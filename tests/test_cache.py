"""
Tests for api/cache.py and the Gold route's cache-aside behaviour.

Redis itself is never required — all tests mock the Redis client so they
run offline in CI without a live Redis instance.
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.main import app
from api.deps.auth import current_user_id
import api.cache as cache_mod

FAKE_USER_ID = "user-cache-test"


@pytest.fixture(autouse=True)
def reset_cache_client():
    """Reset the module-level Redis client singleton between tests."""
    original = cache_mod._client
    yield
    cache_mod._client = original


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER_ID
    yield TestClient(app)
    app.dependency_overrides.clear()


# ── cache.py unit tests ───────────────────────────────────────────────────

def test_get_gold_returns_none_when_redis_not_configured():
    cache_mod._client = None
    with patch.dict("os.environ", {"REDIS_URL": ""}):
        # Re-read the env var in _get_client via the module-level var
        cache_mod._REDIS_URL = ""
        result = cache_mod.get_gold("u1", "monthly_summary")
    assert result is None


def test_set_gold_is_noop_when_redis_not_configured():
    cache_mod._client = None
    cache_mod._REDIS_URL = ""
    # Should not raise
    cache_mod.set_gold("u1", "monthly_summary", [{"a": 1}])


def test_invalidate_user_returns_zero_when_no_redis():
    cache_mod._client = None
    cache_mod._REDIS_URL = ""
    assert cache_mod.invalidate_user("u1") == 0


def _make_mock_redis(stored: dict | None = None):
    """Return a MagicMock that behaves like a connected Redis client."""
    store: dict[str, str] = {}
    if stored:
        store.update(stored)

    mock = MagicMock()
    mock.ping.return_value = True
    mock.get.side_effect = lambda k: store.get(k)
    mock.setex.side_effect = lambda k, ttl, v: store.update({k: v})
    mock.scan_iter.side_effect = lambda pattern: (
        k for k in store if k.startswith(pattern.replace("*", ""))
    )
    mock.delete.side_effect = lambda *keys: sum(1 for k in keys if store.pop(k, None) is not None)
    return mock, store


def test_get_gold_cache_miss_returns_none():
    mock_redis, _ = _make_mock_redis()
    cache_mod._client = mock_redis
    result = cache_mod.get_gold("u1", "monthly_summary")
    assert result is None


def test_set_then_get_gold_round_trips():
    mock_redis, _ = _make_mock_redis()
    cache_mod._client = mock_redis
    records = [{"year_month": "2024-10", "amount": 100}]
    cache_mod.set_gold("u1", "monthly_summary", records)
    cached = cache_mod.get_gold("u1", "monthly_summary")
    assert cached == records


def test_set_gold_uses_configured_ttl():
    mock_redis, _ = _make_mock_redis()
    cache_mod._client = mock_redis
    cache_mod.set_gold("u1", "monthly_summary", [])
    mock_redis.setex.assert_called_once()
    _key, ttl, _val = mock_redis.setex.call_args.args
    assert ttl == cache_mod._TTL


def test_invalidate_user_deletes_only_that_users_keys():
    key_u1 = "spendtrail:gold:u1:monthly_summary"
    key_u2 = "spendtrail:gold:u2:monthly_summary"
    mock_redis, store = _make_mock_redis({key_u1: "[]", key_u2: "[]"})
    cache_mod._client = mock_redis
    deleted = cache_mod.invalidate_user("u1")
    assert deleted == 1
    assert key_u1 not in store
    assert key_u2 in store


def test_get_gold_handles_redis_error_gracefully():
    mock_redis = MagicMock()
    mock_redis.get.side_effect = Exception("connection refused")
    cache_mod._client = mock_redis
    result = cache_mod.get_gold("u1", "monthly_summary")
    assert result is None  # graceful degradation, no exception


def test_set_gold_handles_redis_error_gracefully():
    mock_redis = MagicMock()
    mock_redis.setex.side_effect = Exception("OOM")
    cache_mod._client = mock_redis
    cache_mod.set_gold("u1", "monthly_summary", [])  # must not raise


# ── Gold route cache-aside integration tests ─────────────────────────────

_FAKE_DF = pd.DataFrame([
    {"year_month": "2024-10", "category": "Food", "amount": 200},
    {"year_month": "2024-11", "category": "Food", "amount": 150},
])


def test_gold_route_populates_cache_on_miss(client):
    mock_redis, store = _make_mock_redis()
    cache_mod._client = mock_redis

    # _VIEWS captures function references at module import time, so patch the
    # dict itself, and stub the read connection at its import site in the gold module.
    with patch("api.routes.gold.get_read_conn") as mock_conn:
        mock_conn.return_value.__enter__ = lambda s, *a: MagicMock()
        mock_conn.return_value.__exit__ = lambda s, *a: None
        with patch.dict("api.routes.gold._VIEWS", {"monthly_summary": lambda conn: _FAKE_DF}):
            r = client.get("/gold/monthly_summary")

    assert r.status_code == 200
    assert r.json()["count"] == 2
    # Cache should now contain the entry for this user + view
    assert any("monthly_summary" in k for k in store)


def test_gold_route_serves_from_cache_without_db(client):
    cached_records = [{"year_month": "2024-10", "category": "Food", "amount": 999}]
    key = f"spendtrail:gold:{FAKE_USER_ID}:monthly_summary"
    mock_redis, _ = _make_mock_redis({key: json.dumps(cached_records)})
    cache_mod._client = mock_redis

    # DB should NOT be called when cache has data
    with patch("database.repos.transaction_repo.get_monthly_summary") as mock_db:
        with patch("database.connection.get_conn"):
            r = client.get("/gold/monthly_summary")

    assert r.status_code == 200
    assert r.json()["rows"][0]["amount"] == 999
    mock_db.assert_not_called()


def test_gold_route_month_filter_applied_on_cache_hit(client):
    cached_records = [
        {"year_month": "2024-10", "amount": 100},
        {"year_month": "2024-11", "amount": 200},
    ]
    key = f"spendtrail:gold:{FAKE_USER_ID}:monthly_summary"
    mock_redis, _ = _make_mock_redis({key: json.dumps(cached_records)})
    cache_mod._client = mock_redis

    with patch("database.connection.get_conn"):
        r = client.get("/gold/monthly_summary?months=2024-10")

    assert r.status_code == 200
    rows = r.json()["rows"]
    assert len(rows) == 1
    assert rows[0]["year_month"] == "2024-10"


def test_ingest_invalidates_gold_cache(client):
    mock_redis, store = _make_mock_redis(
        {f"spendtrail:gold:{FAKE_USER_ID}:monthly_summary": "[]"}
    )
    cache_mod._client = mock_redis

    fake_result = {
        "bank": "chase",
        "statement_month": "2024-10",
        "transactions_count": 5,
        "gold_files": [],
        "duplicate": None,
    }
    with patch("pipeline.orchestrator.run_pipeline", return_value=fake_result):
        with patch("database.repos.user_repo.get_plan", return_value="pro"):
            with patch("database.connection.get_conn"):
                r = client.post(
                    "/ingest",
                    files={"file": ("stmt.pdf", b"%PDF-1.4", "application/pdf")},
                )

    assert r.status_code == 200
    # Cache entry for this user should be gone
    assert not any(FAKE_USER_ID in k for k in store)


def test_ingest_duplicate_does_not_invalidate_cache(client):
    key = f"spendtrail:gold:{FAKE_USER_ID}:monthly_summary"
    mock_redis, store = _make_mock_redis({key: "[]"})
    cache_mod._client = mock_redis

    fake_result = {
        "bank": "chase",
        "statement_month": "2024-10",
        "transactions_count": 0,
        "gold_files": [],
        "duplicate": {"id": "x", "bank": "chase", "statement_month": "2024-10"},
    }
    with patch("pipeline.orchestrator.run_pipeline", return_value=fake_result):
        with patch("database.repos.user_repo.get_plan", return_value="pro"):
            with patch("database.connection.get_conn"):
                r = client.post(
                    "/ingest",
                    files={"file": ("stmt.pdf", b"%PDF-1.4", "application/pdf")},
                )

    assert r.status_code == 200
    # Duplicate → no Gold change → cache should be untouched
    assert key in store


def test_delete_invalidates_gold_cache(client):
    key = f"spendtrail:gold:{FAKE_USER_ID}:monthly_summary"
    mock_redis, store = _make_mock_redis({key: "[]"})
    cache_mod._client = mock_redis

    fake_result = {"success": True, "message": "Deleted", "remaining": 0}
    with patch("pipeline.orchestrator.delete_statement", return_value=fake_result):
        r = client.delete("/ingest/uploads/stmt-abc")

    assert r.status_code == 200
    assert not any(FAKE_USER_ID in k for k in store)
