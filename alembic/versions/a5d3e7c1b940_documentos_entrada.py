"""Documentos de entrada (NF-e e CT-e recebidos)

Revision ID: a5d3e7c1b940
Revises: f2b6d9e4a801
Create Date: 2026-12-29 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a5d3e7c1b940'
down_revision: Union[str, Sequence[str], None] = 'f2b6d9e4a801'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('empresas', sa.Column('entrada_ativa', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('empresas', sa.Column('entrada_dias_guarda', sa.Integer(), server_default=sa.text('30'), nullable=False))
    op.add_column('empresas', sa.Column('entrada_dias_pos_envio', sa.Integer(), server_default=sa.text('30'), nullable=False))

    op.create_table(
        'distribuicao_dfe',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('empresa_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tipo', sa.String(length=3), nullable=False),
        sa.Column('cnpj', sa.String(length=14), nullable=False),
        sa.Column('ultimo_nsu', sa.BigInteger(), nullable=False),
        sa.Column('max_nsu', sa.BigInteger(), nullable=False),
        sa.Column('proxima_consulta_em', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ultima_consulta_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ultimo_erro', sa.Text(), nullable=True),
        sa.Column('em_carga', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'tipo', name='uq_distribuicao_dfe_empresa_tipo'),
    )
    op.create_index('ix_distribuicao_dfe_proxima_consulta_em', 'distribuicao_dfe', ['proxima_consulta_em'])

    op.create_table(
        'documentos_entrada',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('empresa_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tipo', sa.String(length=3), nullable=False),
        sa.Column('chave_acesso', sa.String(length=44), nullable=False),
        sa.Column('nsu', sa.BigInteger(), nullable=False),
        sa.Column('emitente_cnpj', sa.String(length=14), nullable=True),
        sa.Column('emitente_nome', sa.String(length=300), nullable=True),
        sa.Column('valor', sa.Numeric(14, 2), nullable=True),
        sa.Column('emitida_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancelada', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('situacao_xml', sa.String(length=20), nullable=False),
        sa.Column('xml', sa.LargeBinary(), nullable=True),
        sa.Column('recebido_em', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ciencia_status', sa.String(length=10), nullable=True),
        sa.Column('ciencia_tentativas', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('ciencia_proxima_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ciencia_erro', sa.Text(), nullable=True),
        sa.Column('enviado_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('excluir_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('excluido_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('envio_tentativas', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('envio_proxima_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('envio_erro', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'tipo', 'chave_acesso', name='uq_documentos_entrada_chave'),
    )
    op.create_index('ix_documentos_entrada_empresa_id', 'documentos_entrada', ['empresa_id'])

    op.create_table(
        'destinatarios_entrada',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('empresa_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('token_confirmacao', sa.String(length=64), nullable=False),
        sa.Column('confirmado_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('criado_em', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_confirmacao'),
        sa.UniqueConstraint('empresa_id', 'email', name='uq_destinatarios_entrada_email'),
    )


def downgrade() -> None:
    op.drop_table('destinatarios_entrada')
    op.drop_index('ix_documentos_entrada_empresa_id', table_name='documentos_entrada')
    op.drop_table('documentos_entrada')
    op.drop_index('ix_distribuicao_dfe_proxima_consulta_em', table_name='distribuicao_dfe')
    op.drop_table('distribuicao_dfe')
    op.drop_column('empresas', 'entrada_dias_pos_envio')
    op.drop_column('empresas', 'entrada_dias_guarda')
    op.drop_column('empresas', 'entrada_ativa')
