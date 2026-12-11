"""Optional configurable appraisal sections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "062_appraisal_sections"
down_revision = "061_recruitment_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("appraisal_templates", sa.Column("sections", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))


def downgrade():
    op.drop_column("appraisal_templates", "sections")
