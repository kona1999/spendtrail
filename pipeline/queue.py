"""
RQ (Redis Queue) wiring for async ingestion (Phase 1).

Mirrors the graceful-degradation contract of api/cache.py: if INGEST_ASYNC is
off, REDIS_URL is unset, or Redis is unreachable, `is_async_enabled()` returns
False and `get_queue()` returns None — so POST /ingest falls back to running the
pipeline inline (today's behaviour). Nothing here is imported by the request path
except through these guarded helpers.

The RQ connection is RAW (no decode_responses) because RQ stores pickled job
payloads — distinct from the decode_responses=True client used by api/cache.py.
"""

import logging
import os

logger = logging.getLogger("spendtrail.queue")

_REDIS_URL = os.getenv("REDIS_URL", "")
QUEUE_NAME = "ingest"
# PDF parsing + Gold refresh can take a while; generous ceiling before RQ kills it.
JOB_TIMEOUT = int(os.getenv("INGEST_JOB_TIMEOUT", "900"))      # 15 min
RESULT_TTL = int(os.getenv("INGEST_RESULT_TTL", "86400"))     # keep results 24h
JOB_MAX_RETRIES = int(os.getenv("INGEST_JOB_RETRIES", "2"))

# Fully-qualified path so the API process enqueues by name without importing the
# worker module (avoids pulling pipeline internals / circular imports into the API).
_JOB_FUNC = "pipeline.ingest_worker.process_ingest_job"

_connection = None  # cached raw redis.Redis


def _async_flag() -> bool:
    return os.getenv("INGEST_ASYNC", "false").strip().lower() in {"1", "true", "yes", "on"}


def _get_connection():
    """Return a shared raw Redis connection, or None if unavailable/disabled."""
    global _connection
    if _connection is not None:
        return _connection
    if not _async_flag() or not _REDIS_URL:
        return None
    try:
        import redis  # optional dependency

        conn = redis.Redis.from_url(_REDIS_URL, socket_connect_timeout=2)
        conn.ping()
        _connection = conn
        logger.info("ingest queue connected", extra={"url": _REDIS_URL.split("@")[-1]})
    except Exception as exc:
        logger.warning("ingest queue unavailable — async ingestion disabled: %s", exc)
        _connection = None
    return _connection


def is_async_enabled() -> bool:
    """True only when async ingestion is opted-in AND Redis is reachable."""
    return _get_connection() is not None


def get_queue():
    """Return the RQ Queue, or None when async ingestion is unavailable."""
    conn = _get_connection()
    if conn is None:
        return None
    try:
        from rq import Queue  # optional dependency

        return Queue(QUEUE_NAME, connection=conn)
    except Exception as exc:
        logger.warning("could not build RQ queue: %s", exc)
        return None


def enqueue_ingest(job_id: str, user_id: str):
    """
    Enqueue process_ingest_job(job_id, user_id). Returns the RQ job id, or None if
    the queue is unavailable (caller should then run the pipeline inline).
    """
    queue = get_queue()
    if queue is None:
        return None
    from rq import Retry

    rq_job = queue.enqueue(
        _JOB_FUNC,
        job_id,
        user_id,
        job_timeout=JOB_TIMEOUT,
        result_ttl=RESULT_TTL,
        retry=Retry(max=JOB_MAX_RETRIES),
    )
    return rq_job.id
