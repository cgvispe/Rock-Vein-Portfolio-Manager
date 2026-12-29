"""hora, cierre anterior, máximo y mínimo del día de cada cotización"""

import sqlalchemy as sa
from alembic import op

revision = '0018'
down_revision = '0015'
branch_labels = None
depends_on = None

DAY = ('previous', 'high', 'low')
TIMES = ('at', 'asked_at')


def upgrade() -> None:
    for name in DAY:
        op.add_column('company_prices', sa.Column(name, sa.Numeric(precision=24, scale=8), nullable=True))
    for name in TIMES:
        op.add_column('company_prices', sa.Column(name, sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Los fondos de referencia no son compañías: la versión anterior no los conoce.
    op.execute("delete from company_prices where company_key like 'fondo:%'")
    for name in (*DAY, *TIMES):
        op.drop_column('company_prices', name)
