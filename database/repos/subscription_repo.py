"""
Subscription repository — user-managed recurring bills (T019).

Distinct from pipeline/analytics.detect_recurring_expenses(): that one is
a read-only heuristic over transaction history. This one is the persistent
ledger where the user confirms / adds / cancels their actual subscriptions.

Monthly-cost normalization
--------------------------
amount × cycle_to_monthly_factor:
    weekly    → ×52/12  ≈ 4.333
    monthly   → ×1
    quarterly → ÷3
    yearly    → ÷12
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import text


VALID_CYCLES   = {"weekly", "monthly", "quarterly", "yearly"}
VALID_STATUSES = {"active", "paused", "cancelled"}

# Multiplier to convert one billing period's amount into monthly equivalent
_MONTHLY_FACTOR = {
    "weekly":    52.0 / 12.0,
    "monthly":   1.0,
    "quarterly": 1.0 / 3.0,
    "yearly":    1.0 / 12.0,
}


def cycle_to_monthly(amount: float, billing_cycle: str) -> float:
    """Return the monthly-equivalent cost of an amount billed at `billing_cycle`."""
    factor = _MONTHLY_FACTOR.get(billing_cycle, 1.0)
    return round(float(amount) * factor, 2)


def _validate(
    *,
    billing_cycle: str | None = None,
    status: str | None = None,
    amount: float | None = None,
) -> None:
    if billing_cycle is not None and billing_cycle not in VALID_CYCLES:
        raise ValueError(f"Invalid billing_cycle '{billing_cycle}'. Allowed: {sorted(VALID_CYCLES)}")
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Allowed: {sorted(VALID_STATUSES)}")
    if amount is not None and float(amount) < 0:
        raise ValueError("amount must be non-negative")


def _row_to_dict(row) -> dict[str, Any]:
    monthly_equiv = cycle_to_monthly(float(row.amount), row.billing_cycle)
    return {
        "id":             str(row.id),
        "name":           row.name,
        "merchant":       row.merchant or "",
        "amount":         float(row.amount),
        "billing_cycle":  row.billing_cycle,
        "monthly_cost":   monthly_equiv,
        "next_due_date":  row.next_due_date.isoformat() if row.next_due_date else None,
        "category":       row.category or "",
        "status":         row.status,
        "notes":          row.notes or "",
        "created_at":     row.created_at.isoformat(),
        "updated_at":     row.updated_at.isoformat(),
    }


def create_subscription(
    conn,
    *,
    user_id: str,
    name: str,
    merchant: str | None = None,
    amount: float = 0.0,
    billing_cycle: str = "monthly",
    next_due_date: date | str | None = None,
    category: str | None = None,
    status: str = "active",
    notes: str | None = None,
) -> dict:
    _validate(billing_cycle=billing_cycle, status=status, amount=amount)
    new_id = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO subscriptions "
            "(id, user_id, name, merchant, amount, billing_cycle, "
            " next_due_date, category, status, notes) "
            "VALUES (:id, :uid, :name, :m, :amt, :cy, :due, :cat, :st, :nt)"
        ),
        {
            "id":   new_id,
            "uid":  user_id,
            "name": name,
            "m":    merchant,
            "amt":  round(float(amount), 2),
            "cy":   billing_cycle,
            "due":  next_due_date,
            "cat":  category,
            "st":   status,
            "nt":   notes,
        },
    )
    return get_subscription(conn, user_id, new_id)


def list_subscriptions(conn, user_id: str, status: str | None = None) -> list[dict]:
    """List subscriptions, optionally filtered by status."""
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid status filter '{status}'")
    params: dict[str, Any] = {"uid": user_id}
    sql = (
        "SELECT id, name, merchant, amount, billing_cycle, next_due_date, "
        "       category, status, notes, created_at, updated_at "
        "FROM subscriptions WHERE user_id = :uid"
    )
    if status is not None:
        sql += " AND status = :st"
        params["st"] = status
    sql += " ORDER BY status, COALESCE(next_due_date, created_at::date), name"
    rows = conn.execute(text(sql), params).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_subscription(conn, user_id: str, subscription_id: str) -> dict | None:
    row = conn.execute(
        text(
            "SELECT id, name, merchant, amount, billing_cycle, next_due_date, "
            "       category, status, notes, created_at, updated_at "
            "FROM subscriptions WHERE user_id = :uid AND id = :id"
        ),
        {"uid": user_id, "id": subscription_id},
    ).fetchone()
    return _row_to_dict(row) if row else None


def update_subscription(
    conn,
    user_id: str,
    subscription_id: str,
    *,
    name: str | None = None,
    merchant: str | None = None,
    amount: float | None = None,
    billing_cycle: str | None = None,
    next_due_date: date | str | None = None,
    category: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict | None:
    _validate(billing_cycle=billing_cycle, status=status, amount=amount)
    sets: list[str] = []
    params: dict[str, Any] = {"uid": user_id, "id": subscription_id}
    field_map = {
        "name":          ("name", name),
        "merchant":      ("m",    merchant),
        "amount":        ("amt",  round(float(amount), 2) if amount is not None else None),
        "billing_cycle": ("cy",   billing_cycle),
        "next_due_date": ("due",  next_due_date),
        "category":      ("cat",  category),
        "status":        ("st",   status),
        "notes":         ("nt",   notes),
    }
    for col, (key, value) in field_map.items():
        if value is not None:
            sets.append(f"{col} = :{key}")
            params[key] = value

    if not sets:
        return get_subscription(conn, user_id, subscription_id)

    sets.append("updated_at = now()")
    result = conn.execute(
        text(f"UPDATE subscriptions SET {', '.join(sets)} "
             f"WHERE user_id = :uid AND id = :id"),
        params,
    )
    if result.rowcount == 0:
        return None
    return get_subscription(conn, user_id, subscription_id)


def delete_subscription(conn, user_id: str, subscription_id: str) -> bool:
    result = conn.execute(
        text("DELETE FROM subscriptions WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": subscription_id},
    )
    return result.rowcount > 0


def total_monthly_cost(conn, user_id: str, status: str = "active") -> float:
    """
    Sum of monthly-equivalent cost across subscriptions of the given status.
    Default 'active' so paused/cancelled don't inflate the figure.
    """
    rows = conn.execute(
        text(
            "SELECT amount, billing_cycle FROM subscriptions "
            "WHERE user_id = :uid AND status = :st"
        ),
        {"uid": user_id, "st": status},
    ).fetchall()
    total = sum(cycle_to_monthly(float(r.amount), r.billing_cycle) for r in rows)
    return round(total, 2)


def active_count(conn, user_id: str) -> int:
    row = conn.execute(
        text(
            "SELECT COUNT(*)::int AS n FROM subscriptions "
            "WHERE user_id = :uid AND status = 'active'"
        ),
        {"uid": user_id},
    ).fetchone()
    return int(row.n) if row else 0
