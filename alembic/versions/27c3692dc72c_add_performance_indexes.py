"""Add performance indexes

Revision ID: 27c3692dc72c
Revises: fc2e3b0692ed
Create Date: 2026-07-11 07:26:01.949906

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '27c3692dc72c'
down_revision: Union[str, None] = 'fc2e3b0692ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index('ix_workflow_executions_status', 'workflow_executions', ['status'], if_not_exists=True)
    op.create_index('ix_workflow_executions_parent_id', 'workflow_executions', ['parent_execution_id'], if_not_exists=True)
    op.create_index('ix_tasks_execution_id', 'tasks', ['execution_id'], if_not_exists=True)
    op.create_index('ix_tasks_status', 'tasks', ['status'], if_not_exists=True)
    op.create_index('ix_events_execution_id', 'events', ['execution_id'], if_not_exists=True)
    op.create_index('ix_side_effects_execution_id', 'side_effects', ['execution_id'], if_not_exists=True)
    op.create_index('ix_timers_execution_id', 'timers', ['execution_id'], if_not_exists=True)

def downgrade() -> None:
    op.drop_index('ix_timers_execution_id', table_name='timers')
    op.drop_index('ix_side_effects_execution_id', table_name='side_effects')
    op.drop_index('ix_events_execution_id', table_name='events')
    op.drop_index('ix_tasks_status', table_name='tasks')
    op.drop_index('ix_tasks_execution_id', table_name='tasks')
    op.drop_index('ix_workflow_executions_parent_id', table_name='workflow_executions')
    op.drop_index('ix_workflow_executions_status', table_name='workflow_executions')
