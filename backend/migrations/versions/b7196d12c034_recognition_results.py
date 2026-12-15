"""Persist OCR/HTR candidates and provenance.

Revision ID: b7196d12c034
Revises: 784458bf7505
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b7196d12c034"
down_revision: Union[str, Sequence[str], None] = "784458bf7505"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recognition_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("page_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_pages.id"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("processing_jobs.id"), nullable=False),
        sa.Column("language", sa.String(10), nullable=False),
        sa.Column("text_mode", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("selected_engine", sa.String(50)),
        sa.Column("model_id", sa.String(500)),
        sa.Column("engine_version", sa.String(100)),
        sa.Column("confidence", sa.Float()),
        sa.Column("geometry", postgresql.JSONB()),
        sa.Column("raw_predictions", postgresql.JSONB(), nullable=False),
        sa.Column("review_required", sa.Boolean(), nullable=False),
        sa.Column("routing_reason", sa.Text(), nullable=False),
        sa.Column("processing_seconds", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_recognition_results_page_id", "recognition_results", ["page_id"])
    op.create_index("ix_recognition_results_job_id", "recognition_results", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_recognition_results_job_id", table_name="recognition_results")
    op.drop_index("ix_recognition_results_page_id", table_name="recognition_results")
    op.drop_table("recognition_results")
