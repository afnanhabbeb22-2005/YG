"""Persist historical-document page quality and preprocessing profile."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "1a2b3c4d5e6f"
down_revision = "6f4a7b8c9d0e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("document_pages", sa.Column("quality_assessment", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("document_pages", sa.Column("preprocessing_profile", sa.String(50), nullable=True))
    op.add_column("document_pages", sa.Column("quality_assessed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("document_pages", "quality_assessed_at")
    op.drop_column("document_pages", "preprocessing_profile")
    op.drop_column("document_pages", "quality_assessment")
