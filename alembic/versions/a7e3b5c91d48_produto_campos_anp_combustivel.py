"""produto campos anp combustivel

Revision ID: a7e3b5c91d48
Revises: c6d1fc959e1e
Create Date: 2026-12-02 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7e3b5c91d48'
down_revision: Union[str, Sequence[str], None] = 'c6d1fc959e1e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('produtos', sa.Column('codigo_anp', sa.String(length=9), nullable=True))
    op.add_column('produtos', sa.Column('descricao_anp', sa.String(length=95), nullable=True))
    op.add_column('produtos', sa.Column('percentual_biodiesel', sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column('produtos', sa.Column('aliquota_ad_rem_icms', sa.Numeric(precision=14, scale=4), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('produtos', 'aliquota_ad_rem_icms')
    op.drop_column('produtos', 'percentual_biodiesel')
    op.drop_column('produtos', 'descricao_anp')
    op.drop_column('produtos', 'codigo_anp')
