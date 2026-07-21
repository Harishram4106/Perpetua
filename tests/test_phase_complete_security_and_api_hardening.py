import uuid
import pytest
from fastapi.testclient import TestClient

from tests.conftest import _TEST_USER_KEY as TEST_USER_KEY
from tests.conftest import _TEST_ADMIN_KEY as TEST_ADMIN_KEY

@pytest.fixture
def api_client(db_engine):
    import os
    os.environ["PERPETUA_USER_API_KEY"] = TEST_USER_KEY
    os.environ["PERPETUA_ADMIN_API_KEY"] = TEST_ADMIN_KEY
    os.environ.setdefault("PERPETUA_CORS_ORIGINS", "http://localhost:5173")

    from perpetua.api.main import app
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client

def test_ownership_enforcement(api_client: TestClient, clean_db):
    user_auth_headers = {"Authorization": f"Bearer {TEST_USER_KEY}"}
    admin_auth_headers = {"Authorization": f"Bearer {TEST_ADMIN_KEY}"}
    
    start_resp = api_client.post(
        "/workflows/start",
        json={"workflow_type": "order_demo", "input": {"message": "hello"}, "timeout_seconds": 60},
        headers=user_auth_headers,
    )
    assert start_resp.status_code == 201, start_resp.text
    exec_id = start_resp.json()["id"]

    get_resp = api_client.get(f"/executions/{exec_id}", headers=user_auth_headers)
    assert get_resp.status_code == 200

    from perpetua.common.db import get_session
    from perpetua.common.models import WorkflowExecution
    with get_session() as session:
        ex = session.get(WorkflowExecution, uuid.UUID(exec_id))
        ex.tenant_id = "other_tenant"
        session.commit()

    get_resp_404 = api_client.get(f"/executions/{exec_id}", headers=user_auth_headers)
    assert get_resp_404.status_code == 404

    get_resp_admin = api_client.get(f"/executions/{exec_id}", headers=admin_auth_headers)
    assert get_resp_admin.status_code == 200

def test_admin_reconciliation_run(api_client: TestClient, clean_db):
    user_auth_headers = {"Authorization": f"Bearer {TEST_USER_KEY}"}
    admin_auth_headers = {"Authorization": f"Bearer {TEST_ADMIN_KEY}"}

    resp = api_client.post("/admin/reconciliation/run", json={"mode": "diagnose"}, headers=user_auth_headers)
    assert resp.status_code == 403

    resp_diag = api_client.post("/admin/reconciliation/run", json={"mode": "diagnose"}, headers=admin_auth_headers)
    assert resp_diag.status_code == 200

    resp_repair = api_client.post("/admin/reconciliation/run", json={"mode": "repair"}, headers=admin_auth_headers)
    assert resp_repair.status_code == 200



def test_checkpoint_replay_failure_surfaces_cleanly(api_client: TestClient, clean_db):
    admin_auth_headers = {"Authorization": f"Bearer {TEST_ADMIN_KEY}"}

    start_resp = api_client.post(
        "/workflows/start",
        json={"workflow_type": "order_demo", "input": {"message": "failme"}, "timeout_seconds": 60},
        headers=admin_auth_headers,
    )
    assert start_resp.status_code == 201
    exec_id = start_resp.json()["id"]

    from perpetua.common.db import get_session
    from perpetua.common.models import ExecutionCheckpoint
    with get_session() as session:
        cp = ExecutionCheckpoint(
            id=uuid.uuid4(),
            execution_id=uuid.UUID(exec_id),
            checkpoint_seq=1,
            state_snapshot={"corrupt": "data", "workflow_version": "wrong"},
        )
        session.add(cp)
        session.commit()

    resp = api_client.get(f"/executions/{exec_id}", headers=admin_auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["diagnosis"]["health"] == "CORRUPT_CHECKPOINT"
