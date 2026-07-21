import uuid
import pytest
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from perpetua.common.models import WorkflowExecution, Event, Task
from perpetua.worker.activity_runtime import (
    ACTIVITY_REGISTRY, ActivityDefinition, ExecutionMode, execute_leased_external
)

def dummy_external_execute(input_data):
    return {"dummy": "success"}

@pytest.fixture(autouse=True)
def register_dummy_activity():
    orig = dict(ACTIVITY_REGISTRY)
    ACTIVITY_REGISTRY["DummyExternal"] = ActivityDefinition(
        name="DummyExternal",
        mode=ExecutionMode.LEASED_EXTERNAL,
        external_execute=dummy_external_execute
    )
    yield
    ACTIVITY_REGISTRY.clear()
    ACTIVITY_REGISTRY.update(orig)

def test_leased_external_zombie_fencing(db_engine):
    """
    Proves that a LEASED_EXTERNAL worker that lost its lease cannot finalize its execution.
    """
    execution_id = uuid.uuid4()
    task_id = uuid.uuid4()
    
    with Session(db_engine) as session:
        execution = WorkflowExecution(
            id=execution_id, workflow_type="Test", status="RUNNING", current_seq=2
        )
        session.add(execution)
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=1,
            event_type="WorkflowStarted", payload={}
        ))
        session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=2,
            event_type="ActivityScheduled", payload={"activity": "DummyExternal"}
        ))
        # Task is claimed by worker B
        session.add(Task(
            id=task_id, execution_id=execution_id,
            task_type="ACTIVITY_TASK", status="RUNNING",
            related_seq=2, claimed_by="worker:B",
            lease_expires_at=datetime.now(timezone.utc)
        ))
        session.commit()

    # Worker A thinks it still owns the task and tries to finalize
    defn = ACTIVITY_REGISTRY["DummyExternal"]
    execute_leased_external(
        task_id=task_id,
        execution_id=execution_id,
        related_seq=2,
        execution_input={},
        defn=defn,
        worker_id="worker:A"  # Stale worker ID
    )
    
    # Verify Worker A was fenced off and no events were added
    with Session(db_engine) as session:
        from sqlalchemy import select, func
        event_count = session.execute(
            select(func.count(Event.id)).where(Event.execution_id == execution_id)
        ).scalar_one()
        assert event_count == 2, "Worker A finalized despite losing the lease!"

