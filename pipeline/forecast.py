"""
Month-end spend forecasting (T018).

Blended model
-------------
    projected = 0.6 × pace + 0.4 × baseline

  pace      = mtd_spend / day_of_month × days_in_month
  baseline  = mean of this category's total spend over the prior 3 closed months

The 0.6/0.4 weighting smooths out early-month noise: on day 3 a single
big grocery trip would extrapolate to a wild number under pure pace,
but the historical baseline pulls it back toward reality. Past day 20
pace usually dominates anyway because the denominator is large.

Confidence buckets
------------------
  < day 7   → low      ("too early to read meaningfully")
  day 7-20  → medium
  > day 20  → high

Status vs budget (per category and total)
-----------------------------------------
  no_budget  → category/budget set to 0
  under      → projected ≤ 100% of budget
  pace       → projected 100-119% of budget (mild overrun)
  over       → projected ≥ 120% of budget (will blow it)
"""

from calendar import monthrange
from datetime import datetime
from typing import Any

import pandas as pd

from database.connection import get_conn
from database.repos import budget_repo, transaction_repo


_PACE_WEIGHT = 0.6
_BASELINE_WEIGHT = 0.4
_BASELINE_LOOKBACK_MONTHS = 3


def _current_year_month() -> str:
    return datetime.now().strftime("%Y-%m")


def _days_in_month(year_month: str) -> int:
    y, m = map(int, year_month.split("-"))
    return monthrange(y, m)[1]


def _day_of_month_for(year_month: str) -> int:
    """How far through the month we are (capped at days_in_month for past months)."""
    today = datetime.now()
    target_y, target_m = map(int, year_month.split("-"))
    if (target_y, target_m) == (today.year, today.month):
        return today.day
    # Past or future months — use the full month for pace denominator
    return _days_in_month(year_month)


def _confidence(day_of_month: int) -> str:
    if day_of_month < 7:
        return "low"
    if day_of_month <= 20:
        return "medium"
    return "high"


def _status_vs_budget(projected: float, budget: float) -> str:
    if budget <= 0:
        return "no_budget"
    ratio = projected / budget
    if ratio < 1.0:
        return "under"
    if ratio < 1.2:
        return "pace"
    return "over"


def _prior_months(year_month: str, n: int) -> list[str]:
    """Return the n year_months immediately before the given one, oldest first."""
    y, m = map(int, year_month.split("-"))
    out: list[str] = []
    for _ in range(n):
        m -= 1
        if m == 0:
            m, y = 12, y - 1
        out.append(f"{y:04d}-{m:02d}")
    return list(reversed(out))


def _baseline_for(monthly_summary: pd.DataFrame, year_month: str,
                  category: str | None = None) -> float:
    """Mean monthly total for the prior 3 closed months. 0 if no history."""
    if monthly_summary is None or monthly_summary.empty:
        return 0.0
    prior_ms = _prior_months(year_month, _BASELINE_LOOKBACK_MONTHS)
    df = monthly_summary[monthly_summary["year_month"].isin(prior_ms)]
    if category is not None:
        df = df[df["category"] == category]
    if df.empty:
        return 0.0
    # Sum per month, then average over the months that actually had any spend
    per_month = df.groupby("year_month")["total_spend"].sum()
    if per_month.empty:
        return 0.0
    return float(per_month.mean())


def _mtd_for(monthly_summary: pd.DataFrame, year_month: str,
             category: str | None = None) -> float:
    """Month-to-date spend in monthly_summary for the target month/category."""
    if monthly_summary is None or monthly_summary.empty:
        return 0.0
    df = monthly_summary[monthly_summary["year_month"] == year_month]
    if category is not None:
        df = df[df["category"] == category]
    return float(df["total_spend"].sum()) if not df.empty else 0.0


def _blend(pace: float, baseline: float) -> float:
    """Weighted blend. If baseline is 0 (no history), trust pace fully."""
    if baseline <= 0:
        return pace
    return _PACE_WEIGHT * pace + _BASELINE_WEIGHT * baseline


def forecast_month_end(
    monthly_summary: pd.DataFrame,
    *,
    year_month: str | None = None,
    user_id: str | None = None,
    budgets: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Build a forecast dict for the given month.

    Categories included: every category that has either a budget OR any
    month-to-date or baseline spend. Categories with no signal anywhere
    are omitted.
    """
    ym = year_month or _current_year_month()
    dim = _days_in_month(ym)
    dom = max(_day_of_month_for(ym), 1)  # Avoid /0 on hypothetical edge cases
    pace_factor = dim / dom  # always ≥ 1

    if budgets is None and user_id:
        with get_conn(user_id) as conn:
            budgets = budget_repo.get_budgets(conn, user_id)
    budgets = budgets or {}

    # Pool of categories to forecast: budgets + anything that's actually in the data
    all_cats: set[str] = set(budgets.keys())
    if monthly_summary is not None and not monthly_summary.empty:
        all_cats.update(monthly_summary["category"].dropna().unique().tolist())

    # ── Total ──
    total_mtd      = _mtd_for(monthly_summary, ym)
    total_baseline = _baseline_for(monthly_summary, ym)
    total_pace     = total_mtd * pace_factor
    total_proj     = _blend(total_pace, total_baseline)
    total_budget   = sum(float(v) for v in budgets.values()) if budgets else 0.0

    # ── Per category ──
    categories: list[dict[str, Any]] = []
    for cat in sorted(all_cats):
        mtd = _mtd_for(monthly_summary, ym, cat)
        baseline = _baseline_for(monthly_summary, ym, cat)
        if mtd == 0 and baseline == 0:
            continue  # Skip empty categories with no signal
        pace = mtd * pace_factor
        projected = _blend(pace, baseline)
        budget = float(budgets.get(cat, 0.0))
        categories.append({
            "category":  cat,
            "mtd":       round(mtd, 2),
            "baseline":  round(baseline, 2),
            "pace":      round(pace, 2),
            "projected": round(projected, 2),
            "budget":    round(budget, 2),
            "status":    _status_vs_budget(projected, budget),
        })

    return {
        "year_month":     ym,
        "day_of_month":   dom,
        "days_in_month":  dim,
        "confidence":     _confidence(dom),
        "weighting":      {"pace": _PACE_WEIGHT, "baseline": _BASELINE_WEIGHT},
        "total": {
            "mtd":       round(total_mtd, 2),
            "baseline":  round(total_baseline, 2),
            "pace":      round(total_pace, 2),
            "projected": round(total_proj, 2),
            "budget":    round(total_budget, 2),
            "status":    _status_vs_budget(total_proj, total_budget),
        },
        "categories":     categories,
    }


def forecast_for_user(user_id: str, year_month: str | None = None) -> dict[str, Any]:
    """Convenience wrapper that loads monthly_summary + budgets from the DB."""
    with get_conn(user_id) as conn:
        monthly_summary = transaction_repo.get_monthly_summary(conn)
        budgets = budget_repo.get_budgets(conn, user_id)
    return forecast_month_end(
        monthly_summary,
        year_month=year_month,
        budgets=budgets,
    )
