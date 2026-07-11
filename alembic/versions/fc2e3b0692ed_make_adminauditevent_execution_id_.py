"""Make AdminAuditEvent execution_id nullable

Revision ID: fc2e3b0692ed
Revises: b77f9a53775f
Create Date: 2026-07-10 21:11:32.106697

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fc2e3b0692ed'
down_revision: Union[str, None] = 'b77f9a53775f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('admin_audit_events', 'execution_id',
               existing_type=sa.UUID(),
               nullable=True)


def downgrade() -> None:
    op.alter_column('admin_audit_events', 'execution_id',
               existing_type=sa.UUID(),
               nullable=False)
