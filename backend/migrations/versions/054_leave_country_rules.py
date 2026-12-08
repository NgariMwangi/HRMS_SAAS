"""Independent leave settings for each company country, retaining existing IDs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "054_leave_country_rules"
down_revision = "053_company_branding"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('leave_types', sa.Column('country_rules', JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column('leave_types', sa.Column('country_specific', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('leave_types', 'country_specific')
    op.drop_column('leave_types', 'country_rules')
