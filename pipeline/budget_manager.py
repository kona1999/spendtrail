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
from database.repos import budget_repo, transaction_repo
from pipeline.category_taxonomy import canonicalize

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


def _prior_year_month(year_month: str) -> str:
    """Return the year_month immediately before the given one."""
    y, m = map(int, year_month.split("-"))
    m -= 1
    if m == 0:
        m, y = 12, y - 1
    return f"{y:04d}-{m:02d}"


def apply_rollover(user_id: str, month: str | None = None) -> dict:
    """
    For each category with rollover_enabled=True, compute last closed month's
    (budget - actual) and store it as rollover_amount for the given month.

    month defaults to the current calendar month.  The prior month is the
    source of the actuals used to compute the carry-forward.

    Returns {category: rollover_amount} for all categories processed.
    """
    from datetime import datetime
    target_month = month or datetime.now().strftime("%Y-%m")
    prior_month  = _prior_year_month(target_month)

    with get_conn(user_id) as conn:
        monthly_limits  = budget_repo.get_budgets(conn, user_id)
        rollover_data   = budget_repo.get_rollover_data(conn, user_id)
        monthly_summary = canonicalize(transaction_repo.get_monthly_summary(conn))

    # Actuals for the prior closed month
    prior_actuals: dict[str, float] = {}
    if not monthly_summary.empty and "year_month" in monthly_summary.columns:
        prior_df = monthly_summary[monthly_summary["year_month"] == prior_month]
        if not prior_df.empty:
            per_cat = prior_df.groupby("category")["total_spend"].sum()
            prior_actuals = {cat: float(per_cat.get(cat, 0.0)) for cat in ALL_CATEGORIES}

    applied: dict[str, float] = {}
    with get_conn(user_id) as conn:
        for cat in ALL_CATEGORIES:
            rd = rollover_data.get(cat, {})
            if not rd.get("rollover_enabled"):
                continue
            prior_limit  = float(monthly_limits.get(cat, 0.0))
            prior_actual = prior_actuals.get(cat, 0.0)
            carry        = round(prior_limit - prior_actual, 2)  # positive = unspent, negative = overspent
            budget_repo.set_rollover_amount(conn, user_id, cat, carry)
            applied[cat] = carry

    return applied


def compute_budget_vs_actual(
    monthly_summary: pd.DataFrame,
    selected_months: list,
    user_id: str = "default",
) -> pd.DataFrame:
    """
    Returns a DataFrame with columns:
      category, budget, actual, variance, pct_used, status,
      rollover_enabled, rollover_amount

    For categories with rollover_enabled=True, effective budget =
    monthly_limit + rollover_amount (carry from last month).
    The rollover is added once (not multiplied by n_months) since it
    represents a one-time historical carry-forward.
    """
    budgets       = load_budgets(user_id)
    rollover_data = {}
    if user_id and user_id != "default":
        with get_conn(user_id) as conn:
            rollover_data = budget_repo.get_rollover_data(conn, user_id)

    # Fold legacy category names (Plaid/Splitwise/manual) into the canonical taxonomy.
    monthly_summary = canonicalize(monthly_summary)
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
        rd              = rollover_data.get(cat, {})
        rollover_en     = bool(rd.get("rollover_enabled", False))
        rollover_amt    = float(rd.get("rollover_amount", 0.0))
        base_budget     = float(budgets.get(cat, 0.0)) * n_months
        # Rollover is a one-time carry — don't multiply by n_months
        effective_budget = base_budget + (rollover_amt if rollover_en else 0.0)
        actual           = actuals[cat]
        variance         = effective_budget - actual
        pct_used         = (actual / effective_budget * 100) if effective_budget > 0 else 0.0

        if effective_budget <= 0:
            status = "No Budget"
        elif pct_used > 100:
            status = "Over Budget"
        elif pct_used >= 80:
            status = "Near Limit"
        else:
            status = "On Track"

        rows.append({
            "category":        cat,
            "budget":          round(effective_budget, 2),
            "actual":          actual,
            "variance":        round(variance, 2),
            "pct_used":        round(pct_used, 2),
            "status":          status,
            "rollover_enabled": rollover_en,
            "rollover_amount":  rollover_amt,
        })

    return pd.DataFrame(rows)
