"""Single-use password recovery and session revocation for tenant accounts."""
from alembic import op
import sqlalchemy as sa

revision = '058_password_reset'
down_revision = '057_transfer_leave'
branch_labels = None
depends_on = None


def upgrade():
    for table in ['users', 'platform_admins']:
        op.add_column(table, sa.Column('auth_version', sa.Integer(), server_default='0', nullable=False))
        op.add_column(table, sa.Column('password_reset_digest', sa.String(64), nullable=True))
        op.add_column(table, sa.Column('password_reset_expires_at', sa.DateTime(), nullable=True))
        op.add_column(table, sa.Column('password_reset_requested_at', sa.DateTime(), nullable=True))


def downgrade():
    for table in ['platform_admins', 'users']:
        for name in ['password_reset_requested_at', 'password_reset_expires_at', 'password_reset_digest', 'auth_version']:
            op.drop_column(table, name)
