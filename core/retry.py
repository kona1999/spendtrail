"""
Retry decorators for transient infrastructure failures.

Two ready-made decorators built on tenacity:

  retry_azure  — wraps Azure Blob ops (connection drops, transient 5xx, throttles).
                 Skipped for auth / 404 / bad-request errors — those are caller bugs.

  retry_db     — wraps DB writes (connection drops, deadlocks, SERIALIZABLE
                 serialization failures). The whole transaction must restart,
                 so apply this to a function that opens its own connection.

Both share an exponential backoff (0.5s → 1s → 2s → 4s, capped at 8s), max 5
attempts. Each retry is logged with `event="retry"` plus the operation name,
attempt number, and exception class — so the structured logging set up in
T027 surfaces retry storms in Sentry breadcrumbs and dashboards.
"""

import logging
from typing import Callable

from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from core.logging import get_logger


_log = get_logger("core.retry")


def _log_retry(retry_state: RetryCallState) -> None:
    fn = retry_state.fn
    fn_name = f"{fn.__module__}.{fn.__qualname__}" if fn else "<unknown>"
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    _log.warning(
        "retry",
        operation=fn_name,
        attempt=retry_state.attempt_number,
        next_sleep_s=round(retry_state.next_action.sleep, 2) if retry_state.next_action else None,
        error=str(exc) if exc else None,
        error_type=type(exc).__name__ if exc else None,
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Azure
# ─────────────────────────────────────────────────────────────────────────────
def _is_retryable_azure(exc: BaseException) -> bool:
    """True if the Azure exception looks transient (network / throttle / 5xx)."""
    # Network-level errors are always retryable
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True

    # Lazy import so test environments without azure-storage-blob still load this module
    try:
        from azure.core.exceptions import (
            HttpResponseError,
            ServiceRequestError,
            ServiceResponseError,
        )
    except ImportError:
        return False

    if isinstance(exc, (ServiceRequestError, ServiceResponseError)):
        return True
    if isinstance(exc, HttpResponseError):
        # 408 timeout, 429 throttle, 500/502/503/504 transient server errors
        status = getattr(exc, "status_code", None)
        return status in {408, 429, 500, 502, 503, 504}
    return False


retry_azure = retry(
    retry=retry_if_exception(_is_retryable_azure),
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=0.5, max=8.0),
    before_sleep=_log_retry,
    reraise=True,
)


# ─────────────────────────────────────────────────────────────────────────────
#  Database (SQLAlchemy / psycopg2)
# ─────────────────────────────────────────────────────────────────────────────
# Postgres SQLSTATEs that indicate a transient failure worth retrying.
# 40001 = serialization_failure (SERIALIZABLE conflict — retry whole txn)
# 40P01 = deadlock_detected
# 08000–08007 = connection_exception family
_RETRYABLE_PG_CODES = {
    "40001", "40P01",
    "08000", "08003", "08006", "08001", "08004", "08007",
}


def _is_retryable_db(exc: BaseException) -> bool:
    """True if the DB exception is transient (deadlock, serialization, conn loss)."""
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    try:
        from sqlalchemy.exc import DBAPIError, OperationalError
    except ImportError:
        return False

    # OperationalError covers connection drops / broken pipes
    if isinstance(exc, OperationalError):
        return True

    if isinstance(exc, DBAPIError):
        # The driver exposes the SQLSTATE on orig.pgcode for psycopg2
        pgcode = getattr(getattr(exc, "orig", None), "pgcode", None)
        if pgcode in _RETRYABLE_PG_CODES:
            return True
        # is_disconnect is set by SQLAlchemy for hard connection failures
        if getattr(exc, "connection_invalidated", False):
            return True
    return False


retry_db = retry(
    retry=retry_if_exception(_is_retryable_db),
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=0.5, max=8.0),
    before_sleep=_log_retry,
    reraise=True,
)
