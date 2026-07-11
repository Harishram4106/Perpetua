"""phase_complete_ownership

Revision ID: b77f9a53775f
Revises: f31a0000000a
Create Date: 2026-07-10 20:24:12.780605

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b77f9a53775f'
down_revision: Union[str, None] = 'f31a0000000a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workflow_executions", sa.Column("tenant_id", sa.Text(), nullable=True))
    op.add_column("workflow_executions", sa.Column("owner_subject", sa.Text(), nullable=True))
    op.create_index("ix_workflow_executions_tenant_id", "workflow_executions", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_workflow_executions_tenant_id", table_name="workflow_executions")
    op.drop_column("workflow_executions", "owner_subject")
    op.drop_column("workflow_executions", "tenant_id")
