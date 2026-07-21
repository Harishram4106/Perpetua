import uuid
import pytest

from perpetua.common.db import get_session
from perpetua.common.models import ExecutionCheckpoint, Timer, WorkflowExecution, Event, Task
from perpetua.worker.main import run_once
from perpetua.worker.activity_runtime import ACTIVITY_REGISTRY, ActivityDefinition, ExecutionMode


@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        session.commit()


def test_worker_blocks_timed_out_execution():
    """Verify worker doesn't run tasks for TIMED_OUT executions."""
    
    # We'll register a mock inline activity for this test
    # Just in case run_once tries to execute it
    if "MockInline" not in ACTIVITY_REGISTRY:
        ACTIVITY_REGISTRY["MockInline"] = ActivityDefinition(
            name="MockInline",
            mode=ExecutionMode.INLINE_TRANSACTIONAL,
            inline_execute=lambda session, input: {"status": "mocked"}
        )
    
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="TIMED_OUT",
            input={},
            current_seq=1,
            terminal_reason="Execution deadline exceeded"
        )
        session.add(execution)
        session.flush()

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=1,
            event_type="ActivityScheduled",
            payload={"activity": "MockInline"}
        )
        session.add(event)

        # pending activity task
        task = Task(
            id=uuid.uuid4(),
            execution_id=execution.id,
            task_type="ACTIVITY_TASK",
            status="PENDING",
            related_seq=1
        )
        session.add(task)
        session.commit()

    # Worker should return False because it filters by WorkflowExecution.status == "RUNNING"
    assert run_once() is False
