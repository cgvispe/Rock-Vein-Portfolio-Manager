"""documentos de la SEC"""

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'sec_companies',
        sa.Column('cik', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint('cik')
    )
    op.create_table(
        'sec_days',
        sa.Column('day', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('day')
    )
    op.create_table(
        'sec_filings',
        sa.Column('accession', sa.String(length=20), nullable=False),
        sa.Column('company_key', sa.String(length=80), nullable=False),
        sa.Column('cik', sa.Integer(), nullable=False),
        sa.Column('form', sa.String(length=10), nullable=False),
        sa.Column('filed_on', sa.Date(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('cut', sa.Boolean(), nullable=False),
        sa.Column('topics', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('accession')
    )
    op.create_index('ix_sec_filings_company_key', 'sec_filings', ['company_key'])
    op.create_table(
        'sec_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('new', sa.Integer(), nullable=False),
        sa.Column('error', sa.String(length=300), nullable=True),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table(
        'insider_trades',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('accession', sa.String(length=20), nullable=False),
        sa.Column('person', sa.String(length=300), nullable=False),
        sa.Column('role', sa.String(length=300), nullable=False),
        sa.Column('security', sa.String(length=200), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('code', sa.String(length=2), nullable=False),
        sa.Column('acquired', sa.Boolean(), nullable=True),
        sa.Column('shares', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('price', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('owned_after', sa.Numeric(precision=24, scale=8), nullable=True),
        sa.Column('derivative', sa.Boolean(), nullable=False),
        sa.Column('planned', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['accession'], ['sec_filings.accession']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_insider_trades_accession', 'insider_trades', ['accession'])
    op.create_table(
        'note_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('accession', sa.String(length=20), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('provider', sa.String(length=40), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('cost', sa.Numeric(precision=24, scale=8), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['accession'], ['sec_filings.accession']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_note_reviews_accession', 'note_reviews', ['accession'])
    op.create_index('ix_note_reviews_user_id', 'note_reviews', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_note_reviews_user_id', table_name='note_reviews')
    op.drop_index('ix_note_reviews_accession', table_name='note_reviews')
    op.drop_table('note_reviews')
    op.drop_index('ix_insider_trades_accession', table_name='insider_trades')
    op.drop_table('insider_trades')
    op.drop_table('sec_runs')
    op.drop_index('ix_sec_filings_company_key', table_name='sec_filings')
    op.drop_table('sec_filings')
    op.drop_table('sec_days')
    op.drop_table('sec_companies')
