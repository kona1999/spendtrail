"""
Stripe billing routes (T038).

POST /billing/checkout   (auth)    — create a Stripe Checkout Session; returns {url}
POST /billing/portal     (auth)    — create a Stripe Customer Portal session; returns {url}
POST /billing/webhook    (no auth) — Stripe webhook; upgrades/downgrades users.plan

Environment variables required:
  STRIPE_SECRET_KEY      — sk_live_… or sk_test_…
  STRIPE_WEBHOOK_SECRET  — whsec_… from Stripe Dashboard → Webhooks
  STRIPE_PRICE_MONTHLY   — price_… for the $5/month Pro price
  STRIPE_PRICE_YEARLY    — price_… for the $48/year Pro price
  FRONTEND_URL           — e.g. https://spendtrail.app  (no trailing slash)
"""

import json
import os

import stripe
from stripe import StripeClient, Webhook as StripeWebhook
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api.deps.auth import current_user_id
from core import plans
from core.logging import get_logger
from database.connection import get_conn  # get_conn(None) → no RLS context
from database.repos import billing_repo, user_repo

logger = get_logger(__name__)
router = APIRouter(prefix="/billing", tags=["billing"])

_FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")


def _stripe_client() -> StripeClient:
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if not key:
        raise HTTPException(status_code=503, detail="Stripe is not configured.")
    return StripeClient(key)


# ── Checkout ─────────────────────────────────────────────────────────────────

class CheckoutRequest(BaseModel):
    price_type: str  # "monthly" | "yearly"


class CheckoutResponse(BaseModel):
    url: str


@router.post("/checkout", response_model=CheckoutResponse)
def create_checkout(
    body: CheckoutRequest,
    user_id: str = Depends(current_user_id),
) -> CheckoutResponse:
    """
    Create a Stripe Checkout Session for the Pro plan.
    Returns a {url} the frontend should redirect the user to.
    """
    if body.price_type == "yearly":
        price_id = os.getenv("STRIPE_PRICE_YEARLY", "")
    else:
        price_id = os.getenv("STRIPE_PRICE_MONTHLY", "")

    if not price_id:
        raise HTTPException(status_code=503, detail="Stripe prices not configured.")

    cli = _stripe_client()

    with get_conn(user_id) as conn:
        existing_customer = billing_repo.get_stripe_customer_id(conn, user_id)
        email = billing_repo.get_email(conn, user_id)

    params: dict = {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "success_url": f"{_FRONTEND_URL}/dashboard?checkout=success",
        "cancel_url": f"{_FRONTEND_URL}/pricing",
        "metadata": {"user_id": user_id},
        "subscription_data": {"metadata": {"user_id": user_id}},
    }

    if existing_customer:
        params["customer"] = existing_customer
    elif email:
        params["customer_email"] = email

    # StripeClient services take a single `params` dict, not kwargs.
    session = cli.v1.checkout.sessions.create(params=params)
    return CheckoutResponse(url=session.url)


# ── Customer Portal ───────────────────────────────────────────────────────────

class PortalResponse(BaseModel):
    url: str


@router.post("/portal", response_model=PortalResponse)
def create_portal(user_id: str = Depends(current_user_id)) -> PortalResponse:
    """
    Create a Stripe Customer Portal session so the user can manage / cancel
    their subscription. The user must have previously checked out (i.e. have a
    stripe_customer_id on file).
    """
    cli = _stripe_client()

    with get_conn(user_id) as conn:
        customer_id = billing_repo.get_stripe_customer_id(conn, user_id)

    if not customer_id:
        raise HTTPException(
            status_code=404,
            detail="No Stripe customer record found. Please subscribe first.",
        )

    session = cli.v1.billing_portal.sessions.create(
        params={"customer": customer_id, "return_url": f"{_FRONTEND_URL}/dashboard"},
    )
    return PortalResponse(url=session.url)


# ── Webhook ───────────────────────────────────────────────────────────────────

# Subscription statuses that map to an active Pro plan.
_ACTIVE_STATUSES = {"active", "trialing"}


def _plan_for_status(status: str | None) -> str:
    return plans.PLAN_PRO if status in _ACTIVE_STATUSES else plans.PLAN_FREE


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict:
    """
    Handle Stripe webhook events. No JWT auth — verified by Stripe signature.

    Events handled:
      checkout.session.completed       → store customer/subscription IDs, set plan=pro
      customer.subscription.updated    → sync plan to subscription status
      customer.subscription.deleted    → set plan=free, clear subscription ID
    """
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")

    try:
        if webhook_secret:
            # Verify the signature (raises on mismatch). The handlers below use
            # plain-dict access (.get), which StripeObject no longer supports,
            # so the verified payload is parsed as JSON just like dev mode.
            StripeWebhook.construct_event(payload, sig, webhook_secret)
        # Dev / test mode (no secret) — no signature verification.
        event = json.loads(payload)
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid Stripe signature.")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")

    try:
        obj = event["data"]["object"]
        event_type = event["type"]
    except (KeyError, TypeError):
        raise HTTPException(status_code=400, detail="Malformed Stripe event.")

    if event_type == "checkout.session.completed":
        _handle_checkout_completed(obj)

    elif event_type == "customer.subscription.updated":
        _handle_subscription_updated(obj)

    elif event_type == "customer.subscription.deleted":
        _handle_subscription_deleted(obj)

    return {"received": True}


def _handle_checkout_completed(session) -> None:
    user_id = (session.get("metadata") or {}).get("user_id")
    customer_id = session.get("customer")
    subscription_id = session.get("subscription")

    if not user_id or not customer_id:
        logger.warning("stripe_checkout_missing_metadata", session_id=session.get("id"))
        return

    with get_conn(user_id) as conn:
        billing_repo.set_stripe_customer_id(conn, user_id, customer_id)
        billing_repo.set_subscription(conn, user_id, subscription_id, "active")
        user_repo.set_plan(conn, user_id, plans.PLAN_PRO)

    logger.info("stripe_checkout_completed", user_id=user_id, customer_id=customer_id)


def _handle_subscription_updated(subscription) -> None:
    customer_id = subscription.get("customer")
    subscription_id = subscription.get("id")
    status = subscription.get("status")
    new_plan = _plan_for_status(status)

    user_id = _lookup_user(customer_id)
    if not user_id:
        return

    with get_conn(user_id) as conn:
        billing_repo.set_subscription(conn, user_id, subscription_id, status)
        user_repo.set_plan(conn, user_id, new_plan)

    logger.info("stripe_subscription_updated", user_id=user_id, status=status, plan=new_plan)


def _handle_subscription_deleted(subscription) -> None:
    customer_id = subscription.get("customer")
    user_id = _lookup_user(customer_id)
    if not user_id:
        return

    with get_conn(user_id) as conn:
        billing_repo.set_subscription(conn, user_id, None, "canceled")
        user_repo.set_plan(conn, user_id, plans.PLAN_FREE)

    logger.info("stripe_subscription_deleted", user_id=user_id)


def _lookup_user(customer_id: str | None) -> str | None:
    if not customer_id:
        return None
    # get_conn(None) opens a connection without setting RLS user context —
    # safe for a lookup-only query that doesn't touch user-owned rows.
    with get_conn(None) as conn:
        return billing_repo.get_user_id_by_stripe_customer(conn, customer_id)
