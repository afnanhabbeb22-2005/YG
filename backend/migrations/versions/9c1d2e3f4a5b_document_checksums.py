"""Index SHA-256 checksums for project duplicate detection."""
from alembic import op
import sqlalchemy as sa

revision = "9c1d2e3f4a5b"
down_revision = "7a1b2c3d4e5f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("checksum_sha256", sa.String(64), nullable=True))
    op.create_index("ix_documents_checksum_sha256", "documents", ["checksum_sha256"])


def downgrade():
    op.drop_index("ix_documents_checksum_sha256", table_name="documents")
    op.drop_column("documents", "checksum_sha256")
