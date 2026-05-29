"""
Analytics — unit tests for classify_503020 and detect_recurring_expenses.

These functions are pure-compute (no DB, no file I/O, no Azure) so every
test builds its own in-memory DataFrame and asserts on the return value.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.analytics import classify_503020, detect_recurring_expenses


# ── Helpers ──────────────────────────────────────────────────────────────────


def _monthly_summary(rows: list[tuple]) -> pd.DataFrame:
    """Build a monthly_summary DataFrame from (year_month, category, total_spend) tuples."""
    return pd.DataFrame(rows, columns=["year_month", "category", "total_spend"])


def _transactions(rows: list[tuple]) -> pd.DataFrame:
    """Build an all_transactions DataFrame from (description, amount, year_month, type) tuples."""
    return pd.DataFrame(rows, columns=["description", "amount", "year_month", "transaction_type"])


# ═══════════════════════════════════════════════════════════════════════════════
#  classify_503020
# ═══════════════════════════════════════════════════════════════════════════════


class TestClassify503020:

    def test_empty_df_returns_zeros(self):
        result = classify_503020(pd.DataFrame())
        assert result["total_spend"] == 0.0
        assert result["by_bucket"] == {"Needs": 0.0, "Wants": 0.0, "Savings": 0.0}

    def test_missing_category_column_returns_zeros(self):
        df = pd.DataFrame({"year_month": ["2024-01"], "total_spend": [100.0]})
        result = classify_503020(df)
        assert result["total_spend"] == 0.0

    def test_needs_bucket_assigned(self):
        # Food and Utilities are Needs
        df = _monthly_summary([
            ("2024-01", "Food",      500.0),
            ("2024-01", "Utilities", 200.0),
        ])
        result = classify_503020(df)
        assert result["by_bucket"]["Needs"] == pytest.approx(700.0)
        assert result["by_bucket"]["Wants"] == pytest.approx(0.0)

    def test_wants_bucket_assigned(self):
        # Entertainment and Shopping are Wants
        df = _monthly_summary([
            ("2024-01", "Entertainment", 300.0),
            ("2024-01", "Shopping",      200.0),
        ])
        result = classify_503020(df)
        assert result["by_bucket"]["Wants"] == pytest.approx(500.0)
        assert result["by_bucket"]["Needs"] == pytest.approx(0.0)

    def test_savings_computed_from_income(self):
        df = _monthly_summary([("2024-01", "Food", 600.0)])
        result = classify_503020(df, income_total=1000.0)
        assert result["by_bucket"]["Savings"] == pytest.approx(400.0)
        assert result["has_income"] is True

    def test_savings_zero_when_spend_exceeds_income(self):
        df = _monthly_summary([("2024-01", "Food", 1500.0)])
        result = classify_503020(df, income_total=1000.0)
        assert result["by_bucket"]["Savings"] == pytest.approx(0.0)

    def test_no_income_savings_is_zero(self):
        df = _monthly_summary([("2024-01", "Food", 800.0)])
        result = classify_503020(df, income_total=0.0)
        assert result["by_bucket"]["Savings"] == pytest.approx(0.0)
        assert result["has_income"] is False

    def test_percentages_sum_to_100_with_income(self):
        df = _monthly_summary([
            ("2024-01", "Food",          500.0),
            ("2024-01", "Entertainment", 300.0),
        ])
        result = classify_503020(df, income_total=1000.0)
        pct = result["pct"]
        total_pct = pct["Needs"] + pct["Wants"] + pct["Savings"]
        assert total_pct == pytest.approx(100.0, abs=0.5)

    def test_refund_credit_excluded(self):
        df = _monthly_summary([
            ("2024-01", "Food",          500.0),
            ("2024-01", "Refund/Credit", 100.0),
        ])
        result = classify_503020(df)
        assert result["total_spend"] == pytest.approx(500.0)

    def test_rule_target_always_present(self):
        result = classify_503020(pd.DataFrame())
        assert result["rule_target"] == {"Needs": 50, "Wants": 30, "Savings": 20}

    def test_multi_month_aggregated(self):
        df = _monthly_summary([
            ("2024-01", "Food", 300.0),
            ("2024-02", "Food", 400.0),
        ])
        result = classify_503020(df)
        assert result["by_bucket"]["Needs"] == pytest.approx(700.0)


# ═══════════════════════════════════════════════════════════════════════════════
#  detect_recurring_expenses
# ═══════════════════════════════════════════════════════════════════════════════


class TestDetectRecurringExpenses:

    def test_empty_df_returns_empty(self):
        result = detect_recurring_expenses(pd.DataFrame())
        assert result.empty

    def test_missing_required_columns_returns_empty(self):
        df = pd.DataFrame({"description": ["Netflix"]})
        result = detect_recurring_expenses(df)
        assert result.empty

    def test_single_month_not_recurring(self):
        df = _transactions([
            ("Netflix", 15.99, "2024-01", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        assert result.empty

    def test_two_months_same_amount_is_recurring(self):
        df = _transactions([
            ("Netflix", 15.99, "2024-01", "debit"),
            ("Netflix", 15.99, "2024-02", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        assert len(result) == 1
        assert result.iloc[0]["description"] == "Netflix"
        assert result.iloc[0]["months_seen"] == 2

    def test_avg_amount_correct(self):
        df = _transactions([
            ("Spotify", 9.99, "2024-01", "debit"),
            ("Spotify", 9.99, "2024-02", "debit"),
            ("Spotify", 9.99, "2024-03", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        assert result.iloc[0]["avg_amount"] == pytest.approx(9.99)

    def test_high_variance_not_recurring(self):
        # Amount swings wildly — not a subscription
        df = _transactions([
            ("AMAZON", 12.50, "2024-01", "debit"),
            ("AMAZON", 250.0, "2024-02", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2, amount_tolerance=0.20)
        assert result.empty

    def test_credits_excluded(self):
        df = _transactions([
            ("SALARY", 5000.0, "2024-01", "credit"),
            ("SALARY", 5000.0, "2024-02", "credit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        assert result.empty

    def test_sorted_by_avg_amount_desc(self):
        df = _transactions([
            ("Rent",    1500.0, "2024-01", "debit"),
            ("Rent",    1500.0, "2024-02", "debit"),
            ("Netflix",   15.99, "2024-01", "debit"),
            ("Netflix",   15.99, "2024-02", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        assert result.iloc[0]["description"] == "Rent"
        assert result.iloc[1]["description"] == "Netflix"

    def test_output_columns_present(self):
        df = _transactions([
            ("Gym", 45.0, "2024-01", "debit"),
            ("Gym", 45.0, "2024-02", "debit"),
        ])
        result = detect_recurring_expenses(df, min_months=2)
        for col in ["description", "avg_amount", "months_seen", "month_list"]:
            assert col in result.columns
