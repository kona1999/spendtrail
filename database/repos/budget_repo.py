"""
Budget repository — replaces shared config/budgets.yaml with per-user DB rows.
Fixes the multi-user isolation bug where all users shared one YAML file.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import text

ALL_CATEGORIES = [
    "Food", "Travel", "Shopping", "Entertainment",
    "Health", "Utilities", "Finance", "Misc",
]


def get_budgets(conn, user_id: str) -> dict:
    """Return {category: monthly_limit} for the given user. Missing categories default to 0."""
    if not user_id or user_id == "default":
        return {cat: 0.0 for cat in ALL_CATEGORIES}
    rows = conn.execute(
        text(
            "SELECT category, monthly_limit FROM budgets WHERE user_id = :uid"
        ),
        {"uid": user_id},
    ).fetchall()
    result = {cat: 0.0 for cat in ALL_CATEGORIES}
    for r in rows:
        if r.category in result:
            result[r.category] = float(r.monthly_limit)
    return result


def upsert_budget(conn, user_id: str, category: str, amount: float) -> None:
    """Insert or update one budget row for a user/category pair."""
    conn.execute(
        text(
            "INSERT INTO budgets (id, user_id, category, monthly_limit, updated_at) "
            "VALUES (:id, :uid, :cat, :amt, now()) "
            "ON CONFLICT (user_id, category) DO UPDATE "
            "SET monthly_limit = EXCLUDED.monthly_limit, updated_at = now()"
        ),
        {
            "id":  str(uuid.uuid4()),
            "uid": user_id,
            "cat": category,
            "amt": round(float(amount), 2),
        },
    )


def seed_default_budgets(conn, user_id: str) -> None:
    """Insert 0-value budget rows for all categories for a new user (idempotent)."""
    for cat in ALL_CATEGORIES:
        conn.execute(
            text(
                "INSERT INTO budgets (id, user_id, category, monthly_limit) "
                "VALUES (:id, :uid, :cat, 0) "
                "ON CONFLICT (user_id, category) DO NOTHING"
            ),
            {"id": str(uuid.uuid4()), "uid": user_id, "cat": cat},
        )
