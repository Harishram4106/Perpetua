import uuid
from datetime import timedelta
import pytest
from sqlalchemy import select, func

from perpetua.common.db import get_session
from perpetua.common.models import ExecutionCheckpoint, Timer, WorkflowExecution, Event, Task
from perpetua.orchestrator.main import sweep_expired_executions, run_once


@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        session.commit()


def test_orchestrator_sweeps_timeout():
    """Verify that sweep_expired_executions catches expired workflows."""
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="RUNNING",
            input={},
            current_seq=0,
            deadline_at=func.now() - timedelta(seconds=1)  # expired
        )
        session.add(execution)
        session.flush()

        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=1,
            event_type="WorkflowStarted",
            payload={}
        )
        session.add(event)
        execution.current_seq = 1

        # pending workflow task
        task = Task(
            id=uuid.uuid4(),
            execution_id=execution.id,
            task_type="WORKFLOW_TASK",
            status="PENDING"
        )
        session.add(task)
        session.commit()

    # 1. Sweep should detect it
    assert sweep_expired_executions() is True

    # 2. Check state
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "TIMED_OUT"
        assert ex.terminal_reason == "Execution deadline exceeded"
        assert ex.current_seq == 2
        
        ev = session.execute(
            select(Event).where(Event.execution_id == execution_id, Event.seq == 2)
        ).scalar_one()
        assert ev.event_type == "WorkflowTimedOut"

    # 3. Check that run_once() ignores the pending task because execution is TIMED_OUT
    assert run_once() is False
