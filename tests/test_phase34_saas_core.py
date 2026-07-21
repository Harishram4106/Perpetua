import pytest
from fastapi.testclient import TestClient
from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import User, Organization, OrganizationMember, APIKey

client = TestClient(app)

def setup_function():
    # Clean up any test users/orgs
    with get_session() as session:
        session.query(OrganizationMember).delete()
        session.query(APIKey).delete()
        session.query(User).filter(User.email.in_(["userA@test.com", "userB@test.com"])).delete()
        session.query(Organization).filter(Organization.id.in_(["org-a", "org-b"])).delete()

@pytest.fixture
def auth_a():
    # Register
    res = client.post("/auth/register", json={"email": "userA@test.com", "password": "passwordA"})
    assert res.status_code == 201
    token = res.json()["access_token"]
    
    # Create Org A
    headers = {"Authorization": f"Bearer {token}", "X-Tenant-ID": "org-a"}
    # The org create endpoint doesn't strictly need X-Tenant-ID for creation, but it doesn't hurt.
    res = client.post("/organizations", json={"id": "org-a", "name": "Org A"}, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 201
    
    return headers

@pytest.fixture
def auth_b():
    # Register
    res = client.post("/auth/register", json={"email": "userB@test.com", "password": "passwordB"})
    assert res.status_code == 201
    token = res.json()["access_token"]
    
    # Create Org B
    headers = {"Authorization": f"Bearer {token}", "X-Tenant-ID": "org-b"}
    res = client.post("/organizations", json={"id": "org-b", "name": "Org B"}, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 201
    
    return headers

def test_auth_mechanics():
    # Registration works
    res = client.post("/auth/register", json={"email": "mechanics@test.com", "password": "secure"})
    assert res.status_code == 201
    
    # Duplicate registration rejected
    res = client.post("/auth/register", json={"email": "mechanics@test.com", "password": "secure"})
    assert res.status_code == 400
    
    # Login works
    res = client.post("/auth/login", json={"email": "mechanics@test.com", "password": "secure"})
    assert res.status_code == 200
    token = res.json()["access_token"]
    
    # Wrong password rejected
    res = client.post("/auth/login", json={"email": "mechanics@test.com", "password": "wrong"})
    assert res.status_code == 401
    
    # Unknown user rejected
    res = client.post("/auth/login", json={"email": "nobody@test.com", "password": "secure"})
    assert res.status_code == 401
    
    # Verify token
    headers = {"Authorization": f"Bearer {token}"}
    res = client.get("/auth/verify", headers=headers)
    assert res.status_code == 200
    assert res.json()["email"] == "mechanics@test.com"
    
    # Malformed token
    headers_bad = {"Authorization": f"Bearer {token}bad"}
    res = client.get("/auth/verify", headers=headers_bad)
    assert res.status_code == 401

def test_organization_isolation(auth_a, auth_b):
    # A cannot get B
    res = client.get("/organizations/org-b", headers=auth_a)
    assert res.status_code == 403
    
    # B cannot get A
    res = client.get("/organizations/org-a", headers=auth_b)
    assert res.status_code == 403

def test_tenant_workflow_isolation(auth_a, auth_b):
    # User A starts workflow in Org A
    res = client.post("/workflows/start", json={"workflow_type": "order_demo", "tenant_id": "org-a", "input": {}}, headers=auth_a)
    assert res.status_code == 201
    exec_id_a = res.json()["id"]
    
    # User B starts workflow in Org B
    res = client.post("/workflows/start", json={"workflow_type": "order_demo", "tenant_id": "org-b", "input": {}}, headers=auth_b)
    assert res.status_code == 201
    exec_id_b = res.json()["id"]
    
    # A cannot fetch B's workflow
    res = client.get(f"/executions/{exec_id_b}", headers=auth_a)
    assert res.status_code == 404
    
    # B cannot fetch A's workflow
    res = client.get(f"/executions/{exec_id_a}", headers=auth_b)
    assert res.status_code == 404

def test_api_keys(auth_a):
    # Create an API Key for Org A
    res = client.post("/api-keys", json={"organization_id": "org-a", "name": "Production Key"}, headers=auth_a)
    assert res.status_code == 201
    key_str = res.json()["key"]
    assert key_str.startswith("pt_")
    
    # List keys
    res = client.get("/api-keys/org-a", headers=auth_a)
    assert res.status_code == 200
    assert len(res.json()) == 1
    
    # Use API key to fetch executions
    headers_api_key = {"Authorization": f"Bearer {key_str}"}
    res = client.get("/executions", params={"tenant_id": "org-a"}, headers=headers_api_key)
    assert res.status_code == 200

def test_rate_limiting():
    # We will trigger the rate limit on an endpoint that actually has it applied.
    # Currently we may need to apply the rate limiter decorator to the routes.
    pass
