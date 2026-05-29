"""
SpendTrail — Goals CRUD and progress calculation.
Goals are time-bound spending limits per category, backed by PostgreSQL.
"""

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from database.connection import get_conn
from database.repos import goal_repo

ALL_CATEGORIES = [
    "Food", "Travel", "Shopping", "Entertainment",
    "Health", "Utilities", "Finance", "Misc",
]

TIMEFRAME_OPTIONS = {
    "1 Month": 1,
    "3 Months": 3,
    "6 Months": 6,
    "1 Year": 12,
}

SAVINGS_TARGET_TIMEFRAMES = {
    "1 Month":  1,
    "3 Months": 3,
    "6 Months": 6,
    "1 Year":   12,
}


def load_goals(user_id: str) -> list:
    with get_conn(user_id) as conn:
        return goal_repo.list_goals(conn)


def create_goal(user_id: str, category: str, amount: float, timeframe_label: str) -> dict:
    with get_conn(user_id) as conn:
        return goal_repo.create_goal(
            conn,
            user_id=user_id,
            category=category,
            amount=amount,
            timeframe_months=TIMEFRAME_OPTIONS[timeframe_label],
            timeframe_label=timeframe_label,
        )


def delete_goal(user_id: str, goal_id: str) -> None:
    with get_conn(user_id) as conn:
        goal_repo.delete_goal(conn, user_id, goal_id)


def create_savings_target(
    user_id: str, name: str, target_amount: float, timeframe_label: str
) -> dict:
    """Create a savings-target goal (save X over Y months, not a spending cap)."""
    with get_conn(user_id) as conn:
        return goal_repo.create_goal(
            conn,
            user_id=user_id,
            category="Savings",
            amount=target_amount,
            timeframe_months=SAVINGS_TARGET_TIMEFRAMES[timeframe_label],
            timeframe_label=timeframe_label,
            goal_type="savings_target",
            name=name,
        )


def compute_savings_progress(
    goal: dict,
    income_df: pd.DataFrame,
    monthly_totals: pd.DataFrame,
) -> dict:
    """
    Progress for a savings_target goal.
    actual_savings = income − expenses over the goal's date range (clamped ≥ 0).
    """
    start = datetime.fromisoformat(goal["start_date"]).date()
    end   = start + timedelta(days=30 * goal["timeframe_months"])

    total_income = 0.0
    if not income_df.empty and "amount" in income_df.columns:
        inc = income_df.copy()
        if "date" in inc.columns:
            inc["_date"] = pd.to_datetime(inc["date"], errors="coerce").dt.date
            inc = inc[(inc["_date"] >= start) & (inc["_date"] <= end)]
        total_income = float(inc["amount"].sum())

    total_expenses = 0.0
    if not monthly_totals.empty and "debit" in monthly_totals.columns:
        mt = monthly_totals.copy()
        if "year_month" in mt.columns:
            start_ym = f"{start.year}-{start.month:02d}"
            end_ym   = f"{end.year}-{end.month:02d}"
            mt = mt[(mt["year_month"] >= start_ym) & (mt["year_month"] <= end_ym)]
        total_expenses = float(mt["debit"].sum())

    actual   = max(0.0, total_income - total_expenses)
    pct_used = (actual / goal["amount"] * 100) if goal["amount"] > 0 else 0.0
    remaining = goal["amount"] - actual

    if pct_used >= 100:
        status = "Goal Met"
    elif pct_used >= 80:
        status = "Near Goal"
    else:
        status = "In Progress"

    return {
        **goal,
        "actual":    actual,
        "remaining": remaining,
        "pct_used":  pct_used,
        "status":    status,
        "end_date":  end.isoformat(),
    }


def compute_goal_progress(goal: dict, transactions_df: pd.DataFrame) -> dict:
    """Return goal dict enriched with actual spend, remaining, pct_used, status."""
    if goal.get("goal_type") == "savings_target":
        raise ValueError("Use compute_savings_progress() for savings_target goals.")
    start = datetime.fromisoformat(goal["start_date"]).date()
    end   = start + timedelta(days=30 * goal["timeframe_months"])

    actual = 0.0
    if not transactions_df.empty and "amount" in transactions_df.columns:
        df = transactions_df.copy()
        df["_date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
        mask = (
            (df["category"] == goal["category"]) &
            (df["_date"] >= start) &
            (df["_date"] <= end)
        )
        if "transaction_type" in df.columns:
            mask &= df["transaction_type"].str.lower() != "credit"
        actual = float(df[mask]["amount"].sum())

    pct_used  = (actual / goal["amount"] * 100) if goal["amount"] > 0 else 0.0
    remaining = goal["amount"] - actual

    if pct_used > 100:
        status = "Over Budget"
    elif pct_used >= 80:
        status = "Near Limit"
    else:
        status = "On Track"

    return {
        **goal,
        "actual":    actual,
        "remaining": remaining,
        "pct_used":  pct_used,
        "status":    status,
        "end_date":  end.isoformat(),
    }
