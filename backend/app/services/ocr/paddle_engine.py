"""Persistent subprocess adapter for the isolated PaddleOCR environment."""
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

from app.services.ocr.contract import Prediction, map_geometry

ROOT = Path(__file__).resolve().parents[4]
REC_NAME = "latin_PP-OCRv5_mobile_rec"
DET_NAME = "PP-OCRv5_mobile_det"
MODEL_ROOT = ROOT / "models" / "paddleocr" / "official_models"


class PaddleEngine:
    name = "paddleocr"

    def __init__(self):
        self.python = Path(os.getenv("PADDLE_PYTHON", ROOT / "models" / ".venv-paddle" / "Scripts" / "python.exe"))
        self.bridge = Path(__file__).resolve().parents[3] / "paddle_bridge.py"
        self._process = None
        self._worker_dir = None
        self._lock = threading.Lock()

    def _start(self, rec_model_dir, *, detect=True):
        if self._worker_dir is not None:
            self._cleanup_worker()
        if not self.python.is_file():
            raise RuntimeError(f"Dedicated PaddleOCR Python not found: {self.python}")
        if not self.bridge.is_file():
            raise RuntimeError(f"PaddleOCR bridge script not found: {self.bridge}")
        model_paths = [Path(rec_model_dir)] + ([MODEL_ROOT / DET_NAME] if detect else [])
        for path in model_paths:
            if not (path / "inference.pdiparams").is_file():
                raise RuntimeError(f"PaddleOCR model files unavailable: {path}")
        env = dict(os.environ, FLAGS_use_mkldnn="0", OMP_NUM_THREADS="1")
        worker_root = ROOT / "storage" / "temp" / "paddle_bridge"
        worker_root.mkdir(parents=True, exist_ok=True)
        self._worker_dir = worker_root / uuid.uuid4().hex
        self._worker_dir.mkdir()
        self._process = subprocess.Popen([str(self.python), str(self.bridge), "--server", str(self._worker_dir)],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, env=env)

    @staticmethod
    def _selected_rec_model(request):
        selected = request.model or REC_NAME
        candidate = Path(selected)
        if not candidate.is_absolute():
            candidate = MODEL_ROOT / candidate
        candidate = candidate.resolve()
        if not candidate.is_relative_to(MODEL_ROOT.resolve()):
            raise RuntimeError("Paddle recognition model must be selected from the local models directory")
        if not candidate.is_dir():
            raise RuntimeError(f"Paddle recognition model directory not found: {candidate}")
        return candidate.name, candidate

    def _cleanup_worker(self):
        if self._worker_dir is None or not self._worker_dir.exists():
            self._worker_dir = None
            return
        root = (ROOT / "storage" / "temp" / "paddle_bridge").resolve()
        target = self._worker_dir.resolve()
        if not target.is_relative_to(root):
            raise RuntimeError("Refusing to clean a Paddle worker directory outside its temp root")
        for path in target.iterdir():
            if path.is_file():
                path.unlink(missing_ok=True)
        target.rmdir()
        self._worker_dir = None

    def close(self):
        with self._lock:
            if self._process is None:
                self._cleanup_worker()
                return
            try:
                (self._worker_dir / "stop").touch()
                self._process.wait(timeout=5)
            except Exception:
                self._process.kill()
            self._process = None
            self._cleanup_worker()

    def recognize(self, request, *, detect=True):
        rec_model_name, rec_model_dir = self._selected_rec_model(request)
        payload = {"op": "recognize", "image": str(request.image_path), "detect": detect,
                   "batch_size": max(1, min(int(request.batch_size), 32)),
                   "cpu_threads": max(1, min(int(os.getenv("PADDLE_CPU_THREADS", "4")), 8)),
                   "rec_model_name": rec_model_name,
                   "rec_model_dir": str(rec_model_dir),
                   "det_model_dir": str(MODEL_ROOT / DET_NAME)}
        timeout = float(os.getenv("PADDLE_TIMEOUT_SECONDS", "180"))
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                if self._process is not None:
                    self._process = None
                    self._cleanup_worker()
                self._start(rec_model_dir, detect=detect)
            request_id = uuid.uuid4().hex
            request_path = self._worker_dir / f"{request_id}.request.json"
            response_path = self._worker_dir / f"{request_id}.response.json"
            temporary_path = self._worker_dir / f"{request_id}.tmp"
            payload["request_id"] = request_id
            try:
                temporary_path.write_text(json.dumps(payload), encoding="utf-8")
                temporary_path.replace(request_path)
                deadline = time.monotonic() + timeout
                while not response_path.is_file():
                    if self._process.poll() is not None:
                        raise RuntimeError("PaddleOCR worker exited without a response")
                    if time.monotonic() >= deadline:
                        self._process.kill()
                        self._process = None
                        raise RuntimeError(f"PaddleOCR inference exceeded {timeout:g}s timeout")
                    time.sleep(0.05)
                data = json.loads(response_path.read_text(encoding="utf-8"))
                response_path.unlink(missing_ok=True)
                if data.get("error"):
                    raise RuntimeError(data["error"])
            except Exception:
                if self._process is not None and self._process.poll() is not None:
                    self._process = None
                raise
        import cv2
        image = cv2.imread(str(request.image_path))
        if image is None:
            raise RuntimeError(f"Unable to read image: {request.image_path}")
        h, w = image.shape[:2]
        predictions = []
        for item in data.get("predictions", []):
            geometry = map_geometry(item.get("geometry"), request, (w, h))
            raw_item = dict(item)
            polygon = item.get("detected_polygon")
            if polygon and request.source_bbox:
                x1, y1, x2, y2 = request.source_bbox
                sx, sy = (x2 - x1) / w, (y2 - y1) / h
                raw_item["detected_polygon_local"] = polygon
                raw_item["detected_polygon"] = [[x1 + point[0] * sx, y1 + point[1] * sy]
                                                for point in polygon]
            predictions.append(Prediction(
                self.name, str(item.get("text", "")), item.get("confidence"), geometry,
                model_id=item.get("model_id", rec_model_name), engine_version=data.get("engine_version"),
                raw={**raw_item,
                     "paddle_version": data.get("paddle_version"),
                     "detection_used": data.get("detection_used")}))
        return predictions or [Prediction(self.name, "", model_id=rec_model_name,
                                          engine_version=data.get("engine_version"),
                                          raw={"detected_regions": 0, "detect": detect})]
