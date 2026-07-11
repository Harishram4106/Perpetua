"""performance audit indexes

Revision ID: f31a0000000b
Revises: f31a0000000a
Create Date: 2026-07-11

Adds missing indexes on foreign keys to prevent N+1 issues and slow cascading deletes.
"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f31a0000000b'
down_revision: Union[str, None] = '3f8018b06a2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    # Add indexes for foreign keys that don't have them
    op.execute("CREATE INDEX IF NOT EXISTS ix_execution_checkpoints_execution_id ON execution_checkpoints (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workflow_executions_parent_execution_id ON workflow_executions (parent_execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_execution_id ON events (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_tasks_execution_id ON tasks (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_timers_execution_id ON timers (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_side_effects_execution_id ON side_effects (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_admin_audit_events_execution_id ON admin_audit_events (execution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reconciliation_findings_run_id ON reconciliation_findings (run_id)")

def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_reconciliation_findings_run_id")
    op.execute("DROP INDEX IF EXISTS ix_admin_audit_events_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_side_effects_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_timers_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_tasks_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_events_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_workflow_executions_parent_execution_id")
    op.execute("DROP INDEX IF EXISTS ix_execution_checkpoints_execution_id")
