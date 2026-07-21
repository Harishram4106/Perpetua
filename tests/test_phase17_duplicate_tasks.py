import uuid
from fastapi.testclient import TestClient
from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import Task, Event
from perpetua.engine import advance_once

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

from perpetua.common.workflows import WorkflowDefinition, WorkflowContext, WORKFLOW_REGISTRY

def simple_signal_wf(ctx: WorkflowContext):
    ctx.wait_for_signal("go")
    return {"done": True}

WORKFLOW_REGISTRY.register(WorkflowDefinition(
    name="simple_signal",
    fn=simple_signal_wf
))

def test_duplicate_workflow_tasks_for_signal():
    # Start a workflow that waits for a signal
    response = client.post("/workflows/start", json={
        "workflow_type": "simple_signal",
        "input": {}
    })
    assert response.status_code == 201
    execution_id = uuid.UUID(response.json()["id"])


    with get_session() as session:
        # 1st advance
        advance_once(session, execution_id)
        
        # Now it is waiting for a signal. Let's add multiple duplicate workflow tasks.
        for _ in range(3):
            session.add(Task(
                id=uuid.uuid4(),
                execution_id=execution_id,
                task_type="WORKFLOW_TASK",
                status="PENDING",
            ))
        session.commit()

        # Advance 3 times. They should pick up the tasks, evaluate, but NOT emit redundant events.
        for _ in range(3):
            with get_session() as s:
                advance_once(s, execution_id)
        
        with get_session() as s:
            # Count SignalWaitStarted events
            signal_wait_events = s.query(Event).filter(
                Event.execution_id == execution_id,
                Event.event_type == "SignalWaitStarted"
            ).all()
            
            # Should only be exactly ONE!
            assert len(signal_wait_events) == 1

