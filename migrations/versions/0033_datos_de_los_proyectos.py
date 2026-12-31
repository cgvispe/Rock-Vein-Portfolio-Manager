"""geología, recursos y reservas de los proyectos, copiados por la IA de documentos oficiales"""

import sqlalchemy as sa
from alembic import op

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'project_facts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('project_key', sa.String(length=80), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('country', sa.String(length=60), nullable=False),
        sa.Column('value', sa.JSON(), nullable=False),
        sa.Column('dated', sa.Date(), nullable=True),
        sa.Column('source', sa.String(length=500), nullable=False),
        sa.Column('quote', sa.String(length=900), nullable=False),
        sa.Column('found_on', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'company_key', 'project_key', 'kind'),
    )


def downgrade() -> None:
    op.drop_table('project_facts')
