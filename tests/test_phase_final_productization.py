from fastapi.testclient import TestClient
from perpetua.api.main import app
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

def test_list_executions_pagination(clean_db):
    from tests.conftest import TEST_USER_HEADERS

    started = []
    for _ in range(3):
        res = client.post(
            "/workflows/start",
            json={"workflow_type": "order_demo", "input": {}},
            headers=TEST_USER_HEADERS,
        )
        assert res.status_code == 201, res.text
        started.append(res.json()["id"])

    # limit caps the page size
    res = client.get("/executions?limit=2&offset=0")
    assert res.status_code == 200
    page1 = res.json()
    assert len(page1) == 2

    # offset returns the remainder, disjoint from page 1
    res = client.get("/executions?limit=2&offset=2")
    assert res.status_code == 200
    page2 = res.json()
    assert len(page2) == 1
    page1_ids = {row["id"] for row in page1}
    page2_ids = {row["id"] for row in page2}
    assert page1_ids.isdisjoint(page2_ids)
    assert page1_ids | page2_ids == set(started)

    # invalid pagination params are rejected, not silently clamped
    assert client.get("/executions?limit=0").status_code == 422
    assert client.get("/executions?offset=-1").status_code == 422

def test_list_executions_rejects_health_filter():
    res = client.get("/executions?health=STUCK")
    assert res.status_code == 400
    assert "health filtering is not supported" in res.json()["detail"].lower()

