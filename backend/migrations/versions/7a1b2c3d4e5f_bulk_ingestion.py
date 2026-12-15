"""Add persistent resumable bulk ingestion batches and file items."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "7a1b2c3d4e5f"
down_revision = "8b73c91ad440"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "bulk_upload_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("extraction_template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("extraction_templates.id", ondelete="SET NULL")),
        sa.Column("extraction_template_version", sa.Integer()),
        sa.Column("client_template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("client_workbook_templates.id", ondelete="SET NULL")),
        sa.Column("recognition_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("expected_file_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expected_total_size", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("uploaded_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_processing_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(30), nullable=False, server_default="uploading"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("upload_progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processing_progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text()),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_bulk_upload_batches_project_id", "bulk_upload_batches", ["project_id"])
    op.create_index("ix_bulk_upload_batches_created_by_user_id", "bulk_upload_batches", ["created_by_user_id"])
    op.create_table(
        "bulk_upload_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("bulk_upload_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.Column("duplicate_of_document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.Column("manifest_index", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("checksum_sha256", sa.String(64)),
        sa.Column("file_size", sa.BigInteger()),
        sa.Column("storage_path", sa.Text()),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("duplicate_decision", sa.String(30)),
        sa.Column("processing_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("recognition_job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("processing_jobs.id", ondelete="SET NULL")),
        sa.Column("extraction_job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("processing_jobs.id", ondelete="SET NULL")),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("batch_id", "manifest_index", name="uq_bulk_item_manifest_index"),
    )
    op.create_index("ix_bulk_upload_items_batch_id", "bulk_upload_items", ["batch_id"])
    op.create_index("ix_bulk_upload_items_project_id", "bulk_upload_items", ["project_id"])
    op.create_index("ix_bulk_upload_items_checksum_sha256", "bulk_upload_items", ["checksum_sha256"])


def downgrade():
    op.drop_index("ix_bulk_upload_items_checksum_sha256", table_name="bulk_upload_items")
    op.drop_index("ix_bulk_upload_items_project_id", table_name="bulk_upload_items")
    op.drop_index("ix_bulk_upload_items_batch_id", table_name="bulk_upload_items")
    op.drop_table("bulk_upload_items")
    op.drop_index("ix_bulk_upload_batches_created_by_user_id", table_name="bulk_upload_batches")
    op.drop_index("ix_bulk_upload_batches_project_id", table_name="bulk_upload_batches")
    op.drop_table("bulk_upload_batches")
