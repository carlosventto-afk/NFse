"""Integracao NFstock: token por empresa e controle de envio nas notas

Revision ID: c7e1a4b9d052
Revises: b4d7e2a9c1f6
Create Date: 2026-12-23 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7e1a4b9d052'
down_revision: Union[str, Sequence[str], None] = 'b4d7e2a9c1f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABELAS = ('emissoes', 'emissoes_nfe')


def upgrade() -> None:
    op.add_column('empresas', sa.Column('nfstock_token_cifrado', sa.Text(), nullable=True))
    op.add_column('empresas', sa.Column('nfstock_ativo_desde', sa.DateTime(timezone=True), nullable=True))
    for tabela in _TABELAS:
        op.add_column(tabela, sa.Column('nfstock_status', sa.String(length=20), nullable=True))
        op.add_column(tabela, sa.Column('nfstock_arquivo_id', sa.String(length=100), nullable=True))
        op.add_column(tabela, sa.Column('nfstock_erro', sa.Text(), nullable=True))
        op.add_column(tabela, sa.Column('nfstock_tentativas', sa.Integer(), server_default='0', nullable=False))
        op.add_column(tabela, sa.Column('nfstock_proxima_tentativa_em', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for tabela in _TABELAS:
        for coluna in ('nfstock_proxima_tentativa_em', 'nfstock_tentativas', 'nfstock_erro',
                       'nfstock_arquivo_id', 'nfstock_status'):
            op.drop_column(tabela, coluna)
    op.drop_column('empresas', 'nfstock_ativo_desde')
    op.drop_column('empresas', 'nfstock_token_cifrado')
