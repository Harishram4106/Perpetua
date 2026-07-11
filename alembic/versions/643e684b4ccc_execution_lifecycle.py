"""execution_lifecycle

Revision ID: 643e684b4ccc
Revises: fed07743dcc4
Create Date: 2026-07-08 22:08:06.875917

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '643e684b4ccc'
down_revision: Union[str, None] = 'fed07743dcc4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('workflow_executions', sa.Column('deadline_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('workflow_executions', sa.Column('cancel_requested_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('workflow_executions', sa.Column('terminal_reason', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('workflow_executions', 'terminal_reason')
    op.drop_column('workflow_executions', 'cancel_requested_at')
    op.drop_column('workflow_executions', 'deadline_at')
