"""historial y actualización de análisis"""

import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('analyses', sa.Column(
        'company_key', sa.String(length=80), server_default='', nullable=False
    ))
    op.add_column('analyses', sa.Column(
        'updates', sa.Integer(), server_default='0', nullable=False
    ))
    op.add_column('analyses', sa.Column('full_on', sa.Date(), nullable=True))
    op.add_column('analysis_sources', sa.Column(
        'carried', sa.Boolean(), server_default=sa.false(), nullable=False
    ))


def downgrade() -> None:
    op.drop_column('analysis_sources', 'carried')
    op.drop_column('analyses', 'full_on')
    op.drop_column('analyses', 'updates')
    op.drop_column('analyses', 'company_key')
