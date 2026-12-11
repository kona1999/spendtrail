"""
Budget repository — replaces shared config/budgets.yaml with per-user DB rows.
Fixes the multi-user isolation bug where all users shared one YAML file.
"""

import uuid

from sqlalchemy import text

from pipeline.category_taxonomy import canonical, expense_categories

# Budgetable categories = the canonical expense taxonomy (config/categories.yaml).
# Rows saved under a legacy name (e.g. "Utilities") are folded into their
# canonical category on read; an explicit canonical row wins over a legacy one.
ALL_CATEGORIES = expense_categories()


def _fold_rows(rows, value_of, default_factory):
    result = {cat: default_factory() for cat in ALL_CATEGORIES}
    explicit: set[str] = set()
    for r in rows:
        cat = canonical(r.category)
        if cat not in result:
            continue
        if r.category == cat:
            result[cat] = value_of(r)
            explicit.add(cat)
        elif cat not in explicit:
            result[cat] = value_of(r)
    return result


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
    return _fold_rows(rows, lambda r: float(r.monthly_limit), float)


def get_rollover_data(conn, user_id: str) -> dict:
    """Return {category: {rollover_enabled, rollover_amount}} for all categories."""
    rows = conn.execute(
        text(
            "SELECT category, rollover_enabled, rollover_amount "
            "FROM budgets WHERE user_id = :uid"
        ),
        {"uid": user_id},
    ).fetchall()
    return _fold_rows(
        rows,
        lambda r: {
            "rollover_enabled": bool(r.rollover_enabled),
            "rollover_amount":  float(r.rollover_amount),
        },
        lambda: {"rollover_enabled": False, "rollover_amount": 0.0},
    )


def set_rollover_enabled(conn, user_id: str, category: str, enabled: bool) -> None:
    """Toggle rollover for a single category. Resets rollover_amount to 0 when disabling."""
    conn.execute(
        text(
            "UPDATE budgets "
            "SET rollover_enabled = :en, "
            "    rollover_amount  = CASE WHEN :en THEN rollover_amount ELSE 0 END, "
            "    updated_at = now() "
            "WHERE user_id = :uid AND category = :cat"
        ),
        {"uid": user_id, "cat": category, "en": enabled},
    )


def set_rollover_amount(conn, user_id: str, category: str, amount: float) -> None:
    """Persist the pre-computed rollover carry-forward for a category."""
    conn.execute(
        text(
            "UPDATE budgets SET rollover_amount = :amt, updated_at = now() "
            "WHERE user_id = :uid AND category = :cat AND rollover_enabled = TRUE"
        ),
        {"uid": user_id, "cat": category, "amt": round(float(amount), 2)},
    )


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
