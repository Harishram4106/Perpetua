import uuid
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import (
    WorkflowExecution, Event, Task, Timer, ExecutionCheckpoint, ReconciliationFinding
)
from perpetua.common.exceptions import StaleTaskException
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowStateView
)
from perpetua.engine import advance_once, enqueue_workflow_task_if_needed
from perpetua.common.reconciliation import run_reconciliation_sweep

# ---------------------------------------------------------------------------
# Test Workflows & Setup
# ---------------------------------------------------------------------------

def mixed_wakeup_workflow(ctx):
    # 1. Wait for signal sig_a
    sig_val = ctx.wait_for_signal("sig_a")
    # 2. Wait for timer
    ctx.sleep_until(datetime.now(timezone.utc) + timedelta(seconds=5))
    # 3. Schedule side effect
    ctx.side_effect("se_target", {"my_key": "my_val"})
    return {"sig": sig_val}


@pytest.fixture(autouse=True)
def setup_phase26_workflows():
    if ("test_mixed_wakeup_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="test_mixed_wakeup_workflow",
            version="1",
            fn=mixed_wakeup_workflow,
            input_validator=lambda x: None
        ))
    yield
    WORKFLOW_REGISTRY._workflows.pop(("test_mixed_wakeup_workflow", "1"), None)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_h26_1_duplicate_workflow_task_dedupe(clean_db):
    """Prove that multiple calls to enqueue_workflow_task_if_needed only create 1 PENDING task."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        
        # Call enqueue_workflow_task_if_needed multiple times
        enqueue_workflow_task_if_needed(session, exec_id)
        enqueue_workflow_task_if_needed(session, exec_id)
        enqueue_workflow_task_if_needed(session, exec_id)
        
    # Query database to assert exactly 1 WORKFLOW_TASK exists
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_h26_2_mixed_wakeup_race(clean_db):
    """Prove that racing wakeups (timer + signal) normalize into a single task and run safely."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        
        # Enqueue first workflow task
        enqueue_workflow_task_if_needed(session, exec_id)
        
    # Advance to Suspend on Signal Await
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        
    # Now simulate two concurrent wakeups: SignalReceived and TimerFired
    with get_session() as session:
        # 1. Signal arrives
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=3,
            event_type="SignalReceived", payload={"signal_name": "sig_a", "payload": "hello"}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=4,
            event_type="SignalConsumed", payload={"signal_id": "dummy", "signal_name": "sig_a", "payload": "hello"}
        ))
        # 2. Timer fires
        timer_id = uuid.uuid4()
        session.add(Timer(
            id=timer_id, execution_id=exec_id, fire_at=datetime.now(timezone.utc), status="FIRED"
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=5,
            event_type="TimerFired", payload={"timer_id": str(timer_id)}
        ))
        
        execution = session.get(WorkflowExecution, exec_id)
        execution.current_seq = 5
        
        # Call enqueue twice (one for signal, one for timer)
        enqueue_workflow_task_if_needed(session, exec_id)
        enqueue_workflow_task_if_needed(session, exec_id)

    # Verify only 1 pending task exists
    with get_session() as session:
        tasks = session.execute(
            select(Task)
            .where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK", Task.status == "PENDING")
        ).scalars().all()
        assert len(tasks) == 1
        
    # Run the workflow task to completion
    with get_session() as session:
        assert advance_once(session, exec_id) is True


def test_h26_3_stale_task_lease_reclaim(clean_db):
    """Prove that a late worker raising StaleTaskException aborts transaction without writing events."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        
        # Task created for worker-1
        task = Task(
            id=uuid.uuid4(),
            execution_id=exec_id,
            task_type="WORKFLOW_TASK",
            status="PENDING"
        )
        session.add(task)

    # Worker-1 begins execution
    with pytest.raises(StaleTaskException) as excinfo:
        with get_session() as session:
            original_execute = session.execute
            
            def mock_execute(*args, **kwargs):
                query_str = str(args[0])
                if "claimed_by" in query_str and "task_type" not in query_str and "status" not in query_str:
                    class MockResult:
                        def scalar(self):
                            return "worker-2"
                    return MockResult()
                return original_execute(*args, **kwargs)
                
            session.execute = mock_execute
            advance_once(session, exec_id, claimant_id="worker-1")
            
    assert "lease was lost or reclaimed" in str(excinfo.value)
        
    # Verify that the event log was NOT modified (no new events written)
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id)
        ).scalars().all()
        assert len(events) == 1


def test_h26_4_terminal_execution_with_leftover_tasks(clean_db):
    """Prove that leftovers on terminal executions no-op and mark themselves DONE safely."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="COMPLETED",  # already terminal
            input={},
            current_seq=2,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=2,
            event_type="WorkflowCompleted", payload={"result": {}}
        ))
        
        # Leftover task
        task = Task(
            id=uuid.uuid4(),
            execution_id=exec_id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        )
        session.add(task)

    # Call advance_once on the terminal execution
    with get_session() as session:
        processed = advance_once(session, exec_id)
        assert processed is True
        
    # Verify task is now DONE and no new events were appended
    with get_session() as session:
        task_db = session.execute(select(Task).where(Task.execution_id == exec_id)).scalar_one()
        assert task_db.status == "DONE"
        events = session.execute(select(Event).where(Event.execution_id == exec_id)).scalars().all()
        assert len(events) == 2


def test_h26_5_replay_decision_determinism(clean_db):
    """Prove that replaying the workflow function yields deterministic next steps."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance (awaits signal sig_a)
    with get_session() as session:
        advance_once(session, exec_id)
        
    # Add signal event
    with get_session() as session:
        sig_id = uuid.uuid4()
        session.add(Event(
            id=sig_id, execution_id=exec_id, seq=3,
            event_type="SignalReceived", payload={"signal_name": "sig_a", "payload": "my_payload"}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=4,
            event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "sig_a", "payload": "my_payload"}
        ))
        execution = session.get(WorkflowExecution, exec_id)
        execution.current_seq = 4
        enqueue_workflow_task_if_needed(session, exec_id)

    # 2. Advance (evaluates sleep timer)
    with get_session() as session:
        advance_once(session, exec_id)
        
    # Verify next scheduled event is a sleep timer
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
        ).scalars().all()
        assert events[-1].event_type == "TimerScheduled"


def test_h26_6_checkpoint_rehydration(clean_db):
    """Prove checkpoint rehydration preserves decision state correctly."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        enqueue_workflow_task_if_needed(session, exec_id)

    # Advance to active wait
    with get_session() as session:
        advance_once(session, exec_id)

    # Create a checkpoint manually to verify deserialization
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.asc())
        ).scalars().all()
        execution = session.get(WorkflowExecution, exec_id)
        state_view = WorkflowStateView.build_from_events(execution, events)
        
        session.add(ExecutionCheckpoint(
            execution_id=exec_id,
            checkpoint_seq=execution.current_seq,
            state_snapshot=state_view.to_json(),
        ))
        
    # Hydrate checkpoint and verify active wait matches
    with get_session() as session:
        checkpoint = session.execute(
            select(ExecutionCheckpoint).where(ExecutionCheckpoint.execution_id == exec_id)
        ).scalar_one()
        rehydrated = WorkflowStateView.from_json(checkpoint.state_snapshot)
        assert rehydrated.active_wait_type == "Signal"
        assert rehydrated.active_wait_key == "sig_a"


def test_h26_7_task_pollution_reconciliation(clean_db):
    """Prove that reconciliation detects and cancels duplicate active workflow tasks."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id,
            workflow_type="test_mixed_wakeup_workflow",
            workflow_version="1",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=1,
            event_type="WorkflowStarted", payload={"input": {}}
        ))
        
        # Manually create multiple PENDING workflow tasks (bypassing deduplication)
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))

    # Run reconciler sweep
    with get_session() as session:
        run_reconciliation_sweep(session)
    
    # Assert findings recorded and duplicate tasks cancelled
    with get_session() as session:
        tasks = session.execute(
            select(Task)
            .where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
            .order_by(Task.created_at.asc())
        ).scalars().all()
        
        # Exactly one active task should remain, others cancelled
        active_tasks = [t for t in tasks if t.status in ("PENDING", "RUNNING")]
        cancelled_tasks = [t for t in tasks if t.status == "CANCELLED"]
        assert len(active_tasks) == 1
        assert len(cancelled_tasks) == 2
        
        findings = session.execute(select(ReconciliationFinding)).scalars().all()
        assert len(findings) > 0
        pollution_findings = [f for f in findings if f.finding_type == "LEFTOVER_TASK"]
        assert len(pollution_findings) == 2
        assert pollution_findings[0].action_taken == "AUTO_CANCELLED_TASK"
