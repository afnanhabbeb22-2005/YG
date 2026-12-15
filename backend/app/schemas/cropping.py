
from uuid import UUID

from pydantic import BaseModel, Field


class RegionResponse(BaseModel):

    region_number: int

    image_path: str

    bbox: list[int] = Field(
        min_length=4,
        max_length=4
    )

    width: int
    height: int
    area_ratio: float


class CroppingResponse(BaseModel):

    page_id: UUID

    original_image: str

    original_width: int
    original_height: int

    total_regions: int

    fallback_used: bool

    preview_path: str

    regions: list[RegionResponse]

    metadata_path: str | None = None

    removed_files: list[str] = Field(
        default_factory=list
    )
