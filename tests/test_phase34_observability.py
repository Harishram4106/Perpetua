from fastapi.testclient import TestClient
from api.main import app
from common.db import get_session
from unittest.mock import MagicMock

client = TestClient(app)

def override_get_session():
    mock_db = MagicMock()
    mock_db.execute.return_value.fetchone.return_value = ["test_version"]
    yield mock_db

app.dependency_overrides[get_session] = override_get_session


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert "status" in response.json()
    assert response.json()["status"] == "healthy"

def test_ready_endpoint():
    response = client.get("/ready")
    assert response.status_code in [200, 503] # Depending on if DB is up in test env

def test_live_endpoint():
    response = client.get("/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}

def test_metrics_endpoint():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "perpetua_api_requests_total" in response.text
    assert "perpetua_api_latency_seconds" in response.text
    assert "perpetua_active_workflows" in response.text

def test_openapi_schema():
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "Perpetua — Workflow Engine"
    
    # Check that tags are populated
    paths = schema.get("paths", {})
    metrics_path = paths.get("/metrics", {}).get("get", {})
    assert metrics_path.get("summary") == "Prometheus Metrics"
    assert "Health & Observability" in metrics_path.get("tags", [])
