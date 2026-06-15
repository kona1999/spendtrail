"""
Transaction splits repository (I008).

A transaction can be split into N lines, each with its own amount/category.
All splits for a transaction are replaced atomically: PUT = delete-all + insert-new.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text


def list_splits(conn, transaction_id: str) -> list[dict[str, Any]]:
    """Return all splits for the given transaction, ordered by amount desc."""
    rows = conn.execute(
        text(
            "SELECT id, transaction_id, amount, category, sub_category, note, created_at "
            "FROM transaction_splits WHERE transaction_id = :txn_id "
            "ORDER BY amount DESC"
        ),
        {"txn_id": transaction_id},
    ).fetchall()
    return [_to_dict(r) for r in rows]


def replace_splits(
    conn,
    user_id: str,
    transaction_id: str,
    splits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Atomically replace all splits for a transaction.
    `splits` is a list of {amount, category, sub_category?, note?}.
    Pass an empty list to remove all splits (restore the parent row to analytics).
    Returns the newly created split rows.
    """
    # Delete existing splits (RLS ensures user_id scope)
    conn.execute(
        text("DELETE FROM transaction_splits WHERE transaction_id = :txn_id"),
        {"txn_id": transaction_id},
    )
    if not splits:
        return []

    inserted = []
    for s in splits:
        row = conn.execute(
            text(
                "INSERT INTO transaction_splits "
                "  (id, transaction_id, user_id, amount, category, sub_category, note) "
                "VALUES (:id, :txn_id, :uid, :amt, :cat, :sub, :note) "
                "RETURNING id, transaction_id, amount, category, sub_category, note, created_at"
            ),
            {
                "id":     str(uuid.uuid4()),
                "txn_id": transaction_id,
                "uid":    user_id,
                "amt":    float(s["amount"]),
                "cat":    s.get("category", "Misc"),
                "sub":    s.get("sub_category", ""),
                "note":   s.get("note", ""),
            },
        ).fetchone()
        inserted.append(_to_dict(row))
    return inserted


def has_splits(conn, transaction_id: str) -> bool:
    """True when the transaction has at least one split row."""
    row = conn.execute(
        text(
            "SELECT 1 FROM transaction_splits WHERE transaction_id = :txn_id LIMIT 1"
        ),
        {"txn_id": transaction_id},
    ).fetchone()
    return row is not None


def _to_dict(row) -> dict[str, Any]:
    return {
        "id":             str(row.id),
        "transaction_id": str(row.transaction_id),
        "amount":         float(row.amount),
        "category":       row.category,
        "sub_category":   row.sub_category,
        "note":           row.note,
        "created_at":     row.created_at.isoformat() if row.created_at else None,
    }
