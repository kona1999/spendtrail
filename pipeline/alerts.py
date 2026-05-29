"""
Budget overspend alerts (T016).

Live-computed from the existing budget_vs_actual logic. No persistence —
each call goes straight from monthly_summary + budgets to a list of
actionable alerts. Dismissals are handled in session_state on the UI side.

Alert shape
-----------
    {
      "category":  str,           # e.g. "Food"
      "severity":  "near"|"over", # 80%+ = near, 100%+ = over
      "budget":    float,
      "actual":    float,
      "pct_used":  float,         # 0..200 typically
      "overspend": float,         # positive if over, else 0.0
      "message":   str,           # human-readable one-liner
      "year_month": str,          # the month this alert is computed for
    }
"""

from datetime import datetime
from typing import Any

import pandas as pd

from database.connection import get_conn
from database.repos import transaction_repo
from pipeline.budget_manager import compute_budget_vs_actual


NEAR_THRESHOLD_PCT = 80.0
OVER_THRESHOLD_PCT = 100.0


def _current_year_month() -> str:
    return datetime.now().strftime("%Y-%m")


def _row_to_alert(row: dict, year_month: str) -> dict[str, Any] | None:
    status = row.get("status")
    if status not in {"Near Limit", "Over Budget"}:
        return None
    severity = "over" if status == "Over Budget" else "near"
    actual = float(row["actual"])
    budget = float(row["budget"])
    pct = float(row["pct_used"])
    overspend = max(actual - budget, 0.0)
    if severity == "over":
        message = (
            f"{row['category']} is {pct:.0f}% of budget — over by "
            f"{overspend:,.2f} ({actual:,.2f} of {budget:,.2f})."
        )
    else:
        message = (
            f"{row['category']} is at {pct:.0f}% of budget "
            f"({actual:,.2f} of {budget:,.2f}) — slow down."
        )
    return {
        "category":   row["category"],
        "severity":   severity,
        "budget":     budget,
        "actual":     actual,
        "pct_used":   pct,
        "overspend":  round(overspend, 2),
        "message":    message,
        "year_month": year_month,
    }


def get_budget_alerts(
    user_id: str,
    year_month: str | None = None,
    monthly_summary: pd.DataFrame | None = None,
) -> list[dict]:
    """
    Return active alerts for the given month (default: current month).

    `monthly_summary` can be passed in by callers who already loaded it
    (avoids a duplicate DB hit on the dashboard render path).
    """
    ym = year_month or _current_year_month()

    if monthly_summary is None:
        with get_conn(user_id) as conn:
            monthly_summary = transaction_repo.get_monthly_summary(conn)

    df = compute_budget_vs_actual(monthly_summary, [ym], user_id)
    alerts: list[dict] = []
    for _, row in df.iterrows():
        alert = _row_to_alert(row.to_dict(), ym)
        if alert is not None:
            alerts.append(alert)

    # Over before near, then by pct desc — most urgent first
    alerts.sort(key=lambda a: (a["severity"] != "over", -a["pct_used"]))
    return alerts


def summarize_alerts(alerts: list[dict]) -> dict[str, int]:
    """Return {'over': n, 'near': m, 'total': n+m}."""
    over = sum(1 for a in alerts if a["severity"] == "over")
    near = sum(1 for a in alerts if a["severity"] == "near")
    return {"over": over, "near": near, "total": over + near}
