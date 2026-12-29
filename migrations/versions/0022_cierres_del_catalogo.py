"""último cierre y dinero negociado de las compañías del catálogo"""

import sqlalchemy as sa
from alembic import op

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'company_closes',
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('code', sa.String(length=2), nullable=False),
        sa.Column('asked_on', sa.Date(), nullable=False),
        sa.Column('outcome', sa.String(length=4), nullable=False),
        sa.Column('price', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('day', sa.Date(), nullable=True),
        sa.Column('currency', sa.String(length=3), nullable=True),
        sa.Column('traded', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('days', sa.Integer(), nullable=True),
        sa.Column('weekdays', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('company_key'),
    )


def downgrade() -> None:
    op.drop_table('company_closes')
