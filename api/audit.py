"""
Best-effort audit recording for API routes (P011).

`record()` opens its own short transaction and inserts one audit row, swallowing
any failure — audit logging must NEVER break or roll back the user action it is
recording. It runs AFTER the main work has committed, on a fresh RLS-scoped
connection.
"""

from typing import Any

from core.logging import get_logger
from database.connection import get_conn
from database.repos import audit_repo

logger = get_logger(__name__)

# Re-export the event-type constants so routes import them from one place.
from database.repos.audit_repo import (  # noqa: E402,F401
    EVENT_AI_QUERY,
    EVENT_CONNECTION_LINKED,
    EVENT_CONNECTION_UNLINKED,
    EVENT_DATA_EXPORT,
    EVENT_LOGIN,
    EVENT_STATEMENT_DELETED,
    EVENT_STATEMENT_UPLOADED,
)


def record(user_id: str, event_type: str, metadata: dict[str, Any] | None = None) -> None:
    """Insert one audit event, best-effort. Never raises."""
    try:
        with get_conn(user_id) as conn:
            audit_repo.log_event(conn, user_id, event_type, metadata or {})
    except Exception as exc:  # pragma: no cover - defensive; audit must not break the action
        logger.warning("audit_log_failed", event_type=event_type, error=str(exc))
