"""nfe campos para emissao real (emitente, produto, operacao, cancelamento)

Revision ID: b8f2d4a6c013
Revises: a7e3b5c91d48
Create Date: 2026-12-07 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b8f2d4a6c013'
down_revision: Union[str, Sequence[str], None] = 'a7e3b5c91d48'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('empresas', sa.Column('nome_fantasia', sa.String(length=60), nullable=True))
    op.add_column('empresas', sa.Column('telefone', sa.String(length=14), nullable=True))
    op.add_column('empresas', sa.Column('aliquota_credito_sn', sa.Numeric(precision=5, scale=2), nullable=True))

    op.add_column('produtos', sa.Column('origem', sa.Integer(), server_default='0', nullable=False))
    op.add_column('produtos', sa.Column('gtin', sa.String(length=14), nullable=True))
    op.add_column('produtos', sa.Column('aliquota_icms', sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column('produtos', sa.Column('cst_pis', sa.String(length=2), nullable=True))
    op.add_column('produtos', sa.Column('aliquota_pis', sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column('produtos', sa.Column('cst_cofins', sa.String(length=2), nullable=True))
    op.add_column('produtos', sa.Column('aliquota_cofins', sa.Numeric(precision=5, scale=2), nullable=True))

    op.add_column('emissoes_nfe', sa.Column(
        'natureza_operacao', sa.String(length=60), server_default='VENDA DE MERCADORIA', nullable=False,
    ))
    op.add_column('emissoes_nfe', sa.Column('indicador_presenca', sa.Integer(), server_default='9', nullable=False))
    op.add_column('emissoes_nfe', sa.Column('modalidade_frete', sa.Integer(), server_default='9', nullable=False))
    op.add_column('emissoes_nfe', sa.Column('forma_pagamento', sa.String(length=2), server_default='17', nullable=False))
    op.add_column('emissoes_nfe', sa.Column('informacoes_complementares', sa.Text(), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('autorizada_em', sa.DateTime(timezone=True), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('protocolo_cancelamento', sa.String(length=20), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('xml_cancelamento', sa.LargeBinary(), nullable=True))
    op.add_column('emissoes_nfe', sa.Column('cancelada_em', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for coluna in (
        'cancelada_em', 'xml_cancelamento', 'protocolo_cancelamento', 'autorizada_em',
        'informacoes_complementares', 'forma_pagamento', 'modalidade_frete', 'indicador_presenca',
        'natureza_operacao',
    ):
        op.drop_column('emissoes_nfe', coluna)
    for coluna in ('aliquota_cofins', 'cst_cofins', 'aliquota_pis', 'cst_pis', 'aliquota_icms', 'gtin', 'origem'):
        op.drop_column('produtos', coluna)
    for coluna in ('aliquota_credito_sn', 'telefone', 'nome_fantasia'):
        op.drop_column('empresas', coluna)
