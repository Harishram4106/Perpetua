"""
Phase 6 tests — Scheduler discipline, backpressure, and multi-worker fairness.

Test groups:
  A  Resumable phase-2 priority over fresh work
  B  Retry-backoff respect (available_at in future → not claimed early)
  C  Worker leased-capacity enforcement (MAX_LEASED_SLOTS cap)
  D  Basic fairness — minority execution makes progress under heavy majority backlog
  E  Expired-lease classification: resumable vs non-durable are treated distinctly
  F  Scheduler summary correctness — counts match expected DB state
"""
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from fastapi.testclient import TestClient

from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import ExecutionCheckpoint, Timer, AdminAuditEvent, Event, SideEffect, Task, WorkflowExecution
from perpetua.common.scheduler import (
    CAT_FRESH_ACTIVITY,
    CAT_LEASE_EXPIRED_NO_SE,
    CAT_RESUMABLE_PHASE2,
    CAT_RETRY_ELIGIBLE,
    DEFAULT_MAX_LEASED_SLOTS,
    current_leased_count,
    next_worker_task,
)

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

# ── DB helpers ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(AdminAuditEvent.__table__.delete())
        session.execute(SideEffect.__table__.delete())
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        session.commit()


def _execution(session, workflow_type="test_wf", status="RUNNING") -> uuid.UUID:
    ex = WorkflowExecution(
        id=uuid.uuid4(),
        workflow_type=workflow_type,
        status=status,
        input={},
        current_seq=1,
    )
    session.add(ex)
    session.add(Event(
        id=uuid.uuid4(), execution_id=ex.id, seq=1,
        event_type="WorkflowStarted", payload={},
    ))
    session.commit()
    return ex.id


def _activity_task(
    session, execution_id, *,
    status="PENDING",
    claimed_by=None,
    lease_expires_at=None,
    available_at=None,
    attempt=1,
    related_seq=1,
    created_at=None,
) -> uuid.UUID:
    t = Task(
        id=uuid.uuid4(),
        execution_id=execution_id,
        task_type="ACTIVITY_TASK",
        status=status,
        claimed_by=claimed_by,
        lease_expires_at=lease_expires_at,
        available_at=available_at,
        attempt=attempt,
        related_seq=related_seq,
        created_at=created_at or datetime.now(timezone.utc),
    )
    session.add(t)
    session.commit()
    return t.id


def _side_effect(session, execution_id, related_seq=1) -> None:
    session.add(SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{execution_id}:{related_seq}",
        target="ChargeActivity",
        payload={"charged": True},
        status="SUCCEEDED",
    ))
    session.commit()


# ── A. Resumable phase-2 priority ─────────────────────────────────────────────

def test_resumable_phase2_claimed_before_fresh_activity():
    """
    Scheduler must prefer RESUMABLE_PHASE2 over FRESH_ACTIVITY.
    """
    with get_session() as session:
        ex_id = _execution(session)
        _activity_task(session, ex_id,
                       status="PENDING", available_at=None, related_seq=2,
                       created_at=datetime.now(timezone.utc) - timedelta(seconds=60))
        phase2_id = _activity_task(session, ex_id,
                                   status="RUNNING",
                                   claimed_by="dead-worker",
                                   lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                                   related_seq=1,
                                   created_at=datetime.now(timezone.utc) - timedelta(seconds=30))
        _side_effect(session, ex_id, related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="test-worker-A")
        assert result is not None
        assert result.category == CAT_RESUMABLE_PHASE2
        assert result.is_phase2 is True
        assert result.task.id == phase2_id


def test_resumable_phase2_not_starved_under_heavy_fresh_load():
    """
    With 10 fresh tasks and 1 phase-2 task, the phase-2 task must still be selected.
    """
    with get_session() as session:
        ex_id = _execution(session)
        for i in range(10):
            _activity_task(session, ex_id, status="PENDING",
                           related_seq=10 + i,
                           created_at=datetime.now(timezone.utc) - timedelta(seconds=100 - i))
        phase2_id = _activity_task(session, ex_id,
                                   status="RUNNING",
                                   claimed_by="dead-worker",
                                   lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                                   related_seq=1)
        _side_effect(session, ex_id, related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="test-worker-A2")
        assert result is not None
        assert result.category == CAT_RESUMABLE_PHASE2
        assert result.task.id == phase2_id


# ── B. Retry-backoff respect ──────────────────────────────────────────────────

def test_retry_delayed_task_not_claimed_before_available_at():
    """
    A task with available_at in the future must not be claimed.
    A fresh task without available_at must be claimed instead.
    """
    with get_session() as session:
        ex_id = _execution(session)
        future_time = datetime.now(timezone.utc) + timedelta(seconds=3600)
        _activity_task(session, ex_id, status="PENDING", available_at=future_time,
                       related_seq=2, created_at=datetime.now(timezone.utc) - timedelta(seconds=60))
        fresh_id = _activity_task(session, ex_id, status="PENDING", available_at=None,
                                  related_seq=3, created_at=datetime.now(timezone.utc) - timedelta(seconds=30))

    with get_session() as session:
        result = next_worker_task(session, worker_id="test-worker-B")
        assert result is not None
        assert result.task.id == fresh_id
        assert result.category == CAT_FRESH_ACTIVITY


def test_retry_eligible_task_claimed_once_available_at_passed():
    """
    A task with available_at in the past must be claimed as RETRY_ELIGIBLE.
    """
    with get_session() as session:
        ex_id = _execution(session)
        past_time = datetime.now(timezone.utc) - timedelta(seconds=5)
        retry_id = _activity_task(session, ex_id, status="PENDING",
                                  available_at=past_time, related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="test-worker-B2")
        assert result is not None
        assert result.task.id == retry_id
        assert result.category == CAT_RETRY_ELIGIBLE


# ── C. Leased-capacity enforcement ───────────────────────────────────────────

def test_worker_at_capacity_skips_leased_categories():
    """
    At-capacity worker skips leased categories and claims fresh work instead.
    """
    with get_session() as session:
        ex_id = _execution(session)
        for i in range(DEFAULT_MAX_LEASED_SLOTS):
            _activity_task(session, ex_id, status="RUNNING",
                           claimed_by="saturated-worker",
                           lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                           related_seq=10 + i)
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="dead-worker",
                       lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                       related_seq=1)
        _side_effect(session, ex_id, related_seq=1)
        fresh_id = _activity_task(session, ex_id, status="PENDING", available_at=None, related_seq=99)

    with get_session() as session:
        live_leased = current_leased_count(session, "saturated-worker")
        assert live_leased == DEFAULT_MAX_LEASED_SLOTS
        result = next_worker_task(session, worker_id="saturated-worker",
                                  max_leased_slots=DEFAULT_MAX_LEASED_SLOTS)
        assert result is not None, "Expected fresh task, got None"
        assert result.category == CAT_FRESH_ACTIVITY
        assert result.task.id == fresh_id


def test_worker_below_capacity_claims_leased_task():
    """
    A worker below its capacity limit MUST be able to claim leased tasks.
    """
    with get_session() as session:
        ex_id = _execution(session)
        for i in range(2):
            _activity_task(session, ex_id, status="RUNNING",
                           claimed_by="partial-worker",
                           lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                           related_seq=10 + i)
        phase2_id = _activity_task(session, ex_id, status="RUNNING",
                                   claimed_by="dead-worker",
                                   lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                                   related_seq=1)
        _side_effect(session, ex_id, related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="partial-worker", max_leased_slots=5)
        assert result is not None
        assert result.category == CAT_RESUMABLE_PHASE2
        assert result.task.id == phase2_id


def test_worker_fully_saturated_returns_none_when_only_leased_work():
    """
    At-capacity worker returns None when the only available work is leased categories.
    """
    with get_session() as session:
        ex_id = _execution(session)
        for i in range(DEFAULT_MAX_LEASED_SLOTS):
            _activity_task(session, ex_id, status="RUNNING",
                           claimed_by="full-worker",
                           lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                           related_seq=10 + i)
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="dead-worker",
                       lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                       related_seq=1)
        _side_effect(session, ex_id, related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="full-worker",
                                  max_leased_slots=DEFAULT_MAX_LEASED_SLOTS)
        assert result is None, "At-capacity worker must return None when only leased work exists"


# ── D. Fairness across executions ─────────────────────────────────────────────

def test_minority_execution_makes_progress_under_heavy_majority():
    """
    EFRR: execution with oldest task wins even against a heavy majority queue.
    """
    with get_session() as session:
        ex_a = _execution(session, workflow_type="heavy_wf")
        ex_b = _execution(session, workflow_type="minority_wf")
        minority_task_id = _activity_task(session, ex_b, status="PENDING", available_at=None,
                                          related_seq=1,
                                          created_at=datetime.now(timezone.utc) - timedelta(seconds=200))
        for i in range(8):
            _activity_task(session, ex_a, status="PENDING", available_at=None,
                           related_seq=10 + i,
                           created_at=datetime.now(timezone.utc) - timedelta(seconds=100 - i))

    with get_session() as session:
        result = next_worker_task(session, worker_id="fairness-worker")
        assert result is not None
        assert result.task.id == minority_task_id


def test_executions_alternate_when_equally_old():
    """
    When two executions have equal-age tasks, both must be claimable in sequence.
    """
    with get_session() as session:
        shared_ts = datetime.now(timezone.utc) - timedelta(seconds=50)
        ex_a = _execution(session, workflow_type="wf_a")
        ex_b = _execution(session, workflow_type="wf_b")
        task_a = _activity_task(session, ex_a, status="PENDING",
                                related_seq=1, created_at=shared_ts)
        task_b = _activity_task(session, ex_b, status="PENDING",
                                related_seq=1, created_at=shared_ts)

    with get_session() as session:
        r1 = next_worker_task(session, worker_id="fair-worker-1")
        assert r1 is not None
        r1_id = r1.task.id
        r1.task.status = "DONE"
        session.commit()

    with get_session() as session:
        r2 = next_worker_task(session, worker_id="fair-worker-2")
        assert r2 is not None
        r2_id = r2.task.id

    picked_ids = {r1_id, r2_id}
    assert task_a in picked_ids
    assert task_b in picked_ids


# ── E. Expired-lease classification ───────────────────────────────────────────

def test_resumable_phase2_and_expired_no_se_are_distinct_categories():
    """
    Phase-2 task must be claimed before expired-no-SE task.
    """
    with get_session() as session:
        ex_id = _execution(session)
        phase2_id = _activity_task(session, ex_id, status="RUNNING",
                                   claimed_by="dead-worker-1",
                                   lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                                   related_seq=1,
                                   created_at=datetime.now(timezone.utc) - timedelta(seconds=30))
        _side_effect(session, ex_id, related_seq=1)
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="dead-worker-2",
                       lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                       related_seq=2,
                       created_at=datetime.now(timezone.utc) - timedelta(seconds=60))

    with get_session() as session:
        result = next_worker_task(session, worker_id="triage-worker")
        assert result is not None
        assert result.category == CAT_RESUMABLE_PHASE2
        assert result.task.id == phase2_id


def test_lease_expired_no_se_returned_when_no_phase2_available():
    """
    With no phase-2 tasks, an expired-lease non-durable task must be returned
    as CAT_LEASE_EXPIRED_NO_SE.
    """
    with get_session() as session:
        ex_id = _execution(session)
        no_se_id = _activity_task(session, ex_id, status="RUNNING",
                                  claimed_by="dead-worker",
                                  lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                                  related_seq=1)

    with get_session() as session:
        result = next_worker_task(session, worker_id="reclaim-worker")
        assert result is not None
        assert result.category == CAT_LEASE_EXPIRED_NO_SE
        assert result.task.id == no_se_id


# ── F. Scheduler summary correctness ─────────────────────────────────────────

def test_scheduler_summary_counts_are_correct():
    """
    Populate the DB with tasks across all categories and assert the scheduler
    summary endpoint returns the correct counts for each.
    """
    with get_session() as session:
        ex_id = _execution(session)

        # 1 resumable phase-2
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="w1",
                       lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                       related_seq=1)
        _side_effect(session, ex_id, related_seq=1)

        # 1 expired no-SE
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="w2",
                       lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                       related_seq=2)

        # 2 fresh activity tasks
        _activity_task(session, ex_id, status="PENDING", available_at=None, related_seq=3)
        _activity_task(session, ex_id, status="PENDING", available_at=None, related_seq=4)

        # 1 retry-eligible
        _activity_task(session, ex_id, status="PENDING",
                       available_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                       related_seq=5)

        # 1 retry-delayed (future)
        _activity_task(session, ex_id, status="PENDING",
                       available_at=datetime.now(timezone.utc) + timedelta(seconds=3600),
                       related_seq=6)

        # 1 currently leased (live)
        _activity_task(session, ex_id, status="RUNNING",
                       claimed_by="w3",
                       lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                       related_seq=7)

    res = client.get("/admin/scheduler/summary")
    assert res.status_code == 200
    body = res.json()

    backlog = body["task_backlog"]
    assert backlog["resumable_phase2_reclaimable"] == 1
    assert backlog["expired_lease_no_side_effect"]  == 1
    assert backlog["fresh_activity_tasks"]           == 2
    assert backlog["retry_eligible_activity_tasks"]  == 1
    assert backlog["retry_delayed_activity_tasks"]   == 1
    assert backlog["currently_leased_activity_tasks"] == 1

    health = body["execution_health"]
    assert health["running"] == 1
    assert health["total"] >= 1

    # Worker pressure should show w3 with 1 lease
    wp = {entry["worker_id"]: entry["leased_tasks"] for entry in body["worker_pressure"]}
    assert wp.get("w3") == 1


# ── Phase 6 admin: tightened force-expire-lease ───────────────────────────────

def test_force_expire_rejected_when_diagnosis_waiting_on_lease():
    """
    Force-expire without ?override=true must be rejected when lease is still active
    (execution diagnosis = WAITING_ON_LEASE).
    """
    with get_session() as session:
        ex_id = _execution(session)
        task_id = _activity_task(session, ex_id,
                                 status="RUNNING",
                                 claimed_by="live-worker",
                                 lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                                 related_seq=1)

    res = client.post(f"/tasks/{task_id}/force-expire-lease")
    assert res.status_code == 409
    assert "WAITING_ON_LEASE" in res.json()["detail"]
    assert "override=true" in res.json()["detail"]


def test_force_expire_override_allowed_and_separately_audited():
    """
    Force-expire with ?override=true on a live lease must succeed and record
    action_type='AdminLeaseForceExpiredOverride' in the audit trail.
    """
    with get_session() as session:
        ex_id = _execution(session)
        task_id = _activity_task(session, ex_id,
                                 status="RUNNING",
                                 claimed_by="live-worker",
                                 lease_expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
                                 related_seq=1)

    res = client.post(f"/tasks/{task_id}/force-expire-lease?override=true")
    assert res.status_code == 200
    body = res.json()
    assert body["action_type"] == "AdminLeaseForceExpiredOverride"

    with get_session() as session:
        audit = session.get(AdminAuditEvent, uuid.UUID(body["audit_event_id"]))
        assert audit is not None
        assert audit.action_type == "AdminLeaseForceExpiredOverride"
        assert audit.details["override_used"] is True
        assert audit.details["lease_was_active"] is True


def test_force_expire_allowed_on_action_required_without_override():
    """
    Force-expire without override must be allowed when execution diagnosis
    is ACTION_REQUIRED (lease already expired, no side effect).
    Audited as 'AdminLeaseForceExpired' (not Override).
    """
    with get_session() as session:
        ex_id = _execution(session)
        task_id = _activity_task(session, ex_id,
                                 status="RUNNING",
                                 claimed_by="dead-worker",
                                 lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=30),
                                 related_seq=1)

    res = client.post(f"/tasks/{task_id}/force-expire-lease")
    assert res.status_code == 200
    body = res.json()
    assert body["action_type"] == "AdminLeaseForceExpired"
    assert body["lease_expired"] is True

    with get_session() as session:
        audit = session.get(AdminAuditEvent, uuid.UUID(body["audit_event_id"]))
        assert audit is not None
        assert audit.action_type == "AdminLeaseForceExpired"
        assert audit.details["override_used"] is False
