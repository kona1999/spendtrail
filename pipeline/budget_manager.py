"""
Budget manager — load/save monthly budgets per user, and compute actuals vs budget.
Backed by PostgreSQL budgets table (per-user isolation).
"""

from pathlib import Path
from typing import Dict
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd

from database.connection import get_conn
from database.repos import budget_repo

ALL_CATEGORIES = budget_repo.ALL_CATEGORIES


def load_budgets(user_id: str) -> Dict[str, float]:
    """Return {category: monthly_budget} for the given user."""
    with get_conn(user_id) as conn:
        return budget_repo.get_budgets(conn, user_id)


def save_budgets(user_id: str, budgets: Dict[str, float]) -> None:
    """Persist updated budgets for the given user."""
    with get_conn(user_id) as conn:
        for cat, amt in budgets.items():
            budget_repo.upsert_budget(conn, user_id, cat, amt)


def compute_budget_vs_actual(
    monthly_summary: pd.DataFrame,
    selected_months: list,
    user_id: str = "default",
) -> pd.DataFrame:
    """
    Returns a DataFrame with columns:
      category, budget, actual, variance, pct_used, status

    budget is the monthly budget * number of selected months so multi-month
    comparisons scale correctly.
    """
    budgets  = load_budgets(user_id)
    n_months = max(len(selected_months), 1)

    if monthly_summary.empty:
        actuals = {cat: 0.0 for cat in ALL_CATEGORIES}
    else:
        filtered = monthly_summary[monthly_summary["year_month"].isin(selected_months)] \
            if selected_months else monthly_summary
        agg = (
            filtered.groupby("category")["total_spend"]
            .sum()
            .to_dict()
        )
        actuals = {cat: float(agg.get(cat, 0.0)) for cat in ALL_CATEGORIES}

    rows = []
    for cat in ALL_CATEGORIES:
        budget   = budgets[cat] * n_months
        actual   = actuals[cat]
        variance = budget - actual
        pct_used = (actual / budget * 100) if budget > 0 else 0.0

        if budget == 0:
            status = "No Budget"
        elif pct_used > 100:
            status = "Over Budget"
        elif pct_used >= 80:
            status = "Near Limit"
        else:
            status = "On Track"

        rows.append({
            "category": cat,
            "budget":   budget,
            "actual":   actual,
            "variance": variance,
            "pct_used": pct_used,
            "status":   status,
        })

    return pd.DataFrame(rows)
