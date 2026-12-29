"""notas y conclusión de la persona en cada análisis"""

import sqlalchemy as sa
from alembic import op

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'study_notes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('analysis_id', sa.Integer(), nullable=False),
        sa.Column('part', sa.String(length=20), nullable=False),
        sa.Column('body', sa.Text(), server_default='', nullable=False),
        sa.Column('stance', sa.String(length=20), server_default='', nullable=False),
        sa.Column('value', sa.Numeric(24, 8), nullable=True),
        sa.Column('change', sa.Text(), server_default='', nullable=False),
        sa.Column(
            'written_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['analysis_id'], ['analyses.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('analysis_id', 'user_id', 'part'),
    )
    op.create_index('ix_study_notes_user_id', 'study_notes', ['user_id'])


def downgrade() -> None:
    op.drop_table('study_notes')
