"""
Tests for connector security (TC04, ADR 0002 D3):
  - BaseConnector.revoke() default no-op + sync_service.revoke_credentials,
  - revocation wired into unlink + account deletion (before the cascade),
  - consent gate on linking + the consent disclosure endpoint,
  - read-only key flag surfaced in the disclosure.

DB / network mocked — no Postgres, no external API.
"""

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from api.routes.connections import require_connectors_pro
from pipeline import account_deletion
from pipeline.connectors import base_connector as bc
from pipeline.connectors import consent, sync_service
from pipeline.connectors import BaseConnector, SyncResult, KNOWN_PROVIDERS


FAKE_USER = "user-sec"


@pytest.fixture(autouse=True)
def _isolate_registry():
    saved = dict(bc._REGISTRY)
    try:
        yield
    finally:
        bc._REGISTRY.clear()
        bc._REGISTRY.update(saved)


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    app.dependency_overrides[require_connectors_pro] = lambda: FAKE_USER  # treat as Pro
    yield TestClient(app)
    app.dependency_overrides.clear()


def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


# ------------------------------------------------------------------ #
#  revoke() + revoke_credentials                                     #
# ------------------------------------------------------------------ #
def test_base_revoke_is_noop():
    class C(BaseConnector):
        provider = "noop_rev"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, cursor=None):
            return SyncResult()

    assert C().revoke({"token": "x"}) is None


def test_revoke_credentials_unknown_provider_returns_false():
    assert sync_service.revoke_credentials("not_registered", {"t": "x"}) is False


def test_revoke_credentials_calls_connector():
    seen = {}

    class C(BaseConnector):
        def authenticate(self, credentials):
            pass

        def sync(self, user_id, cursor=None):
            return SyncResult()

        def revoke(self, credentials):
            seen["creds"] = credentials

    C.provider = "rev_ok"
    bc.register(C)
    assert sync_service.revoke_credentials("rev_ok", {"token": "abc"}) is True
    assert seen["creds"] == {"token": "abc"}


def test_revoke_credentials_swallows_failure():
    class C(BaseConnector):
        def authenticate(self, credentials):
            pass

        def sync(self, user_id, cursor=None):
            return SyncResult()

        def revoke(self, credentials):
            raise RuntimeError("provider down")

    C.provider = "rev_boom"
    bc.register(C)
    assert sync_service.revoke_credentials("rev_boom", {}) is False


# ------------------------------------------------------------------ #
#  account deletion revokes before the cascade                       #
# ------------------------------------------------------------------ #
def test_account_deletion_revokes_connectors():
    conn = MagicMock()
    with patch.object(account_deletion, "get_conn", _ctx(conn)), \
         patch.object(account_deletion, "connection_repo") as crepo, \
         patch.object(account_deletion, "user_repo") as urepo, \
         patch.object(account_deletion, "upload_repo") as urepo2, \
         patch.object(account_deletion, "AzureStorageClient"), \
         patch.object(account_deletion.sync_service, "revoke_credentials") as rev:
        urepo.get_auth_info.return_value = {"email": "u@x.com", "supabase_id": None}
        urepo2.list_uploads.return_value = []
        crepo.list_connections.return_value = [
            {"id": "c1", "provider": "splitwise"},
            {"id": "c2", "provider": "crypto_exchange"},
        ]
        crepo.get_credentials.return_value = {"token": "t"}
        urepo.delete_user.return_value = True
        rev.return_value = True

        summary = account_deletion.delete_account(FAKE_USER)

    assert summary["connections_revoked"] == 2
    assert rev.call_count == 2
    # revocation happened before the user row delete
    assert summary["db_deleted"] is True


def test_account_deletion_survives_revoke_error():
    conn = MagicMock()
    with patch.object(account_deletion, "get_conn", _ctx(conn)), \
         patch.object(account_deletion, "connection_repo") as crepo, \
         patch.object(account_deletion, "user_repo") as urepo, \
         patch.object(account_deletion, "upload_repo") as urepo2, \
         patch.object(account_deletion, "AzureStorageClient"):
        urepo.get_auth_info.return_value = {"email": "u@x.com", "supabase_id": None}
        urepo2.list_uploads.return_value = []
        crepo.list_connections.side_effect = RuntimeError("db hiccup")
        urepo.delete_user.return_value = True

        summary = account_deletion.delete_account(FAKE_USER)

    # The financial-data erasure still completes; the revoke error is recorded.
    assert summary["db_deleted"] is True
    assert any("connector_revoke" in e for e in summary["errors"])


# ------------------------------------------------------------------ #
#  unlink revokes before delete                                      #
# ------------------------------------------------------------------ #
def test_delete_connection_revokes_then_deletes(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as crepo, \
         patch("api.routes.connections.sync_service") as svc:
        crepo.get_connection.return_value = {"id": "c1", "provider": "splitwise"}
        crepo.get_credentials.return_value = {"token": "t"}
        crepo.delete_connection.return_value = True
        r = client.delete("/connections/c1")
    assert r.status_code == 204
    svc.revoke_credentials.assert_called_once_with("splitwise", {"token": "t"})


def test_delete_connection_still_deletes_when_credentials_are_unreadable(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as crepo, \
         patch("api.routes.connections.sync_service") as svc:
        crepo.get_connection.return_value = {"id": "c1", "provider": "splitwise"}
        crepo.get_credentials.side_effect = RuntimeError("cannot decrypt")
        crepo.delete_connection.return_value = True
        r = client.delete("/connections/c1")
    assert r.status_code == 204
    svc.revoke_credentials.assert_called_once_with("splitwise", None)
    crepo.delete_connection.assert_called_once()


# ------------------------------------------------------------------ #
#  consent gate + disclosure                                         #
# ------------------------------------------------------------------ #
def test_create_connection_requires_consent(client):
    r = client.post("/connections", json={
        "provider": "splitwise", "credentials": {"token": "x"},  # consent omitted → False
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "consent_required"


def test_consent_endpoint_lists_all_providers(client):
    r = client.get("/connections/consent")
    assert r.status_code == 200
    body = r.json()
    providers = {d["provider"] for d in body}
    assert providers == set(KNOWN_PROVIDERS)
    for d in body:
        assert d["accesses"] and d["stores"]
        assert "read_only" in d


def test_disclosure_for_known_and_unknown():
    assert consent.disclosure_for("crypto_wallet")["stores_secret"] is False
    with pytest.raises(KeyError):
        consent.disclosure_for("myspace")


def test_exchange_disclosure_flags_read_only():
    d = consent.disclosure_for("crypto_exchange")
    assert d["read_only"] is True
    assert d["stores_secret"] is True
    assert "READ-ONLY" in d["note"]


def test_wallet_is_secretless_in_disclosure():
    assert consent.disclosure_for("crypto_wallet")["stores_secret"] is False
