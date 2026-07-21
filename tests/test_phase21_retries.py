import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import select

from perpetua.common.models import WorkflowExecution, Event, Task
from perpetua.common.workflows import WorkflowStateView
from perpetua.common.diagnosis import (
    diagnose_execution,
    ExecutionSnapshot,
    TaskSnapshot,
    HEALTH_STUCK_TERMINAL_TASK_NO_PROPAGATION,
    HEALTH_STUCK_EVENT_MISMATCH
)
from perpetua.worker.activity_runtime import handle_activity_failure, ActivityDefinition

def _now():
    return datetime.now(timezone.utc)

def test_transient_failure_preserves_active_wait(db_engine):
    execution_id = uuid.uuid4()
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="test", status="RUNNING", input={}, current_seq=0
        )
        session.add(execution)
        
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="ActivityScheduled", payload={"activity": "Dummy", "seq": 1}
        ))
        
        task = Task(
            id=uuid.uuid4(), execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="RUNNING", related_seq=1, attempt=1
        )
        session.add(task)
        session.commit()
        
    with Session(db_engine) as session:
        execution = session.get(WorkflowExecution, execution_id)
        task = session.execute(select(Task).where(Task.execution_id == execution_id)).scalar_one()
        defn = ActivityDefinition("Dummy", lambda: None, max_attempts=3, retry_backoff_seconds=10)
        
        # Simulate transient failure
        handle_activity_failure(session, task, execution, defn, Exception("transient error"), "PENDING")
        session.commit()
        
    with Session(db_engine) as session:
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        assert any(e.event_type == "ActivityTaskFailed" for e in events)
        assert not any(e.event_type == "ActivityFailed" for e in events)
        
        execution = session.get(WorkflowExecution, execution_id)
        # Verify state view preserves active wait
        view = WorkflowStateView.build_from_events(execution, events)
        assert view.active_wait_type == "Activity"
        assert view.active_wait_key == "1"
        assert view.activities[0].attempt == 1
        assert view.activities[0].error == "transient error"


def test_terminal_failure_clears_active_wait(db_engine):
    execution_id = uuid.uuid4()
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="test", status="RUNNING", input={}, current_seq=0
        )
        session.add(execution)
        
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="ActivityScheduled", payload={"activity": "Dummy", "seq": 1}
        ))
        
        task = Task(
            id=uuid.uuid4(), execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="RUNNING", related_seq=1, attempt=3
        )
        session.add(task)
        session.commit()
        
    with Session(db_engine) as session:
        execution = session.get(WorkflowExecution, execution_id)
        task = session.execute(select(Task).where(Task.execution_id == execution_id)).scalar_one()
        defn = ActivityDefinition("Dummy", lambda: None, max_attempts=3, retry_backoff_seconds=10)
        
        # Simulate terminal failure (attempt 3 >= max_attempts 3)
        handle_activity_failure(session, task, execution, defn, Exception("exhausted"), "PENDING")
        session.commit()
        
    with Session(db_engine) as session:
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        assert not any(e.event_type == "ActivityTaskFailed" for e in events)
        assert any(e.event_type == "ActivityFailed" for e in events)
        assert any(e.event_type == "WorkflowFailed" for e in events)
        
        execution = session.get(WorkflowExecution, execution_id)
        # Verify state view clears active wait
        view = WorkflowStateView.build_from_events(execution, events)
        assert view.active_wait_type is None
        assert view.active_wait_key is None
        assert view.is_terminal is True


def test_diagnosis_stuck_terminal_no_propagation():
    now = _now()
    exec_snap = ExecutionSnapshot(id=uuid.uuid4(), workflow_type="test", status="RUNNING", current_seq=5, created_at=now, updated_at=now, deadline_at=None, cancel_requested_at=None, terminal_reason=None)
    
    # Task is terminally failed but execution is RUNNING
    task_snap = TaskSnapshot(id=uuid.uuid4(), task_type="ACTIVITY_TASK", status="FAILED", attempt=3, related_seq=1, claimed_by=None, claimed_at=None, lease_expires_at=None, last_heartbeat_at=None, available_at=None, created_at=now)
    
    diag = diagnose_execution(exec_snap, [task_snap], [])
    assert diag.health == HEALTH_STUCK_TERMINAL_TASK_NO_PROPAGATION


def test_diagnosis_stuck_event_mismatch():
    now = _now()
    exec_snap = ExecutionSnapshot(id=uuid.uuid4(), workflow_type="test", status="RUNNING", current_seq=5, created_at=now, updated_at=now, deadline_at=None, cancel_requested_at=None, terminal_reason=None)
    
    # Task is PENDING (thinks it's retrying)
    task_snap = TaskSnapshot(id=uuid.uuid4(), task_type="ACTIVITY_TASK", status="PENDING", attempt=3, related_seq=1, claimed_by=None, claimed_at=None, lease_expires_at=None, last_heartbeat_at=None, available_at=now + timedelta(seconds=10), created_at=now)
    
    # But state view says it failed terminally
    from perpetua.common.workflows import ActivityState
    state_view = WorkflowStateView(
        execution_id=exec_snap.id, workflow_type="test", workflow_version="1", input={},
        activities=[ActivityState(name="Dummy", input={}, status="FAILED", scheduled_seq=1)],
        side_effects=[], timers=[], unconsumed_signals=[], consumed_signals=[], child_workflows=[]
    )
    
    diag = diagnose_execution(exec_snap, [task_snap], [], state_view=state_view)
    assert diag.health == HEALTH_STUCK_EVENT_MISMATCH
