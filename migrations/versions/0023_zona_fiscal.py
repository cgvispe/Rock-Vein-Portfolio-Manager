"""zona fiscal dentro de España"""

import sqlalchemy as sa
from alembic import op

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('tax_region', sa.String(length=10), nullable=True))
    # Hasta ahora «ES» se elegía con el nombre «España, territorio común».
    op.execute("update users set tax_region = 'comun' where tax_country = 'ES'")


def downgrade() -> None:
    op.drop_column('users', 'tax_region')
