"""Ambiente proprio para NF-e e NFC-e (empresas.ambiente fica sendo o da NFS-e)

Revision ID: 0a9b8c7d6e5f
Revises: f1a2b3c4d5e6
Create Date: 2026-12-11 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0a9b8c7d6e5f'
down_revision: Union[str, Sequence[str], None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Default temporario so para preencher as linhas existentes; logo em
    # seguida copia o ambiente atual, para nada mudar de comportamento.
    for coluna in ('ambiente_nfe', 'ambiente_nfce'):
        op.add_column(
            'empresas', sa.Column(coluna, sa.String(length=20), server_default='homologacao', nullable=False),
        )
    op.execute("UPDATE empresas SET ambiente_nfe = ambiente, ambiente_nfce = ambiente")
    for coluna in ('ambiente_nfe', 'ambiente_nfce'):
        op.alter_column('empresas', coluna, server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('empresas', 'ambiente_nfce')
    op.drop_column('empresas', 'ambiente_nfe')
