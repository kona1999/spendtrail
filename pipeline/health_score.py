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
    accounts: list[dict] | None = None,
    debts: list[dict] | None = None,
) -> dict:
    """
    Returns:
      score                 — int 0–100
      grade                 — str "A" | "B" | "C" | "D" | "F"
      components            — {savings_rate, goal_adherence, spend_trend,
                               emergency_fund, debt_to_income}
                              each with raw/weighted/weight
      insights              — list[str]  (up to 3 plain-English sentences)
      emergency_fund_months — float  months of expenses covered by liquid savings
      debt_to_income_pct    — float  total monthly EMI as % of monthly income
    """
    components: dict[str, dict] = {}
    insights:   list[str]       = []

    # ── 1. Savings Rate (weight 0.25) ──────────────────────────────── #
    w_savings = 0.25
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

    # ── 2. Goal Adherence (weight 0.20) ───────────────────────────── #
    w_goals = 0.20
    # Include all goal types: spending_limit, savings_target, debt_payoff
    spending_goals = [g for g in goals if g.get("goal_type", "spending_limit")
                      not in ("savings_target", "debt_payoff")]
    if not goals:
        raw_goals = 70.0   # neutral when no goals set at all
    elif not spending_goals:
        raw_goals = 70.0   # only non-spending goals — neutral for this component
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

    # ── 3. Spend Trend (weight 0.20) ──────────────────────────────── #
    w_trend = 0.20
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

    # ── 4. Emergency Fund (weight 0.20) ───────────────────────────── #
    w_ef = 0.20
    liquid_savings = 0.0
    if accounts:
        liquid_savings = sum(
            float(a.get("current_balance", 0) or 0)
            for a in accounts
            if a.get("account_type") in ("checking", "savings")
        )

    # avg monthly spend from the last n_months (or all available)
    avg_monthly_spend: float = 0.0
    if not monthly_totals.empty and "debit" in monthly_totals.columns:
        recent = _recent_months(monthly_totals, n_months)
        mt_window = monthly_totals[monthly_totals["year_month"].isin(recent)] if recent else monthly_totals
        total_debit = float(mt_window["debit"].sum())
        n = max(len(mt_window), 1)
        avg_monthly_spend = total_debit / n

    ef_months: float = 0.0
    if avg_monthly_spend > 0:
        ef_months = liquid_savings / avg_monthly_spend

    if ef_months >= 6:
        raw_ef = 100.0
    elif ef_months >= 3:
        raw_ef = 75.0
    elif ef_months >= 1:
        raw_ef = 40.0
    else:
        raw_ef = 10.0
        if liquid_savings == 0 and accounts is not None:
            insights.append("No liquid savings found — add your checking/savings accounts to track your emergency fund.")
        elif liquid_savings > 0:
            insights.append(f"Emergency fund covers {ef_months:.1f} months of expenses — aim for 3–6 months.")

    weighted_ef = raw_ef * w_ef
    components["emergency_fund"] = {"raw": raw_ef, "weighted": round(weighted_ef, 1), "weight": w_ef}

    # ── 5. Debt-to-Income (weight 0.15) ───────────────────────────── #
    w_dti = 0.15
    total_monthly_emi: float = 0.0
    if debts:
        total_monthly_emi = sum(float(d.get("emi_amount", 0) or 0) for d in debts)

    # monthly_income: reuse income_df sum divided by distinct months
    if not income_df.empty and "amount" in income_df.columns:
        total_income_amt = float(income_df["amount"].sum())
        # estimate month count from monthly_totals window
        recent = _recent_months(monthly_totals, n_months)
        n_inc_months = max(len(recent), 1) if recent else 1
        monthly_income = total_income_amt / n_inc_months
    else:
        monthly_income = 0.0

    dti_pct: float = 0.0
    if monthly_income > 0:
        dti_pct = (total_monthly_emi / monthly_income) * 100
        if dti_pct < 28:
            raw_dti = 100.0
        elif dti_pct < 36:
            raw_dti = 75.0
        elif dti_pct < 50:
            raw_dti = 40.0
        else:
            raw_dti = 0.0
            insights.append(
                f"Debt payments are {dti_pct:.0f}% of your income — "
                "consider reducing EMIs to stay under 36%."
            )
    else:
        raw_dti = 50.0   # neutral when no income data (same as savings_rate fallback)

    weighted_dti = raw_dti * w_dti
    components["debt_to_income"] = {"raw": raw_dti, "weighted": round(weighted_dti, 1),
                                     "weight": w_dti}

    # ── Final score + grade ───────────────────────────────────────── #
    score = int(round(weighted_savings + weighted_goals + weighted_trend + weighted_ef + weighted_dti))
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
        "score":                 score,
        "grade":                 grade,
        "components":            components,
        "insights":              insights[:3],
        "emergency_fund_months": round(ef_months, 2),
        "debt_to_income_pct":    round(dti_pct, 1),
    }


def _recent_months(monthly_totals: pd.DataFrame, n: int) -> list[str]:
    if monthly_totals.empty or "year_month" not in monthly_totals.columns:
        return []
    return sorted(monthly_totals["year_month"].unique())[-n:]
