"""Persist batch-stage checkpoints, durable claims and retry metadata."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "6f4a7b8c9d0e"
down_revision = "9c1d2e3f4a5b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("bulk_upload_batches", sa.Column("claimed_by", sa.String(255), nullable=True))
    op.add_column("bulk_upload_batches", sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bulk_upload_batches", sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"))
    op.add_column("bulk_upload_items", sa.Column("processing_stage", sa.String(30), nullable=False, server_default="pending"))
    op.add_column("bulk_upload_items", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("bulk_upload_items", sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bulk_upload_items", sa.Column("permanent_error", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("bulk_upload_items", sa.Column("claimed_by", sa.String(255), nullable=True))
    op.add_column("bulk_upload_items", sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bulk_upload_items", sa.Column("stage_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bulk_upload_items", sa.Column("stage_completed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_bulk_upload_items_processing_stage", "bulk_upload_items", ["processing_stage"])
    op.create_index("ix_bulk_upload_batches_claim_expires_at", "bulk_upload_batches", ["claim_expires_at"])
    op.create_index("ix_bulk_upload_items_claim_expires_at", "bulk_upload_items", ["claim_expires_at"])


def downgrade():
    op.drop_index("ix_bulk_upload_items_claim_expires_at", table_name="bulk_upload_items")
    op.drop_index("ix_bulk_upload_batches_claim_expires_at", table_name="bulk_upload_batches")
    op.drop_index("ix_bulk_upload_items_processing_stage", table_name="bulk_upload_items")
    op.drop_column("bulk_upload_items", "stage_completed_at")
    op.drop_column("bulk_upload_items", "stage_started_at")
    op.drop_column("bulk_upload_items", "claim_expires_at")
    op.drop_column("bulk_upload_items", "claimed_by")
    op.drop_column("bulk_upload_items", "permanent_error")
    op.drop_column("bulk_upload_items", "next_retry_at")
    op.drop_column("bulk_upload_items", "retry_count")
    op.drop_column("bulk_upload_items", "processing_stage")
    op.drop_column("bulk_upload_batches", "metrics")
    op.drop_column("bulk_upload_batches", "claim_expires_at")
    op.drop_column("bulk_upload_batches", "claimed_by")
