"""
Tests for pipeline/forecast.py (T018).

The math depends on `datetime.now()` indirectly via _day_of_month_for(),
so we either freeze time or call forecast_month_end with a year_month
that's NOT the current month — that puts _day_of_month_for() into its
"past/future month → full month" branch (returns days_in_month), which
makes pace_factor == 1.0 and lets us write deterministic assertions.

We also poke the internal helpers directly where it makes the test
clearer.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline import forecast as fc_lib


FAKE_USER = "user-forecast"


def _ms(rows):
    """Build a monthly_summary frame: (year_month, category, total_spend)."""
    return pd.DataFrame(rows, columns=["year_month", "category", "total_spend"])


# ──────────────────────────────────────────────────────────────────────────
#  Helpers
# ──────────────────────────────────────────────────────────────────────────
def test_prior_months_wraps_year():
    assert fc_lib._prior_months("2026-02", 3) == ["2025-11", "2025-12", "2026-01"]
    assert fc_lib._prior_months("2026-05", 3) == ["2026-02", "2026-03", "2026-04"]


def test_days_in_month_known_values():
    assert fc_lib._days_in_month("2026-02") == 28
    assert fc_lib._days_in_month("2024-02") == 29
    assert fc_lib._days_in_month("2026-04") == 30
    assert fc_lib._days_in_month("2026-12") == 31


def test_confidence_buckets():
    assert fc_lib._confidence(1)  == "low"
    assert fc_lib._confidence(6)  == "low"
    assert fc_lib._confidence(7)  == "medium"
    assert fc_lib._confidence(20) == "medium"
    assert fc_lib._confidence(21) == "high"


def test_status_vs_budget():
    assert fc_lib._status_vs_budget(50,   0)   == "no_budget"
    assert fc_lib._status_vs_budget(90,  100)  == "under"
    assert fc_lib._status_vs_budget(105, 100)  == "pace"
    assert fc_lib._status_vs_budget(125, 100)  == "over"


def test_blend_falls_back_to_pace_without_baseline():
    assert fc_lib._blend(pace=300, baseline=0) == 300


def test_blend_weights_60_40():
    # 0.6 * 100 + 0.4 * 200 = 60 + 80 = 140
    assert fc_lib._blend(pace=100, baseline=200) == pytest.approx(140.0)


def test_blend_seasonal_weights_50_30_20():
    # 0.5 * 100 + 0.3 * 200 + 0.2 * 300 = 50 + 60 + 60 = 170
    result = fc_lib._blend(pace=100, baseline=200, seasonal=300, use_seasonal=True)
    assert result == pytest.approx(170.0)


def test_blend_seasonal_skipped_when_seasonal_zero():
    # use_seasonal=True but seasonal==0 → falls back to 2-component
    result = fc_lib._blend(pace=100, baseline=200, seasonal=0, use_seasonal=True)
    assert result == pytest.approx(140.0)  # 0.6 * 100 + 0.4 * 200


def test_has_seasonal_data_false_with_few_months():
    history = _ms([
        ("2025-01", "Food", 400),
        ("2025-02", "Food", 500),
        ("2025-03", "Food", 600),
    ])
    assert fc_lib._has_seasonal_data(history, "2026-02") is False


def test_has_seasonal_data_true_with_full_year():
    # Build 12 consecutive months prior to 2026-02 (2025-02 through 2026-01)
    rows = [(f"2025-{m:02d}", "Food", 500) for m in range(2, 13)]
    rows += [("2026-01", "Food", 500)]
    history = _ms(rows)
    assert fc_lib._has_seasonal_data(history, "2026-02") is True


def test_seasonal_adjustment_pct_above_average():
    # Same month last year = 1200, trailing avg = 1000 → +20%
    assert fc_lib._seasonal_adjustment_pct(1200, 1000) == pytest.approx(20.0)


def test_seasonal_adjustment_pct_below_average():
    # 800 / 1000 - 1 = -20%
    assert fc_lib._seasonal_adjustment_pct(800, 1000) == pytest.approx(-20.0)


def test_seasonal_adjustment_pct_none_when_no_avg():
    assert fc_lib._seasonal_adjustment_pct(500, 0) is None


def _build_full_year_summary(target_ym: str, base_spend: float = 500.0,
                              same_month_multiplier: float = 1.5) -> pd.DataFrame:
    """12 months before target_ym, with the same calendar month having elevated spend."""
    prior_12 = fc_lib._prior_months(target_ym, 12)
    rows = []
    for ym in prior_12:
        spend = base_spend * same_month_multiplier if ym == prior_12[0] else base_spend
        rows.append((ym, "Food", spend))
    return _ms(rows)


def test_forecast_uses_seasonal_blend_with_full_year():
    """When ≥ 12 months of history exist, seasonal component is used."""
    history = _build_full_year_summary("2026-02", base_spend=500.0, same_month_multiplier=1.6)
    # same_month_last_year (Feb 2025) = 800, trailing_12_avg = (800 + 500*11) / 12 = 525
    result = fc_lib.forecast_month_end(history, year_month="2026-02")
    assert result["weighting"].get("seasonal") == fc_lib._SEASONAL_WEIGHT
    cat = next(c for c in result["categories"] if c["category"] == "Food")
    assert cat["seasonal_adjustment_pct"] is not None


def test_forecast_seasonal_pct_none_without_history():
    history = _ms([
        ("2025-01", "Food", 400),
        ("2026-02", "Food", 500),
    ])
    result = fc_lib.forecast_month_end(history, year_month="2026-02")
    assert result["total"]["seasonal_adjustment_pct"] is None
    assert result["weighting"] == {"pace": fc_lib._PACE_WEIGHT, "baseline": fc_lib._BASELINE_WEIGHT}


# ──────────────────────────────────────────────────────────────────────────
#  forecast_month_end — closed-month case (pace_factor == 1.0)
# ──────────────────────────────────────────────────────────────────────────
def test_forecast_empty_inputs():
    """No history, no MTD → everything zero, no categories."""
    result = fc_lib.forecast_month_end(_ms([]), year_month="2025-01")
    assert result["total"]["mtd"] == 0
    assert result["total"]["projected"] == 0
    assert result["categories"] == []


def test_forecast_for_past_month_pace_equals_mtd():
    """When ym is a past month, pace_factor=1 → pace == mtd → projection blends mtd & baseline."""
    history = _ms([
        ("2024-10", "Food", 400),
        ("2024-11", "Food", 500),
        ("2024-12", "Food", 600),
        ("2025-01", "Food", 200),   # MTD for our target month
    ])
    result = fc_lib.forecast_month_end(
        history, year_month="2025-01", budgets={"Food": 500},
    )
    assert result["day_of_month"] == fc_lib._days_in_month("2025-01")  # past month
    cat = next(c for c in result["categories"] if c["category"] == "Food")
    assert cat["mtd"] == 200
    assert cat["pace"] == 200  # pace_factor = 1.0
    # baseline = (400 + 500 + 600) / 3 = 500
    assert cat["baseline"] == 500
    # projected = 0.6 * 200 + 0.4 * 500 = 120 + 200 = 320
    assert cat["projected"] == pytest.approx(320.0)
    assert cat["status"] == "under"  # 320 < 500 budget


def test_forecast_includes_only_categories_with_signal():
    history = _ms([
        ("2024-12", "Food", 500),
        ("2025-01", "Travel", 100),
    ])
    result = fc_lib.forecast_month_end(
        history, year_month="2025-01",
        budgets={"Food": 500, "Travel": 200, "Health": 100},  # Health has nothing
    )
    cats = {c["category"] for c in result["categories"]}
    assert cats == {"Food", "Travel"}  # Health skipped — no signal


def test_forecast_total_status_over():
    """Projection > 120% of budget → status 'over'."""
    history = _ms([
        ("2024-12", "Food", 1000),
        ("2025-01", "Food", 1500),
    ])
    result = fc_lib.forecast_month_end(
        history, year_month="2025-01", budgets={"Food": 1000},
    )
    # pace=1500, baseline=1000 → blend=1300; budget=1000; 130% → over
    assert result["total"]["status"] == "over"


def test_forecast_no_baseline_uses_pure_pace():
    history = _ms([
        ("2025-01", "Food", 200),
    ])
    result = fc_lib.forecast_month_end(
        history, year_month="2025-01", budgets={"Food": 300},
    )
    cat = next(c for c in result["categories"] if c["category"] == "Food")
    assert cat["baseline"] == 0
    assert cat["projected"] == cat["pace"]  # blend → pace only


# ──────────────────────────────────────────────────────────────────────────
#  /forecast endpoint
# ──────────────────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.forecast.forecast_lib.forecast_for_user")
def test_forecast_endpoint_returns_shape(mock_fc, client):
    mock_fc.return_value = {
        "year_month": "2026-05",
        "day_of_month": 15,
        "days_in_month": 31,
        "confidence": "medium",
        "weighting": {"pace": 0.6, "baseline": 0.4},
        "total": {
            "mtd": 1500.0, "baseline": 2000.0, "pace": 3100.0,
            "projected": 2660.0, "budget": 2500.0, "status": "pace",
            "seasonal_adjustment_pct": None,
        },
        "categories": [{
            "category": "Food", "mtd": 500.0, "baseline": 600.0,
            "pace": 1033.33, "projected": 860.0, "budget": 700.0, "status": "pace",
            "seasonal_adjustment_pct": None,
        }],
    }
    r = client.get("/forecast?month=2026-05")
    assert r.status_code == 200
    body = r.json()
    assert body["year_month"] == "2026-05"
    assert body["confidence"] == "medium"
    assert body["total"]["status"] == "pace"
    assert body["categories"][0]["category"] == "Food"
    mock_fc.assert_called_once_with(FAKE_USER, year_month="2026-05")


def test_forecast_endpoint_rejects_bad_month(client):
    r = client.get("/forecast?month=2026/05")
    assert r.status_code == 422


def test_forecast_endpoint_requires_auth():
    plain = TestClient(app)
    r = plain.get("/forecast")
    assert r.status_code == 401
