"""
Tests for the debts feature (T017).

Repo-level: validation logic. API-level: every endpoint with a mocked
auth dep + mocked repo. Mirrors test_accounts.py structure.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from database.repos import debt_repo


FAKE_USER = "user-debts"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


_SAMPLE = {
    "id": "debt-1",
    "name": "HDFC Home Loan",
    "debt_type": "home",
    "lender": "HDFC Bank",
    "principal_amount": 5_000_000.00,
    "current_balance": 4_200_000.00,
    "interest_rate_pct": 8.250,
    "emi_amount": 42_000.00,
    "emi_due_day": 5,
    "start_date": "2024-01-01",
    "tenure_months": 240,
    "notes": "20-year tenure",
    "balance_updated_at": "2026-05-27T00:00:00",
    "created_at": "2024-01-01T00:00:00",
}


# ──────────────────────────────────────────────────────────────────────────
#  Repo validation
# ──────────────────────────────────────────────────────────────────────────
def test_create_rejects_bad_type():
    with pytest.raises(ValueError, match="Invalid debt_type"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", debt_type="mortgage",
        )


def test_create_rejects_due_day_zero():
    with pytest.raises(ValueError, match="emi_due_day must be"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", emi_due_day=0,
        )


def test_create_rejects_due_day_above_28():
    with pytest.raises(ValueError, match="emi_due_day must be"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", emi_due_day=31,
        )


def test_create_rejects_negative_principal():
    with pytest.raises(ValueError, match="principal_amount must be non-negative"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", principal_amount=-100,
        )


def test_create_rejects_negative_balance():
    with pytest.raises(ValueError, match="current_balance must be non-negative"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", current_balance=-50,
        )


def test_create_rejects_negative_tenure():
    with pytest.raises(ValueError, match="tenure_months must be positive"):
        debt_repo.create_debt(
            conn=object(), user_id=FAKE_USER, name="X", tenure_months=0,
        )


def test_update_balance_rejects_negative():
    with pytest.raises(ValueError, match="current_balance must be non-negative"):
        debt_repo.update_balance(
            conn=object(), user_id=FAKE_USER, debt_id="x", new_balance=-1,
        )


# ──────────────────────────────────────────────────────────────────────────
#  API endpoints
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.debts.debt_repo.total_monthly_emi")
@patch("api.routes.debts.debt_repo.total_outstanding")
@patch("api.routes.debts.debt_repo.list_debts")
@patch("api.routes.debts.get_conn")
def test_list_debts(mock_conn, mock_list, mock_out, mock_emi, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_list.return_value = [_SAMPLE]
    mock_out.return_value = 4_200_000.0
    mock_emi.return_value = 42_000.0

    r = client.get("/debts")
    assert r.status_code == 200
    body = r.json()
    assert body["total_outstanding"] == 4_200_000.0
    assert body["total_monthly_emi"] == 42_000.0
    assert body["debts"][0]["name"] == "HDFC Home Loan"


@patch("api.routes.debts.debt_repo.create_debt")
@patch("api.routes.debts.get_conn")
def test_create_debt_success(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.return_value = _SAMPLE
    r = client.post("/debts", json={
        "name": "HDFC Home Loan",
        "debt_type": "home",
        "principal_amount": 5_000_000,
        "current_balance":  4_200_000,
        "interest_rate_pct": 8.25,
        "emi_amount": 42_000,
        "emi_due_day": 5,
        "tenure_months": 240,
    })
    assert r.status_code == 201
    assert r.json()["name"] == "HDFC Home Loan"
    assert mock_create.call_args.kwargs["user_id"] == FAKE_USER


def test_create_debt_pydantic_rejects_due_day_above_28(client):
    r = client.post("/debts", json={"name": "X", "emi_due_day": 30})
    assert r.status_code == 422  # Pydantic ge/le


@patch("api.routes.debts.debt_repo.create_debt")
@patch("api.routes.debts.get_conn")
def test_create_debt_repo_value_error_returns_400(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.side_effect = ValueError("Invalid debt_type 'mortgage'")
    r = client.post("/debts", json={"name": "X", "debt_type": "mortgage"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_debt"


@patch("api.routes.debts.debt_repo.get_debt")
@patch("api.routes.debts.get_conn")
def test_get_debt_not_found(mock_conn, mock_get, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_get.return_value = None
    r = client.get("/debts/missing")
    assert r.status_code == 404


@patch("api.routes.debts.debt_repo.update_balance")
@patch("api.routes.debts.get_conn")
def test_patch_balance_only(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    updated = dict(_SAMPLE); updated["current_balance"] = 4_100_000.0
    mock_update.return_value = updated
    r = client.patch("/debts/debt-1", json={"current_balance": 4_100_000})
    assert r.status_code == 200
    assert r.json()["current_balance"] == 4_100_000.0


@patch("api.routes.debts.debt_repo.update_debt")
@patch("api.routes.debts.get_conn")
def test_patch_other_fields(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    updated = dict(_SAMPLE); updated["interest_rate_pct"] = 7.5
    mock_update.return_value = updated
    r = client.patch("/debts/debt-1", json={"interest_rate_pct": 7.5})
    assert r.status_code == 200
    assert r.json()["interest_rate_pct"] == 7.5


@patch("api.routes.debts.debt_repo.delete_debt")
@patch("api.routes.debts.get_conn")
def test_delete_debt_success(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = True
    r = client.delete("/debts/debt-1")
    assert r.status_code == 204


@patch("api.routes.debts.debt_repo.delete_debt")
@patch("api.routes.debts.get_conn")
def test_delete_debt_not_found(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = False
    r = client.delete("/debts/missing")
    assert r.status_code == 404


def test_debts_requires_auth():
    plain = TestClient(app)
    r = plain.get("/debts")
    assert r.status_code == 401
