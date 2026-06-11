"""
Tests for the audit log (P011).

Covers:
  - audit_repo.log_event inserts a row with JSON metadata,
  - audit_repo.list_events / count_events shape,
  - api.audit.record is best-effort (never raises on DB failure),
  - POST /account/audit/login records a LOGIN event with the client IP,
  - GET /account/audit-log returns the caller's events, paginated,
  - the AI route records an AI_QUERY with token count only (no prompt text).

DB is mocked — no Postgres.
"""

import json
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api import audit
from api.deps.auth import current_user_id
from api.main import app
from database.repos import audit_repo


FAKE_USER = "user-audit"


# ------------------------------------------------------------------ #
#  audit_repo                                                         #
# ------------------------------------------------------------------ #
class _RecordingConn:
    def __init__(self, fetch_rows=None, scalar=None):
        self.calls = []
        self._fetch = list(fetch_rows or [])
        self._scalar = scalar

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))
        result = MagicMock()
        result.fetchall.return_value = self._fetch
        result.scalar.return_value = self._scalar
        return result


def test_log_event_inserts_json_metadata():
    conn = _RecordingConn()
    audit_repo.log_event(conn, FAKE_USER, audit_repo.EVENT_AI_QUERY, {"total_tokens": 99})
    sql, params = conn.calls[0]
    assert "INSERT INTO audit_events" in sql
    assert params["uid"] == FAKE_USER
    assert params["et"] == "AI_QUERY"
    assert json.loads(params["md"]) == {"total_tokens": 99}


def test_log_event_defaults_metadata_to_empty():
    conn = _RecordingConn()
    audit_repo.log_event(conn, FAKE_USER, audit_repo.EVENT_LOGIN)
    _, params = conn.calls[0]
    assert json.loads(params["md"]) == {}


def test_list_events_maps_rows():
    row = MagicMock()
    row.id = "ev-1"
    row.event_type = "DATA_EXPORT"
    row.metadata = {"k": "v"}
    row.created_at = MagicMock()
    row.created_at.isoformat.return_value = "2026-06-10T00:00:00"
    conn = _RecordingConn(fetch_rows=[row])
    out = audit_repo.list_events(conn, FAKE_USER, limit=10, offset=0)
    assert out == [{
        "id": "ev-1", "event_type": "DATA_EXPORT",
        "metadata": {"k": "v"}, "created_at": "2026-06-10T00:00:00",
    }]


def test_count_events_returns_int():
    conn = _RecordingConn(scalar=7)
    assert audit_repo.count_events(conn, FAKE_USER) == 7


# ------------------------------------------------------------------ #
#  api.audit.record — best-effort                                    #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def test_record_calls_log_event():
    conn = MagicMock()
    with patch("api.audit.get_conn", _ctx(conn)), \
         patch("api.audit.audit_repo") as repo:
        audit.record(FAKE_USER, audit.EVENT_DATA_EXPORT, {"x": 1})
    repo.log_event.assert_called_once_with(conn, FAKE_USER, "DATA_EXPORT", {"x": 1})


def test_record_swallows_db_errors():
    """An audit failure must never propagate to the caller's request."""
    def boom(*a, **k):
        raise RuntimeError("db down")
    with patch("api.audit.get_conn", boom):
        audit.record(FAKE_USER, audit.EVENT_LOGIN, {"ip": "1.2.3.4"})  # no raise


# ------------------------------------------------------------------ #
#  Routes                                                            #
# ------------------------------------------------------------------ #
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_login_route_records_event(client):
    with patch("api.routes.account.audit") as aud, \
         patch("api.routes.account.login_alerts"):  # P016 check is mocked out here
        r = client.post("/account/audit/login")
    assert r.status_code == 204
    aud.record.assert_called_once()
    args = aud.record.call_args.args
    assert args[0] == FAKE_USER
    assert args[1] == aud.EVENT_LOGIN
    assert "ip" in args[2]


def test_audit_log_route_returns_events(client):
    with patch("api.routes.account.get_conn", _ctx(MagicMock())), \
         patch("api.routes.account.audit_repo") as repo:
        repo.list_events.return_value = [
            {"id": "e1", "event_type": "LOGIN", "metadata": {"ip": "1.1.1.1"},
             "created_at": "2026-06-10T00:00:00"},
        ]
        repo.count_events.return_value = 1
        r = client.get("/account/audit-log?limit=10&offset=0")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["events"][0]["event_type"] == "LOGIN"
    assert body["limit"] == 10


def test_audit_log_rejects_bad_limit(client):
    r = client.get("/account/audit-log?limit=9999")
    assert r.status_code == 422


def test_ai_chat_records_query_with_token_count_only(client):
    """AI_QUERY audit carries token count + model, never the message/reply text."""
    with patch("api.routes.ai.get_conn", _ctx(MagicMock())), \
         patch("api.routes.ai.user_repo") as ur, \
         patch("api.routes.ai.ai_usage_repo") as usage_repo, \
         patch("api.routes.ai.chat") as chat_fn, \
         patch("api.routes.ai.audit") as aud:
        ur.get_ai_consent.return_value = True
        ur.get_plan.return_value = "pro"
        usage_repo.monthly_usage.return_value = {
            "requests": 1, "input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
            "cost_usd": 0.0, "token_cap": 500000, "cap_enabled": True,
            "remaining": 499985, "over_cap": False, "plan": "pro",
        }
        result = MagicMock()
        result.reply = "secret reply text"
        result.model = "claude-sonnet-4-6"
        result.input_tokens = 10
        result.output_tokens = 5
        chat_fn.return_value = result
        r = client.post("/ai/chat", json={"message": "my secret question", "history": []})

    assert r.status_code == 200
    aud.record.assert_called_once()
    meta = aud.record.call_args.args[2]
    assert meta == {"model": "claude-sonnet-4-6", "total_tokens": 15}
    # Audit metadata must not leak the prompt or the reply.
    blob = json.dumps(meta)
    assert "secret" not in blob
