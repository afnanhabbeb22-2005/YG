"""Dynamic, document-type agnostic extraction contracts."""
from typing import Any, Literal
import re
from pydantic import BaseModel, Field, field_validator, model_validator


class FieldDefinition(BaseModel):
    field_id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,99}$")
    display_name: str
    description: str = ""
    data_type: Literal["string", "integer", "decimal", "boolean", "date", "list", "object"]
    required: bool = False
    instructions: str = ""
    constraints: dict[str, Any] = Field(default_factory=dict)
    cardinality: Literal["one", "many"] = "one"
    output_format: str | None = None
    fields: list["FieldDefinition"] = Field(default_factory=list, max_length=200)
    items: "FieldDefinition | None" = None

    @field_validator("constraints")
    @classmethod
    def valid_constraints(cls, value):
        pattern = value.get("pattern")
        if pattern is not None:
            if not isinstance(pattern, str) or len(pattern) > 256:
                raise ValueError("constraints.pattern must be a regular expression up to 256 characters")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid constraints.pattern: {exc}") from exc
        if "labels" in value and (not isinstance(value["labels"], list) or
                                  any(not isinstance(label, str) for label in value["labels"])):
            raise ValueError("constraints.labels must be a list of strings")
        if "enum" in value and not isinstance(value["enum"], list):
            raise ValueError("constraints.enum must be a list")
        return value

    @model_validator(mode="after")
    def shape_matches_type(self):
        for bound in ("minimum", "maximum"):
            if bound in self.constraints and (isinstance(self.constraints[bound], bool)
                    or not isinstance(self.constraints[bound], (int, float))):
                raise ValueError(f"constraints.{bound} must be numeric")
        if (self.constraints.get("minimum") is not None and self.constraints.get("maximum") is not None
                and self.constraints["minimum"] > self.constraints["maximum"]):
            raise ValueError("constraints.minimum cannot exceed constraints.maximum")
        if "allow_missing_approval" in self.constraints and not isinstance(self.constraints["allow_missing_approval"], bool):
            raise ValueError("constraints.allow_missing_approval must be boolean")
        if "date_format" in self.constraints and not isinstance(self.constraints["date_format"], str):
            raise ValueError("constraints.date_format must be a string")
        if self.data_type == "object" and not self.fields:
            raise ValueError("object fields require child fields")
        if self.data_type == "list" and self.items is None:
            raise ValueError("list fields require an items definition")
        if self.data_type not in {"object", "list"} and (self.fields or self.items):
            raise ValueError("only object/list fields can define children")
        return self


class FieldSchema(BaseModel):
    schema_version: int = 1
    instructions: str = ""
    fields: list[FieldDefinition] = Field(max_length=200)

    @model_validator(mode="after")
    def unique_ids(self):
        ids: list[str] = []
        def walk(field, depth=1):
            if depth > 8:
                raise ValueError("field nesting exceeds maximum depth 8")
            ids.append(field.field_id)
            if len(ids) > 500:
                raise ValueError("schema exceeds 500 fields")
            for child in field.fields:
                walk(child, depth + 1)
            if field.items:
                walk(field.items, depth + 1)
        for field in self.fields:
            walk(field)
        if len(ids) != len(set(ids)):
            raise ValueError("field_id values must be unique throughout the schema")
        return self


class GuidelineCreate(BaseModel):
    title: str
    guideline_text: str | None = None
    structured_rules: dict[str, Any] | None = None

class FieldReviewRequest(BaseModel):
    action: Literal["approve", "edit", "reject", "missing", "illegible", "ambiguous", "select_candidate", "reopen"]
    expected_version: int
    value: Any = None
    candidate_index: int | None = None
    evidence: list[dict[str, str]] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=4000)

class RecordReviewRequest(BaseModel):
    action: Literal["submit", "approve", "reject", "reopen"]
    expected_version: int
    acknowledge_missing: bool = False
    notes: str | None = Field(default=None, max_length=4000)

class TemplateCreate(BaseModel):
    name: str
    description: str | None = None
    guideline_id: str | None = None
    field_schema: FieldSchema
    output_language: str = "original"

class InterpretRequest(BaseModel):
    guideline_id: str
    template_name: str

class ExtractionRequest(BaseModel):
    template_version: int | None = None

