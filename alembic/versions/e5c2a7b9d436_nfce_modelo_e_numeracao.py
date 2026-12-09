"""NFC-e: modelo na emissao, cliente opcional e numeracao propria na empresa

Revision ID: e5c2a7b9d436
Revises: d4b1f6a8c325
Create Date: 2026-12-08 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5c2a7b9d436'
down_revision: Union[str, Sequence[str], None] = 'd4b1f6a8c325'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('empresas', sa.Column('serie_nfce', sa.String(length=3), server_default='1', nullable=False))
    op.add_column('empresas', sa.Column('proximo_numero_nfce', sa.Integer(), server_default='1', nullable=False))
    op.add_column('emissoes_nfe', sa.Column('modelo', sa.Integer(), server_default='55', nullable=False))
    op.alter_column('emissoes_nfe', 'cliente_id', existing_type=sa.UUID(), nullable=True)
    op.drop_constraint('uq_emissao_nfe_empresa_serie_numero', 'emissoes_nfe', type_='unique')
    op.create_unique_constraint(
        'uq_emissao_nfe_empresa_modelo_serie_numero', 'emissoes_nfe', ['empresa_id', 'modelo', 'serie', 'numero'],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('uq_emissao_nfe_empresa_modelo_serie_numero', 'emissoes_nfe', type_='unique')
    op.create_unique_constraint(
        'uq_emissao_nfe_empresa_serie_numero', 'emissoes_nfe', ['empresa_id', 'serie', 'numero'],
    )
    op.alter_column('emissoes_nfe', 'cliente_id', existing_type=sa.UUID(), nullable=False)
    op.drop_column('emissoes_nfe', 'modelo')
    op.drop_column('empresas', 'proximo_numero_nfce')
    op.drop_column('empresas', 'serie_nfce')
