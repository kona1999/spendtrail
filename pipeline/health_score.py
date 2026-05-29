"""
SpendTrail — Financial Health Score computation.
Returns a 0–100 score from three weighted components.
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))


def compute_health_score(
    monthly_summary: pd.DataFrame,
    monthly_totals: pd.DataFrame,
    goals: list[dict],
    all_transactions: pd.DataFrame,
    income_df: pd.DataFrame,
    n_months: int = 3,
) -> dict:
    """
    Returns:
      score      — int 0–100
      grade      — str "A" | "B" | "C" | "D" | "F"
      components — {savings_rate, goal_adherence, spend_trend} each with raw/weighted/weight
      insights   — list[str]  (up to 3 plain-English sentences)
    """
    components: dict[str, dict] = {}
    insights:   list[str]       = []

    # ── 1. Savings Rate (weight 0.40) ──────────────────────────────── #
    w_savings = 0.40
    if income_df.empty or "amount" not in income_df.columns:
        raw_savings = 50.0   # neutral when no income data
        insights.append("Add income via Manual Entry to get a savings-rate score.")
    else:
        recent_months = _recent_months(monthly_totals, n_months)
        if recent_months:
            mt_filtered = monthly_totals[monthly_totals["year_month"].isin(recent_months)]
        else:
            mt_filtered = monthly_totals

        total_spend  = float(mt_filtered["debit"].sum()) if "debit" in mt_filtered.columns else 0.0
        total_income = float(income_df["amount"].sum())

        if total_income <= 0:
            raw_savings = 50.0
        else:
            savings_rate_pct = (total_income - total_spend) / total_income * 100
            if savings_rate_pct >= 30:
                raw_savings = 100.0
            elif savings_rate_pct >= 20:
                raw_savings = 80.0
            elif savings_rate_pct >= 10:
                raw_savings = 60.0
            elif savings_rate_pct >= 0:
                raw_savings = 40.0
            else:
                raw_savings = 0.0
                insights.append("You're spending more than you earn — review your expenses.")

    weighted_savings = raw_savings * w_savings
    components["savings_rate"] = {"raw": raw_savings, "weighted": round(weighted_savings, 1),
                                  "weight": w_savings}

    # ── 2. Goal Adherence (weight 0.30) ───────────────────────────── #
    w_goals = 0.30
    spending_goals = [g for g in goals if g.get("goal_type", "spending_limit") == "spending_limit"]
    if not spending_goals:
        raw_goals = 70.0   # neutral when no goals set
    else:
        try:
            from goals_manager import compute_goal_progress
            status_scores = {"On Track": 100, "Near Limit": 60, "Over Budget": 0}
            per_goal = [
                status_scores.get(compute_goal_progress(g, all_transactions)["status"], 50)
                for g in spending_goals
            ]
            raw_goals = float(sum(per_goal) / len(per_goal))
        except Exception:
            raw_goals = 70.0

    weighted_goals = raw_goals * w_goals
    components["goal_adherence"] = {"raw": raw_goals, "weighted": round(weighted_goals, 1),
                                    "weight": w_goals}
    if raw_goals < 50:
        insights.append("Several spending goals are over budget — consider adjusting limits.")

    # ── 3. Spend Trend (weight 0.30) ──────────────────────────────── #
    w_trend = 0.30
    if monthly_totals.empty or "debit" not in monthly_totals.columns:
        raw_trend = 70.0
    else:
        sorted_mt = monthly_totals.sort_values("year_month")
        debits    = sorted_mt["debit"].tolist()
        if len(debits) < 2:
            raw_trend = 70.0
        else:
            recent = debits[-(n_months + 1):]   # need n+1 points for n deltas
            deltas = []
            for i in range(1, len(recent)):
                prev = recent[i - 1]
                if prev > 0:
                    deltas.append((recent[i] - prev) / prev * 100)

            if not deltas:
                raw_trend = 70.0
            else:
                avg_delta = sum(deltas) / len(deltas)
                if avg_delta <= -5:
                    raw_trend = 100.0
                elif avg_delta <= 5:
                    raw_trend = 70.0
                elif avg_delta <= 15:
                    raw_trend = 50.0
                elif avg_delta <= 30:
                    raw_trend = 30.0
                else:
                    raw_trend = 0.0
                    insights.append(
                        f"Spending has grown by ~{avg_delta:.0f}% per month recently — "
                        "track the drivers in Spending Tracker."
                    )

    weighted_trend = raw_trend * w_trend
    components["spend_trend"] = {"raw": raw_trend, "weighted": round(weighted_trend, 1),
                                 "weight": w_trend}

    # ── Final score + grade ───────────────────────────────────────── #
    score = int(round(weighted_savings + weighted_goals + weighted_trend))
    score = max(0, min(100, score))

    if score >= 90:
        grade = "A"
    elif score >= 75:
        grade = "B"
    elif score >= 60:
        grade = "C"
    elif score >= 45:
        grade = "D"
    else:
        grade = "F"

    # Fallback insight if none generated
    if not insights:
        if score >= 75:
            insights.append("Your finances look healthy — keep it up!")
        elif score >= 50:
            insights.append("Good progress. Focus on saving more each month.")
        else:
            insights.append("Review your spending categories and set goals to improve your score.")

    return {
        "score":      score,
        "grade":      grade,
        "components": components,
        "insights":   insights[:3],
    }


def _recent_months(monthly_totals: pd.DataFrame, n: int) -> list[str]:
    if monthly_totals.empty or "year_month" not in monthly_totals.columns:
        return []
    return sorted(monthly_totals["year_month"].unique())[-n:]
