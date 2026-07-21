import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select

from perpetua.common.models import WorkerRegistry, Task, WorkflowExecution, SideEffect
from perpetua.common.reconciliation import run_reconciliation_sweep, get_worker_liveness


def test_get_worker_liveness():
    now = datetime.now(timezone.utc)
    # Healthy: heartbeat 10s ago
    assert get_worker_liveness(now - timedelta(seconds=10), now) == "HEALTHY"
    # Stale: heartbeat 45s ago
    assert get_worker_liveness(now - timedelta(seconds=45), now) == "STALE"
    # Dead: heartbeat 150s ago
    assert get_worker_liveness(now - timedelta(seconds=150), now) == "DEAD"


def test_reconciliation_sweep_dead_worker_lease_orphaned(db_session):
    now = datetime.now(timezone.utc)
    dead_worker_id = "dead-worker-123"

    worker = WorkerRegistry(
        worker_id=dead_worker_id,
        started_at=now - timedelta(hours=1),
        last_heartbeat_at=now - timedelta(minutes=5),  # Definitely dead
        max_leased_slots=10
    )
    db_session.add(worker)

    execution = WorkflowExecution(
        id=uuid.uuid4(),
        workflow_type="dummy",
        status="RUNNING",
    )
    db_session.add(execution)

    task = Task(
        id=uuid.uuid4(),
        execution_id=execution.id,
        task_type="dummy",
        status="RUNNING",
        claimed_by=dead_worker_id,
        lease_expires_at=now + timedelta(minutes=5)  # Lease mathematically valid
    )
    db_session.add(task)
    db_session.commit()

    # Run sweep
    summary = run_reconciliation_sweep(db_session)
    db_session.commit()

    # Check sweep summary
    assert summary["findings_count"] > 0
    assert summary["auto_repairs_count"] > 0

    # Check task was repaired (lease expired in the past, but claimed_by left intact)
    db_session.refresh(task)
    assert task.lease_expires_at < now
    assert task.claimed_by == dead_worker_id
    assert task.lease_expires_at < now


def test_reconciliation_sweep_leftover_task_in_terminal_execution(db_session):
    datetime.now(timezone.utc)

    execution = WorkflowExecution(
        id=uuid.uuid4(),
        workflow_type="dummy",
        status="COMPLETED",  # Execution is terminal
    )
    db_session.add(execution)

    task = Task(
        id=uuid.uuid4(),
        execution_id=execution.id,
        task_type="dummy",
        status="RUNNING",  # Task is mistakenly left running
    )
    db_session.add(task)
    db_session.commit()

    # Run sweep
    summary = run_reconciliation_sweep(db_session)
    db_session.commit()

    assert summary["auto_repairs_count"] > 0

    db_session.refresh(task)
    assert task.status == "CANCELLED"  # Leftover task should be cancelled


def test_reconciliation_sweep_contradictory_resumable_state(db_session):
    execution = WorkflowExecution(
        id=uuid.uuid4(),
        workflow_type="dummy",
        status="RUNNING",
    )
    db_session.add(execution)

    # Add a side effect for a resumable activity phase 2 that never spawned a task
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{execution.id}:1",
        target="dummy_activity",
        payload={"dummy": "data"},
        status="SUCCEEDED",
    )
    db_session.add(se)
    db_session.commit()

    # Run sweep
    summary = run_reconciliation_sweep(db_session)
    db_session.commit()

    # We shouldn't auto-repair this because it's CRITICAL, but there should be a finding
    from perpetua.common.models import ReconciliationFinding
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == execution.id)
    ).scalars().all()
    types = [f.finding_type for f in findings]
    assert "CONTRADICTORY_RESUMABLE_STATE" in types
    assert summary["auto_repairs_count"] == 0
