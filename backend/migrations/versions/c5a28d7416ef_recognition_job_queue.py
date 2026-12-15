"""Add recognition idempotency key for Redis-backed worker jobs.

Revision ID: c5a28d7416ef
Revises: b7196d12c034
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c5a28d7416ef"
down_revision: Union[str, Sequence[str], None] = "b7196d12c034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("processing_jobs", sa.Column("idempotency_key", sa.String(length=64), nullable=True))
    op.create_index("ix_processing_jobs_idempotency_key", "processing_jobs", ["idempotency_key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_processing_jobs_idempotency_key", table_name="processing_jobs")
    op.drop_column("processing_jobs", "idempotency_key")
