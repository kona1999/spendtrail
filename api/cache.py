"""
Redis cache helpers for the Gold layer.

Design:
  - One cache entry per (user_id, view) — stores the *full* unfiltered record
    list as JSON so month filtering can be applied in Python after cache read.
  - TTL: 30 minutes (REDIS_GOLD_TTL env override in seconds).
  - Graceful degradation: if REDIS_URL is not set or Redis is unreachable,
    every call is a no-op and the caller falls through to the database.
  - Keys: spendtrail:gold:{user_id}:{view}
  - Invalidation: delete all gold keys for a user on ingest / delete.
"""

import json
import logging
import os
from typing import Any

logger = logging.getLogger("spendtrail.cache")

_REDIS_URL = os.getenv("REDIS_URL", "")
_TTL = int(os.getenv("REDIS_GOLD_TTL", "1800"))  # 30 min default
_KEY_PREFIX = "spendtrail:gold"

_client = None


def _get_client():
    """Return a shared Redis client, or None if Redis is not configured."""
    global _client
    if _client is not None:
        return _client
    if not _REDIS_URL:
        return None
    try:
        import redis  # optional dependency

        _client = redis.from_url(_REDIS_URL, decode_responses=True, socket_connect_timeout=2)
        _client.ping()
        logger.info("Redis cache connected", extra={"url": _REDIS_URL.split("@")[-1]})
    except Exception as exc:
        logger.warning("Redis unavailable — caching disabled: %s", exc)
        _client = None
    return _client


def _key(user_id: str, view: str) -> str:
    return f"{_KEY_PREFIX}:{user_id}:{view}"


def get_gold(user_id: str, view: str) -> list[dict[str, Any]] | None:
    """Return cached records for (user_id, view), or None on miss / error."""
    client = _get_client()
    if client is None:
        return None
    try:
        raw = client.get(_key(user_id, view))
        if raw is None:
            return None
        return json.loads(raw)
    except Exception as exc:
        logger.debug("Cache get error: %s", exc)
        return None


def set_gold(user_id: str, view: str, records: list[dict[str, Any]]) -> None:
    """Store records in the cache with the configured TTL."""
    client = _get_client()
    if client is None:
        return
    try:
        client.setex(_key(user_id, view), _TTL, json.dumps(records))
    except Exception as exc:
        logger.debug("Cache set error: %s", exc)


def invalidate_user(user_id: str) -> int:
    """Delete all gold cache entries for user_id. Returns number of keys deleted."""
    client = _get_client()
    if client is None:
        return 0
    try:
        pattern = f"{_KEY_PREFIX}:{user_id}:*"
        keys = list(client.scan_iter(pattern))
        if keys:
            return client.delete(*keys)
        return 0
    except Exception as exc:
        logger.debug("Cache invalidate error: %s", exc)
        return 0
