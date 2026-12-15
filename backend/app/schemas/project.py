
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


# Common project fields
class ProjectBase(BaseModel):

    name: str = Field(
        min_length=1,
        max_length=255
    )

    description: str | None = None

    client_name: str | None = Field(
        default=None,
        max_length=255
    )

    languages: list[str] = Field(
        default_factory=list
    )

    document_type: str | None = Field(
        default=None,
        max_length=100
    )


# Schema for creating projects
class ProjectCreate(ProjectBase):
    pass


# Schema for updating projects
class ProjectUpdate(BaseModel):

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255
    )

    description: str | None = None

    client_name: str | None = Field(
        default=None,
        max_length=255
    )

    languages: list[str] | None = None

    document_type: str | None = Field(
        default=None,
        max_length=100
    )


# Schema for API responses
class ProjectResponse(ProjectBase):

    id: UUID
    status: str
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True
    )
