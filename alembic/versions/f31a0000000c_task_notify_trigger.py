"""task insert NOTIFY trigger

Revision ID: f31a0000000c
Revises: f31a0000000b
Create Date: 2026-07-12

Emits pg_notify('perpetua_tasks', task_type) whenever a task row is
inserted, so workers and the orchestrator can block on LISTEN instead of
sleeping a full poll interval. The trigger fires for every writer (API,
engine, orchestrator, worker), which app-level NOTIFY calls could miss.
"""
from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f31a0000000c'
down_revision: Union[str, None] = 'f31a0000000b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION perpetua_notify_task_insert() RETURNS trigger AS $$
        BEGIN
            PERFORM pg_notify('perpetua_tasks', NEW.task_type);
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER trg_tasks_notify_insert
        AFTER INSERT ON tasks
        FOR EACH ROW EXECUTE FUNCTION perpetua_notify_task_insert()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_tasks_notify_insert ON tasks")
    op.execute("DROP FUNCTION IF EXISTS perpetua_notify_task_insert()")
