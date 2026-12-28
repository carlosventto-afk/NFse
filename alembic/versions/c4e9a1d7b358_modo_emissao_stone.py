"""Modo de emissao dos pedidos de servico (manual/automatico) em empresas

Revision ID: c4e9a1d7b358
Revises: b2d8f4a6c917
Create Date: 2026-12-27 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4e9a1d7b358'
down_revision: Union[str, Sequence[str], None] = 'b2d8f4a6c917'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'empresas',
        sa.Column('modo_emissao_stone', sa.String(length=12), server_default='manual', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('empresas', 'modo_emissao_stone')
