
import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Integer,
    BigInteger,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
    CheckConstraint
)

from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


# 1. Client projects
class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    name: Mapped[str] = mapped_column(
        String(255), nullable=False
    )

    description: Mapped[str | None] = mapped_column(Text)

    client_name: Mapped[str | None] = mapped_column(String(255))

    languages: Mapped[list] = mapped_column(
        JSONB, default=list
    )

    document_type: Mapped[str | None] = mapped_column(String(100))

    status: Mapped[str] = mapped_column(
        String(50), default="active"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("global_role IN ('administrator', 'user')", name="ck_user_global_role"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    global_role: Mapped[str] = mapped_column(String(30), nullable=False, default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_membership_user"),
        CheckConstraint("role IN ('project_manager', 'reviewer', 'viewer')", name="ck_project_membership_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# 2. Uploaded documents
class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )

    original_filename: Mapped[str] = mapped_column(String(500))

    storage_path: Mapped[str] = mapped_column(Text)

    file_type: Mapped[str] = mapped_column(String(100))

    file_size: Mapped[int] = mapped_column(BigInteger)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), index=True)

    total_pages: Mapped[int] = mapped_column(
        Integer, default=0
    )

    detected_language: Mapped[str | None] = mapped_column(
        String(100)
    )

    status: Mapped[str] = mapped_column(
        String(50), default="uploaded"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# 3. Individual document pages
class DocumentPage(Base):
    __tablename__ = "document_pages"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "page_number",
            name="uq_document_page"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id"), index=True
    )

    page_number: Mapped[int] = mapped_column(Integer)

    image_path: Mapped[str] = mapped_column(Text)

    processed_image_path: Mapped[str | None] = mapped_column(Text)

    detected_language: Mapped[str | None] = mapped_column(
        String(100)
    )

    detected_script: Mapped[str | None] = mapped_column(
        String(100)
    )

    text_type: Mapped[str | None] = mapped_column(String(50))

    raw_text: Mapped[str | None] = mapped_column(Text)

    status: Mapped[str] = mapped_column(
        String(50), default="pending"
    )

    quality_assessment: Mapped[dict | None] = mapped_column(JSONB)
    preprocessing_profile: Mapped[str | None] = mapped_column(String(50))
    quality_assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# 4. Client guidelines
class Guideline(Base):
    __tablename__ = "guidelines"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )

    title: Mapped[str] = mapped_column(String(255))

    original_filename: Mapped[str | None] = mapped_column(
        String(500)
    )

    storage_path: Mapped[str | None] = mapped_column(Text)

    guideline_text: Mapped[str | None] = mapped_column(Text)

    parsed_rules: Mapped[dict] = mapped_column(
        JSONB, default=dict
    )

    version: Mapped[int] = mapped_column(
        Integer, default=1
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True
    )

    checksum_sha256: Mapped[str | None] = mapped_column(String(64))

    source_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# 5. Dynamic Excel extraction templates
class ExtractionTemplate(Base):
    __tablename__ = "extraction_templates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )

    guideline_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("guidelines.id")
    )

    name: Mapped[str] = mapped_column(String(255))

    description: Mapped[str | None] = mapped_column(Text)

    template_file_path: Mapped[str | None] = mapped_column(Text)

    field_schema: Mapped[dict] = mapped_column(
        JSONB, default=dict
    )

    version: Mapped[int] = mapped_column(
        Integer, default=1
    )

    output_language: Mapped[str] = mapped_column(
        String(100), default="original"
    )

    is_approved: Mapped[bool] = mapped_column(
        Boolean, default=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# 6. Background processing jobs
class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id"), index=True
    )

    template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("extraction_templates.id")
    )

    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    task_id: Mapped[str | None] = mapped_column(String(255))

    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)

    job_type: Mapped[str] = mapped_column(
        String(100), default="document_processing"
    )

    status: Mapped[str] = mapped_column(
        String(50), default="queued"
    )

    progress: Mapped[int] = mapped_column(
        Integer, default=0
    )

    current_stage: Mapped[str | None] = mapped_column(
        String(100)
    )

    error_message: Mapped[str | None] = mapped_column(Text)

    processing_config: Mapped[dict] = mapped_column(
        JSONB, default=dict
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


class RecognitionRecord(Base):
    """Immutable machine recognition output for a page and processing job."""
    __tablename__ = "recognition_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_pages.id"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_jobs.id"), index=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    text_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    selected_engine: Mapped[str | None] = mapped_column(String(50))
    model_id: Mapped[str | None] = mapped_column(String(500))
    engine_version: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[float | None] = mapped_column(Float)
    geometry: Mapped[list | None] = mapped_column(JSONB)
    raw_predictions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    routing_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    processing_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    comparison: Mapped[dict | None] = mapped_column(JSONB)


class ExtractionResult(Base):
    """One logical record produced from an approved, versioned template."""
    __tablename__ = "extraction_results"
    __table_args__ = (UniqueConstraint("job_id", "record_index", name="uq_extraction_record_index"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), index=True)
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extraction_templates.id"))
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)
    record_index: Mapped[int] = mapped_column(Integer, nullable=False)
    fields: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    human_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    model_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="ollama")
    model_name: Mapped[str | None] = mapped_column(String(255))
    model_error: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="machine_draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    validation_results: Mapped[dict | None] = mapped_column(JSONB)

    __mapper_args__ = {"version_id_col": version}


class ClientWorkbookTemplate(Base):
    """An uploaded, project-scoped XLSX template and user-approved mapping."""
    __tablename__ = "client_workbook_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    worksheet_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    mapping_config: Mapped[dict | None] = mapped_column(JSONB)
    mapping_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExportJob(Base):
    """Persistent project export state and immutable input provenance."""
    __tablename__ = "export_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    client_template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client_workbook_templates.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    request_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    record_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BulkUploadBatch(Base):
    """Persistent logical batch for resumable large-document ingestion."""
    __tablename__ = "bulk_upload_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    extraction_template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("extraction_templates.id", ondelete="SET NULL"))
    extraction_template_version: Mapped[int | None] = mapped_column(Integer)
    client_template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client_workbook_templates.id", ondelete="SET NULL"))
    recognition_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    expected_file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expected_total_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    uploaded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_processing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="uploading")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    upload_progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_by: Mapped[str | None] = mapped_column(String(255))
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class BulkUploadItem(Base):
    """One persistent file entry in a logical upload batch."""
    __tablename__ = "bulk_upload_items"
    __table_args__ = (UniqueConstraint("batch_id", "manifest_index", name="uq_bulk_item_manifest_index"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bulk_upload_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    duplicate_of_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    manifest_index: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    storage_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    duplicate_decision: Mapped[str | None] = mapped_column(String(30))
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    recognition_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"))
    extraction_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    processing_stage: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    permanent_error: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    claimed_by: Mapped[str | None] = mapped_column(String(255))
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExtractionAuditEvent(Base):
    """Append-only audit record for schema/review changes."""
    __tablename__ = "extraction_audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"), index=True)
    result_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("extraction_results.id"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("processing_jobs.id"))
    guideline_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("guidelines.id"), index=True)
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("extraction_templates.id"))
    template_version: Mapped[int | None] = mapped_column(Integer)
    field_id: Mapped[str | None] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_value: Mapped[dict | None] = mapped_column(JSONB)
    new_value: Mapped[dict | None] = mapped_column(JSONB)
    previous_status: Mapped[str | None] = mapped_column(String(50))
    new_status: Mapped[str | None] = mapped_column(String(50))
    reviewer_identity: Mapped[str | None] = mapped_column(String(255))
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
