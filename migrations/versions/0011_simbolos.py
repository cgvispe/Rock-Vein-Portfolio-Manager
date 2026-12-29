"""lista pública de valores cotizados"""

import sqlalchemy as sa
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'symbols',
        sa.Column('code', sa.String(length=2), nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('seen_on', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('code', 'symbol'),
    )
    op.create_table(
        'symbol_lists',
        sa.Column('code', sa.String(length=2), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('next', sa.Text(), nullable=True),
        sa.Column('started_on', sa.Date(), nullable=False),
        sa.Column('finished_on', sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint('code', 'kind'),
    )


def downgrade() -> None:
    op.drop_table('symbol_lists')
    op.drop_table('symbols')
