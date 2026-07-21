import pytest
from fastapi.testclient import TestClient
from perpetua.api.main import app
from perpetua.common.db import get_session
from perpetua.common.models import OrganizationQuota, BillingSubscription

client = TestClient(app)

@pytest.fixture
def auth_a():
    # Helper to register and get a token for Org A
    res = client.post("/auth/register", json={"email": "usera_billing@test.com", "password": "password123"})
    if res.status_code == 400:
        res = client.post("/auth/login", json={"email": "usera_billing@test.com", "password": "password123"})
    token = res.json()["access_token"]
    
    headers = {"Authorization": f"Bearer {token}", "X-Tenant-ID": "org-billing"}
    client.post("/organizations", json={"id": "org-billing", "name": "Org Billing"}, headers={"Authorization": f"Bearer {token}"})
    return headers

def test_billing_dashboard_and_quotas(auth_a):
    headers = auth_a

    # Check dashboard (should be free tier and handle missing subscription gracefully)
    res = client.get("/billing/dashboard", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["subscription"]["plan_tier"] == "free"
    assert data["quota"]["executions_count"] == 0
    assert data["quota"]["executions_limit"] == 100

    # Start 100 workflows
    for _ in range(100):
        res = client.post("/workflows/start", json={"workflow_type": "order_demo", "tenant_id": "org-billing", "input": {}}, headers=headers)
        assert res.status_code == 201

    # Dashboard should show 100 workflows executed
    res = client.get("/billing/dashboard", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["quota"]["executions_count"] == 100

    # The 101st workflow should be rejected
    res = client.post("/workflows/start", json={"workflow_type": "order_demo", "tenant_id": "org-billing", "input": {}}, headers=headers)
    assert res.status_code == 429
    assert "Quota exceeded" in res.json()["detail"]

    # Upgrade to pro manually (simulate webhook)
    with get_session() as db:
        sub = BillingSubscription(
            organization_id="org-billing",
            plan_tier="pro",
            stripe_customer_id="cust_123",
            stripe_subscription_id="sub_123",
            status="active"
        )
        db.add(sub)
        quota = db.query(OrganizationQuota).filter_by(organization_id="org-billing").first()
        quota.executions_limit = 10000
        db.commit()

    # The 101st workflow should now succeed
    res = client.post("/workflows/start", json={"workflow_type": "order_demo", "tenant_id": "org-billing", "input": {}}, headers=headers)
    assert res.status_code == 201

    # Check dashboard reflects upgrade
    res = client.get("/billing/dashboard", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["subscription"]["plan_tier"] == "pro"
    assert data["quota"]["executions_count"] == 101
    assert data["quota"]["executions_limit"] == 10000


def test_checkout_session_creation(auth_a, monkeypatch):
    """The checkout endpoint must pass tenant/plan metadata to Stripe and return the session URL."""
    import stripe

    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        class _Session:
            url = "https://checkout.stripe.test/session_abc"
        return _Session()

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)

    res = client.post(
        "/billing/checkout",
        json={"plan_tier": "enterprise", "success_url": "http://localhost/success", "cancel_url": "http://localhost/cancel"},
        headers=auth_a,
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"checkout_url": "https://checkout.stripe.test/session_abc"}
    # The session must be linked back to the tenant so the webhook can apply the upgrade.
    assert captured["client_reference_id"] == "org-billing"
    assert captured["metadata"] == {"tenant_id": "org-billing", "plan_tier": "enterprise"}
    assert captured["mode"] == "subscription"

    # Unknown tier is rejected before any Stripe call.
    res = client.post(
        "/billing/checkout",
        json={"plan_tier": "platinum", "success_url": "http://x", "cancel_url": "http://x"},
        headers=auth_a,
    )
    assert res.status_code == 400


def test_stripe_webhook_checkout_completed_upgrades_plan(auth_a, monkeypatch):
    """A verified checkout.session.completed event must upsert the subscription and raise the quota."""
    import stripe

    event = {
        "type": "checkout.session.completed",
        "data": {"object": {
            "client_reference_id": "org-billing",
            "metadata": {"plan_tier": "pro"},
            "customer": "cus_test_1",
            "subscription": "sub_test_1",
        }},
    }
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda payload, sig, secret: event)

    # Ensure a quota row exists (created lazily on first workflow start).
    res = client.post("/workflows/start", json={"workflow_type": "order_demo", "input": {}}, headers=auth_a)
    assert res.status_code == 201

    res = client.post("/billing/webhook", content=b"{}", headers={"Stripe-Signature": "sig"})
    assert res.status_code == 200

    with get_session() as db:
        sub = db.query(BillingSubscription).filter_by(organization_id="org-billing").first()
        assert sub is not None
        assert sub.plan_tier == "pro"
        assert sub.status == "active"
        assert sub.stripe_subscription_id == "sub_test_1"
        quota = db.query(OrganizationQuota).filter_by(organization_id="org-billing").first()
        assert quota.executions_limit == 10000


def test_stripe_webhook_rejects_bad_signature():
    """An unverifiable payload must be rejected, not processed."""
    res = client.post("/billing/webhook", content=b"{}", headers={"Stripe-Signature": "forged"})
    assert res.status_code == 400
