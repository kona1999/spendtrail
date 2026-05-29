"""
/budget — get/set monthly budgets, compute budget-vs-actual.
"""

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import budget_repo, transaction_repo
from pipeline import budget_manager


router = APIRouter(prefix="/budget", tags=["budget"])


class BudgetMap(BaseModel):
    budgets: dict[str, float] = Field(
        description="Mapping of category → monthly limit (e.g. {'Food': 500})",
    )


class ActualRow(BaseModel):
    category: str
    budget: float
    actual: float
    variance: float
    pct_used: float
    status: str


@router.get("", response_model=BudgetMap)
def get_budgets(user_id: str = Depends(current_user_id)) -> BudgetMap:
    return BudgetMap(budgets=budget_manager.load_budgets(user_id))


@router.put("", response_model=BudgetMap)
def update_budgets(payload: BudgetMap, user_id: str = Depends(current_user_id)) -> BudgetMap:
    unknown = set(payload.budgets) - set(budget_repo.ALL_CATEGORIES)
    if unknown:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown categories: {sorted(unknown)}. Allowed: {budget_repo.ALL_CATEGORIES}",
            code="unknown_category",
        )
    budget_manager.save_budgets(user_id, payload.budgets)
    return BudgetMap(budgets=budget_manager.load_budgets(user_id))


@router.get("/actuals", response_model=list[ActualRow])
def budget_actuals(
    months: list[str] = Query(..., description="One or more year_month values, e.g. 2026-04"),
    user_id: str = Depends(current_user_id),
) -> list[ActualRow]:
    """Compute budget vs actual for the given months."""
    with get_conn(user_id) as conn:
        monthly_summary = transaction_repo.get_monthly_summary(conn)
    df = budget_manager.compute_budget_vs_actual(monthly_summary, months, user_id)
    return [ActualRow(**row) for row in df.to_dict(orient="records")]
