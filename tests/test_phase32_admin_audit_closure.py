from fastapi.testclient import TestClient
from perpetua.api.main import app
from tests.conftest import TEST_ADMIN_HEADERS, TEST_USER_HEADERS
from unittest.mock import patch

def test_admin_reconciliation_audit(db_session):
    c = TestClient(app, headers=TEST_ADMIN_HEADERS)
    res = c.post("/admin/reconciliation/run", json={"mode": "diagnose", "limit": 10})
    assert res.status_code == 200

    audit_res = c.get("/admin/audit")
    assert audit_res.status_code == 200
    events = audit_res.json()
    assert len(events) >= 1
    assert any(e["action_type"] == "AdminReconciliationSweep" and e["operator"] == "22222222-2222-2222-2222-222222222222" for e in events)

def test_admin_force_expire_lease_audit(start_execution, db_session):
    exec_id = start_execution("demo", {})
    from perpetua.common.models import Task, WorkerRegistry
    import uuid
    import datetime
    
    task = Task(
        id=uuid.uuid4(),
        execution_id=exec_id,
        status="RUNNING",
        task_type="WORKFLOW_TASK",
        related_seq=1,
        claimed_by="test-worker",
        lease_expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=60)
    )
    db_session.add(task)
    worker = WorkerRegistry(worker_id="test-worker", last_heartbeat_at=datetime.datetime.now(datetime.timezone.utc), max_leased_slots=10)
    db_session.add(worker)
    db_session.commit()
    
    c = TestClient(app, headers=TEST_ADMIN_HEADERS)
    # mock _run_diagnosis to bypass the complex state evaluation and just return WAITING_ON_LEASE
    with patch("perpetua.api.main._run_diagnosis", return_value=__import__("unittest.mock").mock.MagicMock(health="WAITING_ON_LEASE")):
        res = c.post(f"/tasks/{task.id}/force-expire-lease?override=true")
    assert res.status_code == 200, res.text
    
    audit_res = c.get("/admin/audit")
    assert audit_res.status_code == 200
    events = audit_res.json()
    assert any(e["action_type"] == "AdminLeaseForceExpiredOverride" and e["operator"] == "22222222-2222-2222-2222-222222222222" and str(e["execution_id"]) == str(exec_id) for e in events)

def test_admin_mutations_reject_users():
    c = TestClient(app, headers=TEST_USER_HEADERS)
    assert c.post("/admin/reconciliation/run").status_code == 403
    assert c.post("/tasks/00000000-0000-0000-0000-000000000000/force-expire-lease").status_code == 403
    
def test_admin_mutations_reject_unauth():
    c = TestClient(app)
    assert c.post("/admin/reconciliation/run").status_code == 401
    assert c.post("/tasks/00000000-0000-0000-0000-000000000000/force-expire-lease").status_code == 401
