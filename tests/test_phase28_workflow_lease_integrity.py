import uuid
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from common.db import get_session
from common.models import (
    WorkflowExecution, Event, Task
)
from common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition
)
from engine import advance_once, enqueue_workflow_task_if_needed
from common.reconciliation import run_reconciliation_sweep
from common.exceptions import StaleTaskException

# ---------------------------------------------------------------------------
# Test Workflow Definition
# ---------------------------------------------------------------------------

def phase28_test_workflow(ctx):
    sig = ctx.wait_for_signal("approval")
    ctx.side_effect("se", {"val": 1})
    return {"sig": sig}


@pytest.fixture(autouse=True)
def setup_phase28_workflows():
    if ("phase28_test_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="phase28_test_workflow",
            version="1",
            fn=phase28_test_workflow,
            input_validator=lambda x: None
        ))
    yield
    WORKFLOW_REGISTRY._workflows.pop(("phase28_test_workflow", "1"), None)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_h28_1_duplicate_pending_tasks_cannot_double_advance(clean_db):
    """Verify that if two pending workflow tasks are claimed, only the first advances, and the second is safely dropped as stale."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # Manually enqueue TWO duplicate pending workflow tasks
        task_1 = Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING")
        task_2 = Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING")
        session.add(task_1)
        session.add(task_2)
        session.flush()
        
        task_1_id = task_1.id
        task_2_id = task_2.id
        session.commit()

    # Worker 1 claims Task 1 and executes it
    with get_session() as session:
        res = advance_once(session, exec_id, claimant_id="worker-1")
        assert res is True

    # Check database state: execution progressed, Task 1 is DONE
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.current_seq == 2 # advanced to SignalWaitStarted

        t1 = session.get(Task, task_1_id)
        assert t1.status == "DONE"

    # Worker 2 now claims Task 2 and executes it.
    with get_session() as session:
        res = advance_once(session, exec_id, claimant_id="worker-2")
        assert res is True
        
        t2 = session.get(Task, task_2_id)
        assert t2.status == "DONE"

        events = session.execute(
            select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)
        ).scalars().all()
        # Events should be: 1. WorkflowStarted, 2. SignalWaitStarted.
        assert len(events) == 2


def test_h28_2_reclaim_race_stale_runner_vs_replacement(clean_db):
    """Verify that if a task is reclaimed by another worker, the stale runner aborts with StaleTaskException."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        task = Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING")
        session.add(task)
        session.flush()
        task_id = task.id
        session.commit()

    # Worker 1 begins execution. We mock the lease check query to return "worker-2" (reclaimed by someone else)
    # wrapping get_session in pytest.raises to trigger transaction rollback.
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

    # Verify that the event log was NOT modified (still only 1 event)
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id)
        ).scalars().all()
        assert len(events) == 1


def test_h28_3_terminal_boundary_under_stale_workflow_task(clean_db):
    """Verify that a stale workflow task no-ops safely if the execution is already terminal."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="COMPLETED", current_seq=2
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="WorkflowCompleted", payload={}))
        
        task = Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING")
        session.add(task)
        session.flush()
        task_id = task.id
        session.commit()

    # Run stale task
    with get_session() as session:
        res = advance_once(session, exec_id, claimant_id="worker-1")
        assert res is True
        
        t = session.get(Task, task_id)
        assert t.status == "DONE"

    # Verify history is unmodified
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id)
        ).scalars().all()
        assert len(events) == 2


def test_h28_4_lost_wakeup_repair_task_vs_stale_running_task(clean_db):
    """Verify that if a stale running task exists and a repair task is enqueued, they do not cause double-advancement."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # Enqueue stale running task
        stale_task = Task(
            id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK",
            status="RUNNING", claimed_by="worker-1", lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        session.add(stale_task)
        
        # Append signal received events (wakeup)
        sig_id = uuid.uuid4()
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalWaitStarted", payload={"signal_name": "approval"}))
        session.add(Event(id=sig_id, execution_id=exec_id, seq=3, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=4, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq = 4
        session.flush()
        stale_task_id = stale_task.id
        session.commit()

    # Run reconciliation: it should detect lost wakeup (because the task is RUNNING but expired)
    # and enqueue a new PENDING workflow task.
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # Verify a new PENDING task was enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 2
        pending_task = next(t for t in tasks if t.status == "PENDING")

    # Worker 2 claims the pending repair task and runs it
    with get_session() as session:
        res = advance_once(session, exec_id, claimant_id="worker-2")
        assert res is True

    # Stale Worker 1 resumes. We mock the lease check query to return "worker-3" (reclaimed by worker 3)
    # so that Worker 1 fails and rolls back.
    with pytest.raises(StaleTaskException):
        with get_session() as session:
            original_execute = session.execute

            def mock_execute(*args, **kwargs):
                query_str = str(args[0])
                if "claimed_by" in query_str and "task_type" not in query_str and "status" not in query_str:
                    class MockResult:
                        def scalar(self):
                            return "worker-3"
                    return MockResult()
                return original_execute(*args, **kwargs)

            session.execute = mock_execute
            advance_once(session, exec_id, claimant_id="worker-1")


def test_h28_5_duplicate_cleanup_does_not_kill_forward_progress(clean_db):
    """Verify that reconciliation cleanup cancels duplicate tasks but preserves exactly one pending task."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        
        # Enqueue 3 duplicate pending workflow tasks
        for _ in range(3):
            session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))

    # Run reconciliation
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # Assert exactly one pending task remains
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        pending = [t for t in tasks if t.status == "PENDING"]
        cancelled = [t for t in tasks if t.status == "CANCELLED"]
        assert len(pending) == 1
        assert len(cancelled) == 2


def test_h28_6_repeated_reconciliation_and_reclaim_are_idempotent(clean_db):
    """Verify that repeated reconciliation and reclaim passes converge without task explosion."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))

    with get_session() as session:
        # Run sweep 3 times
        run_reconciliation_sweep(session)
        run_reconciliation_sweep(session)
        run_reconciliation_sweep(session)

    # Verify only 1 pending task exists
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_h28_7_full_regression_safety_normal_wakeup(clean_db):
    """Verify that a normal workflow execution with wakeup events (signals, timers) progresses normally."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase28_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to signal wait
    with get_session() as session:
        assert advance_once(session, exec_id) is True

    # 2. Satisfy signal and advance to side effect
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq += 2
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        assert advance_once(session, exec_id) is True

    # 3. Advance again to execute the side effect and complete the workflow
    with get_session() as session:
        assert advance_once(session, exec_id) is True

    # 4. Assert side effect scheduled and execution completed
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.status == "COMPLETED"
        events = session.execute(
            select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)
        ).scalars().all()
        types = [e.event_type for e in events]
        assert "SideEffectScheduled" in types
        assert "WorkflowCompleted" in types
