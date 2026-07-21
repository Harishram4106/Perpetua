import uuid
import pytest
import threading
import time
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import ExecutionCheckpoint, Timer, WorkflowExecution, Event, Task
from perpetua.worker.activity_runtime import (
    ACTIVITY_REGISTRY,
    ActivityDefinition,
    ExecutionMode,
    execute_leased_external
)
from perpetua.orchestrator.main import sweep_cancelled_executions


@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        session.commit()


def test_leased_finalization_aborts_on_cancel():
    """Verify that a leased activity drops its result if the execution is cancelled mid-flight."""
    
    # We'll register a mock external activity that pauses,
    # giving us time to cancel the execution in another thread.
    sync_event = threading.Event()
    
    def slow_execute(input):
        sync_event.wait(timeout=5.0)
        return {"status": "success"}
        
    ACTIVITY_REGISTRY["MockExternalCancel"] = ActivityDefinition(
        name="MockExternalCancel",
        mode=ExecutionMode.LEASED_EXTERNAL,
        external_execute=slow_execute
    )
    
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="RUNNING",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.flush()

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=1,
            event_type="ActivityScheduled",
            payload={"activity": "MockExternalCancel"}
        )
        session.add(event)

        task_id = uuid.uuid4()
        task = Task(
            id=task_id,
            execution_id=execution.id,
            task_type="ACTIVITY_TASK",
            status="RUNNING",
            claimed_by="worker-1",
            related_seq=1
        )
        session.add(task)
        session.commit()

    # Cancel the execution in a separate thread just before the activity finishes
    def cancel_execution():
        time.sleep(0.1)
        with get_session() as session:
            ex = session.get(WorkflowExecution, execution_id)
            ex.status = "CANCEL_REQUESTED"
            session.commit()
        sync_event.set()
        
    t = threading.Thread(target=cancel_execution)
    t.start()
    
    # Execute the external activity
    execute_leased_external(
        task_id,
        execution_id,
        1,
        {},
        ACTIVITY_REGISTRY["MockExternalCancel"],
        worker_id="worker-1"
    )
    
    t.join()

    # Run the orchestrator sweep to transition from CANCEL_REQUESTED to CANCELLED
    sweep_cancelled_executions()

    # Verify that the execution transitioned to CANCELLED and no ActivityCompleted was appended
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "CANCELLED"
        
        events = session.execute(
            select(Event).where(Event.execution_id == execution_id).order_by(Event.seq.asc())
        ).scalars().all()
        
        # Last event should be WorkflowCancelled, NOT ActivityCompleted
        assert events[-1].event_type == "WorkflowCancelled"
        assert not any(e.event_type == "ActivityCompleted" for e in events)
