"""McCATMuS adapter through a configured WSL Python/command bridge."""
import json
import os
import subprocess
import threading
from pathlib import Path

from app.services.ocr.contract import Prediction, map_geometry

ROOT = Path(__file__).resolve().parents[4]


class KrakenEngine:
    name = "kraken"

    def __init__(self):
        self._process = None
        self._lock = threading.Lock()

    def _start(self):
        bridge = self._linux_path(Path(__file__).resolve().parents[3] / "kraken_bridge.py")
        command = ["wsl.exe"]
        distro = os.getenv("KRAKEN_WSL_DISTRO", "Ubuntu-24.04")
        user = os.getenv("KRAKEN_WSL_USER", "affu")
        command.extend(["--distribution", distro, "--user", user, "--exec",
                        os.getenv("KRAKEN_WSL_PYTHON", "/home/affu/historical-ai-envs/kraken/bin/python"),
                        bridge, "--server"])
        self._process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         bufsize=1)

    def close(self):
        with self._lock:
            if self._process is None:
                return
            try:
                self._process.stdin.close()
                self._process.wait(timeout=5)
            except Exception:
                self._process.kill()
            self._process = None

    @staticmethod
    def _linux_path(path):
        value = Path(path).resolve()
        drive = value.drive.rstrip(":").lower()
        if not drive:
            return value.as_posix()
        relative = value.as_posix().split(":", 1)[1].lstrip("/")
        return f"/mnt/{drive}/{relative}"

    def recognize(self, request):
        model = request.model or os.getenv("KRAKEN_MODEL", "McCATMuS_nfd_nofix_V1.mlmodel")
        explicit_model = request.model or os.getenv("KRAKEN_MODEL")
        if request.text_mode == "handwritten" and request.language != "fr" and not explicit_model:
            raise RuntimeError(
                f"The default McCATMuS handwriting route is only provisionally validated for French; "
                f"language {request.language!r} is experimental. Select an explicit model to proceed."
            )
        configured_model = os.getenv("KRAKEN_MODEL_PATH")
        if configured_model:
            model_path = Path(configured_model)
        elif request.model and Path(request.model).is_file():
            model_path = Path(request.model)
        else:
            candidates = list((ROOT / "models" / "kraken").rglob(Path(model).name))
            model_path = candidates[0] if candidates else Path(model)
        if not model_path.is_file():
            raise RuntimeError(f"Configured Kraken model is unavailable: {model_path or model}")
        # Existing benchmark segmentation is baseline-based. Require a supplied segmentation file
        # rather than silently applying an unsuitable page segmentation model.
        segmentation = request.segmentation_path
        if not segmentation or not Path(segmentation).is_file():
            raise RuntimeError("Kraken handwriting requires a valid baseline segmentation file")
        payload = json.dumps({"image": self._linux_path(request.image_path),
                              "model": self._linux_path(model_path),
                              "segmentation": self._linux_path(segmentation)})
        with self._lock:
            try:
                if self._process is None or self._process.poll() is not None:
                    self._start()
                self._process.stdin.write(payload + "\n")
                self._process.stdin.flush()
                line = self._process.stdout.readline()
                if not line:
                    raise RuntimeError("Kraken worker stopped without a response")
                data = json.loads(line)
            except Exception:
                if self._process is not None:
                    self._process.kill()
                    self._process = None
                raise
        if data.get("error"):
            raise RuntimeError(data["error"])
        geometry = data.get("geometry")
        if geometry:
            from PIL import Image
            with Image.open(request.image_path) as image:
                geometry = map_geometry(geometry, request, image.size)
                if request.source_bbox:
                    x1, y1, x2, y2 = request.source_bbox
                    sx, sy = (x2 - x1) / image.width, (y2 - y1) / image.height
                    for item in data.get("predictions", []):
                        for key in ("boundary", "baseline"):
                            item[key] = [[x1 + point[0] * sx, y1 + point[1] * sy]
                                         for point in item.get(key, [])]
        return [Prediction(self.name, str(data.get("text", "")), data.get("confidence"),
                           geometry, model_id=model_path.name,
                           engine_version=data.get("engine_version"), raw=data)]
