import os
import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from datetime import datetime

from perpetua.api.auth import Principal, require_user
from perpetua.common.db import get_session
from perpetua.common.models import BillingSubscription, OrganizationQuota
from perpetua.common.schemas import STANDARD_RESPONSES

router = APIRouter(prefix="/billing", tags=["Billing"])

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "sk_test_dummy")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "whsec_dummy")

# For demo purposes, mapping of tiers to limits
TIER_LIMITS = {
    "free": 100,
    "pro": 10000,
    "enterprise": 1000000
}

class CheckoutRequest(BaseModel):
    plan_tier: str # "pro" or "enterprise"
    success_url: str
    cancel_url: str

@router.post(
    "/checkout",
    summary="Create Checkout Session",
    description="Create a Stripe Checkout session to upgrade the tenant's plan.",
    responses=STANDARD_RESPONSES
)
def create_checkout_session(req: CheckoutRequest, principal: Principal = Depends(require_user)):
    """Create a Stripe Checkout session to upgrade plan."""
    if not principal.tenant_id:
        raise HTTPException(status_code=400, detail="X-Tenant-ID header required")

    # Mapping plan_tier to mock Stripe price IDs (In a real app, these would come from config)
    prices = {
        "pro": "price_pro_dummy",
        "enterprise": "price_enterprise_dummy"
    }
    
    if req.plan_tier not in prices:
        raise HTTPException(status_code=400, detail="Invalid plan tier")

    try:
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price': prices[req.plan_tier],
                'quantity': 1,
            }],
            mode='subscription',
            success_url=req.success_url,
            cancel_url=req.cancel_url,
            client_reference_id=principal.tenant_id, # Link session to tenant
            metadata={"tenant_id": principal.tenant_id, "plan_tier": req.plan_tier}
        )
        return {"checkout_url": checkout_session.url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get(
    "/dashboard",
    summary="Get Billing Dashboard",
    description="Fetch current billing and quota usage for the tenant.",
    responses=STANDARD_RESPONSES
)
def get_billing_dashboard(principal: Principal = Depends(require_user)):
    """Fetch current billing and quota usage for the tenant."""
    if not principal.tenant_id:
        raise HTTPException(status_code=400, detail="X-Tenant-ID header required")

    with get_session() as session:
        sub = session.query(BillingSubscription).filter_by(organization_id=principal.tenant_id).first()
        quota = session.query(OrganizationQuota).filter_by(organization_id=principal.tenant_id).first()
        
        return {
            "subscription": {
                "plan_tier": sub.plan_tier if sub else "free",
                "status": sub.status if sub else "active",
                "current_period_end": sub.current_period_end if sub else None,
            },
            "quota": {
                "executions_count": quota.executions_count if quota else 0,
                "executions_limit": quota.executions_limit if quota else TIER_LIMITS["free"],
                "reset_at": quota.reset_at if quota else None,
            }
        }

@router.post(
    "/webhook",
    summary="Stripe Webhook",
    description="Handle async Stripe webhook events for checkout and subscription updates.",
    responses=STANDARD_RESPONSES
)
async def stripe_webhook(request: Request):
    """Handle async Stripe webhook events."""
    payload = await request.body()
    sig_header = request.headers.get("Stripe-Signature")

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, STRIPE_WEBHOOK_SECRET
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid payload")
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid signature")

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        tenant_id = session.get("client_reference_id")
        plan_tier = session.get("metadata", {}).get("plan_tier", "pro")
        customer_id = session.get("customer")
        subscription_id = session.get("subscription")

        if tenant_id:
            with get_session() as db:
                sub = db.query(BillingSubscription).filter_by(organization_id=tenant_id).first()
                if not sub:
                    sub = BillingSubscription(
                        organization_id=tenant_id,
                        plan_tier=plan_tier,
                        stripe_customer_id=customer_id,
                        stripe_subscription_id=subscription_id,
                        status="active"
                    )
                    db.add(sub)
                else:
                    sub.plan_tier = plan_tier
                    sub.stripe_customer_id = customer_id
                    sub.stripe_subscription_id = subscription_id
                    sub.status = "active"

                quota = db.query(OrganizationQuota).filter_by(organization_id=tenant_id).first()
                if quota:
                    quota.executions_limit = TIER_LIMITS.get(plan_tier, TIER_LIMITS["free"])
                db.commit()

    elif event["type"] == "customer.subscription.updated":
        subscription = event["data"]["object"]
        sub_id = subscription.get("id")
        status = subscription.get("status")
        current_period_end = subscription.get("current_period_end")

        with get_session() as db:
            sub = db.query(BillingSubscription).filter_by(stripe_subscription_id=sub_id).first()
            if sub:
                sub.status = status
                sub.current_period_end = datetime.fromtimestamp(current_period_end)
                db.commit()

    elif event["type"] == "customer.subscription.deleted":
        subscription = event["data"]["object"]
        sub_id = subscription.get("id")

        with get_session() as db:
            sub = db.query(BillingSubscription).filter_by(stripe_subscription_id=sub_id).first()
            if sub:
                sub.status = "canceled"
                sub.plan_tier = "free"
                
                quota = db.query(OrganizationQuota).filter_by(organization_id=sub.organization_id).first()
                if quota:
                    quota.executions_limit = TIER_LIMITS["free"]
                db.commit()

    return Response(status_code=200)
