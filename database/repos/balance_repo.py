"""
Connection balance repository — net-worth ledger lines from balance-shaped
connectors (TC05, ADR 0002 D6).

A connector reports a full snapshot of holdings each sync, so the write path is
**replace-all per connection** (`replace_connection_balances`): delete the
connection's existing rows, insert the fresh set, in one transaction. This keeps
the table as current value (a holding that disappears upstream vanishes here too)
rather than accumulating history.
"""

import uuid
from typing import Any

from sqlalchemy import text


VALID_KINDS = {"asset", "liability"}


def replace_connection_balances(
    conn,
    user_id: str,
    connection_id: str,
    balances: list[dict],
) -> int:
    """
    Atomically replace all stored balances for one connection with `balances`.

    Each balance dict: external_id, label, amount (>=0), kind ('asset'|'liability'),
    and optional currency / as_of. Returns the number of rows written.
    """
    conn.execute(
        text("DELETE FROM connection_balances WHERE user_id = :uid AND connection_id = :cid"),
        {"uid": user_id, "cid": connection_id},
    )
    written = 0
    for b in balances:
        kind = str(b["kind"])
        if kind not in VALID_KINDS:
            raise ValueError(f"Invalid balance kind '{kind}'. Allowed: {sorted(VALID_KINDS)}")
        amount = float(b["amount"])
        if amount < 0:
            raise ValueError("balance amount must be non-negative")
        conn.execute(
            text(
                "INSERT INTO connection_balances "
                "(id, user_id, connection_id, external_id, label, amount, kind, currency, as_of) "
                "VALUES (:id, :uid, :cid, :ext, :label, :amount, :kind, :cur, :asof)"
            ),
            {
                "id":     str(uuid.uuid4()),
                "uid":    user_id,
                "cid":    connection_id,
                "ext":    str(b["external_id"]),
                "label":  str(b["label"]),
                "amount": round(amount, 2),
                "kind":   kind,
                "cur":    b.get("currency", "USD"),
                "asof":   b.get("as_of"),
            },
        )
        written += 1
    return written


def list_balances(conn, user_id: str) -> list[dict[str, Any]]:
    """All connection balances for the user, for net-worth aggregation."""
    rows = conn.execute(
        text(
            "SELECT cb.external_id, cb.label, cb.amount, cb.kind, cb.currency, cb.as_of, "
            "       c.provider, c.display_name "
            "FROM connection_balances cb "
            "JOIN connections c ON c.id = cb.connection_id "
            "WHERE cb.user_id = :uid "
            "ORDER BY cb.amount DESC"
        ),
        {"uid": user_id},
    ).fetchall()
    return [
        {
            "external_id": r.external_id,
            "label":       r.label,
            "amount":      float(r.amount),
            "kind":        r.kind,
            "currency":    r.currency,
            "as_of":       r.as_of.isoformat() if r.as_of else None,
            "provider":    r.provider,
            "display_name": r.display_name or "",
        }
        for r in rows
    ]


def delete_for_connection(conn, user_id: str, connection_id: str) -> int:
    """Remove a connection's balances (used on unlink before the cascade also clears them)."""
    result = conn.execute(
        text("DELETE FROM connection_balances WHERE user_id = :uid AND connection_id = :cid"),
        {"uid": user_id, "cid": connection_id},
    )
    return result.rowcount
