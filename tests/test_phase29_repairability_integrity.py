import uuid
import pytest
from datetime import datetime, timezone
from sqlalchemy import select
from fastapi.testclient import TestClient

from perpetua.common.db import get_session
from perpetua.common.models import (
    WorkflowExecution, Event, Task, Timer, ExecutionCheckpoint, SideEffect
)
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition
)
from perpetua.engine import advance_once
from perpetua.common.reconciliation import run_reconciliation_sweep
from perpetua.api.main import app

# ---------------------------------------------------------------------------
# Test Workflow Definition
# ---------------------------------------------------------------------------

def phase29_test_workflow(ctx):
    sig = ctx.wait_for_signal("approval")
    ctx.side_effect("se", {"val": 1})
    return {"sig": sig}


@pytest.fixture(autouse=True)
def setup_phase29_workflows():
    if ("phase29_test_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="phase29_test_workflow",
            version="1",
            fn=phase29_test_workflow,
            input_validator=lambda x: None
        ))
    yield
    WORKFLOW_REGISTRY._workflows.pop(("phase29_test_workflow", "1"), None)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_g29_1_duplicate_repair_invocation_idempotency(clean_db):
    """Run reconciliation sweep twice, verify no duplicate tasks or events, same final diagnosis."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=3
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalWaitStarted", payload={"signal_name": "approval"}))
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=3, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=4, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq = 4
        # St stranded: no tasks enqueued

    # First reconciliation run
    with get_session() as session:
        res1 = run_reconciliation_sweep(session)
        assert res1["auto_repairs_count"] == 1

    # Second reconciliation run
    with get_session() as session:
        res2 = run_reconciliation_sweep(session)
        assert res2["auto_repairs_count"] == 0 # Idempotent!

    # Check tasks count
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"

        events = session.execute(
            select(Event).where(Event.execution_id == exec_id)
        ).scalars().all()
        assert len(events) == 4


def test_g29_2_missing_task_row_rebuilt_from_event_truth(clean_db):
    """If task row is missing but event log says we need wakeup, reconciliation enqueues it."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=4
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalWaitStarted", payload={"signal_name": "approval"}))
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=3, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=4, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        # No task row

    with get_session() as session:
        run_reconciliation_sweep(session)

    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_g29_3_terminal_execution_refuses_repair(clean_db):
    """Terminal execution with leftover items has them cancelled but does NOT revive or enqueue runnable tasks."""
    exec_id = uuid.uuid4()
    # 1. Create running execution with tasks and timers
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.flush()
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.add(Timer(id=uuid.uuid4(), execution_id=exec_id, status="PENDING", fire_at=datetime.now(timezone.utc)))
        session.commit()

    # 2. Update status to COMPLETED and add completed event
    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        ex.status = "COMPLETED"
        ex.current_seq = 2
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="WorkflowCompleted", payload={}))
        session.commit()

    # 3. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # 4. Verify leftovers cancelled, no new tasks enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id)
        ).scalars().all()
        assert all(t.status == "CANCELLED" for t in tasks)

        # No new pending tasks enqueued
        pending_wf = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK", Task.status == "PENDING")
        ).scalars().all()
        assert len(pending_wf) == 0


def test_g29_4_stale_checkpoint_overridden_by_event_truth(clean_db):
    """If a checkpoint state is stale, the engine falls back to full event log replay state view."""
    exec_id = uuid.uuid4()
    
    # 1. Create execution in DB
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=2
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # SignalWaitStarted
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalWaitStarted", payload={"signal_name": "approval"}))
        
        # Enqueue a task
        task = Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING")
        session.add(task)
        
        # Stale Checkpoint: claims active wait is None, which contradicts SignalWaitStarted seq 2
        from perpetua.common.workflows import WorkflowStateView
        stale_view = WorkflowStateView(
            execution_id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1",
            input={}, activities=[], side_effects=[], timers=[], unconsumed_signals=[], consumed_signals=[], child_workflows=[],
            active_wait_type=None, active_wait_key=None
        )
        checkpoint = ExecutionCheckpoint(
            execution_id=exec_id, checkpoint_seq=2, state_snapshot=stale_view.to_json()
        )
        session.add(checkpoint)
        session.commit()

    # Advance the engine. The engine should detect that the checkpoint is inconsistent with
    # the event log (since at seq 2 we are actually waiting on a signal).
    # It should fallback to full event log replay, which correctly identifies wait state is Signal.
    with get_session() as session:
        res = advance_once(session, exec_id)
        assert res is True  # Should execute and suspend waiting on signal

    # Verify that the execution didn't fail and is still RUNNING, suspended on signal
    with get_session() as session:
        ex = session.get(WorkflowExecution, exec_id)
        assert ex.status == "RUNNING"


def test_g29_5a_drifted_side_effect_findings(clean_db):
    """Verify that diagnosis flags drifted side effects."""
    from perpetua.common.diagnosis import diagnose_execution, build_execution_snapshot, build_side_effect_snapshot, HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH
    exec_id = uuid.uuid4()
    
    execution = WorkflowExecution(
        id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
    )
    
    # 1. Orphaned side effect row (outbox row exists, no event in history)
    se_row = SideEffect(
        id=uuid.uuid4(), idempotency_key=f"{exec_id}:2", status="SUCCEEDED", target="se", payload={}, result={"val": 1}
    )
    
    from perpetua.common.workflows import WorkflowStateView
    sv = WorkflowStateView(
        execution_id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1",
        input={}, activities=[], side_effects=[], timers=[], unconsumed_signals=[], consumed_signals=[], child_workflows=[]
    )
    
    diag = diagnose_execution(
        build_execution_snapshot(execution, sv),
        [],
        [build_side_effect_snapshot(se_row)],
        state_view=sv
    )
    assert diag.health == HEALTH_DRIFTED_SIDE_EFFECT_MISMATCH
    assert diag.severity == "CRITICAL"
    assert diag.repairability == "OPERATOR_REQUIRED"


def test_g29_5b_drifted_timer_findings(clean_db):
    """Verify that diagnosis flags drifted timers."""
    from perpetua.common.diagnosis import diagnose_execution, build_execution_snapshot, build_timer_snapshot, HEALTH_DRIFTED_TIMER_MISMATCH
    exec_id = uuid.uuid4()
    
    execution = WorkflowExecution(
        id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
    )
    
    # Timer row exists in DB
    timer_row = Timer(
        id=uuid.uuid4(), execution_id=exec_id, status="PENDING", fire_at=datetime.now(timezone.utc)
    )
    
    # But state view has no timers
    from perpetua.common.workflows import WorkflowStateView
    sv = WorkflowStateView(
        execution_id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1",
        input={}, activities=[], side_effects=[], timers=[], unconsumed_signals=[], consumed_signals=[], child_workflows=[]
    )
    
    diag = diagnose_execution(
        build_execution_snapshot(execution, sv),
        [],
        [],
        timers=[build_timer_snapshot(timer_row)],
        state_view=sv
    )
    assert diag.health == HEALTH_DRIFTED_TIMER_MISMATCH
    assert diag.severity == "CRITICAL"
    assert diag.repairability == "OPERATOR_REQUIRED"


def test_g29_5c_drifted_signal_findings(clean_db):
    """Verify that diagnosis flags signal history corruption."""
    from perpetua.common.diagnosis import diagnose_execution, build_execution_snapshot, HEALTH_DRIFTED_SIGNAL_CORRUPTION
    from perpetua.common.models import Event
    exec_id = uuid.uuid4()
    
    execution = WorkflowExecution(
        id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=2
    )
    
    # History contains a SignalConsumed but NO SignalReceived (missing signal receive)
    sig_id = uuid.uuid4()
    ev1 = Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={})
    ev2 = Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval"})
    
    from perpetua.common.workflows import WorkflowStateView
    sv = WorkflowStateView(
        execution_id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1",
        input={}, activities=[], side_effects=[], timers=[], unconsumed_signals=[], consumed_signals=[{"signal_id": str(sig_id), "signal_name": "approval"}], child_workflows=[]
    )
    
    diag = diagnose_execution(
        build_execution_snapshot(execution, sv),
        [],
        [],
        state_view=sv,
        events=[ev1, ev2]
    )
    assert diag.health == HEALTH_DRIFTED_SIGNAL_CORRUPTION
    assert diag.severity == "CRITICAL"
    assert diag.repairability == "IRREPARABLE"


def test_g29_6_api_visibility_test(clean_db):
    """Verify that the execution detail endpoint surfaces the new structured severity/repairability diagnosis fields."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.commit()

        from tests.conftest import TEST_ADMIN_HEADERS
    client = TestClient(app, headers=TEST_ADMIN_HEADERS)
    resp = client.get(f"/executions/{exec_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert "diagnosis" in data
    diag = data["diagnosis"]
    assert "severity" in diag
    assert "repairability" in diag
    # Since it is a running execution with no task row and no active wait, it should be categorized as STUCK
    assert diag["severity"] == "CRITICAL"
    assert diag["repairability"] == "SAFE_REQUEUEABLE"


def test_g29_7_repair_does_not_violate_active_wait_identity(clean_db):
    """Verify that lost-wakeup repair does not enqueue a task if the wait identity has already progressed."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase29_test_workflow", workflow_version="1", status="RUNNING", current_seq=4
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # History contains resolved activity wait
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="ActivityScheduled", payload={"activity": "foo"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=3, event_type="ActivityCompleted", payload={"related_seq": 2, "result": {}}))
        
        # But currently, the execution state is waiting on a Signal (not the resolved activity!)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=4, event_type="SignalWaitStarted", payload={"signal_name": "approval"}))
        execution.current_seq = 4

    # Run reconciliation: it should see we are currently waiting on Signal (not activity),
    # and since the Signal has NOT been received, it should NOT identify a lost wakeup.
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["auto_repairs_count"] == 0

    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id)
        ).scalars().all()
        assert len(tasks) == 0
