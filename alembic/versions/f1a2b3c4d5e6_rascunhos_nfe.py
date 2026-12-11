"""Rascunhos das telas Emitir NF-e/NFC-e

Revision ID: f1a2b3c4d5e6
Revises: e5c2a7b9d436
Create Date: 2026-12-11 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'e5c2a7b9d436'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'rascunhos_nfe',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('empresa_id', sa.UUID(), nullable=False),
        sa.Column('modelo', sa.Integer(), nullable=False),
        sa.Column('dados', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('resumo', sa.String(length=120), nullable=False),
        sa.Column('criado_por_id', sa.UUID(), nullable=False),
        sa.Column('atualizado_por_id', sa.UUID(), nullable=False),
        sa.Column('criado_em', sa.DateTime(timezone=True), nullable=False),
        sa.Column('atualizado_em', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.ForeignKeyConstraint(['criado_por_id'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['atualizado_por_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_rascunhos_nfe_empresa_modelo', 'rascunhos_nfe', ['empresa_id', 'modelo'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_rascunhos_nfe_empresa_modelo', table_name='rascunhos_nfe')
    op.drop_table('rascunhos_nfe')
