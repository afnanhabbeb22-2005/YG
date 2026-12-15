"""Persist evidence-linked dynamic extraction records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d27c6fa18a01"
down_revision = "c5a28d7416ef"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "extraction_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("extraction_templates.id"), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column("record_index", sa.Integer(), nullable=False),
        sa.Column("fields", postgresql.JSONB(), nullable=False),
        sa.Column("human_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("model_provider", sa.String(50), nullable=False, server_default="ollama"),
        sa.Column("model_name", sa.String(255)), sa.Column("model_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("job_id", "record_index", name="uq_extraction_record_index"),
    )
    op.create_index("ix_extraction_results_job_id", "extraction_results", ["job_id"])
    op.create_index("ix_extraction_results_document_id", "extraction_results", ["document_id"])

def downgrade():
    op.drop_index("ix_extraction_results_document_id", table_name="extraction_results")
    op.drop_index("ix_extraction_results_job_id", table_name="extraction_results")
    op.drop_table("extraction_results")
