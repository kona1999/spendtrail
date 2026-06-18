"""
Global request rate limiting (Phase 2).

Fixed-window per-key limiter backed by the shared Redis client (api/cache.py).
**Fails OPEN**: if Redis isn't configured/reachable, `allow()` returns (True, 0)
so the app keeps serving — this in-app limiter is a backstop, not a hard
dependency. A real edge WAF (Azure Front Door) is the primary control; see
docs/EDGE_AND_OBSERVABILITY.md.
"""

import logging
import time

logger = logging.getLogger("spendtrail.ratelimit")

_KEY_PREFIX = "spendtrail:rl"


def allow(key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
    """
    Return (allowed, retry_after_seconds). Fixed-window: INCR a per-(key, window)
    counter and EXPIRE it. Fails open on any error or when Redis is unavailable.
    """
    if limit <= 0:
        return True, 0

    from api.cache import _get_client  # reuse the shared cache client

    client = _get_client()
    if client is None:
        return True, 0
    try:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        redis_key = f"{_KEY_PREFIX}:{key}:{window_start}"
        count = client.incr(redis_key)
        if count == 1:
            client.expire(redis_key, window_seconds)
        if count > limit:
            return False, max(window_start + window_seconds - now, 1)
        return True, 0
    except Exception as exc:
        logger.debug("rate limit check failed (fail-open): %s", exc)
        return True, 0
