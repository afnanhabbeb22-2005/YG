"""Local Tesseract adapter; uses the bundled Windows binary and tessdata."""
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from app.services.ocr.contract import Prediction, map_geometry

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_EXE = ROOT / "models" / "tesseract" / "tesseract.exe"
TESSDATA = ROOT / "models" / "tesseract_best"
LANGS = {"fr": "fra", "es": "spa", "it": "ita"}


class TesseractEngine:
    name = "tesseract"

    def __init__(self, executable: Path | None = None, tessdata: Path = TESSDATA):
        self.executable = executable or Path(os.getenv("TESSERACT_EXE", DEFAULT_EXE))
        self.tessdata = Path(os.getenv("TESSDATA_DIR", tessdata))

    def recognize(self, request, *, language=None, psm=6, image_path=None):
        exe = self.executable
        if not exe.is_file():
            raise RuntimeError(f"Tesseract executable not found: {exe}")
        lang = language or request.model or LANGS[request.language]
        model_codes = lang.split("+")
        if any(not re.fullmatch(r"[A-Za-z0-9_-]+", code) for code in model_codes):
            raise RuntimeError("Tesseract model selection contains an invalid language code")
        unavailable = [code for code in model_codes if not (self.tessdata / f"{code}.traineddata").is_file()]
        if unavailable:
            raise RuntimeError(f"Tesseract language/model data unavailable: {', '.join(unavailable)}")
        path = Path(image_path or request.image_path)
        common = ["--tessdata-dir", str(self.tessdata), "-l", lang, "--oem", "1", "--psm", str(psm)]
        env = dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1")
        # Plain text is the actual output scored by the existing Spanish runner;
        # TSV is collected separately for confidence and geometry only.
        proc = subprocess.run([str(exe), str(path), "stdout", *common], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120, env=env)
        if proc.returncode:
            raise RuntimeError(proc.stderr.strip() or f"Tesseract exited {proc.returncode}")
        text = proc.stdout.strip()
        tsv = subprocess.run([str(exe), str(path), "stdout", "tsv", *common], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
        if tsv.returncode:
            raise RuntimeError(tsv.stderr.strip() or f"Tesseract TSV exited {tsv.returncode}")
        rows = tsv.stdout.splitlines()
        words, boxes, confs = [], [], []
        for row in rows[1:]:
            cols = row.split("\t", 11)
            if len(cols) < 12 or not cols[11].strip():
                continue
            try:
                conf = float(cols[10])
                x, y, w, h = map(int, cols[6:10])
            except ValueError:
                continue
            words.append(cols[11].strip())
            boxes.append([x, y, x + w, y + h])
            if conf >= 0:
                confs.append(conf / 100.0)
        # Coordinate envelope for a full-page Tesseract result.
        geometry = None
        if boxes:
            geometry = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                        max(b[2] for b in boxes), max(b[3] for b in boxes)]
            from PIL import Image
            with Image.open(path) as image:
                geometry = map_geometry(geometry, request, image.size)
        tsv_text = " ".join(words)
        tsv_confidence = sum(confs) / len(confs) if confs else None
        aligned = tsv_text == text
        source_boxes = []
        if boxes and request.source_bbox:
            from PIL import Image
            with Image.open(path) as image:
                source_boxes = [map_geometry(box, request, image.size) for box in boxes]
        return Prediction(self.name, text,
                          tsv_confidence if aligned else None,
                          geometry if aligned else None, model_id=f"tessdata_best/{lang}",
                          engine_version=self.version(), raw={"words": words, "word_boxes": boxes,
                                                              "word_boxes_source": source_boxes,
                                                              "language": lang, "psm": psm,
                                                              "tsv_alternative_text": tsv_text},
                          alternatives=([{"text": tsv_text, "confidence": tsv_confidence,
                                         "geometry": geometry, "source": "tesseract_tsv"}]
                                       if tsv_text and not aligned else []))

    @lru_cache(maxsize=1)
    def version(self):
        proc = subprocess.run([str(self.executable), "--version"], capture_output=True,
                              text=True, timeout=10)
        return proc.stdout.splitlines()[0] if proc.returncode == 0 else None
