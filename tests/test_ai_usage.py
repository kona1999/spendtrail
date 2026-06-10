"""
Tests for AI token usage tracking and cost controls (T036).

Covers: cost math, monthly cap config, usage endpoint shape, and the
/ai/chat cap enforcement path — all with the repo + llm_analyst mocked
(no DB, no Anthropic calls).
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from database.repos import ai_usage_repo
from pipeline.llm_analyst import ChatResult


FAKE_USER = "user-ai"


@pytest.fixture(autouse=True)
def _mock_plan():
    # /ai routes look up plan (T037) and AI consent (P001); default both to
    # "granted" here so usage tests focus on cap logic, not the consent gate.
    with patch("api.routes.ai.user_repo.get_plan", return_value="pro"), \
         patch("api.routes.ai.user_repo.get_ai_consent", return_value=True):
        yield


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def _usage(**over):
    base = {
        "requests": 2,
        "input_tokens": 1000,
        "output_tokens": 500,
        "total_tokens": 1500,
        "cost_usd": 0.0105,
        "token_cap": 500000,
        "cap_enabled": True,
        "remaining": 498500,
        "over_cap": False,
    }
    base.update(over)
    return base


# ──────────────────────────────────────────────────────────────────────────
#  Cost math
# ──────────────────────────────────────────────────────────────────────────
def test_compute_cost_sonnet():
    # 1M input @ $3 + 1M output @ $15 = $18
    assert ai_usage_repo.compute_cost("claude-sonnet-4-6", 1_000_000, 1_000_000) == 18.0


def test_compute_cost_partial_tokens():
    # 1000 in @ $3/MTok = 0.003 ; 500 out @ $15/MTok = 0.0075 → 0.0105
    assert ai_usage_repo.compute_cost("claude-sonnet-4-6", 1000, 500) == 0.0105


def test_compute_cost_unknown_model_falls_back_to_sonnet():
    assert ai_usage_repo.compute_cost("some-future-model", 1000, 500) == 0.0105


def test_compute_cost_zero():
    assert ai_usage_repo.compute_cost("claude-sonnet-4-6", 0, 0) == 0.0


def test_compute_cost_opus_pricier_than_sonnet():
    opus = ai_usage_repo.compute_cost("claude-opus-4-8", 1000, 1000)
    sonnet = ai_usage_repo.compute_cost("claude-sonnet-4-6", 1000, 1000)
    assert opus > sonnet


# ──────────────────────────────────────────────────────────────────────────
#  Monthly cap config
# ──────────────────────────────────────────────────────────────────────────
def test_monthly_cap_default(monkeypatch):
    monkeypatch.delenv("AI_MONTHLY_TOKEN_CAP", raising=False)
    assert ai_usage_repo.monthly_token_cap() == 500_000


def test_monthly_cap_override(monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_TOKEN_CAP", "1000")
    assert ai_usage_repo.monthly_token_cap() == 1000


def test_monthly_cap_zero_disables(monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_TOKEN_CAP", "0")
    assert ai_usage_repo.monthly_token_cap() == 0


def test_monthly_cap_garbage_falls_back(monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_TOKEN_CAP", "not-a-number")
    assert ai_usage_repo.monthly_token_cap() == 500_000


# ──────────────────────────────────────────────────────────────────────────
#  GET /ai/usage
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.ai.ai_usage_repo.monthly_usage")
@patch("api.routes.ai.get_conn")
def test_get_usage(mock_conn, mock_usage, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_usage.return_value = _usage()
    r = client.get("/ai/usage")
    assert r.status_code == 200
    body = r.json()
    assert body["total_tokens"] == 1500
    assert body["token_cap"] == 500000
    assert body["over_cap"] is False


# ──────────────────────────────────────────────────────────────────────────
#  POST /ai/chat — happy path records usage
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.ai.ai_usage_repo.record_usage")
@patch("api.routes.ai.ai_usage_repo.monthly_usage")
@patch("api.routes.ai.chat")
@patch("api.routes.ai.get_conn")
def test_chat_records_usage(mock_conn, mock_chat, mock_usage, mock_record, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_chat.return_value = ChatResult(
        reply="You spent the most on Food.",
        model="claude-sonnet-4-6",
        input_tokens=1200,
        output_tokens=300,
    )
    # First call (pre-check) under cap; second call (post-record) refreshed.
    mock_usage.side_effect = [_usage(over_cap=False), _usage(total_tokens=1800)]

    r = client.post("/ai/chat", json={"message": "Where do I spend most?"})
    assert r.status_code == 200
    body = r.json()
    assert body["reply"] == "You spent the most on Food."
    assert body["usage"]["total_tokens"] == 1800
    mock_record.assert_called_once()
    assert mock_record.call_args.kwargs["input_tokens"] == 1200
    assert mock_record.call_args.kwargs["output_tokens"] == 300
    assert mock_record.call_args.kwargs["user_id"] == FAKE_USER


# ──────────────────────────────────────────────────────────────────────────
#  POST /ai/chat — cap enforcement
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.ai.ai_usage_repo.record_usage")
@patch("api.routes.ai.ai_usage_repo.monthly_usage")
@patch("api.routes.ai.chat")
@patch("api.routes.ai.get_conn")
def test_chat_blocked_when_over_cap(mock_conn, mock_chat, mock_usage, mock_record, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_usage.return_value = _usage(total_tokens=500000, remaining=0, over_cap=True)

    r = client.post("/ai/chat", json={"message": "anything"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "ai_quota_exceeded"
    # Must not call the model or record usage when over cap.
    mock_chat.assert_not_called()
    mock_record.assert_not_called()


@patch("api.routes.ai.get_conn")
def test_chat_rejects_empty_message(mock_conn, client):
    mock_conn.return_value.__enter__.return_value = object()
    r = client.post("/ai/chat", json={"message": "   "})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "empty_message"


@patch("api.routes.ai.ai_usage_repo.monthly_usage")
@patch("api.routes.ai.chat")
@patch("api.routes.ai.get_conn")
def test_chat_llm_runtime_error_returns_503(mock_conn, mock_chat, mock_usage, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_usage.return_value = _usage()
    mock_chat.side_effect = RuntimeError("Anthropic credit balance is too low.")
    r = client.post("/ai/chat", json={"message": "hi"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "ai_unavailable"
    assert "credit balance" in r.json()["error"]["message"].lower()


def test_ai_requires_auth():
    plain = TestClient(app)
    assert plain.get("/ai/usage").status_code == 401
    assert plain.post("/ai/chat", json={"message": "hi"}).status_code == 401
