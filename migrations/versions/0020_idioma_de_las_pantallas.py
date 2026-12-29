"""idioma de las pantallas"""

import sqlalchemy as sa
from alembic import op

revision = '0020'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column(
        'interface', sa.String(length=2), server_default='es', nullable=False
    ))
    # Vacío es «el mismo que la aplicación», que hasta ahora era siempre el español.
    op.alter_column('users', 'language', nullable=True, server_default=None)
    op.execute("update users set language = null where language = 'es'")


def downgrade() -> None:
    op.execute("update users set language = coalesce(language, interface)")
    op.alter_column('users', 'language', nullable=False, server_default='es')
    op.drop_column('users', 'interface')
