"""
Month-end spend forecasting (T018, I009).

Blended model
-------------
Two-component (< 12 months of history):
    projected = 0.6 × pace + 0.4 × baseline

Three-component seasonal (≥ 12 months of history):
    projected = 0.5 × pace + 0.3 × baseline + 0.2 × same_month_last_year

  pace                  = mtd_spend / day_of_month × days_in_month
  baseline              = mean of this category's spend over the prior 3 months
  same_month_last_year  = total spend for this category in the same calendar month
                          one year ago

The seasonal component captures holiday / tax-season / summer patterns that
a 3-month rolling baseline cannot see. The seasonal_adjustment_pct field
exposes how far above/below the trailing-12-month average that month tends to
run (e.g. "+35%" for December).

Confidence buckets
------------------
  < day 7   → low
  day 7-20  → medium
  > day 20  → high

Status vs budget (per category and total)
-----------------------------------------
  no_budget  → budget == 0
  under      → projected ≤ 100% of budget
  pace       → projected 100-119% of budget
  over       → projected ≥ 120% of budget
"""

from calendar import monthrange
from datetime import datetime
from typing import Any

import pandas as pd

from database.connection import get_conn
from database.repos import budget_repo, transaction_repo
from pipeline.category_taxonomy import canonicalize


# Two-component weights (< 12 months history)
_PACE_WEIGHT = 0.6
_BASELINE_WEIGHT = 0.4
_BASELINE_LOOKBACK_MONTHS = 3

# Three-component seasonal weights (≥ 12 months history)
_PACE_WEIGHT_S = 0.5
_BASELINE_WEIGHT_S = 0.3
_SEASONAL_WEIGHT = 0.2
_SEASONAL_LOOKBACK_MONTHS = 12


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


def _has_seasonal_data(monthly_summary: pd.DataFrame, year_month: str) -> bool:
    """True when there are ≥ 12 distinct closed months of data prior to year_month."""
    if monthly_summary is None or monthly_summary.empty:
        return False
    prior_12 = set(_prior_months(year_month, _SEASONAL_LOOKBACK_MONTHS))
    df = monthly_summary[monthly_summary["year_month"].isin(prior_12)]
    return df["year_month"].nunique() >= _SEASONAL_LOOKBACK_MONTHS


def _same_month_last_year_for(monthly_summary: pd.DataFrame, year_month: str,
                               category: str | None = None) -> float:
    """Total spend for the same calendar month one year ago."""
    prior_12 = _prior_months(year_month, _SEASONAL_LOOKBACK_MONTHS)
    same_last_year = prior_12[0]  # oldest entry = same month 12 months back
    if monthly_summary is None or monthly_summary.empty:
        return 0.0
    df = monthly_summary[monthly_summary["year_month"] == same_last_year]
    if category is not None:
        df = df[df["category"] == category]
    return float(df["total_spend"].sum()) if not df.empty else 0.0


def _trailing_12_avg_for(monthly_summary: pd.DataFrame, year_month: str,
                          category: str | None = None) -> float:
    """Mean monthly spend over the trailing 12 closed months (normalised over 12)."""
    if monthly_summary is None or monthly_summary.empty:
        return 0.0
    prior_12 = _prior_months(year_month, _SEASONAL_LOOKBACK_MONTHS)
    df = monthly_summary[monthly_summary["year_month"].isin(prior_12)]
    if category is not None:
        df = df[df["category"] == category]
    if df.empty:
        return 0.0
    per_month = df.groupby("year_month")["total_spend"].sum()
    # Divide by 12 (not len) so sparse categories get a low, not inflated, average.
    return float(per_month.sum() / _SEASONAL_LOOKBACK_MONTHS)


def _seasonal_adjustment_pct(same_last_year: float, trailing_avg: float) -> float | None:
    """Percentage deviation of same-month-last-year vs trailing average.
    Returns None when there is no meaningful trailing average."""
    if trailing_avg <= 0:
        return None
    return round((same_last_year / trailing_avg - 1) * 100, 1)


def _blend(pace: float, baseline: float,
           seasonal: float = 0.0, *, use_seasonal: bool = False) -> float:
    """Weighted blend. Falls back to pace-only when no baseline, and to the
    two-component formula when seasonal data is unavailable or zero."""
    if use_seasonal and seasonal > 0 and baseline > 0:
        return _PACE_WEIGHT_S * pace + _BASELINE_WEIGHT_S * baseline + _SEASONAL_WEIGHT * seasonal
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
    if monthly_summary is not None:
        monthly_summary = canonicalize(monthly_summary)

    # Pool of categories to forecast: budgets + anything that's actually in the data
    all_cats: set[str] = set(budgets.keys())
    if monthly_summary is not None and not monthly_summary.empty:
        all_cats.update(monthly_summary["category"].dropna().unique().tolist())

    # Seasonal availability (requires ≥ 12 months of closed-month data)
    has_seasonal = _has_seasonal_data(monthly_summary, ym)

    # ── Total ──
    total_mtd      = _mtd_for(monthly_summary, ym)
    total_baseline = _baseline_for(monthly_summary, ym)
    total_pace     = total_mtd * pace_factor
    total_smly     = _same_month_last_year_for(monthly_summary, ym) if has_seasonal else 0.0
    total_t12_avg  = _trailing_12_avg_for(monthly_summary, ym) if has_seasonal else 0.0
    total_proj     = _blend(total_pace, total_baseline, total_smly,
                            use_seasonal=has_seasonal and total_smly > 0)
    total_budget   = sum(float(v) for v in budgets.values()) if budgets else 0.0
    total_seas_pct = _seasonal_adjustment_pct(total_smly, total_t12_avg) if has_seasonal else None

    # ── Per category ──
    categories: list[dict[str, Any]] = []
    for cat in sorted(all_cats):
        mtd = _mtd_for(monthly_summary, ym, cat)
        baseline = _baseline_for(monthly_summary, ym, cat)
        if mtd == 0 and baseline == 0:
            continue  # Skip empty categories with no signal
        pace = mtd * pace_factor
        smly = _same_month_last_year_for(monthly_summary, ym, cat) if has_seasonal else 0.0
        t12_avg = _trailing_12_avg_for(monthly_summary, ym, cat) if has_seasonal else 0.0
        projected = _blend(pace, baseline, smly, use_seasonal=has_seasonal and smly > 0)
        budget = float(budgets.get(cat, 0.0))
        seas_pct = _seasonal_adjustment_pct(smly, t12_avg) if has_seasonal else None
        categories.append({
            "category":               cat,
            "mtd":                    round(mtd, 2),
            "baseline":               round(baseline, 2),
            "pace":                   round(pace, 2),
            "projected":              round(projected, 2),
            "budget":                 round(budget, 2),
            "status":                 _status_vs_budget(projected, budget),
            "seasonal_adjustment_pct": seas_pct,
        })

    weighting: dict[str, float] = (
        {"pace": _PACE_WEIGHT_S, "baseline": _BASELINE_WEIGHT_S, "seasonal": _SEASONAL_WEIGHT}
        if has_seasonal else
        {"pace": _PACE_WEIGHT, "baseline": _BASELINE_WEIGHT}
    )

    return {
        "year_month":     ym,
        "day_of_month":   dom,
        "days_in_month":  dim,
        "confidence":     _confidence(dom),
        "weighting":      weighting,
        "total": {
            "mtd":                    round(total_mtd, 2),
            "baseline":               round(total_baseline, 2),
            "pace":                   round(total_pace, 2),
            "projected":              round(total_proj, 2),
            "budget":                 round(total_budget, 2),
            "status":                 _status_vs_budget(total_proj, total_budget),
            "seasonal_adjustment_pct": total_seas_pct,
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
