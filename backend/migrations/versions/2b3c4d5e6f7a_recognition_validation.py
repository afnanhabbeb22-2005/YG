"""Persist recognition alternatives/comparisons and extraction validation summaries."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "2b3c4d5e6f7a"
down_revision = "1a2b3c4d5e6f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("recognition_results", sa.Column("comparison", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("extraction_results", sa.Column("validation_results", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade():
    op.drop_column("extraction_results", "validation_results")
    op.drop_column("recognition_results", "comparison")
