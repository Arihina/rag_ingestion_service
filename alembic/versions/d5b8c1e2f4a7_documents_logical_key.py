"""documents.logical_key

Revision ID: d5b8c1e2f4a7
Revises: a3f8c1d2e9b4
Create Date: 2026-11-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5b8c1e2f4a7'
down_revision: Union[str, Sequence[str], None] = 'a3f8c1d2e9b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'documents',
        sa.Column('logical_key', sa.String(length=1024), nullable=True),
    )
    op.create_index(
        'ix_documents_rag_logical_key', 'documents', ['rag_id', 'logical_key']
    )


def downgrade() -> None:
    op.drop_index('ix_documents_rag_logical_key', table_name='documents')
    op.drop_column('documents', 'logical_key')
