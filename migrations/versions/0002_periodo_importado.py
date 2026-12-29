"""periodo que cubre cada informe"""

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('broker_reports', sa.Column('from_date', sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column('broker_reports', 'from_date')
