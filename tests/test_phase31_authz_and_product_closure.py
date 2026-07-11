from fastapi.testclient import TestClient
from api.main import app
from tests.conftest import TEST_ADMIN_HEADERS, TEST_USER_HEADERS

# 1. Public route access
def test_public_routes():
    c = TestClient(app)
    assert c.get("/health/live").status_code == 200
    assert c.get("/health/ready").status_code == 200
    assert c.get("/version").status_code == 200

# 2. User auth enforcement
def test_user_routes_reject_missing_token():
    c = TestClient(app)
    assert c.get("/executions").status_code == 401

def test_user_routes_reject_invalid_token():
    c = TestClient(app, headers={"Authorization": "Bearer badtoken"})
    assert c.get("/executions").status_code == 401

def test_user_access_tenant(start_execution):
    # This uses a db fixture, so we use start_execution fixture
    c = TestClient(app, headers=TEST_USER_HEADERS)
    exec_id = start_execution("demo", {})
    
    # 3. List endpoint contract
    res = c.get("/executions")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    if len(data) > 0:
        # verify no fake placeholder values
        assert "health" not in data[0]
        assert "derived_state" not in data[0]
        assert "is_replaying_from_checkpoint" not in data[0]
        assert "latest_checkpoint_seq" not in data[0]

def test_admin_auth_enforcement():
    # 4. Admin auth enforcement
    c_no_auth = TestClient(app)
    assert c_no_auth.get("/admin/scheduler/summary").status_code == 401
    
    c_user = TestClient(app, headers=TEST_USER_HEADERS)
    assert c_user.get("/admin/scheduler/summary").status_code == 403
    
    c_admin = TestClient(app, headers=TEST_ADMIN_HEADERS)
    assert c_admin.get("/admin/scheduler/summary").status_code == 200

def test_admin_reconciliation_audit():
    c_admin = TestClient(app, headers=TEST_ADMIN_HEADERS)
    res = c_admin.post("/admin/reconciliation/run", json={"mode": "diagnose", "limit": 10})
    assert res.status_code == 200
    
    audit_res = c_admin.get("/admin/audit")
    assert audit_res.status_code == 200
    audit_events = audit_res.json()
    
    # Verify the audit event was created
    reconcile_events = [e for e in audit_events if e["action_type"] == "AdminReconciliationSweep"]
    assert len(reconcile_events) >= 1
    assert reconcile_events[0]["operator"] == "22222222-2222-2222-2222-222222222222"
