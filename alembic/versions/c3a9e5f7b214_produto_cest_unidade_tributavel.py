"""produto: CEST e unidade tributavel (botijao vendido em UN, tributado em KG)

Revision ID: c3a9e5f7b214
Revises: b8f2d4a6c013
Create Date: 2026-12-08 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3a9e5f7b214'
down_revision: Union[str, Sequence[str], None] = 'b8f2d4a6c013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('produtos', sa.Column('cest', sa.String(length=7), nullable=True))
    op.add_column('produtos', sa.Column('unidade_tributavel', sa.String(length=6), nullable=True))
    op.add_column('produtos', sa.Column('fator_unidade_tributavel', sa.Numeric(precision=14, scale=4), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for coluna in ('fator_unidade_tributavel', 'unidade_tributavel', 'cest'):
        op.drop_column('produtos', coluna)
