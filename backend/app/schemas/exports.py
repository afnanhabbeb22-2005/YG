from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, field_validator


class ExportColumn(BaseModel):
    field_path: str = Field(min_length=1, max_length=300)
    label: str = Field(min_length=1, max_length=255)
    data_type: Literal["string", "integer", "decimal", "boolean", "date", "list", "object"] = "string"
    required: bool = False
    column_index: int | None = Field(default=None, ge=1, le=16_384)


class MappingConfig(BaseModel):
    extraction_template_id: UUID
    worksheet: str = Field(min_length=1, max_length=255)
    header_row: int = Field(default=1, ge=1, le=500)
    start_row: int = Field(default=2, ge=1, le=1_048_576)
    columns: list[ExportColumn] = Field(min_length=1, max_length=500)
    blank_values: Literal["blank", "status_markers"] = "blank"
    include_issues: bool = False
    include_evidence: bool = False
    include_summary: bool = False

    @field_validator("columns")
    @classmethod
    def unique_columns(cls, values):
        paths = [value.field_path for value in values]
        indexes = [value.column_index for value in values if value.column_index is not None]
        if len(paths) != len(set(paths)):
            raise ValueError("Field mappings must not repeat a source field")
        if len(indexes) != len(set(indexes)):
            raise ValueError("Two fields cannot be mapped to the same worksheet column")
        return values


class ExportRequest(BaseModel):
    mode: Literal["verified", "draft"]
    extraction_template_id: UUID
    client_template_id: UUID | None = None
    document_id: UUID | None = None
    batch_id: UUID | None = None
    record_ids: list[UUID] = Field(default_factory=list, max_length=50_000)
    allow_partial: bool = False
    output_filename: str = Field(default="archive-export.xlsx", min_length=1, max_length=255)
    sort_by: Literal["source_order", "newest_first"] = "source_order"
    columns: list[ExportColumn] = Field(default_factory=list, max_length=500)
    blank_values: Literal["blank", "status_markers"] = "blank"
    include_issues: bool = False
    include_evidence: bool = False
    include_summary: bool = False

    @field_validator("record_ids")
    @classmethod
    def unique_records(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("Selected record IDs must be unique")
        return values
