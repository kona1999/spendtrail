"""
Tests for the accounts feature (T015).

Repo-level: validation logic (account_type, last4) without a DB.
API-level: every endpoint with a mocked auth dep + mocked repo.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from database.repos import account_repo


FAKE_USER = "user-abc"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


# ──────────────────────────────────────────────────────────────────────────
#  Repo validation
# ──────────────────────────────────────────────────────────────────────────
def test_create_account_rejects_bad_type():
    with pytest.raises(ValueError, match="Invalid account_type"):
        account_repo.create_account(
            conn=object(), user_id=FAKE_USER, bank="bofa", account_type="brokerage",
        )


def test_create_account_rejects_bad_last4():
    with pytest.raises(ValueError, match="last4 must be exactly 4 digits"):
        account_repo.create_account(
            conn=object(), user_id=FAKE_USER, bank="bofa", last4="12",
        )


def test_update_account_rejects_bad_last4():
    with pytest.raises(ValueError, match="last4 must be exactly 4 digits"):
        account_repo.update_account(
            conn=object(), user_id=FAKE_USER, account_id="x", last4="abcd",
        )


# ──────────────────────────────────────────────────────────────────────────
#  API endpoints
# ──────────────────────────────────────────────────────────────────────────
_SAMPLE = {
    "id": "acct-1",
    "bank": "bofa",
    "account_type": "checking",
    "last4": "1234",
    "nickname": "Daily checking",
    "current_balance": 1500.50,
    "balance_updated_at": "2026-05-27T00:00:00",
    "created_at": "2026-05-01T00:00:00",
}


@patch("api.routes.accounts.account_repo.total_net_worth")
@patch("api.routes.accounts.account_repo.list_accounts")
@patch("api.routes.accounts.get_conn")
def test_list_accounts(mock_conn, mock_list, mock_nw, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_list.return_value = [_SAMPLE]
    mock_nw.return_value = 1500.50

    r = client.get("/accounts")
    assert r.status_code == 200
    body = r.json()
    assert body["total_net_worth"] == 1500.50
    assert body["accounts"][0]["bank"] == "bofa"
    mock_list.assert_called_once_with(mock_conn.return_value.__enter__.return_value, FAKE_USER)


@patch("api.routes.accounts.account_repo.create_account")
@patch("api.routes.accounts.get_conn")
def test_create_account_success(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.return_value = _SAMPLE

    r = client.post("/accounts", json={
        "bank": "bofa",
        "account_type": "checking",
        "last4": "1234",
        "nickname": "Daily checking",
        "current_balance": 1500.50,
    })
    assert r.status_code == 201
    assert r.json()["nickname"] == "Daily checking"
    assert mock_create.call_args.kwargs["user_id"] == FAKE_USER


def test_create_account_pydantic_rejects_bad_last4(client):
    r = client.post("/accounts", json={"bank": "bofa", "last4": "ab12"})
    assert r.status_code == 422  # FastAPI validation


@patch("api.routes.accounts.account_repo.create_account")
@patch("api.routes.accounts.get_conn")
def test_create_account_repo_value_error_returns_400(mock_conn, mock_create, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_create.side_effect = ValueError("Invalid account_type 'brokerage'")

    r = client.post("/accounts", json={"bank": "bofa", "account_type": "brokerage"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_account"


@patch("api.routes.accounts.account_repo.get_account")
@patch("api.routes.accounts.get_conn")
def test_get_account_not_found(mock_conn, mock_get, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_get.return_value = None

    r = client.get("/accounts/missing")
    assert r.status_code == 404


@patch("api.routes.accounts.account_repo.update_balance")
@patch("api.routes.accounts.get_conn")
def test_patch_account_balance_only(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    updated = dict(_SAMPLE)
    updated["current_balance"] = 2000.00
    mock_update.return_value = updated

    r = client.patch("/accounts/acct-1", json={"current_balance": 2000.00})
    assert r.status_code == 200
    assert r.json()["current_balance"] == 2000.00
    mock_update.assert_called_once()


@patch("api.routes.accounts.account_repo.update_account")
@patch("api.routes.accounts.get_conn")
def test_patch_account_nickname_only(mock_conn, mock_update, client):
    mock_conn.return_value.__enter__.return_value = object()
    updated = dict(_SAMPLE)
    updated["nickname"] = "Renamed"
    mock_update.return_value = updated

    r = client.patch("/accounts/acct-1", json={"nickname": "Renamed"})
    assert r.status_code == 200
    assert r.json()["nickname"] == "Renamed"


@patch("api.routes.accounts.account_repo.delete_account")
@patch("api.routes.accounts.get_conn")
def test_delete_account_success(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = True

    r = client.delete("/accounts/acct-1")
    assert r.status_code == 204


@patch("api.routes.accounts.account_repo.delete_account")
@patch("api.routes.accounts.get_conn")
def test_delete_account_not_found(mock_conn, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_del.return_value = False

    r = client.delete("/accounts/missing")
    assert r.status_code == 404


def test_accounts_requires_auth():
    plain = TestClient(app)
    r = plain.get("/accounts")
    assert r.status_code == 401
