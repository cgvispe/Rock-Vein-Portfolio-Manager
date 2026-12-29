"""precio en directo de los metales"""

import sqlalchemy as sa
from alembic import op

revision = '0021'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'metal_prices',
        sa.Column('symbol', sa.String(length=3), nullable=False),
        sa.Column('price', sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('asked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('previous', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('previous_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('symbol'),
    )


def downgrade() -> None:
    op.drop_table('metal_prices')
