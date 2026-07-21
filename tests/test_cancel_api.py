import uuid
import datetime
import pytest
from sqlalchemy import select

from perpetua.common.db import get_session
from perpetua.common.models import Timer, WorkflowExecution, Event, Task
from perpetua.api.main import app
from fastapi.testclient import TestClient

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)


@pytest.fixture(autouse=True)
def clean_db():
    with get_session() as session:
        session.execute(Task.__table__.delete())
        session.execute(Timer.__table__.delete())
        session.execute(Event.__table__.delete())
        from perpetua.common.models import ExecutionCheckpoint, AdminAuditEvent
        session.execute(AdminAuditEvent.__table__.delete())
        session.execute(ExecutionCheckpoint.__table__.delete())
        session.execute(WorkflowExecution.__table__.delete())
        # get_session() commits on clean exit — no explicit commit needed


def test_cancel_api_transitions_state():
    # 1. Create a running execution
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
        
        event = Event(
            id=uuid.uuid4(),
            execution_id=execution.id,
            seq=1,
            event_type="WorkflowStarted",
            payload={}
        )
        session.add(event)
        session.commit()

    # 2. Call cancel endpoint
    resp = client.post(f"/executions/{execution_id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "CANCEL_REQUESTED"
    assert resp.json()["action"] == "cancel_requested"

    # 3. Verify DB state
    with get_session() as session:
        ex = session.get(WorkflowExecution, execution_id)
        assert ex.status == "CANCEL_REQUESTED"
        assert ex.cancel_requested_at is not None
        assert ex.current_seq == 2
        
        ev = session.execute(
            select(Event).where(Event.execution_id == execution_id, Event.seq == 2)
        ).scalar_one()
        assert ev.event_type == "WorkflowCancelRequested"

def test_cancel_api_ignores_terminal():
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="COMPLETED",
            input={},
            current_seq=1,
        )
        session.add(execution)
        session.commit()

    resp = client.post(f"/executions/{execution_id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "COMPLETED"
    assert resp.json()["action"] == "no_op"


def test_cancel_api_idempotent_on_cancel_requested():
    """Cancelling an already-CANCEL_REQUESTED execution returns no_op."""
    with get_session() as session:
        execution_id = uuid.uuid4()

        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="CANCEL_REQUESTED",
            input={},
            current_seq=1,
            cancel_requested_at=datetime.datetime.now(datetime.timezone.utc),
        )
        session.add(execution)
        event = Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={}
        )
        session.add(event)

    resp = client.post(f"/executions/{execution_id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "CANCEL_REQUESTED"
    assert resp.json()["action"] == "no_op"


def test_signal_rejected_on_cancel_requested():
    """
    Regression test for A2: signal delivery to CANCEL_REQUESTED execution must return 409.
    Previously, signals were only rejected for terminal statuses, not CANCEL_REQUESTED,
    which could cause signal-vs-cancel race conditions.
    """
    import datetime
    with get_session() as session:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type="order_demo",
            status="CANCEL_REQUESTED",
            input={},
            current_seq=1,
            cancel_requested_at=datetime.datetime.now(datetime.timezone.utc),
        )
        session.add(execution)
        event = Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={}
        )
        session.add(event)

    resp = client.post(f"/executions/{execution_id}/signals", json={
        "signal_name": "approval",
        "payload": {"approved": True}
    })
    assert resp.status_code == 409
    assert "being cancelled" in resp.json()["detail"]
