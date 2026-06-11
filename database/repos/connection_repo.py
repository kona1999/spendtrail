"""
Connection repository — linked external accounts for the connector framework
(TC02, ADR 0002).

One row per user per linked provider (Splitwise, crypto wallet/exchange). The
credentials blob (OAuth tokens, read-only API keys) is encrypted at the APP
layer via `pipeline.crypto` before it touches the DB — `credentials_enc` only
ever holds Fernet ciphertext, and `get_credentials()` is the only path that
decrypts. Secret-less connectors (e.g. a public crypto address) pass
`credentials=None` and store NULL.

`_row_to_dict()` deliberately NEVER returns the credential material — list/get
endpoints expose connection metadata only.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text

from pipeline.crypto import decrypt_json, encrypt_json


VALID_STATUSES = {"active", "paused", "error", "pending_expiration", "revoked"}

# History-depth options surfaced in the UI (P009). 0 = "All" (no cap).
ALLOWED_LOOKBACK_DAYS = {0, 90, 180, 365}


def _validate(*, status: str | None = None, provider: str | None = None) -> None:
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Allowed: {sorted(VALID_STATUSES)}")
    if provider is not None and not str(provider).strip():
        raise ValueError("provider must be a non-empty string")


def _validate_lookback(days: int) -> None:
    if days not in ALLOWED_LOOKBACK_DAYS:
        raise ValueError(
            f"Invalid sync_lookback_days {days!r}. Allowed: {sorted(ALLOWED_LOOKBACK_DAYS)} "
            f"(0 = all history)."
        )


def _row_to_dict(row) -> dict[str, Any]:
    """Connection metadata only — never the decrypted credentials."""
    return {
        "id":             str(row.id),
        "provider":       row.provider,
        "display_name":   row.display_name or "",
        "status":         row.status,
        "has_credentials": row.credentials_enc is not None,
        "sync_cursor":    row.sync_cursor,
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
        "last_error":     row.last_error,
        "sync_lookback_days": row.sync_lookback_days,
        "created_at":     row.created_at.isoformat(),
        "updated_at":     row.updated_at.isoformat(),
    }


_SELECT_COLS = (
    "id, provider, display_name, status, credentials_enc, sync_cursor, "
    "last_synced_at, last_error, sync_lookback_days, created_at, updated_at, plaid_item_id"
)


def create_connection(
    conn,
    *,
    user_id: str,
    provider: str,
    display_name: str | None = None,
    credentials: dict | None = None,
    status: str = "active",
    plaid_item_id: str | None = None,
    sync_lookback_days: int = 90,
) -> dict:
    """
    Create a linked connection. `credentials` (if given) is JSON-serialized and
    encrypted before insert. Returns connection metadata (no credentials).
    """
    _validate(status=status, provider=provider)
    _validate_lookback(sync_lookback_days)
    new_id = str(uuid.uuid4())
    creds_enc = encrypt_json(credentials) if credentials is not None else None
    conn.execute(
        text(
            "INSERT INTO connections "
            "(id, user_id, provider, display_name, status, credentials_enc, "
            " plaid_item_id, sync_lookback_days) "
            "VALUES (:id, :uid, :prov, :dn, :st, :ce, :piid, :lb)"
        ),
        {"id": new_id, "uid": user_id, "prov": provider,
         "dn": display_name, "st": status, "ce": creds_enc, "piid": plaid_item_id,
         "lb": sync_lookback_days},
    )
    return get_connection(conn, user_id, new_id)


def list_connections(conn, user_id: str, provider: str | None = None) -> list[dict]:
    params: dict[str, Any] = {"uid": user_id}
    sql = f"SELECT {_SELECT_COLS} FROM connections WHERE user_id = :uid"
    if provider is not None:
        sql += " AND provider = :prov"
        params["prov"] = provider
    sql += " ORDER BY provider, created_at"
    rows = conn.execute(text(sql), params).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_connection(conn, user_id: str, connection_id: str) -> dict | None:
    row = conn.execute(
        text(f"SELECT {_SELECT_COLS} FROM connections "
             f"WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": connection_id},
    ).fetchone()
    return _row_to_dict(row) if row else None


def get_credentials(conn, user_id: str, connection_id: str) -> dict | None:
    """
    Decrypt and return the stored credentials dict. Returns None for secret-less
    connections. The ONLY path that exposes credential material — callers should
    hold the result briefly and never log or return it to clients.
    """
    row = conn.execute(
        text("SELECT credentials_enc FROM connections "
             "WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": connection_id},
    ).fetchone()
    if row is None:
        raise KeyError(f"connection {connection_id!r} not found for user")
    if row.credentials_enc is None:
        return None
    return decrypt_json(row.credentials_enc)


def update_credentials(conn, user_id: str, connection_id: str, credentials: dict | None) -> bool:
    """Replace the stored credentials (e.g. OAuth token refresh). None clears them."""
    creds_enc = encrypt_json(credentials) if credentials is not None else None
    result = conn.execute(
        text("UPDATE connections SET credentials_enc = :ce, updated_at = now() "
             "WHERE user_id = :uid AND id = :id"),
        {"ce": creds_enc, "uid": user_id, "id": connection_id},
    )
    return result.rowcount > 0


def update_sync_state(
    conn,
    user_id: str,
    connection_id: str,
    *,
    cursor: str | None = None,
    last_synced_at: datetime | None = None,
    status: str | None = None,
    last_error: str | None = "",
) -> bool:
    """
    Record the outcome of a sync. `cursor` advances the watermark; `last_error`
    defaults to "" meaning "clear it" — pass a message to record a failure, or
    pass None to leave the existing value untouched.
    """
    _validate(status=status)
    sets: list[str] = ["updated_at = now()"]
    params: dict[str, Any] = {"uid": user_id, "id": connection_id}
    if cursor is not None:
        sets.append("sync_cursor = :cur")
        params["cur"] = cursor
    if last_synced_at is not None:
        sets.append("last_synced_at = :ls")
        params["ls"] = last_synced_at
    if status is not None:
        sets.append("status = :st")
        params["st"] = status
    # last_error: "" (default) → clear it on success; a message → record failure;
    # None → leave the existing value untouched.
    if last_error == "":
        sets.append("last_error = NULL")
    elif last_error is not None:
        sets.append("last_error = :err")
        params["err"] = last_error
    result = conn.execute(
        text(f"UPDATE connections SET {', '.join(sets)} "
             f"WHERE user_id = :uid AND id = :id"),
        params,
    )
    return result.rowcount > 0


def set_status(conn, user_id: str, connection_id: str, status: str) -> bool:
    _validate(status=status)
    result = conn.execute(
        text("UPDATE connections SET status = :st, updated_at = now() "
             "WHERE user_id = :uid AND id = :id"),
        {"st": status, "uid": user_id, "id": connection_id},
    )
    return result.rowcount > 0


def update_lookback_days(conn, user_id: str, connection_id: str, days: int) -> bool:
    """Update a connection's history-depth cap (P009). Returns True if a row changed."""
    _validate_lookback(days)
    result = conn.execute(
        text("UPDATE connections SET sync_lookback_days = :lb, updated_at = now() "
             "WHERE user_id = :uid AND id = :id"),
        {"lb": days, "uid": user_id, "id": connection_id},
    )
    return result.rowcount > 0


def list_due_user_ids(conn, statuses: tuple[str, ...] = ("active",)) -> list[str]:
    """
    Distinct user_ids that own at least one connection in `statuses`, for the
    global scheduled sweep. The runtime app role is NOBYPASSRLS, so a plain
    SELECT here (no app.user_id set) returns nothing — instead we call the
    SECURITY DEFINER `connector_due_user_ids` (migration 014), which enumerates
    owners across users without exposing row data. The per-user sync that
    follows re-enters with RLS via get_conn(user_id).
    """
    rows = conn.execute(
        text("SELECT * FROM connector_due_user_ids(CAST(:st AS text[]))"),
        {"st": list(statuses)},
    ).fetchall()
    return [str(r[0]) for r in rows]


def set_plaid_item_id(conn, user_id: str, connection_id: str, plaid_item_id: str) -> bool:
    """Store the Plaid item_id for webhook lookups (unencrypted — not a secret)."""
    result = conn.execute(
        text("UPDATE connections SET plaid_item_id = :piid, updated_at = now() "
             "WHERE user_id = :uid AND id = :id"),
        {"piid": plaid_item_id, "uid": user_id, "id": connection_id},
    )
    return result.rowcount > 0


def find_by_plaid_item_id(conn, item_id: str) -> tuple[str, str] | None:
    """
    Return (user_id, connection_id) for the given Plaid item_id, or None.
    Used by the webhook handler which has no user context — runs on a pipeline
    connection (NOBYPASSRLS) and queries the unencrypted plaid_item_id column.
    """
    row = conn.execute(
        text("SELECT user_id, id FROM connections WHERE plaid_item_id = :piid LIMIT 1"),
        {"piid": item_id},
    ).fetchone()
    return (str(row.user_id), str(row.id)) if row else None


def delete_connection(conn, user_id: str, connection_id: str) -> bool:
    """
    Delete a connection. Its connector-sourced transactions cascade away via the
    `connection_id` FK (ON DELETE CASCADE) — the unlink/revocation path (T011).
    """
    result = conn.execute(
        text("DELETE FROM connections WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": connection_id},
    )
    return result.rowcount > 0
