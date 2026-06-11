"""
Audit-event repository — append-only record of sensitive data access (P011).

`log_event` inserts one row; `list_events`/`count_events` read the caller's own
history. The table is append-only at the DB-grant level (migration 019): the
runtime role has no UPDATE/DELETE. Callers pass an RLS-scoped connection
(get_conn(user_id)) so the insert's WITH CHECK and the reads' filter both bind
to the active user.

Metadata is a SMALL JSONB blob — counts, ids, provider names, ip. It must never
carry transaction descriptions/amounts, AI prompt/reply text, or credentials.
"""

import json
from typing import Any

from sqlalchemy import text


# Event types (closed set — keep in sync with the instrumentation call sites).
EVENT_LOGIN = "LOGIN"
EVENT_DATA_EXPORT = "DATA_EXPORT"
EVENT_AI_QUERY = "AI_QUERY"
EVENT_CONNECTION_LINKED = "CONNECTION_LINKED"
EVENT_CONNECTION_UNLINKED = "CONNECTION_UNLINKED"
EVENT_STATEMENT_UPLOADED = "STATEMENT_UPLOADED"
EVENT_STATEMENT_DELETED = "STATEMENT_DELETED"

_USER_FILTER = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"


def log_event(conn, user_id: str, event_type: str, metadata: dict[str, Any] | None = None) -> None:
    """Append one audit row. `conn` must be RLS-scoped to `user_id`."""
    conn.execute(
        text(
            "INSERT INTO audit_events (user_id, event_type, metadata) "
            "VALUES (:uid, :et, CAST(:md AS jsonb))"
        ),
        {"uid": user_id, "et": event_type, "md": json.dumps(metadata or {})},
    )


def list_events(conn, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """Most-recent-first page of the caller's own audit events."""
    rows = conn.execute(
        text(
            "SELECT id, event_type, metadata, created_at FROM audit_events "
            f"WHERE {_USER_FILTER} "
            "ORDER BY created_at DESC LIMIT :lim OFFSET :off"
        ),
        {"lim": limit, "off": offset},
    ).fetchall()
    return [
        {
            "id":         str(r.id),
            "event_type": r.event_type,
            "metadata":   r.metadata or {},
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


def count_events(conn, user_id: str) -> int:
    """Total audit events for the caller (for pagination)."""
    return int(
        conn.execute(
            text(f"SELECT COUNT(*) FROM audit_events WHERE {_USER_FILTER}")
        ).scalar()
        or 0
    )
