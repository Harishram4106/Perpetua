def dummy_workflow(): pass
from fastapi.testclient import TestClient
from perpetua.api.main import app
import jwt
from tests.conftest import _TEST_JWT_SECRET

_TENANT_A_KEY = jwt.encode({"sub": "user-a", "role": "user", "tenant_id": "tenant-a"}, _TEST_JWT_SECRET, algorithm="HS256")
_TENANT_B_KEY = jwt.encode({"sub": "user-b", "role": "user", "tenant_id": "tenant-b"}, _TEST_JWT_SECRET, algorithm="HS256")
_ADMIN_KEY = jwt.encode({"sub": "admin", "role": "admin", "tenant_id": "tenant-admin"}, _TEST_JWT_SECRET, algorithm="HS256")

HEADERS_A = {"Authorization": f"Bearer {_TENANT_A_KEY}"}
HEADERS_B = {"Authorization": f"Bearer {_TENANT_B_KEY}"}
HEADERS_ADMIN = {"Authorization": f"Bearer {_ADMIN_KEY}"}

def test_tenant_isolation_list(register_workflow_fixture, db_session):
    try: register_workflow_fixture("demo", dummy_workflow)
    except ValueError: pass
    c_a = TestClient(app, headers=HEADERS_A)
    c_b = TestClient(app, headers=HEADERS_B)

    # Start for A
    res_a = c_a.post("/workflows/start", json={"workflow_type": "demo", "input": {}})
    assert res_a.status_code == 201, res_a.text
    exec_a = res_a.json()["id"]

    # Start for B
    res_b = c_b.post("/workflows/start", json={"workflow_type": "demo", "input": {}})
    assert res_b.status_code == 201, res_b.text
    exec_b = res_b.json()["id"]

    # List A
    list_a = c_a.get("/executions").json()
    assert len(list_a) == 1
    assert list_a[0]["id"] == exec_a

    # List B
    list_b = c_b.get("/executions").json()
    assert len(list_b) == 1
    assert list_b[0]["id"] == exec_b

    # List admin (sees both)
    c_admin = TestClient(app, headers=HEADERS_ADMIN)
    list_admin = c_admin.get("/executions").json()
    assert len(list_admin) >= 2
    ids = [e["id"] for e in list_admin]
    assert exec_a in ids
    assert exec_b in ids

def test_tenant_isolation_detail(register_workflow_fixture, db_session):
    try: register_workflow_fixture("demo", dummy_workflow)
    except ValueError: pass
    c_a = TestClient(app, headers=HEADERS_A)
    c_b = TestClient(app, headers=HEADERS_B)

    res_a = c_a.post("/workflows/start", json={"workflow_type": "demo", "input": {}})
    assert res_a.status_code == 201, res_a.text
    exec_a = res_a.json()["id"]

    # A can see A
    assert c_a.get(f"/executions/{exec_a}").status_code == 200

    # B cannot see A
    assert c_b.get(f"/executions/{exec_a}").status_code == 404

    # Admin can see A
    c_admin = TestClient(app, headers=HEADERS_ADMIN)
    assert c_admin.get(f"/executions/{exec_a}").status_code == 200

def test_tenant_isolation_cancel(register_workflow_fixture, db_session):
    try: register_workflow_fixture("demo", dummy_workflow)
    except ValueError: pass
    c_a = TestClient(app, headers=HEADERS_A)
    c_b = TestClient(app, headers=HEADERS_B)

    res_a = c_a.post("/workflows/start", json={"workflow_type": "demo", "input": {}})
    assert res_a.status_code == 201, res_a.text
    exec_a = res_a.json()["id"]

    # B cannot cancel A
    assert c_b.post(f"/executions/{exec_a}/cancel").status_code == 404

    # A can cancel A
    assert c_a.post(f"/executions/{exec_a}/cancel").status_code == 200

def test_tenant_isolation_signal(register_workflow_fixture, db_session):
    try: register_workflow_fixture("demo", dummy_workflow)
    except ValueError: pass
    c_a = TestClient(app, headers=HEADERS_A)
    c_b = TestClient(app, headers=HEADERS_B)

    res_a = c_a.post("/workflows/start", json={"workflow_type": "demo", "input": {}})
    assert res_a.status_code == 201, res_a.text
    exec_a = res_a.json()["id"]

    payload = {"signal_name": "test", "payload": {}}

    # B cannot signal A
    assert c_b.post(f"/executions/{exec_a}/signals", json=payload).status_code == 404

    # A can signal A
    assert c_a.post(f"/executions/{exec_a}/signals", json=payload).status_code == 200

