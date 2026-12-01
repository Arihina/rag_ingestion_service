"""documents.status add 'empty'

Revision ID: e6c9d3f7a2b8
Revises: d5b8c1e2f4a7
Create Date: 2026-11-21

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e6c9d3f7a2b8'
down_revision: Union[str, Sequence[str], None] = 'd5b8c1e2f4a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('ck_document_status', 'documents', type_='check')
    op.create_check_constraint(
        'ck_document_status', 'documents',
        "status IN ('pending','processing','success','failed','empty')",
    )


def downgrade() -> None:
    op.drop_constraint('ck_document_status', 'documents', type_='check')
    op.create_check_constraint(
        'ck_document_status', 'documents',
        "status IN ('pending','processing','success','failed')",
    )
