"""Platform-managed organisation module agreements; retain existing access."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '055_tenant_modules'
down_revision = '054_leave_country_rules'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('tenants',sa.Column('enabled_modules',JSONB(),nullable=True))


def downgrade():
    op.drop_column('tenants','enabled_modules')
