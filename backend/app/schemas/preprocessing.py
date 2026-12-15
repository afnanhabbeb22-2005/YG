
from uuid import UUID

from pydantic import BaseModel


class PreprocessingResponse(BaseModel):

    page_id: UUID
    status: str
    message: str
    processed_image_path: str
    total_variants: int
    variants: dict[str, str]
