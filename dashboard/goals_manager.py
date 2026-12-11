"""
SpendTrail — Goals CRUD and progress calculation.
Goals are time-bound spending limits per category, backed by PostgreSQL.
"""

from datetime import datetime, timedelta, date as _date
from dateutil.relativedelta import relativedelta
from pathlib import Path

import pandas as pd
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from database.connection import get_conn
from database.repos import goal_repo

from pipeline.category_taxonomy import canonical, expense_categories

# Spending-limit goals use the same canonical taxonomy as budgets.
ALL_CATEGORIES = expense_categories()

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
            (df["category"].map(canonical) == canonical(goal["category"])) &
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


def compute_debt_payoff_progress(goal: dict, debt: dict) -> dict:
    """
    Progress for a debt_payoff goal.

    Uses the debt's current_balance, emi_amount, and interest_rate_pct to
    project a monthly amortization schedule until the balance hits 0.

    Returns the standard GoalProgress shape plus:
      months_remaining   — int
      payoff_date        — ISO date string
      projected_schedule — list[{month: str, balance: float}] (≤60 entries)
    """
    principal    = float(debt.get("principal_amount") or debt.get("current_balance") or 0)
    current_bal  = float(debt.get("current_balance") or 0)
    emi          = float(debt.get("emi_amount") or 0)
    annual_rate  = float(debt.get("interest_rate_pct") or 0)
    monthly_rate = annual_rate / 100 / 12

    today = _date.today()

    # Simulate amortization from current balance
    schedule: list[dict] = []
    balance = current_bal
    month_cursor = today
    months_remaining = 0

    for _ in range(600):   # cap at 50 years
        if balance <= 0 or emi <= 0:
            break
        if monthly_rate > 0:
            interest          = balance * monthly_rate
            principal_payment = max(0.0, emi - interest)
        else:
            principal_payment = emi
        balance      = max(0.0, balance - principal_payment)
        month_cursor = month_cursor + relativedelta(months=1)
        months_remaining += 1
        if len(schedule) < 60:
            schedule.append({
                "month":   month_cursor.strftime("%Y-%m"),
                "balance": round(balance, 2),
            })

    payoff_date = (today + relativedelta(months=months_remaining)).isoformat()

    # Standard GoalProgress fields — amount = original principal, actual = paid so far
    amount_orig = principal if principal > 0 else current_bal
    actual      = max(0.0, amount_orig - current_bal)
    pct_used    = (actual / amount_orig * 100) if amount_orig > 0 else 0.0

    if current_bal <= 0:
        status = "Goal Met"
    elif pct_used >= 80:
        status = "Near Goal"
    else:
        status = "In Progress"

    end = today + relativedelta(months=months_remaining)

    return {
        **goal,
        "amount":             amount_orig,
        "actual":             round(actual, 2),
        "remaining":          round(current_bal, 2),
        "pct_used":           round(pct_used, 2),
        "status":             status,
        "end_date":           end.isoformat(),
        "months_remaining":   months_remaining,
        "payoff_date":        payoff_date,
        "projected_schedule": schedule,
    }
