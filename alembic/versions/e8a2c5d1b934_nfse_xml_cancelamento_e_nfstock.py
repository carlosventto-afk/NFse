"""NFS-e: guarda o XML do evento de cancelamento e controla o envio dele ao NFstock

Revision ID: e8a2c5d1b934
Revises: d3f8b2c6a710
Create Date: 2026-12-28 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e8a2c5d1b934'
down_revision: Union[str, Sequence[str], None] = 'd3f8b2c6a710'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('emissoes', sa.Column('xml_cancelamento', sa.LargeBinary(), nullable=True))
    op.add_column('emissoes', sa.Column('nfstock_cancel_status', sa.String(length=20), nullable=True))
    op.add_column('emissoes', sa.Column('nfstock_cancel_arquivo_id', sa.String(length=100), nullable=True))
    op.add_column('emissoes', sa.Column('nfstock_cancel_erro', sa.Text(), nullable=True))
    op.add_column('emissoes', sa.Column('nfstock_cancel_tentativas', sa.Integer(), server_default='0', nullable=False))
    op.add_column('emissoes', sa.Column('nfstock_cancel_proxima_tentativa_em', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for coluna in ('nfstock_cancel_proxima_tentativa_em', 'nfstock_cancel_tentativas', 'nfstock_cancel_erro',
                   'nfstock_cancel_arquivo_id', 'nfstock_cancel_status', 'xml_cancelamento'):
        op.drop_column('emissoes', coluna)
