
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):

    id: UUID
    project_id: UUID
    original_filename: str
    file_type: str
    file_size: int
    total_pages: int

    detected_language: str | None = None

    status: str
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True
    )

class DocumentPageResponse(BaseModel):

    id: UUID
    document_id: UUID
    page_number: int
    image_path: str

    processed_image_path: str | None = None
    detected_language: str | None = None
    detected_script: str | None = None
    text_type: str | None = None
    raw_text: str | None = None

    status: str
    quality_assessment: dict | None = None
    preprocessing_profile: str | None = None
    quality_assessed_at: datetime | None = None

    model_config = ConfigDict(
        from_attributes=True
    )


class RenderDocumentResponse(BaseModel):

    document_id: UUID
    total_pages: int
    status: str
    message: str
    pages: list[DocumentPageResponse]
