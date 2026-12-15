"""Add evidence review state, concurrency and append-only audit events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects import postgresql

revision = "f41d9a72c6b3"
down_revision = "d27c6fa18a01"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("guidelines", sa.Column("checksum_sha256", sa.String(64)))
    op.add_column("guidelines", sa.Column("source_metadata", postgresql.JSONB(), nullable=False,
                                           server_default=sa.text("'{}'::jsonb")))
    op.add_column("extraction_results", sa.Column("review_status", sa.String(30), nullable=False, server_default="machine_draft"))
    op.add_column("extraction_results", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "extraction_audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id")),
        sa.Column("result_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("extraction_results.id")),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("processing_jobs.id")),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("extraction_templates.id")),
        sa.Column("template_version", sa.Integer()), sa.Column("field_id", sa.String(100)),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("previous_value", postgresql.JSONB()), sa.Column("new_value", postgresql.JSONB()),
        sa.Column("previous_status", sa.String(50)), sa.Column("new_status", sa.String(50)),
        sa.Column("reviewer_identity", sa.String(255)), sa.Column("notes", sa.Text()),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for column in ("project_id", "document_id", "result_id"):
        op.create_index(f"ix_extraction_audit_events_{column}", "extraction_audit_events", [column])

def downgrade():
    op.drop_table("extraction_audit_events")
    op.drop_column("extraction_results", "version")
    op.drop_column("extraction_results", "review_status")
    op.drop_column("guidelines", "source_metadata")
    op.drop_column("guidelines", "checksum_sha256")
