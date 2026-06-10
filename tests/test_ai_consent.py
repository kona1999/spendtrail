"""
Tests for AI data-sharing consent gate (P001).

Covers:
  - GET /ai/consent-status returns {consented: false} when no consent recorded
  - GET /ai/consent-status returns {consented: true} after consent is given
  - POST /ai/consent records consent (idempotent)
  - POST /ai/chat returns 403 ai_consent_required when no consent
  - POST /ai/chat proceeds normally once consent is given
  - user_repo.get_ai_consent / set_ai_consent logic

All DB and LLM calls are mocked — no Postgres, no Anthropic.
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
from database.repos import user_repo

FAKE_USER = "user-consent-test"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@contextmanager
def _mock_conn(consent_given: bool):
    """Context manager that patches get_conn to return a mock connection
    where get_ai_consent returns `consent_given`."""
    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)

    with patch("api.routes.ai.get_conn") as mock_get_conn, \
         patch("api.routes.ai.user_repo.get_ai_consent", return_value=consent_given), \
         patch("api.routes.ai.user_repo.set_ai_consent") as mock_set, \
         patch("api.routes.ai.user_repo.get_plan", return_value="pro"):
        mock_get_conn.return_value.__enter__ = lambda s: conn
        mock_get_conn.return_value.__exit__ = MagicMock(return_value=False)
        yield conn, mock_set


# ------------------------------------------------------------------ #
#  GET /ai/consent-status                                             #
# ------------------------------------------------------------------ #

def test_consent_status_not_consented(client):
    with _mock_conn(consent_given=False):
        r = client.get("/ai/consent-status")
    assert r.status_code == 200
    assert r.json() == {"consented": False}


def test_consent_status_consented(client):
    with _mock_conn(consent_given=True):
        r = client.get("/ai/consent-status")
    assert r.status_code == 200
    assert r.json() == {"consented": True}


# ------------------------------------------------------------------ #
#  POST /ai/consent                                                   #
# ------------------------------------------------------------------ #

def test_post_consent_records_and_returns_204(client):
    with _mock_conn(consent_given=False) as (conn, mock_set):
        r = client.post("/ai/consent")
    assert r.status_code == 204
    mock_set.assert_called_once_with(conn, FAKE_USER)


def test_post_consent_idempotent(client):
    """Calling POST /ai/consent a second time is a no-op (set_ai_consent uses WHERE IS NULL)."""
    with _mock_conn(consent_given=True) as (conn, mock_set):
        r = client.post("/ai/consent")
    assert r.status_code == 204
    mock_set.assert_called_once()


# ------------------------------------------------------------------ #
#  POST /ai/chat — consent enforcement                                #
# ------------------------------------------------------------------ #

def test_chat_blocked_without_consent(client):
    with _mock_conn(consent_given=False):
        r = client.post("/ai/chat", json={"message": "hello"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "ai_consent_required"


def test_chat_allowed_with_consent(client):
    from pipeline.llm_analyst import ChatResult

    mock_result = ChatResult(
        reply="You spent most on Dining.",
        model="claude-sonnet-4-6",
        input_tokens=100,
        output_tokens=50,
    )
    mock_usage = {
        "requests": 1, "input_tokens": 100, "output_tokens": 50,
        "total_tokens": 150, "cost_usd": 0.001,
        "token_cap": 500000, "cap_enabled": True,
        "remaining": 499850, "over_cap": False, "plan": "pro",
    }

    with patch("api.routes.ai.get_conn"), \
         patch("api.routes.ai.user_repo.get_ai_consent", return_value=True), \
         patch("api.routes.ai.user_repo.get_plan", return_value="pro"), \
         patch("api.routes.ai.ai_usage_repo.monthly_usage", return_value=mock_usage), \
         patch("api.routes.ai.ai_usage_repo.record_usage"), \
         patch("api.routes.ai.chat", return_value=mock_result):
        r = client.post("/ai/chat", json={"message": "Where am I spending the most?"})

    assert r.status_code == 200
    assert r.json()["reply"] == "You spent most on Dining."


# ------------------------------------------------------------------ #
#  user_repo helpers                                                  #
# ------------------------------------------------------------------ #

def test_get_ai_consent_false_when_null():
    conn = MagicMock()
    row = MagicMock()
    row.ai_consent_at = None
    conn.execute.return_value.fetchone.return_value = row
    assert user_repo.get_ai_consent(conn, "uid-1") is False


def test_get_ai_consent_true_when_set():
    from datetime import datetime, timezone
    conn = MagicMock()
    row = MagicMock()
    row.ai_consent_at = datetime.now(timezone.utc)
    conn.execute.return_value.fetchone.return_value = row
    assert user_repo.get_ai_consent(conn, "uid-1") is True


def test_get_ai_consent_false_when_user_not_found():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None
    assert user_repo.get_ai_consent(conn, "uid-missing") is False


def test_set_ai_consent_executes_update():
    conn = MagicMock()
    user_repo.set_ai_consent(conn, "uid-1")
    conn.execute.assert_called_once()
    sql = str(conn.execute.call_args[0][0])
    assert "ai_consent_at" in sql
    assert "IS NULL" in sql
