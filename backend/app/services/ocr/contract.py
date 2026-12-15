"""Shared, serializable OCR/HTR request and result types."""
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal


Language = Literal["fr", "es", "it"]
TextMode = Literal["printed", "handwritten"]


@dataclass(frozen=True)
class RecognitionRequest:
    image_path: Path
    language: Language
    text_mode: TextMode = "printed"
    engine: str | None = None
    model: str | None = None
    source_bbox: tuple[int, int, int, int] | None = None
    source_size: tuple[int, int] | None = None
    batch_size: int = 1
    segmentation_path: Path | None = None
    preprocessing_profile: str | None = None


@dataclass
class Prediction:
    engine: str
    text: str
    confidence: float | None = None
    geometry: list[float] | None = None
    alternatives: list[dict] = field(default_factory=list)
    model_id: str | None = None
    engine_version: str | None = None
    raw: dict = field(default_factory=dict)
    error: str | None = None

    def to_dict(self):
        result = asdict(self)
        return result


def map_geometry(box, request, image_size):
    """Map local pixel xyxy geometry into the original page coordinate frame."""
    if not box or not request.source_bbox:
        return box
    x1, y1, x2, y2 = request.source_bbox
    width, height = image_size
    if width <= 0 or height <= 0:
        return box
    scale_x, scale_y = (x2 - x1) / width, (y2 - y1) / height
    return [x1 + box[0] * scale_x, y1 + box[1] * scale_y,
            x1 + box[2] * scale_x, y1 + box[3] * scale_y]


@dataclass
class RecognitionResult:
    text: str
    raw_predictions: list[Prediction]
    selected_engine: str | None
    language: str
    text_mode: str
    model_id: str | None
    engine_version: str | None
    confidence: float | None
    geometry: list[float] | None
    review_required: bool
    status: str
    routing_reason: str
    processing_seconds: float

    def to_dict(self):
        return {
            **asdict(self),
            "raw_predictions": [p.to_dict() for p in self.raw_predictions],
            "confidence_is_accuracy": False,
        }
