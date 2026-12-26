"""Copia dos dados da forma de pagamento cadastrada na emissao de NF-e/NFC-e

Revision ID: b2d8f4a6c917
Revises: a7c3e9f1b524
Create Date: 2026-12-26 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2d8f4a6c917'
down_revision: Union[str, Sequence[str], None] = 'a7c3e9f1b524'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('emissoes_nfe', sa.Column('nome_pagamento', sa.String(length=60), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('cnpj_credenciadora', sa.String(length=14), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('bandeira_pagamento', sa.String(length=2), nullable=True))


def downgrade() -> None:
    for coluna in ('bandeira_pagamento', 'cnpj_credenciadora', 'nome_pagamento'):
        op.drop_column('emissoes_nfe', coluna)
