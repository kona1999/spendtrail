"""
Tests for the global rate limiter (Phase 2): api/ratelimit.allow +
api/middleware.RateLimitMiddleware.
"""

from unittest.mock import patch

from api.ratelimit import allow


class FakeRedis:
    """Minimal INCR/EXPIRE-capable stand-in for the cache client."""

    def __init__(self):
        self.store = {}

    def incr(self, k):
        self.store[k] = self.store.get(k, 0) + 1
        return self.store[k]

    def expire(self, k, _s):
        pass


class TestAllow:
    def test_fail_open_without_redis(self):
        with patch("api.cache._get_client", return_value=None):
            assert allow("1.2.3.4", 5, 60) == (True, 0)

    def test_zero_limit_disables(self):
        # limit <= 0 short-circuits before even touching Redis
        assert allow("1.2.3.4", 0, 60) == (True, 0)

    def test_allows_up_to_limit_then_blocks(self):
        fake = FakeRedis()
        with patch("api.cache._get_client", return_value=fake):
            results = [allow("1.2.3.4", 3, 60) for _ in range(3)]
            assert all(ok for ok, _ in results)
            ok, retry_after = allow("1.2.3.4", 3, 60)  # 4th
        assert ok is False
        assert retry_after > 0

    def test_separate_keys_independent(self):
        fake = FakeRedis()
        with patch("api.cache._get_client", return_value=fake):
            assert allow("ip-a", 1, 60)[0] is True
            assert allow("ip-b", 1, 60)[0] is True   # different key, own bucket
            assert allow("ip-a", 1, 60)[0] is False  # ip-a now over


def _app():
    from fastapi import FastAPI
    from api.middleware import RateLimitMiddleware
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


class TestRateLimitMiddleware:
    def test_429_over_limit_with_envelope(self, monkeypatch):
        monkeypatch.setenv("RATE_LIMIT_PER_MIN", "3")
        from fastapi.testclient import TestClient
        fake = FakeRedis()
        with patch("api.cache._get_client", return_value=fake):
            client = TestClient(_app())
            codes = [client.get("/ping").status_code for _ in range(3)]
            blocked = client.get("/ping")
        assert codes == [200, 200, 200]
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "rate_limited"
        assert "retry-after" in {k.lower() for k in blocked.headers}

    def test_health_exempt(self, monkeypatch):
        monkeypatch.setenv("RATE_LIMIT_PER_MIN", "1")
        from fastapi.testclient import TestClient
        fake = FakeRedis()
        with patch("api.cache._get_client", return_value=fake):
            client = TestClient(_app())
            codes = [client.get("/health").status_code for _ in range(3)]
        assert codes == [200, 200, 200]  # never rate-limited

    def test_disabled_when_zero(self, monkeypatch):
        monkeypatch.setenv("RATE_LIMIT_PER_MIN", "0")
        from fastapi.testclient import TestClient
        # No Redis patch needed — limit 0 short-circuits before the limiter.
        client = TestClient(_app())
        codes = [client.get("/ping").status_code for _ in range(5)]
        assert codes == [200, 200, 200, 200, 200]
