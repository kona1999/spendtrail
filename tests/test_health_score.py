"""
Health score — unit tests for compute_health_score.

All tests use in-memory DataFrames. No DB, no file I/O, no Azure.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.health_score import compute_health_score


# ── Fixtures / helpers ────────────────────────────────────────────────────────


def _monthly_totals(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["year_month", "debit", "credit"])


def _income_df(amounts: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"amount": amounts, "description": ["Salary"] * len(amounts)})


def _summary(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["year_month", "category", "total_spend"])


EMPTY_DF  = pd.DataFrame()
NO_GOALS: list[dict] = []


# ═══════════════════════════════════════════════════════════════════════════════
#  Return-value shape
# ═══════════════════════════════════════════════════════════════════════════════


class TestHealthScoreShape:

    def test_required_keys_present(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert {"score", "grade", "components", "insights",
                "emergency_fund_months", "debt_to_income_pct"} == set(result.keys())

    def test_score_in_range(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert 0 <= result["score"] <= 100

    def test_grade_is_letter(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["grade"] in {"A", "B", "C", "D", "F"}

    def test_components_has_five_keys(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert set(result["components"].keys()) == {
            "savings_rate", "goal_adherence", "spend_trend", "emergency_fund", "debt_to_income"
        }

    def test_insights_is_list(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert isinstance(result["insights"], list)

    def test_insights_max_three(self):
        mt = _monthly_totals([
            ("2024-01", 2000.0, 0.0),
            ("2024-02", 3000.0, 0.0),
            ("2024-03", 5000.0, 0.0),
        ])
        inc = _income_df([500.0])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc)
        assert len(result["insights"]) <= 3


# ═══════════════════════════════════════════════════════════════════════════════
#  Grading thresholds
# ═══════════════════════════════════════════════════════════════════════════════


class TestGradeThresholds:

    def _score_with_savings_rate(self, pct: float) -> dict:
        """Return health score when savings rate = pct%."""
        income = 10_000.0
        spend  = income * (1 - pct / 100)
        mt  = _monthly_totals([("2024-01", spend, 0.0)])
        inc = _income_df([income])
        return compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc)

    def test_high_savings_gives_good_grade(self):
        # 35% savings → raw_savings=100; no accounts → ef drags slightly; expect B or C
        result = self._score_with_savings_rate(35.0)
        assert result["grade"] in {"A", "B", "C"}
        assert result["score"] >= 60

    def test_negative_savings_lowers_score(self):
        result = self._score_with_savings_rate(-20.0)   # spending > income
        assert result["score"] < 75

    def test_no_income_data_uses_neutral(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        # savings(50)*0.25 + goals(70)*0.20 + trend(70)*0.20 + ef(10)*0.20 + dti(50)*0.15
        # = 12.5 + 14 + 14 + 2 + 7.5 = 50
        assert result["score"] == pytest.approx(50, abs=5)


# ═══════════════════════════════════════════════════════════════════════════════
#  Spend trend component
# ═══════════════════════════════════════════════════════════════════════════════


class TestSpendTrend:

    def test_flat_spend_gives_neutral_trend(self):
        mt = _monthly_totals([
            ("2024-01", 1000.0, 0.0),
            ("2024-02", 1000.0, 0.0),
            ("2024-03", 1000.0, 0.0),
        ])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["components"]["spend_trend"]["raw"] == pytest.approx(70.0)

    def test_declining_spend_gives_max_trend(self):
        mt = _monthly_totals([
            ("2024-01", 1200.0, 0.0),
            ("2024-02", 1100.0, 0.0),
            ("2024-03", 1000.0, 0.0),
        ])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["components"]["spend_trend"]["raw"] == pytest.approx(100.0)

    def test_sharply_rising_spend_gives_low_trend(self):
        mt = _monthly_totals([
            ("2024-01", 1000.0, 0.0),
            ("2024-02", 1400.0, 0.0),
            ("2024-03", 2000.0, 0.0),
        ])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["components"]["spend_trend"]["raw"] < 50.0

    def test_single_month_uses_neutral_trend(self):
        mt = _monthly_totals([("2024-01", 1000.0, 0.0)])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["components"]["spend_trend"]["raw"] == pytest.approx(70.0)

    def test_empty_monthly_totals_uses_neutral_trend(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["components"]["spend_trend"]["raw"] == pytest.approx(70.0)


# ═══════════════════════════════════════════════════════════════════════════════
#  Edge cases
# ═══════════════════════════════════════════════════════════════════════════════


class TestEdgeCases:

    def test_score_never_below_zero(self):
        mt  = _monthly_totals([
            ("2024-01", 500.0, 0.0),
            ("2024-02", 5000.0, 0.0),
        ])
        inc = _income_df([100.0])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc)
        assert result["score"] >= 0

    def test_score_never_above_100(self):
        mt  = _monthly_totals([("2024-01", 100.0, 0.0)])
        inc = _income_df([10_000.0])
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc)
        assert result["score"] <= 100

    def test_component_weights_sum_to_1(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        total_weight = sum(c["weight"] for c in result["components"].values())
        assert total_weight == pytest.approx(1.0)


# ═══════════════════════════════════════════════════════════════════════════════
#  Emergency fund component (I001)
# ═══════════════════════════════════════════════════════════════════════════════


def _accounts(*rows: tuple) -> list[dict]:
    """rows: (account_type, current_balance)"""
    return [{"account_type": t, "current_balance": b, "id": f"a{i}"}
            for i, (t, b) in enumerate(rows)]


def _mt_avg_spend(monthly_spend: float, n: int = 3) -> pd.DataFrame:
    """Build monthly_totals where avg monthly debit == monthly_spend."""
    return _monthly_totals([(f"2024-{m:02d}", monthly_spend, 0.0) for m in range(1, n + 1)])


class TestEmergencyFund:

    def test_ef_months_present_in_result(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=[])
        assert "emergency_fund_months" in result

    def test_six_plus_months_scores_100(self):
        # 6000 liquid / 1000 avg spend = 6.0 months → raw 100
        accts = _accounts(("checking", 3000.0), ("savings", 3000.0))
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=accts)
        assert result["components"]["emergency_fund"]["raw"] == pytest.approx(100.0)
        assert result["emergency_fund_months"] == pytest.approx(6.0)

    def test_three_to_six_months_scores_75(self):
        # 4500 / 1000 = 4.5 months
        accts = _accounts(("checking", 4500.0))
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=accts)
        assert result["components"]["emergency_fund"]["raw"] == pytest.approx(75.0)

    def test_one_to_three_months_scores_40(self):
        # 2000 / 1000 = 2.0 months
        accts = _accounts(("savings", 2000.0))
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=accts)
        assert result["components"]["emergency_fund"]["raw"] == pytest.approx(40.0)

    def test_under_one_month_scores_10(self):
        # 500 / 1000 = 0.5 months
        accts = _accounts(("checking", 500.0))
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=accts)
        assert result["components"]["emergency_fund"]["raw"] == pytest.approx(10.0)

    def test_investment_accounts_excluded_from_liquid(self):
        # Only investment account — not liquid
        accts = _accounts(("investment", 50_000.0))
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=accts)
        assert result["emergency_fund_months"] == pytest.approx(0.0)
        assert result["components"]["emergency_fund"]["raw"] == pytest.approx(10.0)

    def test_no_accounts_arg_gives_neutral_ef(self):
        # accounts=None (default) — no insight emitted, ef_months=0
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["emergency_fund_months"] == pytest.approx(0.0)

    def test_empty_accounts_list_emits_insight(self):
        mt = _mt_avg_spend(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      accounts=[])
        assert any("emergency fund" in s.lower() or "checking" in s.lower()
                   for s in result["insights"])

    def test_ef_raises_overall_score_when_funded(self):
        # Fully funded EF should push score higher than baseline
        accts = _accounts(("savings", 6000.0))
        mt = _mt_avg_spend(1000.0)
        baseline = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF)
        funded   = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                        accounts=accts)
        assert funded["score"] > baseline["score"]


# ═══════════════════════════════════════════════════════════════════════════════
#  Debt-to-Income component (I002)
# ═══════════════════════════════════════════════════════════════════════════════


def _debts(*rows: tuple) -> list[dict]:
    """rows: (emi_amount,)"""
    return [{"emi_amount": emi, "id": f"d{i}"} for i, (emi,) in enumerate(rows)]


def _income_monthly(monthly_amount: float, n: int = 3) -> pd.DataFrame:
    return _income_df([monthly_amount * n])


class TestDebtToIncome:

    def test_dti_pct_present_in_result(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      debts=[])
        assert "debt_to_income_pct" in result

    def test_under_28_pct_scores_100(self):
        # EMI 200 / income 1000 = 20% < 28
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        ds  = _debts((200.0,))
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=ds)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(100.0)
        assert result["debt_to_income_pct"] == pytest.approx(20.0, abs=2)

    def test_28_to_36_pct_scores_75(self):
        # EMI 310 / income 1000 = 31%
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        ds  = _debts((310.0,))
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=ds)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(75.0)

    def test_36_to_50_pct_scores_40(self):
        # EMI 420 / income 1000 = 42%
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        ds  = _debts((420.0,))
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=ds)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(40.0)

    def test_over_50_pct_scores_0_and_emits_insight(self):
        # EMI 600 / income 1000 = 60%
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        ds  = _debts((600.0,))
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=ds)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(0.0)
        assert any("debt" in s.lower() or "emi" in s.lower() for s in result["insights"])

    def test_no_income_gives_neutral_dti(self):
        ds = _debts((500.0,))
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF,
                                      debts=ds)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(50.0)
        assert result["debt_to_income_pct"] == pytest.approx(0.0)

    def test_no_debts_scores_100(self):
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=[])
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(100.0)
        assert result["debt_to_income_pct"] == pytest.approx(0.0)

    def test_dti_none_arg_with_income_gives_100(self):
        # debts=None → EMI treated as 0 → DTI 0% → score 100 (no debt is healthy)
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        result = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc)
        assert result["components"]["debt_to_income"]["raw"] == pytest.approx(100.0)

    def test_high_dti_lowers_overall_score(self):
        mt  = _mt_avg_spend(1000.0)
        inc = _income_monthly(1000.0)
        low_debt  = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=_debts((100.0,)))
        high_debt = compute_health_score(EMPTY_DF, mt, NO_GOALS, EMPTY_DF, inc, debts=_debts((700.0,)))
        assert low_debt["score"] > high_debt["score"]
