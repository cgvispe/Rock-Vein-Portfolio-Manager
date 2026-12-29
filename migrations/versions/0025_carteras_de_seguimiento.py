"""varias carteras de seguimiento por usuario; la lista que había pasa a la primera"""

import sqlalchemy as sa
from alembic import op

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'watchlists',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name'),
    )
    op.create_table(
        'watchlist_items',
        sa.Column('watchlist_id', sa.Integer(), nullable=False),
        sa.Column('watch_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['watch_id'], ['watches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('watchlist_id', 'watch_id'),
    )
    op.create_index('ix_watchlist_items_watch_id', 'watchlist_items', ['watch_id'])
    op.execute("""
        INSERT INTO watchlists (user_id, name)
        SELECT id, CASE interface WHEN 'en' THEN 'Main' ELSE 'Principal' END FROM users
        WHERE id IN (SELECT user_id FROM watches)
    """)
    op.execute("""
        INSERT INTO watchlist_items (watchlist_id, watch_id)
        SELECT l.id, w.id FROM watches w JOIN watchlists l ON l.user_id = w.user_id
    """)


def downgrade() -> None:
    op.drop_table('watchlist_items')
    op.drop_table('watchlists')
