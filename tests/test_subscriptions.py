"""
Tests for the subscriptions feature (T019).

Mirrors the test_accounts/test_debts structure: repo validation +
total_monthly_cost math + API endpoint shapes with mocked repo.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from database.repos import subscription_repo


FAKE_USER = "user-subs"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


_SAMPLE = {
    "id": "sub-1",
    "name": "Netflix Premium",
    "merchant": "NETFLIX.COM",
    "amount": 22.99,
    "billing_cycle": "monthly",
    "monthly_cost": 22.99,
    "next_due_date": "2026-06-05",
    "category": "Entertainment",
    "status": "active",
    "notes": "",
    "created_at": "2026-01-01T00:00:00",
    "updated_at": "2026-05-27T00:00:00",
}


# ──────────────────────────────────────────────────────────────────────────
#  cycle_to_monthly math
# ──────────────────────────────────────────────────────────────────────────
def test_cycle_monthly_passthrough():
    assert subscription_repo.cycle_to_monthly(15.0, "monthly") == 15.0


def test_cycle_yearly_divided_by_12():
    assert subscription_repo.cycle_to_monthly(120.0, "yearly") == 10.0


def test_cycle_quarterly_divided_by_3():
    assert subscription_repo.cycle_to_monthly(30.0, "quarterly") == 10.0


def test_cycle_weekly_approx_4_333():
    # 10 * 52/12 = 43.33...
    assert subscription_repo.cycle_to_monthly(10.0, "weekly") == 43.33


def test_cycle_unknown_treated_as_monthly():
    # cycle_to_monthly is forgiving — _validate is where unknown values raise
    assert subscription_repo.cycle_to_monthly(15.0, "nonsense") == 15.0


# ──────────────────────────────────────────────────────────────────────────
#  Repo validation
# ──────────────────────────────────────────────────────────────────────────
def test_create_rejects_bad_cycle():
    with pytest.raises(ValueError, match="Invalid billing_cycle"):
        subscription_repo.create_subscription(
            conn=object(), user_id=FAKE_USER, name="X", billing_cycle="biweekly",
        )


def test_create_rejects_bad_status():
    with pytest.raises(ValueError, match="Invalid status"):
        subscription_repo.create_subscription(
            conn=object(), user_id=FAKE_USER, name="X", status="archived",
        )


def test_create_rejects_negative_amount():
    with pytest.raises(ValueError, match="amount must be non-negative"):
        subscription_repo.create_subscription(
            conn=object(), user_id=FAKE_USER, name="X", amount=-5.0,
        )


def test_list_rejects_bad_status_filter():
    with pytest.raises(ValueError, match="Invalid status"):
        subscription_repo.list_subscriptions(conn=object(), user_id=FAKE_USER, status="bad")


# ──────────────────────────────────────────────────────────────────────────
#  API endpoints
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.subscriptions.subscription_repo.active_count")
@patch("api.routes.subscriptions.subscription_repo.total_monthly_cost")
@patch("api.routes.subscriptions.subscription_repo.list_subscriptions")
@patch("api.routes.subscriptions.get_conn")
def test_list_subscriptions(mock_conn, mock_list, mock_total, mock_count, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_list.return_value = [_SAMPLE]
    mock_total.return_value = 22.99
    mock_count.return_value = 1

    r = client.get("/subscriptions")
    assert r.status_code == 200
    body = r.json()
    assert body["total_monthly_cost"] == 22.99
    assert body["active_count"] == 1
    assert body["subscriptions"][0]["name"] == "Netflix Premium"


@patch("api.routes.subscriptions.subscription_repo.active_count")
@patch("api.routes.subscriptions.subscription_repo.total_monthly_cost")
@patch("api.routes.subscriptions.subscription_repo.list_subscriptions")
@patch("api.routes.subscriptions.get_conn")
def test_list_subscriptions_with_status_filter(
    mock_conn, mock_list, mock_total, mock_count, client,
):
    mock_conn.return_value.__enter__.return_value = object()
    mock_list.return_value = []
    mock_total.return_value = 0.0
    mock_count.return_value = 0

    r = client.get("/subscriptions?status=cancelled")
    assert r.status_code == 200
    mock_list.assert_called_once_with(
        mock_conn.return_value.__enter__.return_value, FAKE_USER, status="cancelled",
    )


@patch("api.routes.subscriptions.subscription_repo.list_subscriptions")
@patch("api.routes.subscriptions.get_conn")
def test_list_subscriptions_bad_status_filter_returns_400(mock_conn, mock_list, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_list.side_effect = ValueError("Invalid status filter 'bogus'")
    r = client.get("/subscriptions?status=bogus")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_subscription"


@patch("api.routes.subscriptions.subscription_repo.create_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_create_subscription_success(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.return_value = _SAMPLE
    r = client.post("/subscriptions", json={
        "name": "Netflix Premium",
        "merchant": "NETFLIX.COM",
        "amount": 22.99,
        "billing_cycle": "monthly",
        "category": "Entertainment",
    })
    assert r.status_code == 201
    assert r.json()["name"] == "Netflix Premium"
    assert mock_create.call_args.kwargs["user_id"] == FAKE_USER


@patch("api.routes.subscriptions.subscription_repo.create_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_create_subscription_repo_value_error_returns_400(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.side_effect = ValueError("Invalid billing_cycle 'biweekly'")
    r = client.post("/subscriptions", json={"name": "X", "billing_cycle": "biweekly"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_subscription"


@patch("api.routes.subscriptions.subscription_repo.get_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_get_subscription_not_found(mock_conn, mock_get, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_get.return_value = None
    r = client.get("/subscriptions/missing")
    assert r.status_code == 404


@patch("api.routes.subscriptions.subscription_repo.update_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_patch_subscription_status(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    updated = dict(_SAMPLE); updated["status"] = "cancelled"
    mock_update.return_value = updated
    r = client.patch("/subscriptions/sub-1", json={"status": "cancelled"})
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"
    # Only the status field should be forwarded (exclude_unset)
    assert mock_update.call_args.kwargs == {"status": "cancelled"}


@patch("api.routes.subscriptions.subscription_repo.update_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_patch_subscription_not_found(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_update.return_value = None
    r = client.patch("/subscriptions/missing", json={"status": "paused"})
    assert r.status_code == 404


@patch("api.routes.subscriptions.subscription_repo.delete_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_delete_subscription_success(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = True
    r = client.delete("/subscriptions/sub-1")
    assert r.status_code == 204


@patch("api.routes.subscriptions.subscription_repo.delete_subscription")
@patch("api.routes.subscriptions.get_conn")
def test_delete_subscription_not_found(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = False
    r = client.delete("/subscriptions/missing")
    assert r.status_code == 404


def test_subscriptions_requires_auth():
    plain = TestClient(app)
    r = plain.get("/subscriptions")
    assert r.status_code == 401
