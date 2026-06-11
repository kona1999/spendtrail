"""
Tests for the per-connection history-depth cap (P009):
  - connection_repo.create_connection default + custom sync_lookback_days,
  - connection_repo.update_lookback_days validation,
  - GET /connections/{id} returns sync_lookback_days,
  - PATCH /connections/{id} updates it (and rejects bad values).

DB is mocked — no Postgres.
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
from database.repos import connection_repo


FAKE_USER = "user-lb"


# ------------------------------------------------------------------ #
#  connection_repo                                                    #
# ------------------------------------------------------------------ #
class _RecordingConn:
    def __init__(self, fetch_rows=None):
        self.calls = []
        self._fetch = list(fetch_rows or [])

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))
        result = MagicMock()
        result.fetchone.return_value = self._fetch.pop(0) if self._fetch else None
        result.rowcount = 1
        return result


def test_create_connection_defaults_lookback_to_90():
    conn = _RecordingConn(fetch_rows=[None])
    connection_repo.create_connection(conn, user_id="u1", provider="plaid_bank")
    _, params = conn.calls[0]
    assert params["lb"] == 90


def test_create_connection_accepts_custom_lookback():
    conn = _RecordingConn(fetch_rows=[None])
    connection_repo.create_connection(
        conn, user_id="u1", provider="plaid_bank", sync_lookback_days=180,
    )
    _, params = conn.calls[0]
    assert params["lb"] == 180


def test_create_connection_rejects_bad_lookback():
    conn = _RecordingConn()
    with pytest.raises(ValueError, match="sync_lookback_days"):
        connection_repo.create_connection(
            conn, user_id="u1", provider="plaid_bank", sync_lookback_days=45,
        )


def test_update_lookback_days_valid():
    conn = _RecordingConn()
    assert connection_repo.update_lookback_days(conn, "u1", "c1", 365) is True
    update_sql, params = conn.calls[0]
    assert "UPDATE connections SET sync_lookback_days" in update_sql
    assert params["lb"] == 365


def test_update_lookback_days_rejects_bad_value():
    conn = _RecordingConn()
    with pytest.raises(ValueError, match="sync_lookback_days"):
        connection_repo.update_lookback_days(conn, "u1", "c1", 9999)
    assert conn.calls == []  # never reached the DB


def test_zero_lookback_is_allowed_all_history():
    conn = _RecordingConn()
    assert connection_repo.update_lookback_days(conn, "u1", "c1", 0) is True


# ------------------------------------------------------------------ #
#  GET / PATCH /connections/{id}                                      #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def _conn_row(**over):
    base = {
        "id": "c1", "provider": "plaid_bank", "display_name": "Chase ••••4242",
        "status": "active", "has_credentials": True, "sync_cursor": None,
        "last_synced_at": None, "last_error": None, "sync_lookback_days": 90,
        "created_at": "2026-06-01T00:00:00", "updated_at": "2026-06-01T00:00:00",
    }
    base.update(over)
    return base


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_get_connection_returns_lookback(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as repo:
        repo.get_connection.return_value = _conn_row(sync_lookback_days=180)
        r = client.get("/connections/c1")
    assert r.status_code == 200
    assert r.json()["sync_lookback_days"] == 180


def test_get_connection_404_when_missing(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as repo:
        repo.get_connection.return_value = None
        r = client.get("/connections/nope")
    assert r.status_code == 404


def test_get_consent_not_shadowed_by_id_route(client):
    """GET /connections/consent must still hit the consent route, not {id}."""
    r = client.get("/connections/consent")
    assert r.status_code == 200
    assert isinstance(r.json(), list)  # disclosures list, not a single ConnectionOut


def test_patch_updates_lookback(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as repo:
        repo.update_lookback_days.return_value = True
        repo.get_connection.return_value = _conn_row(sync_lookback_days=365)
        r = client.patch("/connections/c1", json={"sync_lookback_days": 365})
    assert r.status_code == 200
    assert r.json()["sync_lookback_days"] == 365
    repo.update_lookback_days.assert_called_once()


def test_patch_404_when_connection_missing(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as repo:
        repo.update_lookback_days.return_value = False
        r = client.patch("/connections/nope", json={"sync_lookback_days": 90})
    assert r.status_code == 404


def test_patch_400_on_bad_value(client):
    with patch("api.routes.connections.get_conn", _ctx(MagicMock())), \
         patch("api.routes.connections.connection_repo") as repo:
        repo.update_lookback_days.side_effect = ValueError("Invalid sync_lookback_days 45")
        r = client.patch("/connections/c1", json={"sync_lookback_days": 45})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_lookback"
