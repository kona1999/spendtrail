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
        assert {"score", "grade", "components", "insights"} == set(result.keys())

    def test_score_in_range(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert 0 <= result["score"] <= 100

    def test_grade_is_letter(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert result["grade"] in {"A", "B", "C", "D", "F"}

    def test_components_has_three_keys(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        assert set(result["components"].keys()) == {"savings_rate", "goal_adherence", "spend_trend"}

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
        result = self._score_with_savings_rate(35.0)   # 35% savings → raw_savings=100
        assert result["grade"] in {"A", "B"}

    def test_negative_savings_lowers_score(self):
        result = self._score_with_savings_rate(-20.0)   # spending > income
        assert result["score"] < 75

    def test_no_income_data_uses_neutral(self):
        result = compute_health_score(EMPTY_DF, EMPTY_DF, NO_GOALS, EMPTY_DF, EMPTY_DF)
        # Neutral savings (50) + neutral goals (70) + neutral trend (70) ≈ 63
        assert result["score"] == pytest.approx(63, abs=5)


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
