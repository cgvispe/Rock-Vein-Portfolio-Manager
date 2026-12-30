"""copia de los documentos que se leyeron en cada análisis"""

import sqlalchemy as sa
from alembic import op

revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'source_copies',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('kind', sa.String(length=3), nullable=False),
        sa.Column('body', sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.add_column('analysis_sources', sa.Column('copy_id', sa.String(length=32), nullable=True))
    op.create_index('ix_analysis_sources_copy_id', 'analysis_sources', ['copy_id'])


def downgrade() -> None:
    op.drop_index('ix_analysis_sources_copy_id', table_name='analysis_sources')
    op.drop_column('analysis_sources', 'copy_id')
    op.drop_table('source_copies')
