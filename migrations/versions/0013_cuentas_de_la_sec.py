"""cuentas publicadas en la SEC"""

import sqlalchemy as sa
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    amount = sa.Numeric(precision=24, scale=8)
    op.create_table(
        'sec_accounts',
        sa.Column('cik', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('checked_on', sa.Date(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('cash', amount, nullable=True),
        sa.Column('cash_on', sa.Date(), nullable=True),
        sa.Column('investments', amount, nullable=True),
        sa.Column('accession', sa.String(length=20), nullable=False),
        sa.Column('pace', amount, nullable=True),
        sa.Column('invested', sa.Boolean(), nullable=False),
        sa.Column('shares', amount, nullable=True),
        sa.Column('shares_on', sa.Date(), nullable=True),
        sa.Column('shares_before', amount, nullable=True),
        sa.Column('shares_before_on', sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint('cik'),
    )
    op.create_index(op.f('ix_sec_accounts_company_key'), 'sec_accounts', ['company_key'])


def downgrade() -> None:
    op.drop_table('sec_accounts')
