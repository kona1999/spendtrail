"""
Pure period-resolution logic for the analytics dashboard.

Extracted from dashboard/app.py so it can be unit-tested without importing
Streamlit (which runs UI code at module import time).
"""

from datetime import datetime


PERIOD_PRESETS = [
    "Latest month",
    "Last month",
    "Last 3 months",
    "Last 6 months",
    "This year",
    "All time",
    "Custom range",
]


def resolve_period(
    preset: str,
    all_months: list[str],
    custom: list[str] | None = None,
    latest_statement_months: list[str] | None = None,
) -> list[str]:
    """Convert a preset label into a concrete list of year_month strings.

    Semantics: 'Latest' and 'Last N' are mutually exclusive.
      Latest month  → most recent uploaded statement (may span 2 calendar
                      months when latest_statement_months is supplied — a
                      credit-card statement that closes mid-month covers
                      both the prior month and the new one)
      Last month    → the one statement *before* latest (not latest)
      Last 3 months → the 3 statements before latest (excludes latest)
      Last 6 months → the 6 statements before latest (excludes latest)

    `latest_statement_months` is the list of year_months covered by the
    most-recently uploaded statement (see
    upload_repo.latest_statement_year_months). When provided and it spans
    >1 month, "Latest month" returns the full statement instead of
    clipping to a single calendar month.
    """
    if not all_months:
        return []
    sorted_months = sorted(all_months)
    before_latest = sorted_months[:-1]

    if preset == "Latest month":
        if latest_statement_months and len(latest_statement_months) > 1:
            in_data = [m for m in latest_statement_months if m in sorted_months]
            if in_data:
                return sorted(in_data)
        return [sorted_months[-1]]
    if preset == "Last month":
        return [before_latest[-1]] if before_latest else []
    if preset == "Last 3 months":
        return before_latest[-3:] if before_latest else []
    if preset == "Last 6 months":
        return before_latest[-6:] if before_latest else []
    if preset == "This year":
        current_year = datetime.now().strftime("%Y")
        return [m for m in sorted_months if m.startswith(current_year)] or sorted_months
    if preset == "All time":
        return sorted_months
    if preset == "Custom range":
        return custom if custom else sorted_months
    return sorted_months
