"""phase31_indexes_and_constraints

Revision ID: f31a0000000a
Revises: d27326284846
Create Date: 2026-07-10

Adds production-hardening indexes and check constraints identified in Phase 31.
All indexes are added IF NOT EXISTS to be idempotent against any manually-applied ones.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers
revision: str = 'f31a0000000a'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── tasks indexes ──────────────────────────────────────────────────────────
    # Hot path: per-execution task lookups
    op.create_index(
        'ix_tasks_execution_id',
        'tasks', ['execution_id'],
        if_not_exists=True,
    )
    # Worker claim path: PENDING tasks eligible for claiming
    op.create_index(
        'ix_tasks_claim_path',
        'tasks', ['task_type', 'status', 'available_at'],
        if_not_exists=True,
    )
    # Reconciliation sweep: find leased tasks for expiry checking
    op.create_index(
        'ix_tasks_lease_expiry',
        'tasks', ['status', 'lease_expires_at'],
        if_not_exists=True,
    )

    # ── timers index ────────────────────────────────────────────────────────────
    op.create_index(
        'ix_timers_status_fire_at',
        'timers', ['status', 'fire_at'],
        if_not_exists=True,
    )

    # ── side_effects indexes ───────────────────────────────────────────────────
    # Reclaim sweep for expired side-effect leases
    op.create_index(
        'ix_side_effects_lease_expiry',
        'side_effects', ['status', 'lease_expires_at'],
        if_not_exists=True,
    )
    # Execution-scoped lookups (secondary to idempotency_key prefix scan)
    op.create_index(
        'ix_side_effects_execution_id',
        'side_effects', ['execution_id'],
        if_not_exists=True,
    )

    # ── workflow_executions index ──────────────────────────────────────────────
    # List + filter endpoints that sort/filter by status and created_at
    op.create_index(
        'ix_workflow_executions_status_created_at',
        'workflow_executions', ['status', 'created_at'],
        if_not_exists=True,
    )

    # ── admin_audit_events index ───────────────────────────────────────────────
    op.create_index(
        'ix_admin_audit_events_created_at',
        'admin_audit_events', ['created_at'],
        if_not_exists=True,
    )

    # ── Check constraints on status columns ────────────────────────────────────
    # These catch bugs where an invalid status value is written to the DB.
    op.execute("""
        ALTER TABLE workflow_executions
        ADD CONSTRAINT chk_workflow_executions_status
        CHECK (status IN (
            'RUNNING', 'CANCEL_REQUESTED',
            'COMPLETED', 'FAILED', 'TIMED_OUT', 'CANCELLED'
        ))
    """)

    op.execute("""
        ALTER TABLE tasks
        ADD CONSTRAINT chk_tasks_status
        CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED', 'FAILED_RETRYABLE', 'CANCELLED'))
    """)

    op.execute("""
        ALTER TABLE timers
        ADD CONSTRAINT chk_timers_status
        CHECK (status IN ('PENDING', 'FIRED', 'CANCELLED'))
    """)

    op.execute("""
        ALTER TABLE side_effects
        ADD CONSTRAINT chk_side_effects_status
        CHECK (status IN (
            'PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'FAILED_RETRYABLE',
            'FAILED_TERMINAL', 'CANCELLED', 'DONE'
        ))
    """)


def downgrade() -> None:
    # Remove check constraints
    op.execute("ALTER TABLE workflow_executions DROP CONSTRAINT IF EXISTS chk_workflow_executions_status")
    op.execute("ALTER TABLE tasks DROP CONSTRAINT IF EXISTS chk_tasks_status")
    op.execute("ALTER TABLE timers DROP CONSTRAINT IF EXISTS chk_timers_status")
    op.execute("ALTER TABLE side_effects DROP CONSTRAINT IF EXISTS chk_side_effects_status")

    # Drop indexes
    op.drop_index('ix_admin_audit_events_created_at', table_name='admin_audit_events', if_exists=True)
    op.drop_index('ix_workflow_executions_status_created_at', table_name='workflow_executions', if_exists=True)
    op.drop_index('ix_side_effects_execution_id', table_name='side_effects', if_exists=True)
    op.drop_index('ix_side_effects_lease_expiry', table_name='side_effects', if_exists=True)
    op.drop_index('ix_timers_status_fire_at', table_name='timers', if_exists=True)
    op.drop_index('ix_tasks_lease_expiry', table_name='tasks', if_exists=True)
    op.drop_index('ix_tasks_claim_path', table_name='tasks', if_exists=True)
    op.drop_index('ix_tasks_execution_id', table_name='tasks', if_exists=True)
