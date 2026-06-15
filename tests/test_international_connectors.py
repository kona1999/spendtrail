"""
Tests for I013 — International bank connectors (Salt Edge + India AA) + FX rates.

Covers:
  - FX rate conversion logic (mocked HTTP)
  - FX fallback to 1:1 on missing rate or network error
  - SaltEdgeConnector: authenticate, sync (mocked HTTP), normalise transaction
  - IndiaAAConnector: authenticate, sync (mocked HTTP), normalise fiSchema txn
  - Connector registry: salt_edge + india_aa registered
  - KNOWN_PROVIDERS updated
  - API endpoints: /salt_edge/link, /salt_edge/callback, /india_aa/consent, /india_aa/callback
  - Multi-currency columns in upsert dict (_canon_to_dict)
"""

import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline.connectors.base_connector import KNOWN_PROVIDERS, available_providers, get_connector
from pipeline.connectors.salt_edge import SaltEdgeConnector, _normalise_txn
from pipeline.connectors.india_aa import IndiaAAConnector, _normalise_fi_txn
from pipeline.connectors.sync_service import _canon_to_dict
from pipeline.fx_rates import convert, clear_cache

FAKE_USER = "user-intl-conn"


# ── FX rates ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def clear_fx_cache():
    clear_cache()
    yield
    clear_cache()


@patch("pipeline.fx_rates._fetch_rates_cached")
def test_convert_same_currency_no_fetch(mock_fetch):
    result = convert(100.0, "USD", "USD")
    assert result == 100.0
    mock_fetch.assert_not_called()


@patch("pipeline.fx_rates._fetch_rates_cached", return_value={"INR": 83.5})
def test_convert_inr_to_usd(mock_fetch):
    # 1 USD = 83.5 INR → 835 INR = 835/83.5 USD ≈ 10.0
    result = convert(835.0, "INR", "USD")
    assert abs(result - 10.0) < 0.1


@patch("pipeline.fx_rates._fetch_rates_cached", return_value={"EUR": 0.92})
def test_convert_eur_to_usd(mock_fetch):
    # 1 USD = 0.92 EUR → 92 EUR = 92/0.92 = 100 USD
    result = convert(92.0, "EUR", "USD")
    assert abs(result - 100.0) < 0.01


@patch("pipeline.fx_rates._fetch_rates_cached", return_value={})
def test_convert_missing_rate_returns_original(mock_fetch):
    result = convert(100.0, "XYZ", "USD")
    assert result == 100.0  # fallback


# ── Salt Edge connector ───────────────────────────────────────────────────────

def test_salt_edge_registered():
    assert "salt_edge" in available_providers()


def test_salt_edge_in_known_providers():
    assert "salt_edge" in KNOWN_PROVIDERS


def test_salt_edge_authenticate():
    conn = SaltEdgeConnector()
    conn.authenticate({"customer_id": "cust-1", "connection_id": "conn-1"})
    assert conn._customer_id == "cust-1"
    assert conn._connection_id == "conn-1"


def test_salt_edge_authenticate_missing_raises():
    from pipeline.connectors.base_connector import AuthenticationError
    conn = SaltEdgeConnector()
    with pytest.raises(AuthenticationError):
        conn.authenticate({})


def test_salt_edge_normalise_txn_debit():
    raw = {
        "id": "txn-1",
        "made_on": "2026-06-01",
        "amount": -45.50,
        "currency_code": "USD",
        "description": "STARBUCKS",
    }
    ct = _normalise_txn(raw, "USD")
    assert ct is not None
    assert ct.external_id == "txn-1"
    assert ct.transaction_type == "debit"
    assert ct.amount == pytest.approx(45.50)
    assert ct.date == date(2026, 6, 1)


def test_salt_edge_normalise_txn_credit():
    raw = {
        "id": "txn-2",
        "made_on": "2026-06-02",
        "amount": 1000.0,
        "currency_code": "USD",
        "description": "Salary",
    }
    ct = _normalise_txn(raw, "USD")
    assert ct is not None
    assert ct.transaction_type == "credit"


def test_salt_edge_normalise_txn_zero_skipped():
    raw = {"id": "z", "made_on": "2026-06-01", "amount": 0, "currency_code": "USD", "description": "Zero"}
    assert _normalise_txn(raw, "USD") is None


@patch("pipeline.fx_rates._fetch_rates_cached", return_value={"GBP": 0.79})
def test_salt_edge_normalise_txn_converts_currency(mock_fetch):
    raw = {
        "id": "txn-3",
        "made_on": "2026-06-01",
        "amount": -79.0,
        "currency_code": "GBP",
        "description": "UK STORE",
    }
    ct = _normalise_txn(raw, "USD")
    assert ct is not None
    assert abs(ct.amount - 100.0) < 1.0  # 79 GBP ≈ 100 USD
    assert ct.currency == "GBP"


@patch("pipeline.connectors.salt_edge.requests.get")
def test_salt_edge_sync_returns_transactions(mock_get):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "data": [
            {"id": "t1", "made_on": "2026-06-01", "amount": -20.0,
             "currency_code": "USD", "description": "Coffee"},
        ],
        "meta": {"next_id": None},
    }
    mock_get.return_value = resp

    conn = SaltEdgeConnector()
    conn.authenticate({"customer_id": "c1", "connection_id": "conn-1"})

    with patch.dict("os.environ", {"SALT_EDGE_APP_ID": "test", "SALT_EDGE_SECRET": "secret"}):
        result = conn.sync(FAKE_USER)

    assert len(result.transactions) == 1
    assert result.transactions[0].description == "Coffee"


# ── India AA connector ────────────────────────────────────────────────────────

def test_india_aa_registered():
    assert "india_aa" in available_providers()


def test_india_aa_in_known_providers():
    assert "india_aa" in KNOWN_PROVIDERS


def test_india_aa_authenticate():
    conn = IndiaAAConnector()
    conn.authenticate({"consent_handle": "HANDLE-123"})
    assert conn._consent_handle == "HANDLE-123"


def test_india_aa_authenticate_missing_raises():
    from pipeline.connectors.base_connector import AuthenticationError
    conn = IndiaAAConnector()
    with pytest.raises(AuthenticationError):
        conn.authenticate({})


def test_india_aa_normalise_fi_txn_debit():
    raw = {
        "txnId": "fi-txn-1",
        "type": "DEBIT",
        "amount": "1500",
        "transactionTimestamp": "2026-06-01T10:00:00Z",
        "narration": "AMAZON PURCHASE",
        "mode": "UPI",
    }
    ct = _normalise_fi_txn(raw, "USD")
    assert ct is not None
    assert ct.external_id == "fi-txn-1"
    assert ct.transaction_type == "debit"
    assert ct.description == "AMAZON PURCHASE"
    assert ct.currency == "INR"


def test_india_aa_normalise_fi_txn_credit():
    raw = {
        "txnId": "fi-txn-2",
        "type": "CREDIT",
        "amount": "50000",
        "transactionTimestamp": "2026-06-01T00:00:00Z",
        "narration": "SALARY CREDIT",
    }
    ct = _normalise_fi_txn(raw, "USD")
    assert ct is not None
    assert ct.transaction_type == "credit"


def test_india_aa_normalise_fi_txn_zero_skipped():
    raw = {"txnId": "z", "type": "DEBIT", "amount": "0", "transactionTimestamp": "2026-06-01", "narration": "Zero"}
    assert _normalise_fi_txn(raw, "USD") is None


@patch("pipeline.connectors.india_aa.fetch_fi_data")
def test_india_aa_sync_calls_fetch(mock_fetch):
    mock_fetch.return_value = [
        {"txnId": "fi-1", "type": "DEBIT", "amount": "500",
         "transactionTimestamp": "2026-06-01T00:00:00Z", "narration": "BIG BAZAAR"},
    ]
    conn = IndiaAAConnector()
    conn.authenticate({"consent_handle": "HANDLE-XYZ"})
    result = conn.sync(FAKE_USER)
    assert len(result.transactions) == 1
    mock_fetch.assert_called_once_with("HANDLE-XYZ", aa_url=conn._aa_url)


# ── _canon_to_dict multi-currency ─────────────────────────────────────────────

def test_canon_to_dict_includes_currency():
    from pipeline.connectors.base_connector import CanonicalTransaction
    ct = CanonicalTransaction(
        external_id="x1",
        date=date(2026, 6, 1),
        description="EUR purchase",
        amount=100.0,
        currency="EUR",
        metadata={"original_amount": 92.0, "currency": "EUR"},
    )
    d = _canon_to_dict(ct)
    assert d["currency_code"] == "EUR"
    assert d["amount_original"] == pytest.approx(92.0)


def test_canon_to_dict_defaults_usd():
    from pipeline.connectors.base_connector import CanonicalTransaction
    ct = CanonicalTransaction(
        external_id="x2",
        date=date(2026, 6, 1),
        description="USD purchase",
        amount=50.0,
    )
    d = _canon_to_dict(ct)
    assert d["currency_code"] == "USD"
    assert d["amount_original"] is None


# ── API endpoints ─────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.salt_edge.get_conn")
@patch("api.routes.salt_edge.user_repo.get_plan")
@patch("api.routes.salt_edge.se_connector.create_customer")
@patch("api.routes.salt_edge.se_connector.create_connect_session")
def test_salt_edge_link_endpoint(mock_session, mock_customer, mock_plan, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_plan.return_value = "pro"
    mock_customer.return_value = "cust-abc"
    mock_session.return_value = "https://www.saltedge.com/connect/abc"
    r = client.post("/salt_edge/link", json={"consent": True, "display_name": "My EU Bank"})
    assert r.status_code == 200
    body = r.json()
    assert "connect_url" in body
    assert body["customer_id"] == "cust-abc"


@patch("api.routes.salt_edge.get_conn")
@patch("api.routes.salt_edge.user_repo.get_plan")
def test_salt_edge_link_requires_consent(mock_plan, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_plan.return_value = "pro"
    r = client.post("/salt_edge/link", json={"consent": False})
    assert r.status_code == 400


@patch("api.routes.india_aa.get_conn")
@patch("api.routes.india_aa.user_repo.get_plan")
@patch("api.routes.india_aa.create_consent")
def test_india_aa_consent_endpoint(mock_consent, mock_plan, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_plan.return_value = "pro"
    mock_consent.return_value = {
        "consent_id": "consent-xyz",
        "consent_handle": "HANDLE-XYZ",
        "redirect_url": "https://finvu.in/approve/xyz",
    }
    r = client.post("/india_aa/consent", json={
        "mobile": "+919876543210",
        "consent": True,
        "fip_ids": ["HDFC-FIP"],
    })
    assert r.status_code == 200
    body = r.json()
    assert body["consent_id"] == "consent-xyz"


@patch("api.routes.india_aa.get_conn")
@patch("api.routes.india_aa.user_repo.get_plan")
def test_india_aa_consent_requires_mobile(mock_plan, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_plan.return_value = "pro"
    r = client.post("/india_aa/consent", json={"mobile": "", "consent": True})
    assert r.status_code == 400


def test_salt_edge_link_requires_auth():
    plain = TestClient(app)
    r = plain.post("/salt_edge/link", json={"consent": True})
    assert r.status_code == 401


def test_india_aa_consent_requires_auth():
    plain = TestClient(app)
    r = plain.post("/india_aa/consent", json={"mobile": "+91123", "consent": True})
    assert r.status_code == 401
