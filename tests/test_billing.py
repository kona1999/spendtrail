"""
Tests for Stripe billing routes (T038).

All Stripe SDK calls and DB operations are mocked — no real Stripe account or
Postgres needed. We verify routing, plan transitions, and webhook event handling.
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app

FAKE_USER = "user-billing-test"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


# ── /billing/checkout ─────────────────────────────────────────────────────────

@patch("api.routes.billing.billing_repo.get_stripe_customer_id", return_value=None)
@patch("api.routes.billing.billing_repo.get_email", return_value="user@example.com")
@patch("api.routes.billing._stripe_client")
@patch("api.routes.billing.get_conn")
def test_checkout_monthly_returns_url(mock_conn, mock_cli, _email, _cid, client, monkeypatch):
    monkeypatch.setenv("STRIPE_PRICE_MONTHLY", "price_test_monthly")
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_session = MagicMock()
    mock_session.url = "https://checkout.stripe.com/pay/cs_test_abc"
    mock_cli.return_value.checkout.sessions.create.return_value = mock_session

    r = client.post("/billing/checkout", json={"price_type": "monthly"})

    assert r.status_code == 200
    assert r.json()["url"] == "https://checkout.stripe.com/pay/cs_test_abc"


@patch("api.routes.billing._stripe_client")
def test_checkout_missing_price_id_returns_503(mock_cli, client, monkeypatch):
    monkeypatch.delenv("STRIPE_PRICE_MONTHLY", raising=False)
    monkeypatch.delenv("STRIPE_PRICE_YEARLY", raising=False)
    # _stripe_client must not raise (key is set separately)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")

    r = client.post("/billing/checkout", json={"price_type": "monthly"})
    assert r.status_code == 503


def test_checkout_no_stripe_key_returns_503(client, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    r = client.post("/billing/checkout", json={"price_type": "monthly"})
    assert r.status_code == 503


# ── /billing/portal ──────────────────────────────────────────────────────────

@patch("api.routes.billing.billing_repo.get_stripe_customer_id", return_value="cus_test_123")
@patch("api.routes.billing._stripe_client")
@patch("api.routes.billing.get_conn")
def test_portal_returns_url(mock_conn, mock_cli, _cid, client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_portal = MagicMock()
    mock_portal.url = "https://billing.stripe.com/session/bps_test_abc"
    mock_cli.return_value.billing_portal.sessions.create.return_value = mock_portal

    r = client.post("/billing/portal")

    assert r.status_code == 200
    assert "billing.stripe.com" in r.json()["url"]


@patch("api.routes.billing.billing_repo.get_stripe_customer_id", return_value=None)
@patch("api.routes.billing._stripe_client")
@patch("api.routes.billing.get_conn")
def test_portal_no_customer_returns_404(mock_conn, mock_cli, _cid, client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.post("/billing/portal")
    assert r.status_code == 404


# ── /billing/webhook ─────────────────────────────────────────────────────────

def _make_webhook_event(event_type: str, obj: dict) -> bytes:
    payload = {
        "id": "evt_test",
        "type": event_type,
        "data": {"object": obj},
    }
    return json.dumps(payload).encode()


@patch("api.routes.billing.user_repo.set_plan")
@patch("api.routes.billing.billing_repo.set_subscription")
@patch("api.routes.billing.billing_repo.set_stripe_customer_id")
@patch("api.routes.billing.get_conn")
def test_webhook_checkout_completed_sets_pro(mock_conn, _cid, _sub, mock_set_plan, monkeypatch):
    """checkout.session.completed → plan flipped to pro."""
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)  # skip sig verify
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    fake_conn = MagicMock()
    mock_conn.return_value.__enter__ = MagicMock(return_value=fake_conn)
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    plain = TestClient(app)  # no auth override — webhook has no JWT
    payload = _make_webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_test",
            "customer": "cus_test_abc",
            "subscription": "sub_test_abc",
            "metadata": {"user_id": FAKE_USER},
        },
    )
    r = plain.post(
        "/billing/webhook",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 200
    mock_set_plan.assert_called_once_with(fake_conn, FAKE_USER, "pro")


@patch("api.routes.billing.user_repo.set_plan")
@patch("api.routes.billing.billing_repo.set_subscription")
@patch("api.routes.billing.billing_repo.get_user_id_by_stripe_customer", return_value=FAKE_USER)
@patch("api.routes.billing.get_conn")
def test_webhook_subscription_deleted_sets_free(mock_conn, _lookup, _sub, mock_set_plan, monkeypatch):
    """customer.subscription.deleted → plan flipped to free."""
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    fake_conn = MagicMock()
    mock_conn.return_value.__enter__ = MagicMock(return_value=fake_conn)
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    plain = TestClient(app)
    payload = _make_webhook_event(
        "customer.subscription.deleted",
        {"id": "sub_test_abc", "customer": "cus_test_abc", "status": "canceled"},
    )
    r = plain.post(
        "/billing/webhook",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 200
    mock_set_plan.assert_called_once_with(fake_conn, FAKE_USER, "free")


@patch("api.routes.billing.user_repo.set_plan")
@patch("api.routes.billing.billing_repo.set_subscription")
@patch("api.routes.billing.billing_repo.get_user_id_by_stripe_customer", return_value=FAKE_USER)
@patch("api.routes.billing.get_conn")
def test_webhook_subscription_past_due_sets_free(mock_conn, _lookup, _sub, mock_set_plan, monkeypatch):
    """subscription status 'past_due' → downgraded to free."""
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    fake_conn = MagicMock()
    mock_conn.return_value.__enter__ = MagicMock(return_value=fake_conn)
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    plain = TestClient(app)
    payload = _make_webhook_event(
        "customer.subscription.updated",
        {"id": "sub_test_abc", "customer": "cus_test_abc", "status": "past_due"},
    )
    r = plain.post(
        "/billing/webhook",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 200
    mock_set_plan.assert_called_once_with(fake_conn, FAKE_USER, "free")


@patch("api.routes.billing.user_repo.set_plan")
@patch("api.routes.billing.billing_repo.set_subscription")
@patch("api.routes.billing.billing_repo.get_user_id_by_stripe_customer", return_value=FAKE_USER)
@patch("api.routes.billing.get_conn")
def test_webhook_subscription_active_sets_pro(mock_conn, _lookup, _sub, mock_set_plan, monkeypatch):
    """subscription status 'active' after reactivation → upgraded to pro."""
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    fake_conn = MagicMock()
    mock_conn.return_value.__enter__ = MagicMock(return_value=fake_conn)
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    plain = TestClient(app)
    payload = _make_webhook_event(
        "customer.subscription.updated",
        {"id": "sub_test_abc", "customer": "cus_test_abc", "status": "active"},
    )
    r = plain.post(
        "/billing/webhook",
        content=payload,
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 200
    mock_set_plan.assert_called_once_with(fake_conn, FAKE_USER, "pro")
