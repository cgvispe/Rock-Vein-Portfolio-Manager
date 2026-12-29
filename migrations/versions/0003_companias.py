"""compañía de cada valor y correcciones de sus proyectos"""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('instruments', sa.Column('company_key', sa.String(length=80), nullable=True))
    op.create_table(
        'project_edits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('project_key', sa.String(length=80), nullable=False),
        sa.Column('hidden', sa.Boolean(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('metals', sa.JSON(), nullable=False),
        sa.Column('country', sa.String(length=60), nullable=False),
        sa.Column('stage', sa.String(length=40), nullable=False),
        sa.Column('stake', sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column('source', sa.String(length=500), nullable=False),
        sa.Column('updated_on', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'company_key', 'project_key'),
    )


def downgrade() -> None:
    op.drop_table('project_edits')
    op.drop_column('instruments', 'company_key')
