"""consumo de la IA, petición a petición"""

import sqlalchemy as sa
from alembic import op

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ai_calls',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('analysis_id', sa.Integer(), nullable=True),
        sa.Column('step', sa.String(length=20), nullable=False),
        sa.Column('provider', sa.String(length=40), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('tokens_in', sa.Integer(), server_default='0', nullable=False),
        sa.Column('cache_write', sa.Integer(), server_default='0', nullable=False),
        sa.Column('cache_read', sa.Integer(), server_default='0', nullable=False),
        sa.Column('tokens_out', sa.Integer(), server_default='0', nullable=False),
        sa.Column('searches', sa.Integer(), server_default='0', nullable=False),
        sa.Column('cost', sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column('uncertain', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['analysis_id'], ['analyses.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_calls_analysis_id', 'ai_calls', ['analysis_id'])
    op.create_index('ix_ai_calls_user_id', 'ai_calls', ['user_id'])
    # Lo gastado hasta ahora solo consta como total: entra como un paso sin reparto. El modelo se
    # deja vacío porque la búsqueda y los agentes usaban dos distintos.
    op.execute(
        "insert into ai_calls (user_id, analysis_id, step, provider, model, tokens_in, tokens_out,"
        " cost, created_at) select user_id, id, 'anterior', provider, '', tokens_in, tokens_out,"
        " cost, coalesce(finished_at, created_at) from analyses where cost > 0 or tokens_in > 0"
    )
    op.execute(
        "insert into ai_calls (user_id, step, provider, model, cost, created_at)"
        " select user_id, 'nota', provider, model, cost, created_at from note_reviews"
    )


def downgrade() -> None:
    op.drop_table('ai_calls')
