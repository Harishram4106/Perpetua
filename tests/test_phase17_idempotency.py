import uuid
from fastapi.testclient import TestClient
from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import WorkflowExecution

from tests.conftest import TEST_ADMIN_HEADERS
client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_start_workflow_idempotency():
    # Generate a fixed execution_id
    execution_id = str(uuid.uuid4())

    # Send the first request
    req = {
        "workflow_type": "timer_signal_demo",
        "input": {},
        "execution_id": execution_id
    }
    response1 = client.post("/workflows/start", json=req)
    assert response1.status_code == 201
    assert response1.json()["id"] == execution_id

    # Send a duplicate request with the exact same execution_id
    response2 = client.post("/workflows/start", json=req)
    assert response2.status_code == 409
    assert "already exists" in response2.json()["detail"]

    # Verify only one execution exists in the DB
    with get_session() as session:
        execs = session.query(WorkflowExecution).filter(WorkflowExecution.id == execution_id).all()
        assert len(execs) == 1
