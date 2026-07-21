from fastapi.testclient import TestClient
from perpetua.api.main import app

def test_public_routes():
    c = TestClient(app)
    # These should not return 401
    assert c.get("/health/live").status_code == 200
    assert c.get("/health/ready").status_code == 200
    assert c.get("/version").status_code == 200

def test_missing_auth():
    c = TestClient(app)
    # Should all be 401
    assert c.post("/workflows/start", json={"workflow_type": "demo", "input": {}}).status_code == 401
    assert c.get("/executions").status_code == 401
    assert c.get("/executions/stuck").status_code == 401
    assert c.get("/executions/00000000-0000-0000-0000-000000000000").status_code == 401
    assert c.post("/executions/00000000-0000-0000-0000-000000000000/cancel").status_code == 401
    assert c.post("/executions/00000000-0000-0000-0000-000000000000/signals", json={}).status_code == 401

    assert c.get("/admin/audit").status_code == 401
    assert c.get("/admin/scheduler/summary").status_code == 401
    assert c.get("/admin/workers").status_code == 401
    assert c.get("/admin/reconciliation/summary").status_code == 401
    assert c.get("/admin/reconciliation/findings").status_code == 401
    assert c.post("/admin/reconciliation/run").status_code == 401
    assert c.post("/tasks/00000000-0000-0000-0000-000000000000/force-expire-lease").status_code == 401

def test_invalid_auth():
    c = TestClient(app, headers={"Authorization": "Bearer invalid_token"})
    # Should be 401
    assert c.get("/executions").status_code == 401
    assert c.get("/admin/audit").status_code == 401
