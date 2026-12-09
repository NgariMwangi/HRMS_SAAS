"""Allow independent public holiday names per company country."""
from alembic import op
import sqlalchemy as sa

revision = '059_holiday_countries'
down_revision = '058_password_reset'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('uq_public_holiday_name', 'public_holidays', type_='unique')
    op.create_unique_constraint('uq_public_holiday_country_name', 'public_holidays', ['company_id', 'country_id', 'name'])
    op.create_index('uq_public_holiday_shared_name', 'public_holidays', ['company_id', 'name'], unique=True, postgresql_where=sa.text('country_id IS NULL'))
    for name, columns, kind in [('uq_public_holiday_yearly', ['company_id', 'country_id', 'month', 'day'], 'YEARLY'), ('uq_public_holiday_once', ['company_id', 'country_id', 'observed_on'], 'ONCE')]:
        op.drop_index(name, table_name='public_holidays')
        op.create_index(name, 'public_holidays', columns, unique=True, postgresql_where=sa.text(f"kind = '{kind}'"), postgresql_nulls_not_distinct=True)


def downgrade():
    # Refuse conflicting names rather than silently removing country records.
    op.create_unique_constraint('uq_public_holiday_name', 'public_holidays', ['company_id', 'name'])
    for name, columns, kind in [('uq_public_holiday_yearly', ['company_id', 'month', 'day'], 'YEARLY'), ('uq_public_holiday_once', ['company_id', 'observed_on'], 'ONCE')]:
        op.drop_index(name, table_name='public_holidays')
        op.create_index(name, 'public_holidays', columns, unique=True, postgresql_where=sa.text(f"kind = '{kind}'"))
    op.drop_index('uq_public_holiday_shared_name', table_name='public_holidays')
    op.drop_constraint('uq_public_holiday_country_name', 'public_holidays', type_='unique')
