"""ubicación de los proyectos, escrita a mano o encontrada por la IA"""

import sqlalchemy as sa
from alembic import op

revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'project_places',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('project_key', sa.String(length=80), nullable=False),
        sa.Column('country', sa.String(length=60), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.Column('origin', sa.String(length=4), nullable=False),
        sa.Column('source', sa.String(length=500), nullable=False),
        sa.Column('quote', sa.String(length=600), nullable=False),
        sa.Column('updated_on', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'company_key', 'project_key'),
    )


def downgrade() -> None:
    op.drop_table('project_places')
