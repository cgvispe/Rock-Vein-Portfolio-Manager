"""idioma de los análisis"""

import sqlalchemy as sa
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ('users', 'analyses'):
        op.add_column(table, sa.Column(
            'language', sa.String(length=2), server_default='es', nullable=False
        ))


def downgrade() -> None:
    for table in ('analyses', 'users'):
        op.drop_column(table, 'language')
