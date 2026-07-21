"""
Phase 5 tests — Operator observability and admin repair actions.

Tests prove:
  A. diagnose_execution returns WAITING_ON_LEASE for active leased task
  B. diagnose_execution returns WAITING_ON_RETRY for future available_at
  C. diagnose_execution returns RESUMABLE_RECLAIMABLE for durable side effect + expired lease
  D. diagnose_execution returns STUCK for RUNNING execution with no runnable state
  E. Force-expire-lease admin action — expires lease, creates audit event, does not progress execution
  F. Force-expire-lease admin action — rejected correctly for non-leased tasks
"""
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from fastapi.testclient import TestClient

from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import ExecutionCheckpoint, Timer, AdminAuditEvent, Event, Task, WorkflowExecution, SideEffect
from perpetua.common.diagnosis import (
    HEALTH_RESUMABLE_RECLAIMABLE,
    HEALTH_STUCK,
    HEALTH_WAITING_ON_LEASE,
    HEALTH_WAITING_ON_RETRY,
    ExecutionSnapshot,
    SideEffectSnapshot,
    TaskSnapshot,
    diagnose_execution,
)

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(AdminAuditEvent.__table__.delete())
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(SideEffect.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        session.commit()


def _running_execution(session) -> uuid.UUID:
    ex = WorkflowExecution(
        id=uuid.uuid4(),
        workflow_type="test_wf",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    session.add(ex)
    session.add(Event(
        id=uuid.uuid4(),
        execution_id=ex.id,
        seq=1,
        event_type="WorkflowStarted",
        payload={},
    ))
    session.commit()
    return ex.id


def _activity_task(session, execution_id, *, status="RUNNING", claimed_by=None,
                   lease_expires_at=None, available_at=None, attempt=1) -> uuid.UUID:
    t = Task(
        id=uuid.uuid4(),
        execution_id=execution_id,
        task_type="ACTIVITY_TASK",
        status=status,
        claimed_by=claimed_by,
        lease_expires_at=lease_expires_at,
        available_at=available_at,
        attempt=attempt,
        related_seq=1,
    )
    session.add(t)
    session.commit()
    return t.id


def _make_execution_snap(status="RUNNING") -> ExecutionSnapshot:
    now = datetime.now(timezone.utc)
    return ExecutionSnapshot(
        id=uuid.uuid4(),
        workflow_type="test",
        status=status,
        current_seq=1,
        created_at=now,
        updated_at=now,
        deadline_at=None,
        cancel_requested_at=None,
        terminal_reason=None,
    )


def _make_task_snap(*, status="RUNNING", claimed_by=None, lease_expires_at=None,
                    available_at=None, attempt=1, related_seq=1) -> TaskSnapshot:
    return TaskSnapshot(
        id=uuid.uuid4(),
        task_type="ACTIVITY_TASK",
        status=status,
        attempt=attempt,
        related_seq=related_seq,
        claimed_by=claimed_by,
        claimed_at=None,
        lease_expires_at=lease_expires_at,
        last_heartbeat_at=None,
        available_at=available_at,
        created_at=datetime.now(timezone.utc),
    )


def _make_side_effect(execution_id, related_seq=1) -> SideEffectSnapshot:
    return SideEffectSnapshot(
        id=uuid.uuid4(),
        idempotency_key=f"{execution_id}:{related_seq}",
        status="SUCCEEDED",
        target="ChargeActivity",
        payload={"charged": True},
        result=None,
        attempt=1,
        last_error=None,
        lease_expires_at=None,
        created_at=datetime.now(timezone.utc),
    )


# ── A. WAITING_ON_LEASE ───────────────────────────────────────────────────────

def test_diagnosis_waiting_on_lease():
    """Active non-expired lease → WAITING_ON_LEASE."""
    ex = _make_execution_snap()
    task = _make_task_snap(
        claimed_by="worker-abc",
        lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
    )
    result = diagnose_execution(ex, [task], [], now=datetime.now(timezone.utc))
    assert result.health == HEALTH_WAITING_ON_LEASE
    assert "worker-abc" in result.derived_state
    assert result.affected_task_id == task.id


# ── B. WAITING_ON_RETRY ───────────────────────────────────────────────────────

def test_diagnosis_waiting_on_retry():
    """Future available_at with no active lease → WAITING_ON_RETRY."""
    ex = _make_execution_snap()
    task = _make_task_snap(
        status="PENDING",
        claimed_by=None,
        lease_expires_at=None,
        available_at=datetime.now(timezone.utc) + timedelta(seconds=120),
        attempt=2,
    )
    result = diagnose_execution(ex, [task], [], now=datetime.now(timezone.utc))
    assert result.health == HEALTH_WAITING_ON_RETRY
    assert "retry" in result.derived_state.lower()


# ── C. RESUMABLE_RECLAIMABLE ──────────────────────────────────────────────────

def test_diagnosis_resumable_reclaimable():
    """Durable side effect + expired lease → RESUMABLE_RECLAIMABLE."""
    ex = _make_execution_snap()
    task = _make_task_snap(
        claimed_by="worker-dead",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=30),
        related_seq=1,
    )
    se = _make_side_effect(ex.id, related_seq=1)
    result = diagnose_execution(ex, [task], [se], now=datetime.now(timezone.utc))
    assert result.health == HEALTH_RESUMABLE_RECLAIMABLE
    assert "durable" in result.derived_state.lower()


# ── D. STUCK ──────────────────────────────────────────────────────────────────

def test_diagnosis_stuck():
    """RUNNING execution with no tasks → STUCK."""
    ex = _make_execution_snap()
    result = diagnose_execution(ex, [], [], now=datetime.now(timezone.utc))
    assert result.health == HEALTH_STUCK
    assert "stuck" in result.derived_state.lower()


# ── E. Admin force-expire lease — success ────────────────────────────────────

def test_admin_force_expire_lease_success():
    """Force-expiring an active lease sets it expired and creates an audit event."""
    with get_session() as session:
        ex_id = _running_execution(session)
        task_id = _activity_task(
            session,
            ex_id,
            status="RUNNING",
            claimed_by="worker-dead",
            lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=120),
        )

    res = client.post(f"/tasks/{task_id}/force-expire-lease?override=true")
    assert res.status_code == 200
    body = res.json()
    assert body["lease_expired"] is True
    audit_id = body["audit_event_id"]

    # Verify task lease is now expired
    with get_session() as session:
        refreshed = session.get(Task, task_id)
        assert refreshed.claimed_by == "worker-dead"
        now = datetime.now(timezone.utc)
        exp = refreshed.lease_expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        assert exp < now, "Lease should now be in the past"

        # Verify audit event was recorded
        audit = session.get(AdminAuditEvent, uuid.UUID(audit_id))
        assert audit is not None
        assert audit.action_type == "AdminLeaseForceExpiredOverride"
        assert audit.task_id == task_id
        assert audit.execution_id == ex_id

    # Verify execution was NOT progressed
    detail_res = client.get(f"/executions/{ex_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["status"] == "RUNNING"          # still running
    assert detail["current_seq"] == 1             # seq not advanced


# ── F. Admin force-expire lease — rejection ───────────────────────────────────

def test_admin_force_expire_lease_rejected_no_lease():
    """Force-expire is rejected with 409 if task has no active lease."""
    with get_session() as session:
        ex_id = _running_execution(session)
        # PENDING task with no lease
        task_id = _activity_task(session, ex_id, status="PENDING", claimed_by=None)

    res = client.post(f"/tasks/{task_id}/force-expire-lease")
    assert res.status_code == 409
    detail_msg = res.json()["detail"]
    assert "RUNNING" in detail_msg or "claimed_by" in detail_msg.lower()


def test_admin_force_expire_lease_rejected_terminal_execution():
    """Force-expire is rejected with 409 if execution is already terminal."""
    with get_session() as session:
        ex = WorkflowExecution(
            id=uuid.uuid4(),
            workflow_type="test",
            status="COMPLETED",
            input={},
            current_seq=2,
        )
        session.add(ex)
        session.flush()
        task = Task(
            id=uuid.uuid4(),
            execution_id=ex.id,
            task_type="ACTIVITY_TASK",
            status="RUNNING",
            claimed_by="worker-1",
            lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
            attempt=1,
            related_seq=1,
        )
        session.add(task)
        session.commit()
        task_id = task.id

    res = client.post(f"/tasks/{task_id}/force-expire-lease")
    assert res.status_code == 409
    assert "terminal" in res.json()["detail"].lower() or "COMPLETED" in res.json()["detail"]


# ── G. Stuck execution surfaces via API ───────────────────────────────────────

def test_stuck_execution_surfaced_via_list_api():
    """A RUNNING execution with no tasks is classified as STUCK and appears in /executions/stuck."""
    with get_session() as session:
        ex_id = _running_execution(session)

    # All tasks deleted (simulate no-task stuck state)
    with get_session() as session:
        session.execute(Task.__table__.delete().where(Task.execution_id == ex_id))
        session.commit()

    res = client.get("/executions/stuck")
    assert res.status_code == 200
    stuck_ids = [e["id"] for e in res.json()]
    assert str(ex_id) in stuck_ids

    # Also verify via /executions with health filter
    res2 = client.get("/executions?health=STUCK")
    assert res2.status_code == 400
