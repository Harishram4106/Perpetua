from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from perpetua.api.main import app
from perpetua.common.db import get_db_dependency

client = TestClient(app)


class _BrokenSession:
    """Stands in for a session whose DB connection is down: every execute raises."""

    def execute(self, *args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def _broken_get_session():
    yield _BrokenSession()


def test_health_endpoint_with_real_db():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "database": "connected"}


def test_health_endpoint_returns_503_when_db_down():
    app.dependency_overrides[get_db_dependency] = _broken_get_session
    try:
        response = client.get("/health")
    finally:
        app.dependency_overrides.pop(get_db_dependency, None)
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unhealthy"
    assert body["database"] == "disconnected"


def test_ready_endpoint_with_real_db_reports_migration_version():
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    # The test DB is migrated by conftest via alembic; a real revision id must appear.
    assert body["migration_version"] not in (None, "", "unknown")


def test_ready_endpoint_returns_503_when_db_down():
    app.dependency_overrides[get_db_dependency] = _broken_get_session
    try:
        response = client.get("/ready")
    finally:
        app.dependency_overrides.pop(get_db_dependency, None)
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_live_endpoint():
    response = client.get("/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_metrics_endpoint_reflects_running_workflows(clean_db):
    from conftest import TEST_USER_HEADERS

    # Baseline: no running workflows after clean_db truncation.
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "perpetua_active_workflows 0.0" in response.text

    res = client.post(
        "/workflows/start",
        json={"workflow_type": "order_demo", "input": {}},
        headers=TEST_USER_HEADERS,
    )
    assert res.status_code == 201, res.text

    # Gauge must track the real RUNNING count, not a mocked value.
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "perpetua_active_workflows 1.0" in response.text
    # The request-metrics middleware must actually record samples (labeled series),
    # not merely register the metric names (bare HELP/TYPE lines).
    assert 'perpetua_api_requests_total{endpoint="/workflows/start"' in response.text
    assert 'perpetua_api_latency_seconds_count{endpoint="/workflows/start"}' in response.text


def test_openapi_schema():
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "Perpetua — Workflow Engine"

    paths = schema.get("paths", {})
    metrics_path = paths.get("/metrics", {}).get("get", {})
    assert metrics_path.get("summary") == "Prometheus Metrics"
    assert "Health & Observability" in metrics_path.get("tags", [])
