"""alertas: reglas y avisos"""

import sqlalchemy as sa
from alembic import op

revision = '0016'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'alert_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('target', sa.String(length=110), nullable=False),
        sa.Column('side', sa.String(length=5), nullable=False),
        sa.Column('threshold', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('standard', sa.Boolean(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('snoozed_until', sa.Date(), nullable=True),
        sa.Column('muted', sa.JSON(), nullable=False),
        sa.Column('state', sa.JSON(), nullable=False),
        sa.Column('since', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_alert_rules_user_id'), 'alert_rules', ['user_id'])
    op.create_table(
        'alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('rule_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('mark', sa.String(length=200), nullable=False),
        sa.Column('subject', sa.String(length=110), nullable=False),
        sa.Column('facts', sa.JSON(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('silenced', sa.Boolean(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['rule_id'], ['alert_rules.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'mark'),
    )
    op.create_index(op.f('ix_alerts_rule_id'), 'alerts', ['rule_id'])


def downgrade() -> None:
    op.drop_table('alerts')
    op.drop_table('alert_rules')
