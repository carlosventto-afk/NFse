"""Cadastro de formas de pagamento por empresa (tPag, credenciadora e bandeira do cartao)

Revision ID: a7c3e9f1b524
Revises: d3f8b2c6a710
Create Date: 2026-12-26 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'a7c3e9f1b524'
down_revision: Union[str, Sequence[str], None] = 'd3f8b2c6a710'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'formas_pagamento',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('empresa_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('nome', sa.String(length=60), nullable=False),
        sa.Column('codigo_tpag', sa.String(length=2), nullable=False),
        sa.Column('cnpj_credenciadora', sa.String(length=14), nullable=True),
        sa.Column('bandeira', sa.String(length=2), nullable=True),
        sa.Column('ativo', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('criado_em', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'nome', name='uq_forma_pagamento_empresa_nome'),
    )


def downgrade() -> None:
    op.drop_table('formas_pagamento')
