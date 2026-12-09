"""Public applications with email-based private access, without login accounts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '060_public_recruitment'
down_revision = '059_holiday_countries'
branch_labels = None
depends_on = None


def upgrade():
    for name in ['public_enabled', 'applicant_edit_enabled']:
        op.add_column('recruitment_jobs', sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))
    for name, kind in [('applicant_data', JSONB()), ('applicant_cv_name', sa.String(255)), ('applicant_cv_type', sa.String(100)), ('applicant_cv_data', sa.LargeBinary()), ('tracking_digest', sa.String(64)), ('tracking_expires_at', sa.DateTime(timezone=True)), ('tracking_sent_at', sa.DateTime(timezone=True))]:
        op.add_column('recruitment_applications', sa.Column(name, kind, nullable=True))
    op.create_table('recruitment_public_limits', sa.Column('key', sa.String(64), primary_key=True), sa.Column('count', sa.Integer(), nullable=False), sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('recruitment_public_limits')
    for name in ['applicant_data', 'applicant_cv_name', 'applicant_cv_type', 'applicant_cv_data', 'tracking_digest', 'tracking_expires_at', 'tracking_sent_at']:
        op.drop_column('recruitment_applications', name)
    for name in ['public_enabled', 'applicant_edit_enabled']:
        op.drop_column('recruitment_jobs', name)
