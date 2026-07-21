import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from perpetua.common.models import WorkflowExecution, Task, Event
from perpetua.common.exceptions import NonRetryableError
from perpetua.worker.main import run_once
from perpetua.worker.activity_runtime import ACTIVITY_REGISTRY, ActivityDefinition, ExecutionMode

# Test activities
def always_fail(session, input_data=None):
    raise ValueError("I always fail")

def fail_once(session, input_data=None):
    assert input_data is not None, "fail_once requires input_data to get execution_id"
    execution_id = input_data["execution_id"]
    failed_count = session.execute(
        select(func.count(Event.id))
        .where(Event.execution_id == execution_id, Event.event_type == "ActivityTaskFailed")
    ).scalar_one()
    if failed_count == 0:
        raise ValueError("Failing first time")
    return {"success": True}

def fail_non_retryable(session, input_data=None):
    raise NonRetryableError("This is fatal")

def fail_phase2(input_data):
    pass

@pytest.fixture(autouse=True)
def register_test_activities():
    original = dict(ACTIVITY_REGISTRY)
    ACTIVITY_REGISTRY["AlwaysFail"] = ActivityDefinition(
        name="AlwaysFail", mode=ExecutionMode.INLINE_TRANSACTIONAL, inline_execute=always_fail, max_attempts=3, retry_backoff_seconds=1
    )
    ACTIVITY_REGISTRY["FailOnce"] = ActivityDefinition(
        name="FailOnce", mode=ExecutionMode.INLINE_TRANSACTIONAL, inline_execute=fail_once, max_attempts=3, retry_backoff_seconds=1
    )
    ACTIVITY_REGISTRY["FailNonRetryable"] = ActivityDefinition(
        name="FailNonRetryable", mode=ExecutionMode.INLINE_TRANSACTIONAL, inline_execute=fail_non_retryable, max_attempts=3, retry_backoff_seconds=1
    )
    yield
    ACTIVITY_REGISTRY.clear()
    ACTIVITY_REGISTRY.update(original)

def create_execution(db_engine, activity_name):
    execution_id = uuid.uuid4()
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="test", status="RUNNING", input={"execution_id": str(execution_id)}, current_seq=0
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="ActivityScheduled", payload={"activity": activity_name, "input": {"execution_id": str(execution_id)}}
        ))
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="PENDING", related_seq=1, attempt=0
        ))
        session.commit()
    return execution_id


def test_retryable_atomic_failure_reschedules(db_engine):
    execution_id = create_execution(db_engine, "AlwaysFail")
    
    with Session(db_engine) as session:
        processed = run_once()
        assert processed is True
        session.commit()

    with Session(db_engine) as session:
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        assert task.status == "PENDING"
        assert task.attempt == 1
        assert task.available_at is not None
        assert task.available_at > datetime.now(timezone.utc)
        
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        assert any(e.event_type == "ActivityTaskFailed" for e in events)
        assert not any(e.event_type == "WorkflowFailed" for e in events)


def test_retry_delay_prevents_immediate_reclaim(db_engine):
    create_execution(db_engine, "AlwaysFail")
    
    with Session(db_engine) as session:
        run_once()
        session.commit()

    with Session(db_engine) as session:
        # Task is now PENDING but available_at is in the future.
        # It should not be claimable.
        processed = run_once()
        assert processed is False


def test_retry_eventually_succeeds(db_engine):
    execution_id = create_execution(db_engine, "FailOnce")
    
    # 1st attempt: fails, reschedules
    with Session(db_engine) as session:
        run_once()
        session.commit()
        
    with Session(db_engine) as session:
        # Fast-forward available_at
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        task.available_at = datetime.now(timezone.utc) - timedelta(seconds=1)  # type: ignore  # type: ignore
        session.commit()

    # 2nd attempt: succeeds
    with Session(db_engine) as session:
        processed = run_once()
        assert processed is True
        session.commit()

    with Session(db_engine) as session:
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        assert task.status == "DONE"
        
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        event_types = [e.event_type for e in events]
        assert "ActivityTaskFailed" in event_types
        assert "ActivityCompleted" in event_types


def test_retries_exhausted_fails_workflow(db_engine):
    execution_id = create_execution(db_engine, "AlwaysFail")
    
    # Needs to fail 3 times
    for i in range(3):
        with Session(db_engine) as session:
            run_once()
            session.commit()
            
        with Session(db_engine) as session:
            task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
            task.available_at = datetime.now(timezone.utc) - timedelta(seconds=10)  # type: ignore  # type: ignore
            session.commit()

    with Session(db_engine) as session:
        # By now, attempt is 3 and it failed terminally
        execution = session.get(WorkflowExecution, execution_id)
        assert execution is not None
        assert execution is not None
        assert execution.status == "FAILED"
        
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        assert task.status == "FAILED"
        
        events = session.execute(
            select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
        ).scalars().all()
        event_types = [str(e.event_type) for e in events]
        assert event_types.count("ActivityTaskFailed") == 2
        assert event_types.count("ActivityFailed") == 1
        assert "WorkflowFailed" in event_types


def test_non_retryable_error_fails_immediately(db_engine):
    execution_id = create_execution(db_engine, "FailNonRetryable")
    
    with Session(db_engine) as session:
        run_once()
        session.commit()
        
    with Session(db_engine) as session:
        execution = session.get(WorkflowExecution, execution_id)
        assert execution is not None
        assert execution.status == "FAILED"
        
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        assert task.status == "FAILED"
        assert task.attempt == 1
        
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        assert any(e.event_type == "ActivityFailed" for e in events)
        assert any(e.event_type == "WorkflowFailed" for e in events)

def test_resumable_phase_2_failure(db_engine):
    from unittest.mock import patch
    
    execution_id = uuid.uuid4()
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="test", status="RUNNING", input={"execution_id": str(execution_id)}, current_seq=0
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="ActivityScheduled", payload={"activity": "ChargeActivity"}
        ))
        session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="RUNNING", related_seq=1, attempt=1,
            claimed_by="worker-1",
            lease_expires_at=datetime.now(timezone.utc) - timedelta(hours=1)  # type: ignore
        ))
        
        from perpetua.common.models import SideEffect
        session.add(SideEffect(
            id=uuid.uuid4(), idempotency_key=f"{execution_id}:1", target="ChargeActivity", payload={"charge_id": "ch_123"}, status="SUCCEEDED"
        ))
        session.commit()

    # We can patch something inside execute_resumable_phase2 to raise an exception.
    # We want it to raise when creating the ActivityCompleted event, so let's mock event creation or something.
    mock_state = {"called": False, "id": 12345}
    def mock_uuid4():
        if mock_state["called"]:
            import uuid as real_uuid
            mock_state["id"] += 1
            return real_uuid.UUID(int=mock_state["id"])
        mock_state["called"] = True
        raise Exception("Simulated Phase 2 crash")
        
    with patch("perpetua.worker.activity_runtime.uuid.uuid4", side_effect=mock_uuid4):
        with Session(db_engine) as session:
            processed = run_once()
            assert processed is True
            session.commit()

    with Session(db_engine) as session:
        task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
        assert task.status == "RUNNING"  # Original status was RUNNING, so it goes back to RUNNING!
        assert task.available_at > datetime.now(timezone.utc)
        
        events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
        assert any(e.event_type == "ActivityTaskFailed" for e in events)

    # Now let it succeed
    with patch("perpetua.worker.activity_runtime.uuid.uuid4", side_effect=uuid.uuid4):
        with Session(db_engine) as session:
            task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
            task.available_at = datetime.now(timezone.utc) - timedelta(hours=1)  # type: ignore
            session.commit()
            
        with Session(db_engine) as session:
            processed = run_once()
            assert processed is True
            session.commit()
            
        with Session(db_engine) as session:
            task = session.execute(select(Task).where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK")).scalar_one()
            assert task.status == "DONE"
            events = session.execute(select(Event).where(Event.execution_id == execution_id).order_by(Event.seq)).scalars().all()
            event_types = [e.event_type for e in events]
            assert "ActivityTaskFailed" in event_types
            assert "ActivityCompleted" in event_types

