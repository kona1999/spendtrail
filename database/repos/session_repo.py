"""
Session repository — replaces file-based sessions.json operations.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

SESSION_TTL_HOURS  = 24 * 7   # absolute expiry: 7 days
IDLE_TIMEOUT_SECS  = 5 * 60   # idle timeout: 5 minutes


def create(conn, user: dict) -> str:
    """Create a new session for user. Returns the token string."""
    token = secrets.token_urlsafe(32)
    now   = datetime.now(timezone.utc)
    conn.execute(
        text(
            "INSERT INTO sessions (token, user_id, user_snapshot, expires_at, last_active) "
            "VALUES (:token, :uid, CAST(:snapshot AS jsonb), :exp, :la)"
        ),
        {
            "token":    token,
            "uid":      user["id"],
            "snapshot": json.dumps(user),
            "exp":      now + timedelta(hours=SESSION_TTL_HOURS),
            "la":       now,
        },
    )
    return token


def validate(conn, token: str) -> dict | None:
    """
    Return the user dict if token is valid, non-expired, and not idle.
    Deletes and returns None otherwise.
    """
    if not token:
        return None
    row = conn.execute(
        text("SELECT user_snapshot, expires_at, last_active FROM sessions WHERE token = :t"),
        {"t": token},
    ).fetchone()
    if not row:
        return None

    now = datetime.now(timezone.utc)

    if row.expires_at.replace(tzinfo=timezone.utc) <= now:
        _delete(conn, token)
        return None

    last_active = row.last_active.replace(tzinfo=timezone.utc)
    if (now - last_active).total_seconds() > IDLE_TIMEOUT_SECS:
        _delete(conn, token)
        return None

    return row.user_snapshot if isinstance(row.user_snapshot, dict) else json.loads(row.user_snapshot)


def refresh(conn, token: str) -> None:
    """Update last_active — call on every authenticated page load."""
    if not token:
        return
    conn.execute(
        text("UPDATE sessions SET last_active = now() WHERE token = :t"),
        {"t": token},
    )


def delete(conn, token: str) -> None:
    """Invalidate a token on sign-out."""
    if not token:
        return
    _delete(conn, token)


def _delete(conn, token: str) -> None:
    conn.execute(text("DELETE FROM sessions WHERE token = :t"), {"t": token})


def purge_expired(conn) -> int:
    """Remove sessions that have expired absolutely or by idle timeout. Returns count deleted."""
    result = conn.execute(
        text(
            "DELETE FROM sessions "
            "WHERE expires_at <= now() "
            "   OR last_active <= now() - make_interval(secs => :idle)"
        ),
        {"idle": IDLE_TIMEOUT_SECS},
    )
    return result.rowcount
