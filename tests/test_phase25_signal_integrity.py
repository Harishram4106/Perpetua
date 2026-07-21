import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from perpetua.api.main import app
from perpetua.common.models import (
    WorkflowExecution, Event, Task, ReconciliationFinding
)
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowStateView, WorkflowRunner
)
from perpetua.engine import advance_once
from perpetua.common.reconciliation import run_reconciliation_sweep

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

# ---------------------------------------------------------------------------
# Test stubs & registries helpers
# ---------------------------------------------------------------------------

def sample_signal_workflow(ctx):
    # 1. Wait for sig_a
    val1 = ctx.wait_for_signal("sig_a")
    # 2. Wait for sig_b
    val2 = ctx.wait_for_signal("sig_b")
    # 3. Wait for sig_a again (to test buffer FIFO & reuse)
    val3 = ctx.wait_for_signal("sig_a")
    return {"val1": val1, "val2": val2, "val3": val3}

def validate_input(input_data: dict) -> None:
    pass

@pytest.fixture(autouse=True)
def setup_teardown_signals():
    if ("sample_signal_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="sample_signal_workflow",
            version="1",
            fn=sample_signal_workflow,
            input_validator=validate_input
        ))
    yield
    WORKFLOW_REGISTRY._workflows.pop(("sample_signal_workflow", "1"), None)


def _setup_running_execution(db_session: Session, exec_id: uuid.UUID) -> WorkflowExecution:
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_signal_workflow",
        workflow_version="1",
        status="RUNNING",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    
    # Add initial WorkflowStarted event
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=1,
        event_type="WorkflowStarted",
        payload={}
    ))
    db_session.commit()
    return execution


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------

def test_t25_1_buffered_before_wait_then_consumed_later(db_session: Session):
    """H1 — Signal arrives first, workflow waits later. Exactly one consumption occurs."""
    exec_id = uuid.uuid4()
    execution = _setup_running_execution(db_session, exec_id)

    # 1. Send signal before workflow is actively waiting
    sig_id = uuid.uuid4()
    db_session.add(Event(
        id=sig_id,
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {"data": "hello_a"}}
    ))
    execution.current_seq = 2
    # Enqueue a workflow task to run
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.commit()

    # 2. Run the workflow task.
    # Replay matches sig_a immediately since it is already in the unconsumed buffer.
    assert advance_once(db_session, exec_id) is True
    # The next step waits for sig_b (which is not received yet), creating SignalWaitStarted
    assert advance_once(db_session, exec_id) is True

    db_session.expire_all()
    # Workflow should have appended SignalConsumed for sig_a
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    consumed = [e for e in events if e.event_type == "SignalConsumed"]
    assert len(consumed) == 1
    assert consumed[0].payload["signal_id"] == str(sig_id)
    assert consumed[0].payload["signal_name"] == "sig_a"

    # WaitStarted event for sig_b should be appended since workflow moved to sig_b wait
    wait_b = [e for e in events if e.event_type == "SignalWaitStarted"]
    assert len(wait_b) == 1
    assert wait_b[0].payload["signal_name"] == "sig_b"

    # The unconsumed list should be empty, and consumed list should have sig_a
    state_view = WorkflowStateView.build_from_events(db_session.get(WorkflowExecution, exec_id), events)
    assert len(state_view.unconsumed_signals) == 0
    assert len(state_view.consumed_signals) == 1
    assert state_view.consumed_signals[0]["signal_name"] == "sig_a"


def test_t25_2_two_buffered_signals_of_same_name(db_session: Session):
    """H2 — Two buffered signals of same name: first consumes one, second remains buffered and is consumed at second wait."""
    exec_id = uuid.uuid4()
    execution = _setup_running_execution(db_session, exec_id)

    # Pre-populate two sig_a signals and one sig_b signal in the buffer
    sig1_id = uuid.uuid4()
    db_session.add(Event(
        id=sig1_id,
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {"num": 1}}
    ))
    sig2_id = uuid.uuid4()
    db_session.add(Event(
        id=sig2_id,
        execution_id=exec_id,
        seq=3,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {"num": 2}}
    ))
    sig_b_id = uuid.uuid4()
    db_session.add(Event(
        id=sig_b_id,
        execution_id=exec_id,
        seq=4,
        event_type="SignalReceived",
        payload={"signal_name": "sig_b", "payload": {"num": 99}}
    ))
    execution.current_seq = 4
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.commit()

    # Run until workflow finishes/idle
    while advance_once(db_session, exec_id):
        pass

    db_session.expire_all()
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()

    # The workflow completed
    complete_event = next(e for e in events if e.event_type == "WorkflowCompleted")
    result = complete_event.payload["result"]
    assert result["val1"] == {"num": 1} # First sig_a consumed
    assert result["val2"] == {"num": 99} # sig_b consumed
    assert result["val3"] == {"num": 2} # Second sig_a consumed


def test_t25_3_mixed_signal_names(db_session: Session):
    """H3 — A wait on sig_a does not consume a buffered sig_b."""
    exec_id = uuid.uuid4()
    execution = _setup_running_execution(db_session, exec_id)

    # 1. Send sig_b
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_b", "payload": {"data": "from_b"}}
    ))
    execution.current_seq = 2
    # Workflow task
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.commit()

    # Run the workflow. It starts and needs "sig_a". Since only "sig_b" is buffered,
    # it raises AwaitSignal("sig_a") and appends SignalWaitStarted("sig_a").
    assert advance_once(db_session, exec_id) is True

    db_session.expire_all()
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    # Verify we did NOT consume anything yet
    consumed = [e for e in events if e.event_type == "SignalConsumed"]
    assert len(consumed) == 0

    wait_started = [e for e in events if e.event_type == "SignalWaitStarted"]
    assert len(wait_started) == 1
    assert wait_started[0].payload["signal_name"] == "sig_a"


def test_t25_4_duplicate_workflow_task_does_not_duplicate_consumption(db_session: Session):
    """H4 — Duplicate workflow tasks do not duplicate SignalConsumed."""
    exec_id = uuid.uuid4()
    execution = _setup_running_execution(db_session, exec_id)

    # Send sig_a
    sig_id = uuid.uuid4()
    db_session.add(Event(
        id=sig_id,
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {"val": 100}}
    ))
    execution.current_seq = 2
    # Add two PENDING tasks
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.commit()

    # Advance first task
    assert advance_once(db_session, exec_id) is True

    db_session.expire_all()
    events_after_first = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    consumed_count_1 = len([e for e in events_after_first if e.event_type == "SignalConsumed"])
    assert consumed_count_1 == 1

    # Advance second duplicate task
    assert advance_once(db_session, exec_id) is True

    db_session.expire_all()
    events_after_second = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    consumed_count_2 = len([e for e in events_after_second if e.event_type == "SignalConsumed"])
    # Should still be exactly 1 SignalConsumed
    assert consumed_count_2 == 1


def test_t25_5_terminal_execution_rejects_late_signals(db_session: Session):
    """H5 — Terminal or cancel-requested execution rejects late signals via API."""
    exec_id = uuid.uuid4()
    
    # 1. COMPLETED execution
    execution = WorkflowExecution(
        id=exec_id,
        workflow_type="sample_signal_workflow",
        workflow_version="1",
        status="COMPLETED",
        input={},
        current_seq=1,
    )
    db_session.add(execution)
    db_session.commit()

    resp = client.post(f"/executions/{exec_id}/signals", json={
        "signal_name": "sig_a",
        "payload": {}
    })
    assert resp.status_code == 409
    assert "Cannot send signal to terminal execution" in resp.json()["detail"]

    # 2. CANCEL_REQUESTED execution
    exec2_id = uuid.uuid4()
    execution2 = WorkflowExecution(
        id=exec2_id,
        workflow_type="sample_signal_workflow",
        workflow_version="1",
        status="CANCEL_REQUESTED",
        input={},
        current_seq=1,
    )
    db_session.add(execution2)
    db_session.commit()

    resp2 = client.post(f"/executions/{exec2_id}/signals", json={
        "signal_name": "sig_a",
        "payload": {}
    })
    assert resp2.status_code == 409
    assert "Cannot send signal to an execution that is being cancelled" in resp2.json()["detail"]


def test_t25_6_signal_cancel_race(db_session: Session):
    """H6 — If signal is processed while workflow becomes CANCELLED, verify it is ignored and does not resurrect work."""
    exec_id = uuid.uuid4()
    execution = _setup_running_execution(db_session, exec_id)

    # 1. Send signal and add a task
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {}}
    ))
    execution.current_seq = 2
    db_session.add(Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        task_type="WORKFLOW_TASK",
        status="PENDING"
    ))
    db_session.commit()

    # 2. Concurrently mark execution as CANCELLED before worker advances
    execution.status = "CANCELLED"
    db_session.commit()

    # 3. Advance the task. The engine should skip the task since the execution is terminal/CANCELLED
    assert advance_once(db_session, exec_id) is True

    db_session.expire_all()
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    # Confirm no ConsumeSignal event or WorkflowCompleted event was appended
    assert all(e.event_type != "SignalConsumed" for e in events)


def test_t25_7_checkpoint_roundtrip():
    """H7 — Checkpoint round-trip preserves unconsumed signals, consumed signals, and active signal wait."""
    view = WorkflowStateView(
        execution_id=uuid.uuid4(),
        workflow_type="sample_signal_workflow",
        workflow_version="1",
        input={"test": 1},
        active_wait_type="Signal",
        active_wait_key="sig_a",
        activities=[],
        side_effects=[],
        timers=[],
        unconsumed_signals=[{"signal_id": "s1", "signal_name": "sig_a", "payload": {}}],
        consumed_signals=[{"signal_id": "s0", "signal_name": "sig_b", "payload": {}}],
        child_workflows=[]
    )

    data = view.to_json()
    rehydrated = WorkflowStateView.from_json(data)

    assert rehydrated.workflow_type == "sample_signal_workflow"
    assert rehydrated.workflow_version == "1"
    assert rehydrated.is_waiting_for_signal is True
    assert rehydrated.active_wait_key == "sig_a"
    assert rehydrated.unconsumed_signals == [{"signal_id": "s1", "signal_name": "sig_a", "payload": {}}]
    assert rehydrated.consumed_signals == [{"signal_id": "s0", "signal_name": "sig_b", "payload": {}}]


def test_t25_8_replay_determinism_mismatch():
    """H8 — If the workflow changes the expected signal name during replay, non-determinism check fails."""
    view = WorkflowStateView(
        execution_id=uuid.uuid4(),
        workflow_type="sample_signal_workflow",
        workflow_version="1",
        input={},
        active_wait_type=None,
        active_wait_key=None,
        activities=[],
        side_effects=[],
        timers=[],
        unconsumed_signals=[],
        # History recorded sig_x was consumed first, but the workflow definition sample_signal_workflow waits for sig_a
        consumed_signals=[{"signal_id": "s0", "signal_name": "sig_x", "payload": {}}],
        child_workflows=[]
    )

    wf_def = WORKFLOW_REGISTRY.get("sample_signal_workflow", "1")
    with pytest.raises(ValueError, match="Non-determinism detected at signal step 0"):
        WorkflowRunner.evaluate(wf_def, view)


def test_t25_9_concurrency_and_idempotency_api(db_session: Session):
    """H9 — Concurrent/duplicate signal requests with the same idempotency key are safely de-duplicated."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)

    # 1. Post a signal with idempotency key
    resp1 = client.post(f"/executions/{exec_id}/signals", json={
        "signal_name": "sig_a",
        "payload": {"val": 10},
        "idempotency_key": "idem_123"
    })
    assert resp1.status_code == 200
    assert resp1.json()["status"] == "ok"

    # 2. Post duplicate request with same key
    resp2 = client.post(f"/executions/{exec_id}/signals", json={
        "signal_name": "sig_a",
        "payload": {"val": 10},
        "idempotency_key": "idem_123"
    })
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "ok"
    assert resp2.json().get("action") == "idempotent_noop"

    # Verify only 1 SignalReceived event is present in the database
    db_session.expire_all()
    events = db_session.execute(
        select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
    ).scalars().all()
    
    received = [e for e in events if e.event_type == "SignalReceived"]
    assert len(received) == 1
    assert received[0].payload["idempotency_key"] == "idem_123"


def test_t25_10a_reconciliation_duplicate_signal_consumed(db_session: Session):
    """H10a — Reconciler flags DUPLICATE_SIGNAL_CONSUMED if duplicate consumption exists."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)

    # Add 1 SignalReceived
    sig_id = uuid.uuid4()
    db_session.add(Event(
        id=sig_id,
        execution_id=exec_id,
        seq=2,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {}}
    ))
    # Add 2 SignalConsumed with the same signal_id
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=3,
        event_type="SignalConsumed",
        payload={"signal_id": str(sig_id), "signal_name": "sig_a", "payload": {}}
    ))
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=4,
        event_type="SignalConsumed",
        payload={"signal_id": str(sig_id), "signal_name": "sig_a", "payload": {}}
    ))
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "DUPLICATE_SIGNAL_CONSUMED" for f in findings)


def test_t25_10b_reconciliation_missing_signal_received(db_session: Session):
    """H10b — Reconciler flags MISSING_SIGNAL_RECEIVED if consumed signal references missing received event."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)

    # SignalConsumed for a non-existent received signal
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="SignalConsumed",
        payload={"signal_id": str(uuid.uuid4()), "signal_name": "sig_a", "payload": {}}
    ))
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "MISSING_SIGNAL_RECEIVED" for f in findings)


def test_t25_10c_reconciliation_unbounded_buffered_signals(db_session: Session):
    """H10c — Reconciler flags UNBOUNDED_BUFFERED_SIGNALS if execution has > 50 unconsumed signals."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)

    # Add 51 SignalReceived events
    for seq in range(2, 53):
        db_session.add(Event(
            id=uuid.uuid4(),
            execution_id=exec_id,
            seq=seq,
            event_type="SignalReceived",
            payload={"signal_name": "sig_a", "payload": {}}
        ))
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "UNBOUNDED_BUFFERED_SIGNALS" for f in findings)


def test_t25_10d_reconciliation_signal_post_terminal(db_session: Session):
    """H10d — Reconciler flags SIGNAL_POST_TERMINAL if signal events appear after workflow completion."""
    exec_id = uuid.uuid4()
    _setup_running_execution(db_session, exec_id)

    # 1. Complete workflow at seq 2
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=2,
        event_type="WorkflowCompleted",
        payload={"result": {}}
    ))
    # 2. SignalReceived appears at seq 3 (post-terminal)
    db_session.add(Event(
        id=uuid.uuid4(),
        execution_id=exec_id,
        seq=3,
        event_type="SignalReceived",
        payload={"signal_name": "sig_a", "payload": {}}
    ))
    db_session.commit()

    run_reconciliation_sweep(db_session)
    db_session.commit()

    db_session.expire_all()
    findings = db_session.execute(
        select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
    ).scalars().all()
    assert any(f.finding_type == "SIGNAL_POST_TERMINAL" for f in findings)
