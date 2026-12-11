"""Canonical category taxonomy: budgets, 50/30/20 and goals see one category list."""
from types import SimpleNamespace

import pandas as pd

from database.repos import budget_repo
from pipeline import analytics
from pipeline.category_taxonomy import LEGACY_ALIASES, canonical, canonicalize, expense_categories


def test_expense_categories_come_from_yaml():
    cats = expense_categories()
    assert "Housing & Bills" in cats and "Transport" in cats and "Subscriptions" in cats
    assert "Income" not in cats and "Financial Movement" not in cats
    assert cats[-1] == "Misc" or "Misc" in cats


def test_every_legacy_alias_targets_a_canonical_category():
    cats = set(expense_categories())
    assert all(target in cats for target in LEGACY_ALIASES.values())


def test_canonical_maps_legacy_and_passes_through_others():
    assert canonical("Utilities") == "Housing & Bills"
    assert canonical("Groceries") == "Food"
    assert canonical("Transport") == "Transport"
    assert canonical(None) is None


def test_canonicalize_folds_dataframe_column():
    df = pd.DataFrame({"category": ["Utilities", "Food", "Groceries"], "total_spend": [1, 2, 3]})
    out = canonicalize(df)
    assert out["category"].tolist() == ["Housing & Bills", "Food", "Food"]
    assert df["category"].tolist()[0] == "Utilities"  # input untouched


def test_every_canonical_category_has_a_bucket():
    assert set(expense_categories()) <= set(analytics.BUCKET_MAP)


def test_503020_counts_rent_and_transport_as_needs():
    ms = pd.DataFrame([
        ("2026-01", "Housing & Bills", 1500.0),
        ("2026-01", "Transport", 200.0),
        ("2026-01", "Utilities", 100.0),       # legacy source → Housing & Bills → Needs
        ("2026-01", "Subscriptions", 50.0),
        ("2026-01", "Shopping", 150.0),
    ], columns=["year_month", "category", "total_spend"])
    res = analytics.classify_503020(ms, income_total=4000.0)
    assert res["by_bucket"]["Needs"] == 1800.0
    assert res["by_bucket"]["Wants"] == 200.0
    assert res["by_bucket"]["Savings"] == 2000.0


def _row(category, limit):
    return SimpleNamespace(category=category, monthly_limit=limit,
                           rollover_enabled=False, rollover_amount=0)


class _FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *_a, **_k):
        return SimpleNamespace(fetchall=lambda: self.rows)


def test_budgets_fold_legacy_rows_into_canonical_categories():
    conn = _FakeConn([_row("Utilities", 200), _row("Food", 500)])
    b = budget_repo.get_budgets(conn, "user-1")
    assert set(b) == set(expense_categories())
    assert b["Housing & Bills"] == 200.0
    assert b["Food"] == 500.0


def test_explicit_canonical_budget_wins_over_legacy_row():
    conn = _FakeConn([_row("Housing & Bills", 1800), _row("Utilities", 200)])
    assert budget_repo.get_budgets(conn, "user-1")["Housing & Bills"] == 1800.0
    conn = _FakeConn([_row("Utilities", 200), _row("Housing & Bills", 1800)])
    assert budget_repo.get_budgets(conn, "user-1")["Housing & Bills"] == 1800.0
