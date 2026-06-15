"""
Savings goals repository — replaces file-based goals JSON operations.
"""

import uuid
from datetime import datetime

from sqlalchemy import text


def list_goals(conn) -> list:
    """Return the active user's goals as a list of dicts.

    Filters explicitly on the GUC get_conn sets (SET LOCAL app.user_id) rather than
    relying on RLS — the prod app role bypasses RLS, so RLS alone would leak (T041).
    """
    rows = conn.execute(
        text(
            "SELECT id, goal_type, name, category, amount, timeframe_months, "
            "       timeframe_label, start_date, created_at, linked_debt_id "
            "FROM savings_goals "
            "WHERE user_id = NULLIF(current_setting('app.user_id', true), '')::uuid "
            "ORDER BY created_at"
        )
    ).fetchall()
    return [
        {
            "id":               str(r.id),
            "goal_type":        r.goal_type,
            "name":             r.name,
            "category":         r.category,
            "amount":           float(r.amount),
            "timeframe_months": r.timeframe_months,
            "timeframe_label":  r.timeframe_label,
            "start_date":       r.start_date.isoformat(),
            "created_at":       r.created_at.isoformat(),
            "linked_debt_id":   str(r.linked_debt_id) if r.linked_debt_id else None,
        }
        for r in rows
    ]


def create_goal(
    conn,
    user_id: str,
    category: str,
    amount: float,
    timeframe_months: int,
    timeframe_label: str,
    goal_type: str = "spending_cap",
    name: str | None = None,
    linked_debt_id: str | None = None,
) -> dict:
    """Insert a new goal. Returns the new goal dict."""
    gid   = str(uuid.uuid4())
    today = datetime.now().date()
    conn.execute(
        text(
            "INSERT INTO savings_goals "
            "(id, user_id, goal_type, name, category, amount, "
            " timeframe_months, timeframe_label, start_date, linked_debt_id) "
            "VALUES (:id, :uid, :gt, :name, :cat, :amt, :tm, :tl, :sd, :did)"
        ),
        {
            "id":  gid,
            "uid": user_id,
            "gt":  goal_type,
            "name": name,
            "cat": category,
            "amt": amount,
            "tm":  timeframe_months,
            "tl":  timeframe_label,
            "sd":  today,
            "did": linked_debt_id,
        },
    )
    return {
        "id":               gid,
        "goal_type":        goal_type,
        "name":             name,
        "category":         category,
        "amount":           amount,
        "timeframe_months": timeframe_months,
        "timeframe_label":  timeframe_label,
        "start_date":       today.isoformat(),
        "created_at":       datetime.now().isoformat(),
        "linked_debt_id":   linked_debt_id,
    }


def delete_goal(conn, user_id: str, goal_id: str) -> None:
    """Delete a goal by id (RLS also enforces user ownership)."""
    conn.execute(
        text("DELETE FROM savings_goals WHERE id = :id AND user_id = :uid"),
        {"id": goal_id, "uid": user_id},
    )
