"""Vacancy CV/resume choice and uploaded cover letters."""
from alembic import op
import sqlalchemy as sa

revision = '061_recruitment_documents'
down_revision = '060_public_recruitment'
branch_labels = None
depends_on = None


def upgrade():
    for table in ['recruitment_jobs', 'recruitment_applications']:
        op.add_column(table, sa.Column('application_document_type', sa.String(10), nullable=False, server_default='CV'))
    for name, kind in [('cover_letter_name', sa.String(255)), ('cover_letter_type', sa.String(100)), ('cover_letter_data', sa.LargeBinary())]:
        op.add_column('recruitment_applications', sa.Column(name, kind, nullable=True))


def downgrade():
    for name in ['cover_letter_name', 'cover_letter_type', 'cover_letter_data']:
        op.drop_column('recruitment_applications', name)
    for table in ['recruitment_applications', 'recruitment_jobs']:
        op.drop_column(table, 'application_document_type')
