"""Monitor de NFS-e do Ambiente de Dados Nacional

Revision ID: b4d7e2a9c1f6
Revises: 0a9b8c7d6e5f
Create Date: 2026-12-18 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4d7e2a9c1f6'
down_revision: Union[str, Sequence[str], None] = '0a9b8c7d6e5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'monitor_nfse',
        sa.Column('empresa_id', sa.UUID(), nullable=False),
        sa.Column('cnpj', sa.String(length=14), nullable=False),
        sa.Column('ultimo_nsu', sa.BigInteger(), nullable=False),
        sa.Column('proxima_consulta_em', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ultima_consulta_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('em_carga', sa.Boolean(), nullable=False),
        sa.Column('novas', sa.Integer(), nullable=False),
        sa.Column('ultimo_erro', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('empresa_id'),
    )
    op.create_index('ix_monitor_nfse_proxima_consulta_em', 'monitor_nfse', ['proxima_consulta_em'])
    op.create_table(
        'notas_nacionais',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('empresa_id', sa.UUID(), nullable=False),
        sa.Column('cnpj', sa.String(length=14), nullable=False),
        sa.Column('chave_acesso', sa.String(length=50), nullable=False),
        sa.Column('nsu', sa.BigInteger(), nullable=False),
        sa.Column('papel', sa.String(length=15), nullable=False),
        sa.Column('situacao', sa.String(length=15), nullable=False),
        sa.Column('numero', sa.String(length=20), nullable=True),
        sa.Column('serie_dps', sa.String(length=5), nullable=True),
        sa.Column('numero_dps', sa.String(length=15), nullable=True),
        sa.Column('emitida_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('competencia', sa.Date(), nullable=True),
        sa.Column('prestador_doc', sa.String(length=40), nullable=True),
        sa.Column('prestador_nome', sa.String(length=300), nullable=True),
        sa.Column('tomador_doc', sa.String(length=40), nullable=True),
        sa.Column('tomador_nome', sa.String(length=300), nullable=True),
        sa.Column('descricao', sa.Text(), nullable=True),
        sa.Column('valor_servico', sa.Numeric(17, 2), nullable=True),
        sa.Column('valor_liquido', sa.Numeric(17, 2), nullable=True),
        sa.Column('valor_iss', sa.Numeric(17, 2), nullable=True),
        sa.Column('iss_retido', sa.Boolean(), nullable=False),
        sa.Column('emitida_pelo_portal', sa.Boolean(), nullable=False),
        sa.Column('xml', sa.LargeBinary(), nullable=False),
        sa.Column('recebida_em', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'cnpj', 'chave_acesso', name='uq_notas_nacionais_chave'),
    )
    op.create_index('ix_notas_nacionais_competencia', 'notas_nacionais', ['empresa_id', 'cnpj', 'competencia'])
    op.create_table(
        'eventos_notas_nacionais',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('empresa_id', sa.UUID(), nullable=False),
        sa.Column('cnpj', sa.String(length=14), nullable=False),
        sa.Column('chave_acesso', sa.String(length=50), nullable=False),
        sa.Column('nsu', sa.BigInteger(), nullable=False),
        sa.Column('tipo', sa.String(length=60), nullable=False),
        sa.Column('xml', sa.LargeBinary(), nullable=False),
        sa.Column('recebido_em', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'cnpj', 'nsu', name='uq_eventos_notas_nacionais_nsu'),
    )
    op.create_index(
        'ix_eventos_notas_nacionais_chave', 'eventos_notas_nacionais', ['empresa_id', 'cnpj', 'chave_acesso'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('eventos_notas_nacionais')
    op.drop_table('notas_nacionais')
    op.drop_table('monitor_nfse')
