import uuid
import pytest
from datetime import datetime, timezone
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import (
    WorkflowExecution, Event, Task, Timer, ReconciliationFinding
)
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition
)
from perpetua.engine import advance_once, enqueue_workflow_task_if_needed
from perpetua.common.reconciliation import run_reconciliation_sweep

# ---------------------------------------------------------------------------
# Test Workflow Definition
# ---------------------------------------------------------------------------

def phase27_test_workflow(ctx):
    # 1. Wait for signal approval
    sig = ctx.wait_for_signal("approval")
    # 2. Wait for timer
    ctx.sleep_until(datetime(2030, 1, 1, tzinfo=timezone.utc))
    # 3. Call activity
    res = ctx.activity("EchoActivity", {"msg": "hello"})
    # 4. Wait for child
    child_res = ctx.child_workflow("child_task", version="1")
    return {"sig": sig, "act": res, "child": child_res}


@pytest.fixture(autouse=True)
def setup_phase27_workflows():
    if ("phase27_test_workflow", "1") not in WORKFLOW_REGISTRY._workflows:
        WORKFLOW_REGISTRY.register(WorkflowDefinition(
            name="phase27_test_workflow",
            version="1",
            fn=phase27_test_workflow,
            input_validator=lambda x: None
        ))
    yield
    WORKFLOW_REGISTRY._workflows.pop(("phase27_test_workflow", "1"), None)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_p27_1_signal_wakeup_not_stranded(clean_db):
    """Verify that a lost signal wakeup task is detected and enqueued by reconciler."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to wait on signal
    with get_session() as session:
        assert advance_once(session, exec_id) is True

    # 2. Simulate signal received, but delete the enqueued workflow task (lost task)
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(
            id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="SignalReceived", payload={"signal_name": "approval", "payload": "approved"}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2,
            event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "approved"}
        ))
        execution.current_seq += 2

        # Delete any existing workflow tasks to simulate lost task
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        for t in tasks:
            session.delete(t)

    # 3. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # 4. Verify task was enqueued and finding recorded
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"

        findings = session.execute(
            select(ReconciliationFinding).where(ReconciliationFinding.execution_id == exec_id)
        ).scalars().all()
        assert any(f.finding_type == "MISSING_WORKFLOW_WAKEUP" for f in findings)

    # 5. Run reconciler again: assert no duplicate tasks enqueued (idempotence)
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1


def test_p27_2_timer_wakeup_not_stranded(clean_db):
    """Verify that a lost timer wakeup task is detected and enqueued by reconciler."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to signal wait, satisfy signal, then advance to timer wait
    with get_session() as session:
        advance_once(session, exec_id)

    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq += 2
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # This schedules the timer

    # 2. Simulate timer fired in history, but no workflow task
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        # Find scheduled timer ID
        scheduled = next(e for e in events if e.event_type == "TimerScheduled")
        timer_id = scheduled.payload["timer_id"]

        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="TimerFired", payload={"timer_id": timer_id}
        ))
        execution.current_seq += 1

        # Delete any existing workflow tasks to simulate lost task
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")).scalars().all()
        for t in tasks:
            session.delete(t)

    # 3. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # 4. Verify task was enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_p27_3_activity_completion_wakeup_not_stranded(clean_db):
    """Verify that a lost activity completion wakeup is detected, and retryable backoffs are ignored."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to signal wait
    with get_session() as session:
        advance_once(session, exec_id)

    # 2. Satisfy signal and advance to timer wait
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq += 2
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules timer

    # 3. Fire timer and advance to schedule activity
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "TimerScheduled")
        timer_id = scheduled.payload["timer_id"]

        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1, event_type="TimerFired", payload={"timer_id": timer_id}))
        execution.current_seq += 1
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules activity

    # 4. Simulate activity completion, mark activity task DONE, and delete workflow task
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "ActivityScheduled")
        act_seq = scheduled.seq

        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="ActivityCompleted", payload={"activity": "EchoActivity", "result": {"res": 1}, "related_seq": act_seq}
        ))
        execution.current_seq += 1

        # Mark active activity task as DONE
        act_tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "ACTIVITY_TASK")
        ).scalars().all()
        for t in act_tasks:
            t.status = "DONE"

        # Delete any existing workflow tasks
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")).scalars().all()
        for t in tasks:
            session.delete(t)

    # 5. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # 6. Verify task was enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_p27_3b_retryable_activity_failure_does_not_wake_workflow(clean_db):
    """Verify that a retryable activity failure (which reschedules the activity) does not trigger a workflow wakeup task."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to signal wait
    with get_session() as session:
        advance_once(session, exec_id)

    # 2. Satisfy signal and advance to timer wait
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq += 2
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules timer

    # 3. Fire timer and advance to schedule activity
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "TimerScheduled")
        timer_id = scheduled.payload["timer_id"]

        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1, event_type="TimerFired", payload={"timer_id": timer_id}))
        execution.current_seq += 1
        timer = session.get(Timer, uuid.UUID(timer_id))
        if timer:
            timer.status = "FIRED"
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules activity

    # 4. Simulate retryable failure (ActivityTaskFailed event + PENDING ACTIVITY_TASK)
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "ActivityScheduled")
        act_seq = scheduled.seq

        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="ActivityTaskFailed", payload={"activity": "EchoActivity", "attempt": 1, "reason": "conn error", "related_seq": act_seq}
        ))
        execution.current_seq += 1

        # Reschedule activity task (keeping it PENDING/RUNNING)
        act_tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "ACTIVITY_TASK")
        ).scalars().all()
        for t in act_tasks:
            t.status = "PENDING"

        # Delete any existing workflow tasks
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")).scalars().all()
        for t in tasks:
            session.delete(t)

    # 5. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        # Should not find any missing workflow wakeups because the activity task is pending/retrying
        assert res["findings_count"] == 0

    # 6. Verify no workflow task was enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 0


def test_p27_4_child_completion_wakeup_not_stranded(clean_db):
    """Verify that a lost child completion wakeup task is enqueued."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to signal wait
    with get_session() as session:
        advance_once(session, exec_id)

    # 2. Satisfy signal and advance to timer wait
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2, event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "ok"}))
        execution.current_seq += 2
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules timer

    # 3. Fire timer and advance to schedule activity
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "TimerScheduled")
        timer_id = scheduled.payload["timer_id"]

        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1, event_type="TimerFired", payload={"timer_id": timer_id}))
        execution.current_seq += 1
        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules activity

    # 4. Complete activity and advance to schedule child
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "ActivityScheduled")
        act_seq = scheduled.seq

        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1, event_type="ActivityCompleted", payload={"activity": "EchoActivity", "result": {}, "related_seq": act_seq}))
        execution.current_seq += 1

        # Mark activity task as DONE
        act_tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "ACTIVITY_TASK")
        ).scalars().all()
        for t in act_tasks:
            t.status = "DONE"

        enqueue_workflow_task_if_needed(session, exec_id)

    with get_session() as session:
        advance_once(session, exec_id)  # schedules child

    # 5. Simulate child completion, but no workflow task
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq.desc())).scalars().all()
        scheduled = next(e for e in events if e.event_type == "ChildWorkflowStarted")
        child_id = scheduled.payload["child_execution_id"]

        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="ChildWorkflowCompleted", payload={"child_execution_id": child_id, "result": {"child_res": 1}}
        ))
        execution.current_seq += 1

        # Delete any existing workflow tasks
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")).scalars().all()
        for t in tasks:
            session.delete(t)

    # 6. Run reconciliation sweep
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] > 0

    # 7. Verify task was enqueued
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"


def test_p27_5_no_false_positive_during_legitimate_waiting(clean_db):
    """Verify that reconciler remains silent during active waiting (no wakeup event has happened yet)."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # Advance to signal wait
    with get_session() as session:
        advance_once(session, exec_id)

    # Delete any pending workflow tasks (since it is legitimately waiting, no task should be present)
    with get_session() as session:
        tasks = session.execute(select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")).scalars().all()
        for t in tasks:
            session.delete(t)

    # Run reconciler: should NOT enqueue task, should NOT report findings
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] == 0

    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 0


def test_p27_6_no_false_positive_for_terminal_execution(clean_db):
    """Verify that reconciler does not enqueue tasks for COMPLETED or FAILED executions."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="COMPLETED", current_seq=2
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        # Add SignalReceived but execution is completed
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=2, event_type="SignalReceived", payload={"signal_name": "approval", "payload": "ok"}))

    # Run reconciler
    with get_session() as session:
        res = run_reconciliation_sweep(session)
        assert res["findings_count"] == 0

    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 0


def test_p27_7_duplicate_safety_idempotency(clean_db):
    """Verify that running reconciler multiple times in missing wakeup state enqueues exactly one workflow task."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="phase27_test_workflow", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        enqueue_workflow_task_if_needed(session, exec_id)

    # 1. Advance to wait on signal
    with get_session() as session:
        assert advance_once(session, exec_id) is True

    # 2. Simulate signal received, and delete workflow tasks
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        sig_id = uuid.uuid4()
        session.add(Event(
            id=sig_id, execution_id=exec_id, seq=execution.current_seq + 1,
            event_type="SignalReceived", payload={"signal_name": "approval", "payload": "approved"}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=exec_id, seq=execution.current_seq + 2,
            event_type="SignalConsumed", payload={"signal_id": str(sig_id), "signal_name": "approval", "payload": "approved"}
        ))
        execution.current_seq += 2

        # Delete any existing workflow tasks
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        for t in tasks:
            session.delete(t)

    # 3. Run reconciler twice
    with get_session() as session:
        run_reconciliation_sweep(session)
    with get_session() as session:
        run_reconciliation_sweep(session)

    # 4. Verify exactly one pending workflow task exists
    with get_session() as session:
        tasks = session.execute(
            select(Task).where(Task.execution_id == exec_id, Task.task_type == "WORKFLOW_TASK")
        ).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].status == "PENDING"
