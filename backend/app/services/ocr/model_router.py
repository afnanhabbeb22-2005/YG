"""Deterministic provisional model routing from saved local benchmarks."""
from app.services.ocr.tesseract_engine import LANGS


class ModelRouter:
    def route(self, language, text_mode, quality="clear", requested=None, preprocessing_profile=None):
        if requested:
            if requested not in {"tesseract", "paddleocr", "kraken"}:
                raise ValueError(f"Unsupported recognition engine: {requested}")
            provisional, fallbacks = self.route(language, text_mode, quality,
                                                preprocessing_profile=preprocessing_profile)
            ordered = [provisional] + fallbacks
            return requested, [candidate for candidate in ordered if candidate.split(":", 1)[0] != requested]
        if text_mode == "handwritten":
            return "kraken", []
        if preprocessing_profile == "degraded_print" and language == "fr":
            return "tesseract", ["tesseract:fra+frm", "paddleocr"]
        if language == "fr" and quality == "degraded":
            # French degraded print benchmark favored Tesseract; retry with the
            # historical French model only when the primary prediction is empty.
            return "tesseract", ["tesseract:fra+frm"]
        if language == "es":
            # SPA_VAL_001 accelerated run explicitly used spa primary, Paddle only
            # for empty predictions, then padded PSM 7/13 as the final retry.
            return "tesseract:spa:psm7", ["paddleocr", "tesseract:spa:pad"]
        if language in {"fr", "it"}:
            return "paddleocr", ["tesseract"]
        if language not in LANGS:
            raise ValueError(f"Unsupported language: {language}")
        return "paddleocr", ["tesseract"]


model_router = ModelRouter()
