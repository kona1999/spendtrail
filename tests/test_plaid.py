"""
Tests for Plaid backend connector (P002) and webhooks (P004).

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
  P004 webhooks:
  - Valid signature + TRANSACTIONS/DEFAULT_UPDATE → 200, sync triggered
  - Valid signature + ITEM/ERROR LOGIN_REQUIRED → 200, status=error
  - Valid signature + ITEM/PENDING_EXPIRATION → 200, status=pending_expiration
  - Missing Plaid-Verification → 400
  - Invalid JWT → 400
  - Body hash mismatch → 400
  - Unknown item_id → 200 ignored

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
    PlaidClient,
    PlaidConnector,
    SyncError,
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
        "sync_lookback_days": 90,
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
    item = MagicMock()
    item.products = []
    item.billed_products = []
    item.available_products = []
    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.item_get.return_value = item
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
    added = [_make_fake_txn(txn_id="t1", amount=50.0)]
    modified = [_make_fake_txn(txn_id="t2", amount=20.0, pfc_primary="TRANSPORTATION")]
    removed = []

    with patch("pipeline.connectors.plaid.make_client") as mk:
        item = MagicMock()
        item.products = []
        item.billed_products = []
        item.available_products = []
        mk.return_value.item_get.return_value = item
        mk.return_value.transactions_sync.return_value = (added, modified, removed, "cursor-next")
        mk.return_value.accounts_balance_get.return_value = [
            _make_fake_account(balance=2000.0),
        ]
        c.authenticate({"access_token": "access-sandbox-xyz", "item_id": "item-abc"})
        result = c.sync("user-123")

    assert len(result.transactions) == 2
    assert len(result.balances) == 1
    assert result.cursor == "cursor-next"
    result.validate()


# ------------------------------------------------------------------ #
#  P009 — first-sync history-depth cap                                #
# ------------------------------------------------------------------ #
def _run_sync(connector, added, cursor_in=None):
    """Drive PlaidConnector.sync with mocked client; return the SyncResult."""
    with patch("pipeline.connectors.plaid.make_client") as mk:
        item = MagicMock()
        item.products = []
        item.billed_products = []
        item.available_products = []
        mk.return_value.item_get.return_value = item
        mk.return_value.transactions_sync.return_value = (added, [], [], "cur-next")
        mk.return_value.accounts_balance_get.return_value = []
        connector.authenticate({"access_token": "tok", "item_id": "item-1"})
        return connector.sync("u1", cursor=cursor_in)


def test_first_sync_caps_history_by_lookback():
    """First sync (cursor=None) drops transactions older than today - lookback."""
    from datetime import timedelta
    c = PlaidConnector()
    c.sync_lookback_days = 90
    recent = _make_fake_txn(txn_id="new", amount=10.0, txn_date=date.today())
    old = _make_fake_txn(txn_id="old", amount=10.0, txn_date=date.today() - timedelta(days=365))
    result = _run_sync(c, added=[recent, old], cursor_in=None)
    assert {t.external_id for t in result.transactions} == {"plaid:new"}


def test_incremental_sync_is_not_capped():
    """A cursor-based incremental sync keeps even old-dated changes (no cap)."""
    from datetime import timedelta
    c = PlaidConnector()
    c.sync_lookback_days = 90
    old = _make_fake_txn(txn_id="old", amount=10.0, txn_date=date.today() - timedelta(days=365))
    result = _run_sync(c, added=[old], cursor_in="prev-cursor")
    assert {t.external_id for t in result.transactions} == {"plaid:old"}


def test_lookback_zero_keeps_all_history():
    """0 == 'All' — no cap even on first sync."""
    from datetime import timedelta
    c = PlaidConnector()
    c.sync_lookback_days = 0
    old = _make_fake_txn(txn_id="old", amount=10.0, txn_date=date.today() - timedelta(days=3650))
    result = _run_sync(c, added=[old], cursor_in=None)
    assert {t.external_id for t in result.transactions} == {"plaid:old"}


def test_lookback_unset_keeps_all_history():
    """When the sync worker never set a cap (None), keep everything."""
    from datetime import timedelta
    c = PlaidConnector()  # sync_lookback_days stays None
    old = _make_fake_txn(txn_id="old", amount=10.0, txn_date=date.today() - timedelta(days=3650))
    result = _run_sync(c, added=[old], cursor_in=None)
    assert {t.external_id for t in result.transactions} == {"plaid:old"}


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


# ------------------------------------------------------------------ #
#  P008 — data scope enforcement                                      #
# ------------------------------------------------------------------ #

def _make_item(products=None, billed=None, available=None):
    item = MagicMock()
    item.products = [MagicMock(__str__=lambda s: p) for p in (products or [])]
    item.billed_products = [MagicMock(__str__=lambda s: p) for p in (billed or [])]
    item.available_products = [MagicMock(__str__=lambda s: p) for p in (available or [])]
    return item


def test_link_token_create_only_requests_transactions():
    """
    CI guard: link_token_create must pass products=["transactions"] and nothing else.
    Any addition of auth/identity/investments would silently expand scope.
    """
    import inspect
    import ast

    src = inspect.getsource(PlaidClient.link_token_create)
    # Must contain exactly one Products() call and it must be "transactions".
    assert 'Products("transactions")' in src, \
        "link_token_create must hard-code Products('transactions')"
    # Must NOT request any other product.
    disallowed = ["auth", "identity", "investments", "liabilities"]
    for product in disallowed:
        assert f'Products("{product}")' not in src, \
            f"link_token_create must not request the '{product}' product"


# ── Environment resolution (sandbox ↔ production) ─────────────────────────
def test_plaid_host_resolves_env(monkeypatch):
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.setenv("PLAID_ENV", "production")
    monkeypatch.delenv("PLAID_HOST", raising=False)
    assert plaid_mod._plaid_host() == "https://production.plaid.com"


def test_plaid_host_accepts_legacy_PLAID_HOST_alias(monkeypatch):
    """Older .env files set PLAID_HOST; it must still switch environments."""
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.delenv("PLAID_ENV", raising=False)
    monkeypatch.setenv("PLAID_HOST", "production")
    assert plaid_mod._plaid_host() == "https://production.plaid.com"


def test_plaid_host_defaults_to_sandbox(monkeypatch):
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.delenv("PLAID_ENV", raising=False)
    monkeypatch.delenv("PLAID_HOST", raising=False)
    assert plaid_mod._plaid_host() == "https://sandbox.plaid.com"


def test_plaid_env_wins_over_legacy_host(monkeypatch):
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.setenv("PLAID_ENV", "sandbox")
    monkeypatch.setenv("PLAID_HOST", "production")
    assert plaid_mod._plaid_host() == "https://sandbox.plaid.com"


def test_webhook_url_reads_env(monkeypatch):
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.setenv("PLAID_WEBHOOK_URL", "https://app.example/api/plaid/webhook")
    assert plaid_mod._webhook_url() == "https://app.example/api/plaid/webhook"
    monkeypatch.delenv("PLAID_WEBHOOK_URL", raising=False)
    assert plaid_mod._webhook_url() == ""


def test_link_token_create_registers_webhook_when_configured():
    """CI guard: the webhook is wired into link_token_create (P004) and gated
    on PLAID_WEBHOOK_URL so sandbox without a webhook still works."""
    import inspect

    src = inspect.getsource(PlaidClient.link_token_create)
    assert "_webhook_url()" in src
    assert 'kwargs["webhook"]' in src


def test_redirect_uri_reads_env(monkeypatch):
    from pipeline.connectors import plaid as plaid_mod
    monkeypatch.setenv("PLAID_REDIRECT_URI", "https://app.example/dashboard/connections")
    assert plaid_mod._redirect_uri() == "https://app.example/dashboard/connections"
    monkeypatch.delenv("PLAID_REDIRECT_URI", raising=False)
    assert plaid_mod._redirect_uri() == ""


def test_link_token_create_sends_redirect_uri_when_configured():
    """CI guard: OAuth redirect_uri is wired into link_token_create and gated on
    PLAID_REDIRECT_URI (so sandbox / non-OAuth flows are unaffected when unset)."""
    import inspect

    src = inspect.getsource(PlaidClient.link_token_create)
    assert "_redirect_uri()" in src
    assert 'kwargs["redirect_uri"]' in src


def test_authenticate_passes_when_only_transactions():
    """authenticate() accepts an item whose products list is just transactions."""
    c = PlaidConnector()
    item = _make_item(products=["transactions"], billed=["transactions"])
    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.item_get.return_value = item
        c.authenticate({"access_token": "tok", "item_id": "item-1"})
    # No exception raised — connector is ready.
    assert c._access_token == "tok"


def test_authenticate_blocks_auth_product():
    """authenticate() raises AuthenticationError if auth product is present."""
    from pipeline.connectors.base_connector import AuthenticationError
    c = PlaidConnector()
    item = _make_item(products=["transactions"], billed=["transactions", "auth"])
    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.item_get.return_value = item
        with pytest.raises(AuthenticationError, match="auth"):
            c.authenticate({"access_token": "tok", "item_id": "item-1"})


def test_authenticate_blocks_identity_product():
    """authenticate() raises AuthenticationError if identity product is present."""
    from pipeline.connectors.base_connector import AuthenticationError
    c = PlaidConnector()
    item = _make_item(available=["identity"])
    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.item_get.return_value = item
        with pytest.raises(AuthenticationError, match="identity"):
            c.authenticate({"access_token": "tok", "item_id": "item-1"})


def test_authenticate_continues_when_item_get_fails():
    """If item_get raises SyncError (e.g. sandbox key), authenticate() logs a
    warning but does not block — verify() will catch a dead token separately."""
    c = PlaidConnector()
    with patch("pipeline.connectors.plaid.make_client") as mk:
        mk.return_value.item_get.side_effect = SyncError("item_get failed")
        # Should not raise
        c.authenticate({"access_token": "tok", "item_id": "item-1"})
    assert c._access_token == "tok"


def test_consent_disclosure_explicit_product_scope():
    """consent.py note must name the exact product and disallowed products."""
    from pipeline.connectors.consent import DISCLOSURES
    note = DISCLOSURES["plaid_bank"]["note"]
    assert "transactions" in note
    assert "auth" in note
    assert "identity" in note
    assert "payment" in note.lower() or "initiat" in note.lower()


# ------------------------------------------------------------------ #
#  POST /plaid/webhook (P004)                                         #
# ------------------------------------------------------------------ #

import hashlib
import json

import jwt as pyjwt
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    generate_private_key,
)
from cryptography.hazmat.backends import default_backend


def _make_ec_key_pair():
    """Return (private_key, public_key) EC P-256 pair for test JWT signing."""
    private_key = generate_private_key(SECP256R1(), default_backend())
    return private_key, private_key.public_key()


def _sign_webhook_jwt(private_key, raw_body: bytes, kid: str = "test-kid-1") -> str:
    """Build a Plaid-Verification JWT signed with the given EC key."""
    import time
    body_hash = hashlib.sha256(raw_body).hexdigest()
    token = pyjwt.encode(
        {"request_body_sha256": body_hash, "iat": int(time.time())},
        private_key,
        algorithm="ES256",
        headers={"kid": kid},
    )
    return token


def _make_jwk_mock(private_key_or_key_pair, kid: str = "test-kid-1"):
    """Build a mock JWK object that matches the Plaid SDK's response shape."""
    import base64
    # Accept either a private key (has .public_key()) or already a public key.
    try:
        pub = private_key_or_key_pair.public_key()
    except AttributeError:
        pub = private_key_or_key_pair
    pub_numbers = pub.public_numbers()

    def _b64url(n: int) -> str:
        # P-256 coordinates are exactly 32 bytes; pad with leading zeros.
        raw = n.to_bytes(32, "big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    jwk = MagicMock()
    jwk.key_type = "EC"
    jwk.crv = "P-256"
    jwk.x = _b64url(pub_numbers.x)
    jwk.y = _b64url(pub_numbers.y)
    return jwk


@pytest.fixture
def wh_client():
    """TestClient with no auth override — webhook is a public endpoint."""
    yield TestClient(app)


def _mock_pipeline_conn(found: tuple | None):
    """Context manager that mocks get_pipeline_conn to return found."""
    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)
    conn_ctx = MagicMock()
    conn_ctx.__enter__ = lambda s: conn
    conn_ctx.__exit__ = MagicMock(return_value=False)

    def _find_by(*_a, **_kw):
        return found

    conn.execute.return_value.fetchone.return_value = (
        MagicMock(user_id="uid-1", id="conn-1") if found else None
    )
    return conn, conn_ctx


# ── Valid signature tests ──────────────────────────────────────────

def test_webhook_transactions_default_update(wh_client):
    private_key, public_key = _make_ec_key_pair()
    body = json.dumps({
        "webhook_type": "TRANSACTIONS",
        "webhook_code": "DEFAULT_UPDATE",
        "item_id": "item-wh-001",
    }).encode()
    token = _sign_webhook_jwt(private_key, body)
    jwk_mock = _make_jwk_mock(private_key)

    pipeline_conn = MagicMock()
    pipeline_conn.__enter__ = lambda s: s
    pipeline_conn.__exit__ = MagicMock(return_value=False)

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.get_pipeline_conn") as mock_pc, \
         patch("api.routes.plaid.connection_repo.find_by_plaid_item_id",
               return_value=("uid-1", "conn-1")), \
         patch("api.routes.plaid.sync_connection") as mock_sync, \
         patch("threading.Thread") as mock_thread:
        key_resp = MagicMock()
        key_resp.key = jwk_mock
        mk.return_value.webhook_verification_key_get.return_value = key_resp
        mock_pc.return_value.__enter__ = lambda s: pipeline_conn
        mock_pc.return_value.__exit__ = MagicMock(return_value=False)

        r = wh_client.post(
            "/plaid/webhook",
            content=body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 200
    assert r.json()["action"] == "sync_triggered"


def test_webhook_item_error_sets_status(wh_client):
    private_key, public_key = _make_ec_key_pair()
    body = json.dumps({
        "webhook_type": "ITEM",
        "webhook_code": "ERROR",
        "item_id": "item-wh-002",
        "error": {"error_code": "LOGIN_REQUIRED"},
    }).encode()
    token = _sign_webhook_jwt(private_key, body)
    jwk_mock = _make_jwk_mock(private_key)

    pipeline_conn = MagicMock()
    pipeline_conn.__enter__ = lambda s: s
    pipeline_conn.__exit__ = MagicMock(return_value=False)

    user_conn = MagicMock()
    user_conn.__enter__ = lambda s: s
    user_conn.__exit__ = MagicMock(return_value=False)

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.get_pipeline_conn") as mock_pc, \
         patch("api.routes.plaid.get_conn") as mock_gc, \
         patch("api.routes.plaid.connection_repo.find_by_plaid_item_id",
               return_value=("uid-1", "conn-1")), \
         patch("api.routes.plaid.connection_repo.update_sync_state") as mock_upd:
        key_resp = MagicMock()
        key_resp.key = jwk_mock
        mk.return_value.webhook_verification_key_get.return_value = key_resp
        mock_pc.return_value.__enter__ = lambda s: pipeline_conn
        mock_pc.return_value.__exit__ = MagicMock(return_value=False)
        mock_gc.return_value.__enter__ = lambda s: user_conn
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)

        r = wh_client.post(
            "/plaid/webhook",
            content=body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 200
    assert r.json()["action"] == "status_set_error"
    mock_upd.assert_called_once()
    call_kwargs = mock_upd.call_args.kwargs
    assert call_kwargs["status"] == "error"
    assert call_kwargs["last_error"] == "LOGIN_REQUIRED"


def test_webhook_item_pending_expiration(wh_client):
    private_key, public_key = _make_ec_key_pair()
    body = json.dumps({
        "webhook_type": "ITEM",
        "webhook_code": "PENDING_EXPIRATION",
        "item_id": "item-wh-003",
    }).encode()
    token = _sign_webhook_jwt(private_key, body)
    jwk_mock = _make_jwk_mock(private_key)

    pipeline_conn = MagicMock()
    pipeline_conn.__enter__ = lambda s: s
    pipeline_conn.__exit__ = MagicMock(return_value=False)

    user_conn = MagicMock()
    user_conn.__enter__ = lambda s: s
    user_conn.__exit__ = MagicMock(return_value=False)

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.get_pipeline_conn") as mock_pc, \
         patch("api.routes.plaid.get_conn") as mock_gc, \
         patch("api.routes.plaid.connection_repo.find_by_plaid_item_id",
               return_value=("uid-1", "conn-1")), \
         patch("api.routes.plaid.connection_repo.update_sync_state") as mock_upd:
        key_resp = MagicMock()
        key_resp.key = jwk_mock
        mk.return_value.webhook_verification_key_get.return_value = key_resp
        mock_pc.return_value.__enter__ = lambda s: pipeline_conn
        mock_pc.return_value.__exit__ = MagicMock(return_value=False)
        mock_gc.return_value.__enter__ = lambda s: user_conn
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)

        r = wh_client.post(
            "/plaid/webhook",
            content=body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 200
    assert r.json()["action"] == "status_set_pending_expiration"
    mock_upd.assert_called_once()
    assert mock_upd.call_args.kwargs["status"] == "pending_expiration"


def test_webhook_unknown_item_id_returns_ignored(wh_client):
    private_key, _ = _make_ec_key_pair()
    body = json.dumps({
        "webhook_type": "TRANSACTIONS",
        "webhook_code": "DEFAULT_UPDATE",
        "item_id": "item-nobody-knows",
    }).encode()
    token = _sign_webhook_jwt(private_key, body)
    jwk_mock = _make_jwk_mock(private_key)

    pipeline_conn = MagicMock()
    pipeline_conn.__enter__ = lambda s: s
    pipeline_conn.__exit__ = MagicMock(return_value=False)

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk, \
         patch("api.routes.plaid.get_pipeline_conn") as mock_pc, \
         patch("api.routes.plaid.connection_repo.find_by_plaid_item_id", return_value=None):
        key_resp = MagicMock()
        key_resp.key = jwk_mock
        mk.return_value.webhook_verification_key_get.return_value = key_resp
        mock_pc.return_value.__enter__ = lambda s: pipeline_conn
        mock_pc.return_value.__exit__ = MagicMock(return_value=False)

        r = wh_client.post(
            "/plaid/webhook",
            content=body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 200
    assert r.json()["status"] == "ignored"


# ── Signature rejection tests ──────────────────────────────────────

def test_webhook_missing_verification_header(wh_client):
    r = wh_client.post(
        "/plaid/webhook",
        content=b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"x"}',
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "webhook_missing_signature"


def test_webhook_invalid_jwt(wh_client):
    r = wh_client.post(
        "/plaid/webhook",
        content=b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"x"}',
        headers={
            "Plaid-Verification": "not.a.jwt",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] in ("webhook_invalid_signature", "webhook_key_fetch_failed")


def test_webhook_body_hash_mismatch(wh_client):
    """Sign with body A but send body B — hash mismatch should be 400."""
    private_key, _ = _make_ec_key_pair()
    original_body = b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"x"}'
    token = _sign_webhook_jwt(private_key, original_body)
    jwk_mock = _make_jwk_mock(private_key)

    tampered_body = b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"EVIL"}'

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk:
        key_resp = MagicMock()
        key_resp.key = jwk_mock
        mk.return_value.webhook_verification_key_get.return_value = key_resp

        r = wh_client.post(
            "/plaid/webhook",
            content=tampered_body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 400
    assert r.json()["error"]["code"] == "webhook_body_mismatch"


def test_webhook_wrong_signing_key_is_rejected(wh_client):
    """JWT signed with key A but server fetches key B — sig verification fails."""
    signing_key, _ = _make_ec_key_pair()
    wrong_key, _ = _make_ec_key_pair()
    body = b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"x"}'
    token = _sign_webhook_jwt(signing_key, body)
    wrong_jwk = _make_jwk_mock(wrong_key)

    with patch("api.routes.plaid._plaid_configured", return_value=True), \
         patch("api.routes.plaid.make_client") as mk:
        key_resp = MagicMock()
        key_resp.key = wrong_jwk
        mk.return_value.webhook_verification_key_get.return_value = key_resp

        r = wh_client.post(
            "/plaid/webhook",
            content=body,
            headers={"Plaid-Verification": token, "Content-Type": "application/json"},
        )

    assert r.status_code == 400
    assert r.json()["error"]["code"] == "webhook_invalid_signature"
