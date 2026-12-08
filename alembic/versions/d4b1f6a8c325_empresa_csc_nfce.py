"""empresa: CSC da NFC-e (identificador e codigo cifrado)

Revision ID: d4b1f6a8c325
Revises: c3a9e5f7b214
Create Date: 2026-12-08 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4b1f6a8c325'
down_revision: Union[str, Sequence[str], None] = 'c3a9e5f7b214'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('empresas', sa.Column('nfce_id_csc', sa.String(length=6), nullable=True))
    op.add_column('empresas', sa.Column('nfce_csc_cifrado', sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('empresas', 'nfce_csc_cifrado')
    op.drop_column('empresas', 'nfce_id_csc')
