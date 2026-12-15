"""Link audit events to versioned guidelines."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "4cb58f2f0ab1"
down_revision = "f41d9a72c6b3"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("extraction_audit_events", sa.Column("guideline_id", postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("guidelines.id"), nullable=True))
    op.create_index("ix_extraction_audit_events_guideline_id", "extraction_audit_events", ["guideline_id"])

def downgrade():
    op.drop_index("ix_extraction_audit_events_guideline_id", table_name="extraction_audit_events")
    op.drop_column("extraction_audit_events", "guideline_id")
