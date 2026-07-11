from fastapi.testclient import TestClient
from api.main import app
from tests.conftest import TEST_ADMIN_HEADERS

client = TestClient(app, headers=TEST_ADMIN_HEADERS)

def test_health_live():
    # Health checks don't require auth
    c = TestClient(app)
    res = c.get("/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "alive"}

def test_health_ready():
    c = TestClient(app)
    res = c.get("/health/ready")
    assert res.status_code == 200
    assert res.json() == {"status": "ready"}

def test_version_info():
    c = TestClient(app)
    res = c.get("/version")
    assert res.status_code == 200
    assert "version" in res.json()

def test_list_executions_pagination():
    res = client.get("/executions?limit=2&offset=0")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

def test_list_executions_rejects_health_filter():
    res = client.get("/executions?health=STUCK")
    assert res.status_code == 400
    assert "health filtering is not supported" in res.json()["detail"].lower()

