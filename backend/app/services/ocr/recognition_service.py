"""Unified OCR/HTR orchestration with bounded engine reuse and empty-only fallback."""
import logging
import os
import threading
from dataclasses import replace
from time import perf_counter

from app.services.ocr.contract import Prediction, RecognitionResult
from app.services.ocr.kraken_engine import KrakenEngine
from app.services.ocr.model_router import model_router
from app.services.ocr.paddle_engine import PaddleEngine
from app.services.ocr.tesseract_engine import TesseractEngine

logger = logging.getLogger(__name__)


class RecognitionService:
    def __init__(self):
        self.engines = {"tesseract": TesseractEngine(), "paddleocr": PaddleEngine(), "kraken": KrakenEngine()}
        concurrency = max(1, min(int(os.getenv("OCR_MAX_CONCURRENT", "4")), 6))
        self._slots = threading.BoundedSemaphore(concurrency)

    @staticmethod
    def _text(predictions):
        return "\n".join(p.text for p in predictions if p.text.strip()).strip()

    def recognize(self, request, quality="clear"):
        start = perf_counter()
        primary, fallback = model_router.route(request.language, request.text_mode, quality,
                                               request.engine, request.preprocessing_profile)
        primary_name = primary.split(":", 1)[0]
        attempts = []
        selected = None
        reasons = []
        candidates = [primary] + fallback
        for spec in candidates:
            parts = spec.split(":")
            engine_name = parts[0]
            try:
                with self._slots:
                    engine = self.engines[engine_name]
                    engine_request = replace(request, model=request.model if engine_name == primary_name else None)
                    if engine_name == "paddleocr":
                        prediction = engine.recognize(engine_request)
                    elif engine_name == "tesseract":
                        kwargs = {}
                        if len(parts) > 1 and "+" in parts[1]:
                            kwargs["language"] = parts[1]
                        elif len(parts) > 1 and parts[1] in {"fra", "spa", "ita"}:
                            kwargs["language"] = parts[1]
                        if len(parts) > 2 and parts[2].startswith("psm"):
                            kwargs["psm"] = int(parts[2][3:])
                        if len(parts) > 2 and parts[2] == "pad":
                            prediction = self._padded_tesseract(engine_request)
                        else:
                            prediction = [engine.recognize(engine_request, **kwargs)]
                    else:
                        prediction = engine.recognize(engine_request)
                attempts.extend(prediction)
                if self._text(prediction):
                    selected = prediction
                    if engine_name != primary_name:
                        reasons.append(f"empty_or_failed_{primary_name}_fallback_{engine_name}")
                    break
                reasons.append(f"empty_{engine_name}")
            except Exception as exc:
                logger.warning("OCR engine %s failed: %s", engine_name, exc)
                attempts.append(Prediction(engine_name, "", model_id=request.model, error=str(exc)))
                reasons.append(f"failed_{engine_name}")
                # In Spanish routing, Paddle is evaluated after empty Tesseract,
                # even when the Tesseract executable failed.
        text = self._text(selected or [])
        confidence_values = [p.confidence for p in (selected or []) if p.confidence is not None]
        boxes = [p.geometry for p in (selected or []) if p.geometry]
        geometry = None
        if boxes:
            geometry = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                        max(b[2] for b in boxes), max(b[3] for b in boxes)]
        result = RecognitionResult(
            text=text, raw_predictions=attempts,
            selected_engine=selected[0].engine if selected else None,
            language=request.language, text_mode=request.text_mode,
            model_id=selected[0].model_id if selected else None,
            engine_version=selected[0].engine_version if selected else None,
            confidence=sum(confidence_values) / len(confidence_values) if confidence_values else None,
            geometry=geometry, review_required=True,
            status="completed" if text else "failed",
            routing_reason=";".join(reasons) or "primary_prediction", processing_seconds=perf_counter() - start)
        return result

    def _padded_tesseract(self, request):
        from PIL import Image, ImageOps
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from app.services.ocr.contract import Prediction
        engine = self.engines["tesseract"]
        with TemporaryDirectory(prefix="hdai-ocr-") as directory:
            image = Image.open(request.image_path).convert("L")
            target = Path(directory) / "padded.png"
            ImageOps.expand(image, border=10, fill=255).save(target)
            for psm in (7, 13):
                prediction = engine.recognize(request, language="spa", psm=psm, image_path=target)
                prediction.raw["fallback"] = f"grayscale_padding_10px_psm{psm}"
                if prediction.text:
                    return [prediction]
        return [Prediction("tesseract", "", model_id="tessdata_best/spa",
                           raw={"fallback": "grayscale_padding_10px_psm7_then_13"})]


recognition_service = RecognitionService()
