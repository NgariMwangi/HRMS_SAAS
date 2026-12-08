"""Retain service continuity and employment period dates across company transfers."""
from alembic import op
import sqlalchemy as sa

revision = '056_transfer_terms'
down_revision = '055_tenant_modules'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('employees', sa.Column('service_start_date', sa.Date(), nullable=True))
    op.add_column('employees', sa.Column('employment_period_start_date', sa.Date(), nullable=True))


def downgrade():
    op.drop_column('employees', 'employment_period_start_date')
    op.drop_column('employees', 'service_start_date')
