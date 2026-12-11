"""
SpendTrail — analytics computation module.
Pure functions that read from Gold DataFrames and return structured results.
No I/O, no Streamlit — safe to import anywhere.
"""

import re
from calendar import monthrange
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from pipeline.category_taxonomy import canonical

# ── Category → 50/30/20 bucket mapping ──────────────────────────────── #
# Keys are the canonical categories from config/categories.yaml; legacy names
# (Utilities, Groceries, Finance, ...) are folded in via category_taxonomy first.
# Anything unmapped falls back to "Wants".
BUCKET_MAP: dict[str, str] = {
    # Needs — essentials and obligations
    "Housing & Bills":  "Needs",
    "Food":             "Needs",
    "Transport":        "Needs",
    "Health":           "Needs",
    "Education":        "Needs",
    "Family / Kids":    "Needs",
    "Pets":             "Needs",
    "Fees & Taxes":     "Needs",
    # Wants — discretionary
    "Shopping":         "Wants",
    "Subscriptions":    "Wants",
    "Entertainment":    "Wants",
    "Travel":           "Wants",
    "Charity & Gifts":  "Wants",
    "Misc":             "Wants",
    "Refund/Credit":    "Wants",   # treated as negative spend; handled by caller
}

BUCKET_TARGETS = {"Needs": 50.0, "Wants": 30.0, "Savings": 20.0}



# ------------------------------------------------------------------ #
#  1. Recurring Expense Detector                                       #
# ------------------------------------------------------------------ #
def detect_recurring_expenses(
    all_transactions: pd.DataFrame,
    min_months: int = 2,
    amount_tolerance: float = 0.20,
) -> pd.DataFrame:
    """
    Find merchants that appear in 2+ distinct months with consistent amounts.

    Returns DataFrame: description, avg_amount, months_seen, month_list, category
    Sorted by avg_amount descending. Empty DataFrame if no data / no recurrences.
    """
    if all_transactions.empty:
        return pd.DataFrame(columns=["description", "avg_amount",
                                      "months_seen", "month_list", "category"])

    needed = {"description", "amount", "year_month"}
    if not needed.issubset(all_transactions.columns):
        return pd.DataFrame(columns=["description", "avg_amount",
                                      "months_seen", "month_list", "category"])

    # Only debits
    df = all_transactions.copy()
    if "transaction_type" in df.columns:
        df = df[df["transaction_type"] == "debit"]

    if df.empty:
        return pd.DataFrame(columns=["description", "avg_amount",
                                      "months_seen", "month_list", "category"])

    # Group by merchant: collect amounts and distinct months
    grouped = (
        df.groupby("description")
        .agg(
            amounts=("amount", list),
            year_months=("year_month", lambda x: sorted(set(x))),
            category=("category", "first") if "category" in df.columns else ("amount", "count"),
        )
        .reset_index()
    )

    if "category" not in df.columns:
        grouped["category"] = "Misc"

    rows = []
    for _, row in grouped.iterrows():
        months = row["year_months"]
        if len(months) < min_months:
            continue
        amounts = np.array(row["amounts"], dtype=float)
        mean_amt = float(amounts.mean())
        if mean_amt == 0:
            continue
        cv = float(amounts.std() / mean_amt) if len(amounts) > 1 else 0.0
        if cv > amount_tolerance:
            continue
        rows.append({
            "description": row["description"],
            "avg_amount":  round(mean_amt, 2),
            "months_seen": len(months),
            "month_list":  ", ".join(months[-6:]),   # last 6 months shown
            "category":    row["category"],
        })

    if not rows:
        return pd.DataFrame(columns=["description", "avg_amount",
                                      "months_seen", "month_list", "category"])

    result = pd.DataFrame(rows).sort_values("avg_amount", ascending=False)
    return result.reset_index(drop=True)


# ------------------------------------------------------------------ #
#  2. 50/30/20 Rule Classifier                                         #
# ------------------------------------------------------------------ #
def classify_503020(
    monthly_summary: pd.DataFrame,
    income_total: float = 0.0,
) -> dict:
    """
    Map spending categories to Needs / Wants / Savings buckets.

    Args:
        monthly_summary: Gold monthly_summary.csv (year_month, category, total_spend)
        income_total: total income over the same period (0 = unknown)

    Returns dict with keys:
        by_bucket   — {Needs: float, Wants: float, Savings: float}
        pct         — percentage of income (or of total spend if no income)
        rule_target — {Needs:50, Wants:30, Savings:20}
        category_map — {category: bucket}
        total_spend — float
        has_income  — bool
    """
    empty = {
        "by_bucket":   {"Needs": 0.0, "Wants": 0.0, "Savings": 0.0},
        "pct":         {"Needs": 0.0, "Wants": 0.0, "Savings": 0.0},
        "rule_target": BUCKET_TARGETS.copy(),
        "category_map": BUCKET_MAP.copy(),
        "total_spend": 0.0,
        "has_income":  income_total > 0,
    }

    if monthly_summary.empty or "category" not in monthly_summary.columns:
        return empty

    cat_totals = (
        monthly_summary[monthly_summary["category"] != "Refund/Credit"]
        .groupby("category")["total_spend"]
        .sum()
    )

    buckets: dict[str, float] = {"Needs": 0.0, "Wants": 0.0}
    for cat, amt in cat_totals.items():
        bucket = BUCKET_MAP.get(canonical(cat), "Wants")
        if bucket in buckets:
            buckets[bucket] = buckets.get(bucket, 0.0) + float(amt)

    total_spend = sum(buckets.values())

    # Savings = income − total_spend (clamped to 0 if deficit)
    if income_total > 0:
        savings = max(0.0, income_total - total_spend)
        base = income_total
    else:
        savings = 0.0
        base = total_spend if total_spend > 0 else 1.0

    buckets["Savings"] = savings

    pct = {k: round(v / base * 100, 1) for k, v in buckets.items()}

    return {
        "by_bucket":   {k: round(v, 2) for k, v in buckets.items()},
        "pct":         pct,
        "rule_target": BUCKET_TARGETS.copy(),
        "category_map": BUCKET_MAP.copy(),
        "total_spend": round(total_spend, 2),
        "has_income":  income_total > 0,
    }


# ------------------------------------------------------------------ #
#  3. Spending Anomaly Detector                                        #
# ------------------------------------------------------------------ #
def detect_spending_anomalies(
    monthly_summary: pd.DataFrame,
    current_month: str | None = None,
    threshold_pct: float = 0.30,
    rolling_months: int = 3,
) -> list[dict]:
    """
    Compare current month's per-category spend vs rolling average of prior months.
    Returns list of anomaly dicts sorted by pct_over descending.
    Each dict: {category, current_spend, avg_spend, pct_over, severity}
    """
    if monthly_summary.empty or "year_month" not in monthly_summary.columns:
        return []

    all_months = sorted(monthly_summary["year_month"].unique())
    if len(all_months) < 2:
        return []

    curr = current_month or all_months[-1]
    if curr not in all_months:
        return []

    prior_months = [m for m in all_months if m < curr][-rolling_months:]
    if not prior_months:
        return []

    curr_df  = monthly_summary[monthly_summary["year_month"] == curr]
    prior_df = monthly_summary[monthly_summary["year_month"].isin(prior_months)]

    prior_avg = (
        prior_df[prior_df["category"] != "Refund/Credit"]
        .groupby("category")["total_spend"]
        .mean()
    )

    anomalies = []
    for _, row in curr_df[curr_df["category"] != "Refund/Credit"].iterrows():
        cat     = row["category"]
        current = float(row["total_spend"])
        avg     = float(prior_avg.get(cat, 0.0))

        if avg <= 0:
            continue

        pct_over = (current - avg) / avg
        if pct_over <= threshold_pct:
            continue

        if pct_over > 0.75:
            severity = "high"
        elif pct_over > 0.50:
            severity = "medium"
        else:
            severity = "low"

        anomalies.append({
            "category":     cat,
            "current_spend": round(current, 2),
            "avg_spend":    round(avg, 2),
            "pct_over":     round(pct_over * 100, 1),
            "severity":     severity,
        })

    return sorted(anomalies, key=lambda x: x["pct_over"], reverse=True)


# ------------------------------------------------------------------ #
#  4. Weekly Digest                                                    #
# ------------------------------------------------------------------ #
def compute_weekly_digest(all_transactions: pd.DataFrame) -> dict | None:
    """
    Compare spending this ISO week vs last ISO week.
    Returns None if fewer than 2 weeks of debit data exist.
    """
    empty_week = {"spend": 0.0, "count": 0, "top_category": "—"}

    if all_transactions.empty or "date" not in all_transactions.columns:
        return None

    df = all_transactions.copy()
    if "transaction_type" in df.columns:
        df = df[df["transaction_type"] == "debit"]
    if df.empty:
        return None

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])

    today     = datetime.today().date()
    this_iso  = today.isocalendar()[:2]          # (year, week)
    last_day  = today - timedelta(days=7)
    last_iso  = last_day.isocalendar()[:2]

    df["_iso"] = df["date"].apply(lambda d: d.isocalendar()[:2])

    this_df = df[df["_iso"] == this_iso]
    last_df = df[df["_iso"] == last_iso]

    if this_df.empty and last_df.empty:
        return None

    def _summarise(sub: pd.DataFrame) -> dict:
        if sub.empty:
            return empty_week.copy()
        top_cat = "—"
        if "category" in sub.columns and not sub.empty:
            top_cat = sub.groupby("category")["amount"].sum().idxmax()
        return {
            "spend":        round(float(sub["amount"].sum()), 2),
            "count":        int(len(sub)),
            "top_category": top_cat,
        }

    this_week = _summarise(this_df)
    last_week = _summarise(last_df)

    # Week label e.g. "May 12 – May 18"
    mon = today - timedelta(days=today.weekday())
    sun = mon + timedelta(days=6)
    week_label = f"{mon.strftime('%b %-d')} – {sun.strftime('%b %-d')}"

    return {
        "this_week":   this_week,
        "last_week":   last_week,
        "spend_delta": round(this_week["spend"] - last_week["spend"], 2),
        "count_delta": this_week["count"] - last_week["count"],
        "week_label":  week_label,
    }


# ------------------------------------------------------------------ #
#  5. Home "What's left" — upcoming recurring & days remaining         #
# ------------------------------------------------------------------ #
def upcoming_recurring_this_month(
    all_transactions: pd.DataFrame,
    today: date | None = None,
    horizon_days: int = 31,
) -> list[dict]:
    """
    Predict which recurring charges are still expected before month-end.

    For each detected recurring merchant, take the median day-of-month of
    its historical occurrences as the expected next charge date for the
    current month. If that day is in the future (within horizon_days) and
    we haven't already seen the charge this month, include it.

    Each row: {description, amount, expected_date, days_until, category}
    Sorted by expected_date ascending.
    """
    today = today or date.today()
    out: list[dict] = []

    recurring = detect_recurring_expenses(all_transactions)
    if recurring.empty or all_transactions.empty:
        return out

    df = all_transactions.copy()
    if "transaction_type" in df.columns:
        df = df[df["transaction_type"] == "debit"]
    if df.empty or "date" not in df.columns:
        return out
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])

    cur_ym = f"{today.year:04d}-{today.month:02d}"
    last_dom = monthrange(today.year, today.month)[1]

    for _, r in recurring.iterrows():
        desc = r["description"]
        merch = df[df["description"] == desc]
        if merch.empty:
            continue
        # Already charged this month? Skip.
        already_this_month = (
            (merch["date"].dt.year == today.year)
            & (merch["date"].dt.month == today.month)
        ).any()
        if already_this_month:
            continue

        days = sorted(merch["date"].dt.day.tolist())
        if not days:
            continue
        median_dom = int(np.median(days))
        expected_dom = min(median_dom, last_dom)
        try:
            expected_dt = date(today.year, today.month, expected_dom)
        except ValueError:
            continue

        days_until = (expected_dt - today).days
        # Only future charges within horizon. Allow today (0) but not past.
        if days_until < 0 or days_until > horizon_days:
            continue

        out.append({
            "description":   desc,
            "amount":        float(r["avg_amount"]),
            "expected_date": expected_dt,
            "days_until":    days_until,
            "category":      r.get("category", "Misc"),
        })

    out.sort(key=lambda x: x["expected_date"])
    return out


# ------------------------------------------------------------------ #
#  6. Home Nudges — ranked actionable insights for the landing page    #
# ------------------------------------------------------------------ #
_NUDGE_PRIORITY = {
    "budget_over":          100,
    "anomaly_high":          90,
    "recurring_soon":        85,
    "budget_near":           80,
    "anomaly_medium":        70,
    "recurring_week":        65,
    "unusual_large":         50,
    "anomaly_low":           40,
    "on_pace_good":          10,
}


def _fmt_money(amount: float, symbol: str = "$") -> str:
    return f"{symbol}{amount:,.2f}"


def compute_home_nudges(
    *,
    monthly_summary: pd.DataFrame,
    all_transactions: pd.DataFrame,
    budget_alerts: list[dict] | None = None,
    forecast: dict | None = None,
    currency_symbol: str = "$",
    today: date | None = None,
    max_nudges: int = 3,
) -> list[dict]:
    """
    Build a ranked list of actionable nudges for the home dashboard.

    Sources (in rank order):
      1. Budget overruns (over/near) — from pipeline.alerts
      2. Category anomalies (high/medium/low) — vs 3-month rolling avg
      3. Upcoming recurring charges — predicted from past day-of-month
      4. Unusual large transactions this month vs category history
      5. On-pace positive note (only if nothing else fires)

    Each nudge dict:
      {kind, priority, severity, icon, title, detail}
    """
    today = today or date.today()
    sym = currency_symbol
    nudges: list[dict] = []

    # ── 1. Budget overruns ─────────────────────────────────────────── #
    for a in (budget_alerts or []):
        if a["severity"] == "over":
            kind = "budget_over"
            severity = "high"
            icon = "🚨"
            title = f"{a['category']} is over budget"
            detail = (f"Spent {_fmt_money(a['actual'], sym)} of "
                      f"{_fmt_money(a['budget'], sym)} "
                      f"({a['pct_used']:.0f}%)")
        else:
            kind = "budget_near"
            severity = "medium"
            icon = "⚠️"
            title = f"{a['category']} near budget"
            detail = (f"{a['pct_used']:.0f}% used — "
                      f"{_fmt_money(a['actual'], sym)} of "
                      f"{_fmt_money(a['budget'], sym)}")
        nudges.append({
            "kind":     kind,
            "priority": _NUDGE_PRIORITY[kind],
            "severity": severity,
            "icon":     icon,
            "title":    title,
            "detail":   detail,
        })

    # ── 2. Category anomalies ──────────────────────────────────────── #
    anomalies = detect_spending_anomalies(monthly_summary)
    for a in anomalies[:4]:
        sev = a["severity"]
        kind = f"anomaly_{sev}"
        icon = "🔥" if sev == "high" else "📈" if sev == "medium" else "📊"
        title = f"{a['category']} +{a['pct_over']:.0f}% vs usual"
        detail = (f"{_fmt_money(a['current_spend'], sym)} this month vs "
                  f"{_fmt_money(a['avg_spend'], sym)} 3-mo average")
        nudges.append({
            "kind":     kind,
            "priority": _NUDGE_PRIORITY[kind],
            "severity": sev,
            "icon":     icon,
            "title":    title,
            "detail":   detail,
        })

    # ── 3. Upcoming recurring ──────────────────────────────────────── #
    upcoming = upcoming_recurring_this_month(all_transactions, today=today)
    for u in upcoming[:5]:
        days = u["days_until"]
        if days <= 3:
            kind, severity = "recurring_soon", "high"
            when = "today" if days == 0 else (
                "tomorrow" if days == 1 else f"in {days} days"
            )
        elif days <= 7:
            kind, severity = "recurring_week", "medium"
            when = f"in {days} days"
        else:
            continue  # >7 days out → not urgent
        nudges.append({
            "kind":     kind,
            "priority": _NUDGE_PRIORITY[kind],
            "severity": severity,
            "icon":     "📅",
            "title":    f"{u['description']} renews {when}",
            "detail":   (f"~{_fmt_money(u['amount'], sym)} on "
                         f"{u['expected_date'].strftime('%b %d')}"),
        })

    # ── 4. Unusual single transaction this month ───────────────────── #
    nudges.extend(
        _unusual_large_nudges(all_transactions, today, sym)
    )

    # ── Rank, dedupe by kind+title, cap ────────────────────────────── #
    nudges.sort(key=lambda n: (-n["priority"], n["title"]))
    seen: set[str] = set()
    out: list[dict] = []
    for n in nudges:
        key = f"{n['kind']}::{n['title']}"
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
        if len(out) >= max_nudges:
            break

    # ── 5. Positive fallback ───────────────────────────────────────── #
    if not out and forecast is not None:
        total = forecast.get("total") or {}
        status = total.get("status")
        if status == "under":
            out.append({
                "kind":     "on_pace_good",
                "priority": _NUDGE_PRIORITY["on_pace_good"],
                "severity": "info",
                "icon":     "✅",
                "title":    "You're tracking well this month",
                "detail":   (f"Projected {_fmt_money(total['projected'], sym)} "
                             f"vs {_fmt_money(total['budget'], sym)} budget"),
            })
        elif total.get("projected", 0) > 0:
            out.append({
                "kind":     "on_pace_good",
                "priority": _NUDGE_PRIORITY["on_pace_good"],
                "severity": "info",
                "icon":     "👀",
                "title":    "Nothing urgent — keep an eye on the month",
                "detail":   (f"On pace for {_fmt_money(total['projected'], sym)} "
                             f"by month-end"),
            })

    return out


def _unusual_large_nudges(
    all_transactions: pd.DataFrame,
    today: date,
    sym: str,
    min_amount: float = 75.0,
    multiplier: float = 3.0,
) -> list[dict]:
    """Single-txn outliers in the current month vs prior 3-month per-category median."""
    if all_transactions.empty or "date" not in all_transactions.columns:
        return []

    df = all_transactions.copy()
    if "transaction_type" in df.columns:
        df = df[df["transaction_type"] == "debit"]
    if df.empty:
        return []

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    if df.empty or "category" not in df.columns:
        return []

    cur_mask = (df["date"].dt.year == today.year) & (df["date"].dt.month == today.month)
    cur = df[cur_mask]
    # Prior history: last 90 days before this month
    month_start = pd.Timestamp(today.year, today.month, 1)
    prior_start = month_start - pd.Timedelta(days=90)
    prior = df[(df["date"] >= prior_start) & (df["date"] < month_start)]

    out: list[dict] = []
    if cur.empty or prior.empty:
        return out

    for cat in cur["category"].dropna().unique():
        if cat == "Refund/Credit":
            continue
        cur_cat = cur[cur["category"] == cat]
        prior_cat = prior[prior["category"] == cat]
        if cur_cat.empty or prior_cat.empty:
            continue
        prior_median = float(prior_cat["amount"].median())
        if prior_median <= 0:
            continue
        biggest = cur_cat.loc[cur_cat["amount"].idxmax()]
        amt = float(biggest["amount"])
        if amt < min_amount or amt < prior_median * multiplier:
            continue
        desc = str(biggest.get("description", "Transaction"))
        desc = re.sub(r"\s+", " ", desc).strip()
        # Strip leading date tokens like "04/30/2026 " that some parsers
        # leave glued into the description.
        desc = re.sub(r"^\d{1,2}[/-]\d{1,2}([/-]\d{2,4})?\s+", "", desc)
        if len(desc) > 38:
            desc = desc[:35].rstrip() + "…"
        out.append({
            "kind":     "unusual_large",
            "priority": _NUDGE_PRIORITY["unusual_large"],
            "severity": "medium",
            "icon":     "🔍",
            "title":    f"Large {cat} charge: {_fmt_money(amt, sym)}",
            "detail":   (f"{desc} on "
                         f"{biggest['date'].strftime('%b %d')} — "
                         f"{amt / prior_median:.1f}× your usual"),
        })

    out.sort(key=lambda n: n["title"])
    return out[:2]
