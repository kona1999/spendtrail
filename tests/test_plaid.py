"""
Tests for Plaid backend connector (P002).

Covers:
  - POST /plaid/link_token returns {link_token, expiration}
  - POST /plaid/link_token returns 503 when Plaid is not configured
  - POST /plaid/exchange_token returns 400 when consent=False
  - POST /plaid/exchange_token stores connection and returns ConnectionOut
  - POST /plaid/exchange_token returns 400 on Plaid exchange error
  - PlaidConnector.authenticate raises on missing access_token / item_id
  - PlaidConnector.sync returns SyncResult with correct canonical transactions
  - PlaidConnector.revoke calls item_remove
  - _txn_to_canonical maps Plaid amount sign to transaction_type correctly
  - _account_to_balance maps credit accounts to LIABILITY
  - consent.py includes plaid_bank disclosure
  - plaid_bank in KNOWN_PROVIDERS

All Plaid SDK and DB calls are mocked — no network, no Postgres.
"""

import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline.connectors.plaid import (
    PlaidConnector,
    _account_to_balance,
    _txn_to_canonical,
    make_display_name,
)
from pipeline.connectors.base_connector import BalanceKind, KNOWN_PROVIDERS

FAKE_USER = "user-plaid-test"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@contextmanager
def _mock_pro():
    """Patch plan check + DB for Pro user."""
    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)
    with patch("api.routes.plaid.get_conn") as mock_gc, \
         patch("api.routes.plaid.user_repo.get_plan", return_value="pro"):
        mock_gc.return_value.__enter__ = lambda s: conn
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)
        yield conn


# ------------------------------------------------------------------ #
#  KNOWN_PROVIDERS + consent disclosure                               #
# ------------------------------------------------------------------ #

def test_plaid_bank_in_known_providers():
    assert "plaid_bank" in KNOWN_PROVIDERS


def test_plaid_bank_consent_disclosure():
    from pipeline.connectors.consent import DISCLOSURES
    d = DISCLOSURES["plaid_bank"]
    assert d["stores_secret"] is True
    assert d["read_only"] is True
    assert "transactions" in d["note"].lower() or "read-only" in d["note"].lower()


# ------------------------------------------------------------------ #
#  POST /plaid/link_token                                             #
# ------------------------------------------------------------------ #

def _fake_link_token_resp():
    resp = MagicMock()
    resp.link_token = "link-sandbox-abc123"
    resp.expiration = datetime(2026, 6, 9, 12, 0, 0, tzinfo=timezone.utc)
    return resp


def test_link_token_returns_token(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk:
        mk.return_value.link_token_create.return_value = _fake_link_token_resp()
        r = client.post("/plaid/link_token")
    assert r.status_code == 200
    body = r.json()
    assert body["link_token"] == "link-sandbox-abc123"
    assert "2026" in body["expiration"]


def test_link_token_503_when_not_configured(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=False):
        r = client.post("/plaid/link_token")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "plaid_not_configured"


def test_link_token_502_on_plaid_error(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk:
        mk.return_value.link_token_create.side_effect = RuntimeError("plaid down")
        r = client.post("/plaid/link_token")
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "plaid_upstream_error"


# ------------------------------------------------------------------ #
#  POST /plaid/exchange_token                                         #
# ------------------------------------------------------------------ #

def _fake_exchange_resp():
    resp = MagicMock()
    resp.access_token = "access-sandbox-token"
    resp.item_id = "item-sandbox-123"
    return resp


def _fake_connection_row():
    return {
        "id": "conn-uuid-1",
        "provider": "plaid_bank",
        "display_name": "Chase ••••4242",
        "status": "active",
        "has_credentials": True,
        "sync_cursor": None,
        "last_synced_at": None,
        "last_error": None,
        "created_at": "2026-06-09T00:00:00",
        "updated_at": "2026-06-09T00:00:00",
    }


def test_exchange_token_consent_required(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=True):
        r = client.post("/plaid/exchange_token", json={
            "public_token": "public-sandbox-xxx",
            "consent": False,
        })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "consent_required"


def test_exchange_token_success(client):
    with _mock_pro() as conn, \
         patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.connection_repo.create_connection", return_value=_fake_connection_row()):
        mk.return_value.item_public_token_exchange.return_value = _fake_exchange_resp()
        mk.return_value.accounts_balance_get.return_value = []
        r = client.post("/plaid/exchange_token", json={
            "public_token": "public-sandbox-xxx",
            "consent": True,
        })
    assert r.status_code == 201
    body = r.json()
    assert body["provider"] == "plaid_bank"
    assert body["has_credentials"] is True


def test_exchange_token_plaid_error(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk:
        mk.return_value.item_public_token_exchange.side_effect = RuntimeError("bad token")
        r = client.post("/plaid/exchange_token", json={
            "public_token": "public-sandbox-bad",
            "consent": True,
        })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "plaid_exchange_failed"


def test_exchange_token_uses_provided_display_name(client):
    with _mock_pro(), \
         patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.connection_repo.create_connection") as mock_create:
        mock_create.return_value = {**_fake_connection_row(), "display_name": "My Chase"}
        mk.return_value.item_public_token_exchange.return_value = _fake_exchange_resp()
        r = client.post("/plaid/exchange_token", json={
            "public_token": "public-sandbox-xxx",
            "display_name": "My Chase",
            "consent": True,
        })
    assert r.status_code == 201
    # display_name passed directly should be forwarded to create_connection
    call_kwargs = mock_create.call_args.kwargs
    assert call_kwargs["display_name"] == "My Chase"


# ------------------------------------------------------------------ #
#  PlaidConnector unit tests                                          #
# ------------------------------------------------------------------ #

def test_authenticate_missing_access_token():
    from pipeline.connectors.base_connector import AuthenticationError
    c = PlaidConnector()
    with pytest.raises(AuthenticationError, match="access_token"):
        c.authenticate({"item_id": "item-123"})


def test_authenticate_missing_item_id():
    from pipeline.connectors.base_connector import AuthenticationError
    c = PlaidConnector()
    with pytest.raises(AuthenticationError, match="item_id"):
        c.authenticate({"access_token": "access-token"})


def test_authenticate_succeeds():
    c = PlaidConnector()
    c.authenticate({"access_token": "access-sandbox-xyz", "item_id": "item-abc"})
    assert c._access_token == "access-sandbox-xyz"
    assert c._item_id == "item-abc"


def _make_fake_txn(
    txn_id="txn-001",
    amount=25.50,
    name="Coffee Shop",
    txn_date=None,
    pending=False,
    pfc_primary="FOOD_AND_DRINK",
):
    txn = MagicMock()
    txn.transaction_id = txn_id
    txn.amount = amount
    txn.name = name
    txn.merchant_name = None
    txn.date = txn_date or date(2026, 6, 1)
    txn.pending = pending
    txn.iso_currency_code = "USD"
    txn.unofficial_currency_code = None
    txn.account_id = "acct-001"
    txn.payment_channel = "online"
    pfc = MagicMock()
    pfc.primary = pfc_primary
    txn.personal_finance_category = pfc
    txn.category = []
    return txn


def test_txn_to_canonical_debit():
    txn = _make_fake_txn(amount=25.50)
    result = _txn_to_canonical(txn)
    assert result is not None
    assert result.amount == 25.50
    assert result.transaction_type == "debit"
    assert result.category == "Food"
    assert result.external_id == "plaid:txn-001"


def test_txn_to_canonical_credit():
    txn = _make_fake_txn(txn_id="txn-002", amount=-100.0, pfc_primary="INCOME")
    result = _txn_to_canonical(txn)
    assert result is not None
    assert result.amount == 100.0
    assert result.transaction_type == "credit"
    assert result.category == "Income"


def test_txn_to_canonical_skips_pending():
    txn = _make_fake_txn(pending=True)
    assert _txn_to_canonical(txn) is None


def test_txn_to_canonical_skips_zero():
    txn = _make_fake_txn(amount=0.0)
    assert _txn_to_canonical(txn) is None


def _make_fake_account(acct_id="acct-001", name="Checking", mask="1234", acct_type="depository", balance=500.0):
    acct = MagicMock()
    acct.account_id = acct_id
    acct.name = name
    acct.official_name = None
    acct.mask = mask
    acct.type = acct_type
    balances = MagicMock()
    balances.current = balance
    acct.balances = balances
    return acct


def test_account_to_balance_depository_is_asset():
    acct = _make_fake_account(acct_type="depository", balance=1000.0)
    snap = _account_to_balance(acct)
    assert snap is not None
    assert snap.kind == BalanceKind.ASSET
    assert snap.amount == 1000.0
    assert "1234" in snap.label


def test_account_to_balance_credit_is_liability():
    acct = _make_fake_account(acct_id="acct-cc", acct_type="credit", balance=300.0)
    snap = _account_to_balance(acct)
    assert snap is not None
    assert snap.kind == BalanceKind.LIABILITY


def test_connector_sync_maps_transactions():
    c = PlaidConnector()
    c.authenticate({"access_token": "access-sandbox-xyz", "item_id": "item-abc"})

    added = [_make_fake_txn(txn_id="t1", amount=50.0)]
    modified = [_make_fake_txn(txn_id="t2", amount=20.0, pfc_primary="TRANSPORTATION")]
    removed = []

    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.transactions_sync.return_value = (added, modified, removed, "cursor-next")
        mk.return_value.accounts_balance_get.return_value = [
            _make_fake_account(balance=2000.0),
        ]
        result = c.sync("user-123")

    assert len(result.transactions) == 2
    assert len(result.balances) == 1
    assert result.cursor == "cursor-next"
    result.validate()


def test_connector_revoke_calls_item_remove():
    c = PlaidConnector()
    with patch("pipeline.connectors.plaid.make_client") as mk:
        c.revoke({"access_token": "access-sandbox-xyz", "item_id": "item-abc"})
    mk.return_value.item_remove.assert_called_once_with("access-sandbox-xyz")


def test_make_display_name_with_mask():
    acct = _make_fake_account(name="Chase Checking", mask="4242")
    assert make_display_name([acct]) == "Chase Checking ••••4242"


def test_make_display_name_empty():
    assert make_display_name([]) == "Plaid Bank"
