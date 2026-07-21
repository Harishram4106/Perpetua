import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution, Event, Task, Timer
from perpetua.common.workflows import WorkflowStateView
from perpetua.engine import advance_once
from perpetua.orchestrator.main import sweep_timers, _cascade_cancel_children


def test_terminal_bound_enforcement_advance_once(clean_db):
    """
    Test that advance_once does not process a WORKFLOW_TASK or append events
    if the execution is no longer RUNNING (e.g. CANCELLED).
    """
    execution_id = uuid.uuid4()
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="EchoDemo",
            workflow_version="1",
            status="RUNNING",
            input={"message": "hello"},
            current_seq=1,
        )
        session.add(execution)
        session.flush()
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="WorkflowStarted", payload={}
        ))
        task = Task(
            id=uuid.uuid4(),
            execution_id=execution_id,
            task_type="WORKFLOW_TASK",
            status="PENDING"
        )
        session.add(task)
        session.flush()
        # Now mark as CANCELLED to simulate terminal execution with leftover task
        execution.status = "CANCELLED"

    # Call advance_once
    with get_session() as session:
        processed = advance_once(session, execution_id)
        
    assert processed is True # It processed the task by marking it DONE

    # Verify no events were appended
    with get_session() as session:
        events = session.execute(
            select(Event).where(Event.execution_id == execution_id)
        ).scalars().all()
        assert len(events) == 1
        assert events[0].event_type == "WorkflowStarted"
        
        task = session.execute(
            select(Task).where(Task.execution_id == execution_id)
        ).scalar_one()
        assert task.status == "DONE"


def test_wait_state_monotonicity():
    """
    Test that WorkflowStateView.build_from_events correctly maintains wait states
    even if an out-of-band event like ActivityCompleted arrives.
    """
    execution = WorkflowExecution(id=uuid.uuid4(), workflow_type="TimerSignalDemo")
    
    events = [
        # Schedule activity
        Event(id=uuid.uuid4(), execution_id=execution.id, seq=1, event_type="ActivityScheduled", payload={"activity": "EchoActivity"}),
        # Wait for signal
        Event(id=uuid.uuid4(), execution_id=execution.id, seq=2, event_type="SignalWaitStarted", payload={"signal_name": "approve"}),
        # Activity completes (out-of-band)
        Event(id=uuid.uuid4(), execution_id=execution.id, seq=3, event_type="ActivityCompleted", payload={"activity": "EchoActivity", "result": "done", "related_seq": 1}),
    ]
    
    state_view = WorkflowStateView.build_from_events(execution, events)
    
    # wait state should NOT be cleared by the ActivityCompleted event
    assert state_view.is_waiting_for_signal is True
    
    # Now consume signal
    events.append(
        Event(id=uuid.uuid4(), execution_id=execution.id, seq=4, event_type="SignalConsumed", payload={"signal_id": "sig-123", "signal_name": "approve"})
    )
    
    state_view = WorkflowStateView.build_from_events(execution, events)
    assert state_view.is_waiting_for_signal is False


def test_cascade_cancel_children_adds_event(clean_db):
    """
    Test that cascading a cancellation to a child workflow appends a
    WorkflowCancelRequested event and updates current_seq.
    """
    parent_id = uuid.uuid4()
    child_id = uuid.uuid4()
    
    with get_session() as session:
        parent = WorkflowExecution(
            id=parent_id, workflow_type="BranchingDemo", status="RUNNING", current_seq=1, input={}
        )
        child = WorkflowExecution(
            id=child_id, workflow_type="EchoDemo", status="RUNNING", current_seq=1, input={},
            parent_execution_id=parent_id
        )
        session.add(parent)
        session.add(child)
        session.flush()
        session.add(Event(
            id=uuid.uuid4(), execution_id=child_id, seq=1,
            event_type="WorkflowStarted", payload={}
        ))
        
    with get_session() as session:
        _cascade_cancel_children(session, parent_id)
        
    with get_session() as session:
        child = session.get(WorkflowExecution, child_id)
        assert child.status == "CANCEL_REQUESTED"
        assert child.current_seq == 2
        
        events = session.execute(
            select(Event).where(Event.execution_id == child_id).order_by(Event.seq.asc())
        ).scalars().all()
        assert len(events) == 2
        assert events[-1].event_type == "WorkflowCancelRequested"


def test_sweep_timers_ignores_terminal_execution(clean_db):
    """
    Test that sweep_timers does not append TimerFired for a cancelled execution.
    """
    execution_id = uuid.uuid4()
    timer_id = uuid.uuid4()
    
    with get_session() as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="TimerSignalDemo", status="RUNNING", current_seq=1, input={}
        )
        session.add(execution)
        session.flush()
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="WorkflowStarted", payload={}
        ))
        timer = Timer(
            id=timer_id, execution_id=execution_id,
            fire_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="PENDING"
        )
        session.add(timer)
        session.flush()
        execution.status = "CANCELLED"
        
    sweep_timers()
    
    with get_session() as session:
        timer = session.get(Timer, timer_id)
        # Should be ignored (stay PENDING) because execution is terminal
        assert timer.status == "PENDING"
        
        events = session.execute(
            select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
        ).scalars().all()
        assert len(events) == 1
        assert events[0].event_type == "WorkflowStarted"
