from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class RecognitionRequestSchema(BaseModel):
    language: Literal["fr", "es", "it"]
    text_mode: Literal["printed", "handwritten"] = "printed"
    engine: Literal["tesseract", "paddleocr", "kraken"] | None = None
    model: str | None = None
    segmentation_paths: dict[int, str] = Field(default_factory=dict)
    quality: Literal["clear", "degraded"] = "clear"
    batch_size: int = Field(default=1, ge=1, le=16)
    preprocessing_profile: Literal["clean_print", "degraded_print", "historical_handwritten",
                                    "low_contrast", "uneven_illumination",
                                    "structured_register"] | None = None


class RecognitionResultSchema(BaseModel):
    id: UUID
    page_id: UUID
    job_id: UUID
    language: str
    text_mode: str
    status: str
    text: str
    selected_engine: str | None
    model_id: str | None
    engine_version: str | None
    confidence: float | None
    geometry: list | None
    raw_predictions: list
    review_required: bool
    routing_reason: str
    processing_seconds: float
    created_at: datetime | None = None


class ProcessingStatusSchema(BaseModel):
    job_id: UUID
    document_id: UUID
    status: str
    progress: int
    current_stage: str | None
    error_message: str | None
    created_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    result_count: int
