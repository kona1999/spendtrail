"""
Tests for the connector sync engine + /connections routes (TC03, ADR 0002).

DB and provider network are mocked — a dummy connector is registered to drive
the sync engine. No Postgres / no external API.
"""

import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import InvalidToken
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from api.routes.connections import require_connectors_pro
from pipeline.connectors import base_connector as bc
from pipeline.connectors import (
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    CanonicalTransaction,
    SyncError,
    SyncResult,
)
from pipeline.connectors import sync_service


FAKE_USER = "user-conn"


# ------------------------------------------------------------------ #
#  Fixtures                                                           #
# ------------------------------------------------------------------ #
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
    """Build a context-manager factory that yields `yields` (a conn mock)."""
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def _txn(ext="e1"):
    return CanonicalTransaction(
        external_id=ext, date=date(2026, 6, 1), description="Dinner",
        amount=20.0, transaction_type="debit",
    )


# ------------------------------------------------------------------ #
#  sync_service.sync_connection                                      #
# ------------------------------------------------------------------ #
def _patch_engine(meta, creds=None, upsert=None):
    """Patch get_conn / get_pipeline_conn / repos in sync_service."""
    conn = MagicMock()
    patches = {
        "get_conn": patch.object(sync_service, "get_conn", _ctx(conn)),
        "get_pipeline_conn": patch.object(sync_service, "get_pipeline_conn", _ctx(conn)),
        "connection_repo": patch.object(sync_service, "connection_repo"),
        "transaction_repo": patch.object(sync_service, "transaction_repo"),
    }
    mocks = {k: p.start() for k, p in patches.items()}
    mocks["connection_repo"].get_connection.return_value = meta
    mocks["connection_repo"].get_credentials.return_value = creds
    mocks["transaction_repo"].upsert_connector_batch.return_value = (
        upsert or {"inserted": 0, "updated": 0}
    )
    return mocks, [p for p in patches.values()]


def _stop(patches):
    for p in patches:
        p.stop()


def _register_dummy(result=None, exc=None, provider="dummy_sync"):
    res = result if result is not None else SyncResult()

    # Methods defined in the body so the class is concrete (not abstract).
    class Dummy(BaseConnector):
        def authenticate(self, credentials):
            self._c = credentials

        def sync(self, user_id, cursor=None):
            if exc:
                raise exc
            return res

    Dummy.provider = provider
    bc.register(Dummy)
    return Dummy


def test_sync_connection_success_upserts_and_advances_cursor():
    meta = {"id": "c1", "provider": "dummy_sync", "sync_cursor": None, "status": "active"}
    mocks, patches = _patch_engine(meta, upsert={"inserted": 2, "updated": 1})
    _register_dummy(SyncResult(transactions=[_txn("a"), _txn("b"), _txn("c")], cursor="2026-06-01T00:00:00"))
    try:
        out = sync_service.sync_connection(FAKE_USER, "c1")
    finally:
        _stop(patches)

    assert out["ok"] is True
    assert out["inserted"] == 2 and out["updated"] == 1
    assert out["cursor"] == "2026-06-01T00:00:00"
    mocks["transaction_repo"].upsert_connector_batch.assert_called_once()
    mocks["transaction_repo"].refresh_views.assert_called_once()
    # cursor advanced + error cleared
    _, kw = mocks["connection_repo"].update_sync_state.call_args
    assert kw["cursor"] == "2026-06-01T00:00:00"
    assert kw["status"] == "active"
    assert kw["last_error"] == ""


def test_sync_connection_no_txns_skips_refresh():
    meta = {"id": "c1", "provider": "dummy_sync", "sync_cursor": None, "status": "active"}
    mocks, patches = _patch_engine(meta)
    _register_dummy(SyncResult(balances=[BalanceSnapshot("0xabc", "ETH", 100.0, BalanceKind.ASSET)], cursor="x"))
    try:
        out = sync_service.sync_connection(FAKE_USER, "c1")
    finally:
        _stop(patches)

    assert out["ok"] is True
    assert out["balances"] == 1
    mocks["transaction_repo"].refresh_views.assert_not_called()


def test_sync_connection_failure_records_error():
    meta = {"id": "c1", "provider": "dummy_sync", "sync_cursor": None, "status": "active"}
    mocks, patches = _patch_engine(meta)
    _register_dummy(exc=SyncError("provider 500"))
    try:
        out = sync_service.sync_connection(FAKE_USER, "c1")
    finally:
        _stop(patches)

    assert out["ok"] is False
    assert "provider 500" in out["error"]
    _, kw = mocks["connection_repo"].update_sync_state.call_args
    assert kw["status"] == "error"
    assert "provider 500" in kw["last_error"]
    mocks["transaction_repo"].upsert_connector_batch.assert_not_called()


def test_sync_connection_unreadable_credentials_records_error():
    meta = {"id": "c1", "provider": "dummy_sync", "sync_cursor": None, "status": "active"}
    mocks, patches = _patch_engine(meta)
    mocks["connection_repo"].get_credentials.side_effect = InvalidToken()
    try:
        out = sync_service.sync_connection(FAKE_USER, "c1")
    finally:
        _stop(patches)

    assert out["ok"] is False
    assert "could not be decrypted" in out["error"]
    _, kw = mocks["connection_repo"].update_sync_state.call_args
    assert kw["status"] == "error"
    assert "Unlink and reconnect" in kw["last_error"]
    mocks["transaction_repo"].upsert_connector_batch.assert_not_called()


def test_sync_connection_unknown_provider_is_recorded_failure():
    meta = {"id": "c1", "provider": "not_registered", "sync_cursor": None, "status": "active"}
    mocks, patches = _patch_engine(meta)
    try:
        out = sync_service.sync_connection(FAKE_USER, "c1")
    finally:
        _stop(patches)
    assert out["ok"] is False
    _, kw = mocks["connection_repo"].update_sync_state.call_args
    assert kw["status"] == "error"


def test_sync_connection_missing_raises_keyerror():
    mocks, patches = _patch_engine(meta=None)
    try:
        with pytest.raises(KeyError):
            sync_service.sync_connection(FAKE_USER, "missing")
    finally:
        _stop(patches)


def test_sync_user_skips_non_active():
    conn = MagicMock()
    with patch.object(sync_service, "get_conn", _ctx(conn)), \
         patch.object(sync_service, "connection_repo") as crepo, \
         patch.object(sync_service, "user_repo") as urepo, \
         patch.object(sync_service, "sync_connection") as sc:
        urepo.get_plan.return_value = "pro"
        crepo.list_connections.return_value = [
            {"id": "c1", "status": "active"},
            {"id": "c2", "status": "paused"},
            {"id": "c3", "status": "active"},
        ]
        sc.return_value = {"ok": True}
        out = sync_service.sync_user(FAKE_USER)

    assert len(out) == 2
    assert sc.call_count == 2
    synced_ids = [call.args[1] for call in sc.call_args_list]
    assert synced_ids == ["c1", "c3"]


def test_sync_all_fans_out_per_user():
    conn = MagicMock()
    with patch.object(sync_service, "get_pipeline_conn", _ctx(conn)), \
         patch.object(sync_service, "connection_repo") as crepo, \
         patch.object(sync_service, "sync_user") as su:
        crepo.list_due_user_ids.return_value = ["u1", "u2"]
        su.side_effect = [
            [{"ok": True}, {"ok": False}],   # u1
            [{"ok": True}],                  # u2
        ]
        total = sync_service.sync_all()

    assert total == {"users": 2, "connections": 3, "ok": 2, "failed": 1}


# ------------------------------------------------------------------ #
#  /connections routes                                               #
# ------------------------------------------------------------------ #
_META = {
    "id": "c1", "provider": "splitwise", "display_name": "My SW", "status": "active",
    "has_credentials": True, "sync_cursor": None, "last_synced_at": None,
    "last_error": None, "sync_lookback_days": 90,
    "created_at": "2026-06-01T00:00:00", "updated_at": "2026-06-01T00:00:00",
}


def test_list_connections_exposes_providers(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as crepo:
        crepo.list_connections.return_value = [_META]
        r = client.get("/connections")
    assert r.status_code == 200
    body = r.json()
    assert body["connections"][0]["id"] == "c1"
    assert "splitwise" in body["providers"]
    # credentials never leak through the API
    assert "credentials" not in body["connections"][0]


def test_create_connection_rejects_unknown_provider(client):
    r = client.post("/connections", json={"provider": "myspace", "credentials": {"k": "v"}})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unknown_provider"


def test_create_connection_ok(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as crepo, \
         patch("api.routes.connections._verify_link_credentials") as verify:
        crepo.create_connection.return_value = _META
        r = client.post("/connections", json={
            "provider": "splitwise", "display_name": "My SW",
            "credentials": {"token": "x"}, "consent": True,
        })
    assert r.status_code == 201
    assert r.json()["provider"] == "splitwise"
    # the raw credential was passed to the repo (which encrypts it)
    _, kw = crepo.create_connection.call_args
    assert kw["credentials"] == {"token": "x"}
    verify.assert_called_once_with("splitwise", {"token": "x"})


def test_create_connection_rejects_bad_credentials(client):
    with patch("api.routes.connections.get_connector") as gc:
        connector = MagicMock()
        connector.authenticate.side_effect = bc.AuthenticationError("bad key")
        gc.return_value = connector
        r = client.post("/connections", json={
            "provider": "splitwise",
            "credentials": {"api_key": "wrong"},
            "consent": True,
        })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_connector_credentials"


def test_delete_connection_404(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as crepo:
        crepo.delete_connection.return_value = False
        r = client.delete("/connections/nope")
    assert r.status_code == 404


def test_sync_one_route(client):
    with patch("api.routes.connections.sync_service") as svc:
        svc.sync_connection.return_value = {"connection_id": "c1", "ok": True, "inserted": 3}
        r = client.post("/connections/c1/sync")
    assert r.status_code == 200
    assert r.json()["inserted"] == 3


def test_sync_one_route_404(client):
    with patch("api.routes.connections.sync_service") as svc:
        svc.sync_connection.side_effect = KeyError("missing")
        r = client.post("/connections/c1/sync")
    assert r.status_code == 404


def test_sync_all_mine_route(client):
    with patch("api.routes.connections.sync_service") as svc:
        svc.sync_user.return_value = [{"ok": True}, {"ok": False}, {"ok": True}]
        r = client.post("/connections/sync")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] == 2 and body["failed"] == 1


# ------------------------------------------------------------------ #
#  /connections/sync/all  — token-guarded global sweep              #
# ------------------------------------------------------------------ #
def test_sync_all_users_disabled_when_token_unset(client, monkeypatch):
    monkeypatch.delenv("CONNECTOR_SYNC_TOKEN", raising=False)
    r = client.post("/connections/sync/all", headers={"X-Connector-Sync-Token": "anything"})
    assert r.status_code == 404


def test_sync_all_users_rejects_bad_token(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    r = client.post("/connections/sync/all", headers={"X-Connector-Sync-Token": "wrong"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "bad_sync_token"


def test_sync_all_users_rejects_missing_header(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    r = client.post("/connections/sync/all")
    assert r.status_code == 401


def test_sync_all_users_ok_with_token(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    with patch("api.routes.connections.sync_service") as svc:
        svc.sync_all.return_value = {"users": 3, "connections": 5, "ok": 5, "failed": 0}
        r = client.post("/connections/sync/all", headers={"X-Connector-Sync-Token": "right-token"})
    assert r.status_code == 200
    assert r.json() == {"users": 3, "connections": 5, "ok": 5, "failed": 0}
    svc.sync_all.assert_called_once()


def test_sync_all_users_path_not_shadowed_by_connection_id(client, monkeypatch):
    """`/connections/sync/all` must hit the sweep, not the per-connection route."""
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "tok")
    with patch("api.routes.connections.sync_service") as svc:
        svc.sync_all.return_value = {"users": 0, "connections": 0, "ok": 0, "failed": 0}
        r = client.post("/connections/sync/all", headers={"X-Connector-Sync-Token": "tok"})
    assert r.status_code == 200
    svc.sync_all.assert_called_once()
    svc.sync_connection.assert_not_called()


# ------------------------------------------------------------------ #
#  TC08 — Pro gate                                                    #
# ------------------------------------------------------------------ #
def test_link_blocked_for_free_user():
    """Without the require_connectors_pro override, a Free user gets 403."""
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    try:
        with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
             patch("api.routes.connections.user_repo") as urepo:
            urepo.get_plan.return_value = "free"
            c = TestClient(app)
            r = c.post("/connections", json={
                "provider": "splitwise", "credentials": {"api_key": "x"}, "consent": True,
            })
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "upgrade_required"


def test_sync_blocked_for_free_user():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    try:
        with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
             patch("api.routes.connections.user_repo") as urepo:
            urepo.get_plan.return_value = "free"
            c = TestClient(app)
            r = c.post("/connections/sync")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 403


def test_list_and_consent_open_to_free_users():
    """Viewing connections + the disclosure must NOT be Pro-gated."""
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    try:
        with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
             patch("api.routes.connections.connection_repo") as crepo:
            crepo.list_connections.return_value = []
            c = TestClient(app)
            r_list = c.get("/connections")
            r_consent = c.get("/connections/consent")
    finally:
        app.dependency_overrides.clear()
    assert r_list.status_code == 200
    assert r_consent.status_code == 200


def test_sweep_skips_non_pro_user():
    conn = MagicMock()
    with patch.object(sync_service, "get_conn", _ctx(conn)), \
         patch.object(sync_service, "user_repo") as urepo, \
         patch.object(sync_service, "connection_repo") as crepo, \
         patch.object(sync_service, "sync_connection") as sc:
        urepo.get_plan.return_value = "free"
        out = sync_service.sync_user(FAKE_USER)
    assert out == []
    crepo.list_connections.assert_not_called()
    sc.assert_not_called()
