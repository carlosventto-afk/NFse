"""NFstock: controle de envio do evento de cancelamento da NF-e/NFC-e

Revision ID: d3f8b2c6a710
Revises: c7e1a4b9d052
Create Date: 2026-12-26 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd3f8b2c6a710'
down_revision: Union[str, Sequence[str], None] = 'c7e1a4b9d052'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('emissoes_nfe', sa.Column('nfstock_cancel_status', sa.String(length=20), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('nfstock_cancel_arquivo_id', sa.String(length=100), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('nfstock_cancel_erro', sa.Text(), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('nfstock_cancel_tentativas', sa.Integer(), server_default='0', nullable=False))
    op.add_column('emissoes_nfe', sa.Column('nfstock_cancel_proxima_tentativa_em', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for coluna in ('nfstock_cancel_proxima_tentativa_em', 'nfstock_cancel_tentativas', 'nfstock_cancel_erro',
                   'nfstock_cancel_arquivo_id', 'nfstock_cancel_status'):
        op.drop_column('emissoes_nfe', coluna)
