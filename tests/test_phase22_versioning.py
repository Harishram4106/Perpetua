import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Event, Task
from perpetua.common.workflows import (
    WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowContext
)
from perpetua.engine import advance_once



def test_timer_determinism_mismatch():
    """Verify that changing a timer's fire_at time after it was scheduled causes a determinism failure."""
    def workflow_v1(ctx: WorkflowContext):
        ctx.sleep_until(datetime(2030, 1, 1, tzinfo=timezone.utc))
        return "done"

    WORKFLOW_REGISTRY.register(WorkflowDefinition("timer_test", workflow_v1, version="1"))

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="timer_test", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    # Advance to schedule the timer
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "TimerScheduled"

    # Mutate the workflow definition to request a DIFFERENT fire_at time

    def workflow_v2(ctx: WorkflowContext):
        ctx.sleep_until(datetime(2031, 1, 1, tzinfo=timezone.utc))
        return "done"
    WORKFLOW_REGISTRY._workflows[("timer_test", "1")] = WorkflowDefinition("timer_test", workflow_v2, version="1")

    # Force a workflow task to replay the mutated code against the old history
    with get_session() as session:
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.status == "FAILED"
        assert execution.terminal_reason == "Non-determinism" or "Non-determinism" in (execution.terminal_reason or "")
        
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "non_deterministic_error"
        assert "fire_at" in events[-1].payload["message"]


def test_signal_determinism_mismatch():
    """Verify that changing a signal name causes a determinism failure."""
    def workflow_v1(ctx: WorkflowContext):
        ctx.wait_for_signal("SignalA")
        return "done"

    WORKFLOW_REGISTRY.register(WorkflowDefinition("signal_test", workflow_v1, version="1"))

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="signal_test", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    # Advance to schedule SignalWaitStarted
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "SignalWaitStarted"

    # Mutate the workflow definition to wait for SignalB

    def workflow_v2(ctx: WorkflowContext):
        ctx.wait_for_signal("SignalB")
        return "done"
    WORKFLOW_REGISTRY._workflows[("signal_test", "1")] = WorkflowDefinition("signal_test", workflow_v2, version="1")

    # Force a workflow task
    with get_session() as session:
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.status == "FAILED"
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "non_deterministic_error"
        assert "SignalB" in events[-1].payload["message"]


def test_child_workflow_determinism_mismatch():
    """Verify that changing a child workflow's type or version causes a determinism failure."""
    def workflow_v1(ctx: WorkflowContext):
        ctx.child_workflow("child_task", version="1")
        return "done"

    # Ensure test starts clean if another test failed midway
    WORKFLOW_REGISTRY._workflows[("parent_test", "1")] = WorkflowDefinition("parent_test", workflow_v1, version="1")

    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="parent_test", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    # Advance to schedule child
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        # Since child started adds another workflow task to the parent, consume it
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "ChildWorkflowStarted"

    # Mutate the workflow definition to request version 2

    def workflow_v2(ctx: WorkflowContext):
        ctx.child_workflow("child_task", version="2")
        return "done"
    WORKFLOW_REGISTRY._workflows[("parent_test", "1")] = WorkflowDefinition("parent_test", workflow_v2, version="1")

    # Force a workflow task
    with get_session() as session:
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.status == "FAILED"
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "non_deterministic_error"
        assert "version" in events[-1].payload["message"]


def test_missing_workflow_version():
    """Verify that a missing workflow version gracefully fails the execution."""
    exec_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=exec_id, workflow_type="missing_test", workflow_version="1", status="RUNNING", current_seq=1
        )
        session.add(execution)
        session.add(Event(id=uuid.uuid4(), execution_id=exec_id, seq=1, event_type="WorkflowStarted", payload={}))
        session.add(Task(id=uuid.uuid4(), execution_id=exec_id, task_type="WORKFLOW_TASK", status="PENDING"))
        session.commit()

    # Attempt to advance an execution whose definition is missing from the registry
    with get_session() as session:
        assert advance_once(session, exec_id) is True
        session.commit()
        
    with get_session() as session:
        execution = session.get(WorkflowExecution, exec_id)
        assert execution.status == "FAILED"
        assert execution.terminal_reason == "Missing workflow version"
        events = session.execute(select(Event).where(Event.execution_id == exec_id).order_by(Event.seq)).scalars().all()
        assert events[-1].event_type == "missing_workflow_version_error"
        assert "Missing workflow version" in events[-1].payload["message"]
