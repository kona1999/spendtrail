"""
Tests for dashboard.period.resolve_period — the pure period-resolution logic
extracted from dashboard/app.py. The new latest_statement_months hint is
the main thing exercised here; it's the fix that prevents "Latest month"
from clipping a credit-card statement that straddles two calendar months.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from dashboard.period import PERIOD_PRESETS, resolve_period


ALL = ["2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]


# ──────────────────────────────────────────────────────────────────────────
#  Existing behaviors (regression coverage for the extract)
# ──────────────────────────────────────────────────────────────────────────
def test_empty_input_returns_empty():
    assert resolve_period("Latest month", []) == []


def test_latest_month_single_calendar_month():
    """Default behavior with no hint — pick the most recent calendar month."""
    assert resolve_period("Latest month", ALL) == ["2026-05"]


def test_last_month_excludes_latest():
    assert resolve_period("Last month", ALL) == ["2026-04"]


def test_last_3_months_excludes_latest():
    assert resolve_period("Last 3 months", ALL) == ["2026-02", "2026-03", "2026-04"]


def test_last_6_months_caps_at_available():
    # before_latest has 5 entries; requesting 6 returns all 5
    assert resolve_period("Last 6 months", ALL) == [
        "2025-12", "2026-01", "2026-02", "2026-03", "2026-04",
    ]


def test_all_time_returns_everything_sorted():
    assert resolve_period("All time", ALL) == sorted(ALL)


def test_custom_range_returns_custom():
    assert resolve_period("Custom range", ALL, custom=["2026-01"]) == ["2026-01"]


def test_custom_range_falls_back_to_all_if_empty():
    assert resolve_period("Custom range", ALL, custom=None) == sorted(ALL)


def test_presets_list_is_stable():
    assert PERIOD_PRESETS[0] == "Latest month"
    assert "Custom range" in PERIOD_PRESETS


# ──────────────────────────────────────────────────────────────────────────
#  THE FIX — latest_statement_months hint
# ──────────────────────────────────────────────────────────────────────────
def test_latest_month_expands_when_statement_straddles_two_months():
    """
    Zolve-style scenario: the most recent statement covers 2026-04 and
    2026-05. With the hint, 'Latest month' returns BOTH months instead
    of clipping to just 2026-05.
    """
    result = resolve_period(
        "Latest month", ALL,
        latest_statement_months=["2026-04", "2026-05"],
    )
    assert result == ["2026-04", "2026-05"]


def test_latest_month_hint_with_single_month_does_not_expand():
    """When the latest statement fits in one month, behavior is unchanged."""
    result = resolve_period(
        "Latest month", ALL,
        latest_statement_months=["2026-05"],
    )
    assert result == ["2026-05"]


def test_latest_month_hint_intersected_with_available_months():
    """
    Safety net: if the hint mentions a month that has no transactions
    in all_months (shouldn't happen, but defensive), drop it.
    """
    result = resolve_period(
        "Latest month",
        ["2026-04", "2026-05"],
        latest_statement_months=["2026-04", "2026-05", "2099-01"],  # bogus future
    )
    assert result == ["2026-04", "2026-05"]


def test_latest_month_hint_with_empty_intersection_falls_back():
    """
    If none of the hinted months are in all_months, fall back to the
    plain single-most-recent-calendar-month behavior rather than
    returning an empty selection.
    """
    result = resolve_period(
        "Latest month", ALL,
        latest_statement_months=["2099-01", "2099-02"],
    )
    assert result == ["2026-05"]


def test_latest_month_hint_does_not_affect_other_presets():
    """The hint is 'Latest month'-specific — other presets ignore it."""
    assert resolve_period(
        "Last 3 months", ALL,
        latest_statement_months=["2026-04", "2026-05"],
    ) == ["2026-02", "2026-03", "2026-04"]
    assert resolve_period(
        "All time", ALL,
        latest_statement_months=["2026-04", "2026-05"],
    ) == sorted(ALL)
