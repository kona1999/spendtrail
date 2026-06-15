"""
Notification repository — records, reads, and marks delivered alerts.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import text


def already_sent_today(conn, user_id: str, dedup_key: str) -> bool:
    """True when a notification with this dedup_key was already created today for user."""
    row = conn.execute(
        text(
            "SELECT 1 FROM notifications "
            "WHERE user_id = :uid AND dedup_key = :key "
            # UTC day, matching the notifications_dedup_day unique index.
            "  AND (created_at AT TIME ZONE 'UTC')::date = (now() AT TIME ZONE 'UTC')::date "
            "LIMIT 1"
        ),
        {"uid": user_id, "key": dedup_key},
    ).fetchone()
    return row is not None


def record(
    conn,
    user_id: str,
    ntype: str,
    payload: dict[str, Any],
    dedup_key: str,
    sent: bool = False,
    channel: str = "email",
) -> dict[str, Any]:
    """Insert a notification row; returns the stored row."""
    row = conn.execute(
        text(
            "INSERT INTO notifications "
            "  (user_id, type, channel, payload, dedup_key, sent_at) "
            "VALUES (:uid, :type, :ch, :payload::jsonb, :key, "
            "        CASE WHEN :sent THEN now() ELSE NULL END) "
            "RETURNING id, type, channel, payload, dedup_key, sent_at, read_at, created_at"
        ),
        {
            "uid":     user_id,
            "type":    ntype,
            "ch":      channel,
            "payload": json.dumps(payload),
            "key":     dedup_key,
            "sent":    sent,
        },
    ).fetchone()
    return _to_dict(row)


def list_notifications(
    conn,
    user_id: str,
    *,
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    where = "WHERE user_id = :uid"
    if unread_only:
        where += " AND read_at IS NULL"
    rows = conn.execute(
        text(
            f"SELECT id, type, channel, payload, dedup_key, sent_at, read_at, created_at "
            f"FROM notifications {where} "
            f"ORDER BY created_at DESC LIMIT :lim OFFSET :off"
        ),
        {"uid": user_id, "lim": limit, "off": offset},
    ).fetchall()
    return [_to_dict(r) for r in rows]


def count_unread(conn, user_id: str) -> int:
    row = conn.execute(
        text(
            "SELECT COUNT(*)::int FROM notifications "
            "WHERE user_id = :uid AND read_at IS NULL"
        ),
        {"uid": user_id},
    ).fetchone()
    return int(row[0]) if row else 0


def mark_read(conn, user_id: str, notification_ids: list[str]) -> int:
    """Mark the given notification IDs as read. Returns count updated."""
    if not notification_ids:
        return 0
    result = conn.execute(
        text(
            "UPDATE notifications SET read_at = now() "
            "WHERE user_id = :uid AND id = ANY(:ids::uuid[]) AND read_at IS NULL"
        ),
        {"uid": user_id, "ids": notification_ids},
    )
    return result.rowcount


def mark_all_read(conn, user_id: str) -> int:
    result = conn.execute(
        text(
            "UPDATE notifications SET read_at = now() "
            "WHERE user_id = :uid AND read_at IS NULL"
        ),
        {"uid": user_id},
    )
    return result.rowcount


def _to_dict(row) -> dict[str, Any]:
    return {
        "id":         str(row.id),
        "type":       row.type,
        "channel":    row.channel,
        "payload":    row.payload if isinstance(row.payload, dict) else json.loads(row.payload or "{}"),
        "dedup_key":  row.dedup_key,
        "sent_at":    row.sent_at.isoformat() if row.sent_at else None,
        "read_at":    row.read_at.isoformat() if row.read_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
