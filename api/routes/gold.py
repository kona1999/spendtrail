"""
/gold — read-only access to the Gold materialized views.

View names map to transaction_repo getters one-to-one.
"""

from typing import Callable

import pandas as pd
from fastapi import APIRouter, Depends, Query, status

from api import cache as gold_cache
from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_read_conn
from database.repos import transaction_repo


router = APIRouter(prefix="/gold", tags=["gold"])


# view name → fetcher function returning a DataFrame
_VIEWS: dict[str, Callable] = {
    "monthly_summary":  transaction_repo.get_monthly_summary,
    "cashflow_summary":   transaction_repo.get_cashflow_summary,
    "splitwise_summary":  transaction_repo.get_splitwise_summary,
    "category_totals":  transaction_repo.get_category_totals,
    "top_merchants":    transaction_repo.get_top_merchants,
    "monthly_totals":   transaction_repo.get_monthly_totals,
    "income_summary":   transaction_repo.get_income_summary,
    "all_transactions": transaction_repo.get_all_transactions,
}


def _df_to_records(df: pd.DataFrame) -> list[dict]:
    if df.empty:
        return []
    # Stringify dates so JSON serializes cleanly
    for col in df.select_dtypes(include=["datetime64[ns]", "datetime64"]).columns:
        df[col] = df[col].dt.strftime("%Y-%m-%d")
    if "date" in df.columns:
        df["date"] = df["date"].astype(str)
    return df.to_dict(orient="records")


@router.get("/views", tags=["gold"])
def list_views() -> dict:
    """Enumerate the available Gold views."""
    return {"views": sorted(_VIEWS.keys())}


@router.get("/{view}")
def get_view(
    view: str,
    months: list[str] | None = Query(
        None,
        description="Optional year_month filter, e.g. months=2026-04&months=2026-05",
    ),
    user_id: str = Depends(current_user_id),
) -> dict:
    fetcher = _VIEWS.get(view)
    if not fetcher:
        raise APIError(
            status.HTTP_404_NOT_FOUND,
            f"Unknown view '{view}'. Available: {sorted(_VIEWS)}",
            code="unknown_view",
        )

    # Cache-aside: try Redis first (full unfiltered records), fall through to DB.
    rows = gold_cache.get_gold(user_id, view)
    if rows is None:
        with get_read_conn(user_id) as conn:
            df = fetcher(conn)
        rows = _df_to_records(df)
        gold_cache.set_gold(user_id, view, rows)

    # Apply month filter in Python so we cache one entry per view (not per combo).
    if months:
        month_set = set(months)
        rows = [r for r in rows if r.get("year_month") in month_set]

    return {
        "view":  view,
        "rows":  rows,
        "count": int(len(rows)),
    }
