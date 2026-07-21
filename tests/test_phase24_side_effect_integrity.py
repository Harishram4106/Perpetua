import uuid
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from perpetua.common.models import WorkflowExecution, SideEffect, Event, Task, ReconciliationFinding
from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowStateView, WorkflowRunner
from perpetua.engine import advance_once
from perpetua.worker.side_effects import SIDE_EFFECT_REGISTRY, run_side_effect_once
from perpetua.common.reconciliation import run_reconciliation_sweep

# ---------------------------------------------------------------------------
# Test stubs & registries helpers
# ---------------------------------------------------------------------------

call_count = 0
last_payload = None

def sample_side_effect_handler(payload: dict):
    global call_count, last_payload
    call_count += 1
    last_payload = payload
    if payload.get("should_fail"):
        raise ValueError("Simulated handler failure")

def sample_workflow(ctx):
    ctx.side_effect("target_24", {"value": ctx.input.get("value", 42)})
    return "SUCCESS"

@pytest.fixture(autouse=True)
def setup_teardown_side_effects():
    global call_count, last_payload
    call_count = 0
    last_payload = None
    
    SIDE_EFFECT_REGISTRY["target_24"] = sample_side_effect_handler
    
    if ("sample_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="sample_workflow",
            version="1",
            fn=sample_workflow
        ))
        
    yield
    
    SIDE_EFFECT_REGISTRY.pop("target_24", None)
    WORKFLOW_REGISTRY._workflows.pop(("sample_workflow", "1"), None)


def _setup_running_execution(db_session: Session, exec_id: uuid.UUID) -> WorkflowExecution:
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()
    return execution

# ---------------------------------------------------------------------------
# Test Cases (T24.1 - T24.9)
# ---------------------------------------------------------------------------

def test_t24_1_replay_does_not_duplicate_logical_side_effect(db_session: Session):
    """T24.1 — Start workflow, schedule side effect, replay, verify no duplication."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={"value": 100},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=1,
        event_type="WorkflowStarted",
        payload={"input": {"value": 100}},
    ))
    # Add initial workflow task
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.commit()

    # First advance: should schedule the side effect
    advanced = advance_once(db_session, exec_id)
    assert advanced is True

    # Check that SideEffectScheduled event and SideEffect outbox row exist
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    se_scheduled = [e for e in events if e.event_type == "SideEffectScheduled"]
    assert len(se_scheduled) == 1
    assert se_scheduled[0].payload["logical_id"] == 0
    
    se_rows = db_session.execute(
        select(SideEffect).where(SideEffect.execution_id == exec_id)
    ).scalars().all()
    assert len(se_rows) == 1
    assert se_rows[0].target == "target_24"
    assert se_rows[0].payload == {"value": 100}
    assert se_rows[0].status == "PENDING"

    # Re-run advance_once (simulate workflow replay/task retry)
    # The workflow task will re-evaluate sample_workflow. Replay matches by logical_id=0.
    # It must NOT append a second SideEffectScheduled event or create another outbox row.
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING",
    ))
    db_session.commit()

    advanced_again = advance_once(db_session, exec_id)
    assert advanced_again is True

    events_after = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    se_scheduled_after = [e for e in events_after if e.event_type == "SideEffectScheduled"]
    assert len(se_scheduled_after) == 1  # Still exactly 1 event!
    
    se_rows_after = db_session.execute(
        select(SideEffect).where(SideEffect.execution_id == exec_id)
    ).scalars().all()
    assert len(se_rows_after) == 1  # Still exactly 1 row!


def test_t24_2_structural_mismatch_on_replay_fails_deterministically(db_session: Session):
    """T24.2 — If workflow code changes definition during replay, fail with non-determinism error."""
    exec_id = uuid.uuid4()
    from perpetua.common.workflows import SideEffectState
    
    # Pre-populate history saying target_24 was scheduled with payload={"value": 100}
    view = WorkflowStateView(
        execution_id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        input={"value": 999}, # Workflow code will see 999
        activities=[],
        side_effects=[
            SideEffectState(target="target_24", payload={"value": 100}, logical_id=0, scheduled_seq=2)
        ],
        timers=[],
        unconsumed_signals=[],
        consumed_signals=[],
        child_workflows=[]
    )
    
    wf_def = WORKFLOW_REGISTRY.get("sample_workflow", "1")
    # Evaluating wf_def on view should raise ValueError because requested != history
    with pytest.raises(ValueError, match="Non-determinism detected at side effect step 0"):
        WorkflowRunner.evaluate(wf_def, view)


def test_t24_3_duplicate_row_prevention(db_session: Session):
    """T24.3 — uq_side_effects_idempotency_key UniqueConstraint prevents duplicate rows."""
    from sqlalchemy.exc import IntegrityError
    
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    # Insert first side effect
    se1 = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 1},
        status="PENDING"
    )
    db_session.add(se1)
    db_session.commit()

    # Try inserting another side effect with the exact same idempotency_key
    se2 = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 2},
        status="PENDING"
    )
    db_session.add(se2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_t24_4_lease_reclaim_race(db_session: Session):
    """T24.4 — Suppress completions from worker whose lease was expired and reclaimed."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 1},
        status="PENDING",
        max_attempts=3
    )
    db_session.add(se)
    db_session.commit()

    # We want Worker A to claim it, execute handler, but during handler execution
    # B claims and completes it.
    worker_id_running = "worker_a"
    
    def racing_side_effect(payload):
        nonlocal worker_id_running
        if worker_id_running == "worker_a":
            # Let worker_b claim and complete it
            with Session(db_session.bind) as s:
                row = s.get(SideEffect, se.id)
                # Expire Worker A's lease
                row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
                s.commit()
            
            # Run Worker B's worker (change running ID to B to prevent recursion)
            worker_id_running = "worker_b"
            run_side_effect_once(worker_id="worker_b")

    SIDE_EFFECT_REGISTRY["target_24"] = racing_side_effect
    
    # Run Worker A's worker
    run_side_effect_once(worker_id="worker_a")
    
    # Re-fetch the row from the database
    db_session.expire_all()
    se_after = db_session.get(SideEffect, se.id)
    
    # Verify Worker B completed it, and Worker A's late complete was suppressed (status remains SUCCEEDED, claimed_by is worker_b)
    assert se_after.status == "SUCCEEDED"
    assert se_after.claimed_by == "worker_b"


def test_t24_5_terminal_stale_completion_suppression(db_session: Session):
    """T24.5 — If workflow becomes terminal while side effect is in flight, complete cancels the row."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit() # Commit execution first!
    
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 1},
        status="PENDING",
        max_attempts=3
    )
    db_session.add(se)
    db_session.commit()

    def terminal_side_effect_handler(payload):
        # Make execution FAILED during execution of the side effect
        with Session(db_session.bind) as s:
            exec_row = s.get(WorkflowExecution, exec_id)
            exec_row.status = "FAILED"
            s.commit()

    SIDE_EFFECT_REGISTRY["target_24"] = terminal_side_effect_handler
    
    # Run the worker. It will claim, run the handler (which fails the execution),
    # then check if execution is terminal. Since it is, the status of the row goes to CANCELLED!
    run_side_effect_once(worker_id="worker_a")

    db_session.expire_all()
    se_after = db_session.get(SideEffect, se.id)
    assert se_after.status == "CANCELLED"
    assert "Execution terminated" in se_after.last_error


def test_t24_6_retryable_failure_preserves_pending_side_effect(db_session: Session):
    """T24.6 — A retryable failure increments attempt and schedules backoff, keeping it non-terminal."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"should_fail": True},
        status="PENDING",
        attempt=0,
        max_attempts=3
    )
    db_session.add(se)
    db_session.commit()

    # Run side-effect worker
    run_side_effect_once(worker_id="worker_a")

    db_session.expire_all()
    se_after = db_session.get(SideEffect, se.id)
    assert se_after.status == "FAILED_RETRYABLE"
    assert se_after.attempt == 1
    assert "Simulated handler failure" in se_after.last_error
    assert se_after.lease_expires_at > datetime.now(timezone.utc)


def test_t24_7_terminal_side_effect_failure_behavior(db_session: Session):
    """T24.7 — Exhausting retries or unknown target marks row FAILED_TERMINAL immediately."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    # 1. Exhausting retries
    se_exhaust = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"should_fail": True},
        status="PENDING",
        attempt=2, # Next attempt is 3 (max_attempts = 3)
        max_attempts=3
    )
    db_session.add(se_exhaust)
    db_session.commit()

    run_side_effect_once(worker_id="worker_a")

    db_session.expire_all()
    se_after = db_session.get(SideEffect, se_exhaust.id)
    assert se_after.status == "FAILED_TERMINAL"
    assert se_after.attempt == 3

    # 2. Unknown target target
    se_unknown = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:3",
        execution_id=exec_id,
        target="non_existent_target",
        payload={},
        status="PENDING",
        attempt=0,
        max_attempts=3
    )
    db_session.add(se_unknown)
    db_session.commit()

    run_side_effect_once(worker_id="worker_a")

    db_session.expire_all()
    se_un_after = db_session.get(SideEffect, se_unknown.id)
    assert se_un_after.status == "FAILED_TERMINAL"
    assert "Unknown side effect target" in se_un_after.last_error
    assert se_un_after.attempt == 1 # Terminated on first attempt!


def test_t24_8a_reconciliation_detects_expired_lease(db_session: Session):
    """T24.8a — Reconciler detects side effect stuck RUNNING past lease expiry and resets it."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()
    
    se_expired = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:1",
        execution_id=exec_id,
        target="target_24",
        payload={},
        status="RUNNING",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=10)
    )
    db_session.add(se_expired)
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    # Expired lease should be auto-reset to FAILED_RETRYABLE
    assert db_session.get(SideEffect, se_expired.id).status == "FAILED_RETRYABLE"
    
    # Verify finding was raised
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    types = [f.finding_type for f in findings]
    assert "SIDE_EFFECT_EXPIRED_LEASE" in types


def test_t24_8b_reconciliation_detects_terminal_execution_with_pending_side_effect(db_session: Session):
    """T24.8b — Reconciler cancels pending side effects for a terminal execution."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="COMPLETED",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()
    
    se_pending = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={},
        status="PENDING"
    )
    db_session.add(se_pending)
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    # Should be auto-cancelled
    assert db_session.get(SideEffect, se_pending.id).status == "CANCELLED"
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "TERMINAL_EXEC_PENDING_SIDE_EFFECT" for f in findings)


def test_t24_8c_reconciliation_detects_orphaned_side_effect_row(db_session: Session):
    """T24.8c — Reconciler flags orphaned side-effect rows (resumable activity with no matching task)."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()
    
    se_orphaned = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:99", # No event for seq 99
        execution_id=exec_id,
        target="target_24",
        payload={},
        status="SUCCEEDED"
    )
    db_session.add(se_orphaned)
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "CONTRADICTORY_RESUMABLE_STATE" for f in findings)


def test_t24_8d_reconciliation_detects_missing_side_effect_row(db_session: Session):
    """T24.8d — Reconciler flags missing side-effect outbox rows for SideEffectScheduled events."""
    exec_id = uuid.uuid4()
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()
    
    # Add SideEffectScheduled event
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=5,
        event_type="SideEffectScheduled",
        payload={"target": "target_24", "payload": {}, "logical_id": 1}
    ))
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "MISSING_SIDE_EFFECT_ROW" for f in findings)



def test_t24_9a_crash_before_execution_recovery(db_session: Session):
    """T24.9a — Worker claims side effect but crashes before executing handler. Verify recovery."""
    global call_count
    call_count = 0
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    # 1. Simulate worker crash after claim by directly inserting RUNNING state in DB
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 10},
        status="RUNNING",
        attempt=1,
        claimed_by="worker_first",
        # Expired lease
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        max_attempts=3
    )
    db_session.add(se)
    db_session.commit()

    # Reconciliation runs, resets expired lease to FAILED_RETRYABLE so it can be reclaimed
    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    se_row = db_session.get(SideEffect, se.id)
    assert se_row.status == "FAILED_RETRYABLE"
    assert se_row.claimed_by is None

    # Worker B claims and runs it again (at-least-once delivery recovery)
    run_side_effect_once(worker_id="worker_second")

    db_session.expire_all()
    se_row_final = db_session.get(SideEffect, se.id)
    assert se_row_final.status == "SUCCEEDED"
    assert se_row_final.claimed_by == "worker_second"
    # The handler was executed only once because the first worker crashed before running it.
    assert call_count == 1


def test_t24_9b_crash_after_execution_recovery(db_session: Session):
    """T24.9b — Worker executes external action but crashes before writing DB outcome. Verify recovery (at-least-once)."""
    global call_count
    call_count = 0
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)
    
    # 1. Simulate worker executing the handler (incrementing call_count)
    sample_side_effect_handler({"value": 10})
    assert call_count == 1
    
    # 2. Simulate worker crashing right after execution, leaving row in RUNNING state with expired lease
    se = SideEffect(
        id=uuid.uuid4(),
        idempotency_key=f"{exec_id}:2",
        execution_id=exec_id,
        target="target_24",
        payload={"value": 10},
        status="RUNNING",
        attempt=1,
        claimed_by="worker_first",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        max_attempts=3
    )
    db_session.add(se)
    db_session.commit()

    # Reconciliation runs, resets expired lease to FAILED_RETRYABLE so it can be reclaimed
    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    se_row = db_session.get(SideEffect, se.id)
    assert se_row.status == "FAILED_RETRYABLE"
    assert se_row.claimed_by is None

    # Worker B claims and runs it again (at-least-once delivery recovery)
    run_side_effect_once(worker_id="worker_second")

    db_session.expire_all()
    se_row_final = db_session.get(SideEffect, se.id)
    assert se_row_final.status == "SUCCEEDED"
    assert se_row_final.claimed_by == "worker_second"
    # The handler was executed twice, demonstrating that exactly-once is not guaranteed
    # for external actions across crashes, and we rely on handler idempotence.
    assert call_count == 2

