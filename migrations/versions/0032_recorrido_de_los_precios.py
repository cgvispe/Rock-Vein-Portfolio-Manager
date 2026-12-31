"""recorrido de los precios de los últimos días y hora de lo recibido por el canal continuo"""

import sqlalchemy as sa
from alembic import op

revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('company_prices', sa.Column('heard_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        'price_points',
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('minute', sa.DateTime(timezone=True), nullable=False),
        sa.Column('price', sa.Numeric(precision=24, scale=8), nullable=False),
        sa.PrimaryKeyConstraint('key', 'minute'),
    )


def downgrade() -> None:
    op.drop_table('price_points')
    op.drop_column('company_prices', 'heard_at')
