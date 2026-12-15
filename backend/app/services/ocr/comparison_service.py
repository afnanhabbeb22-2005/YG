"""Compare OCR/HTR alternatives without converting uncertainty into transcription."""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Iterable


class RecognitionComparisonService:
    @staticmethod
    def _ratio(left: str, right: str) -> float:
        return round(SequenceMatcher(None, left.casefold(), right.casefold()).ratio(), 4)

    def compare(self, predictions: Iterable[dict]) -> dict:
        usable = []
        for prediction in predictions:
            if not isinstance(prediction, dict):
                continue
            text = str(prediction.get("text") or "").strip()
            if not text:
                continue
            usable.append({
                "engine": prediction.get("engine"),
                "model_id": prediction.get("model_id"),
                "text": text,
                "confidence": prediction.get("confidence"),
                "error": prediction.get("error"),
                "geometry": prediction.get("geometry"),
            })
        alternatives = []
        for index, left in enumerate(usable):
            for right in usable[index + 1:]:
                alternatives.append({
                    "left_engine": left["engine"],
                    "right_engine": right["engine"],
                    "similarity": self._ratio(left["text"], right["text"]),
                    "disagree": left["text"].casefold().strip() != right["text"].casefold().strip(),
                })
        unique_texts = {}
        for prediction in usable:
            unique_texts[prediction["text"].casefold()] = prediction
        selected = unique_texts.get(str(next(iter(unique_texts), "")), None)
        return {
            "usable_alternative_count": len(usable),
            "unique_normalized_readings": len(unique_texts),
            "disagreement_count": sum(item["disagree"] for item in alternatives),
            "comparisons": alternatives,
            "alternatives": usable,
            "uncertainty": "unknown" if len(unique_texts) > 1 else ("none" if usable else "no_text"),
        }


recognition_comparison_service = RecognitionComparisonService()
