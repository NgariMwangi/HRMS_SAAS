"""Preserve remaining leave and accrual continuity when employment transfers."""
from alembic import op
import sqlalchemy as sa

revision = '057_transfer_leave'
down_revision = '056_transfer_terms'
branch_labels = None
depends_on = None


def upgrade():
    for name, kind in [('transferred_days', sa.Numeric(6, 2)), ('transfer_on', sa.Date()),
                       ('accrual_start_on', sa.Date()), ('entitlement_at_transfer', sa.Numeric(6, 2)),
                       ('closed_on', sa.Date())]:
        op.add_column('leave_balances', sa.Column(name, kind, nullable=True))


def downgrade():
    for name in ['closed_on', 'entitlement_at_transfer', 'accrual_start_on', 'transfer_on', 'transferred_days']:
        op.drop_column('leave_balances', name)
