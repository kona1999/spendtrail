"""
/forecast — month-end spend forecast (T018).
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from api.deps.auth import current_user_id
from pipeline import forecast as forecast_lib


router = APIRouter(prefix="/forecast", tags=["forecast"])


class ForecastTotal(BaseModel):
    mtd: float
    baseline: float
    pace: float
    projected: float
    budget: float
    status: str                              # under | pace | over | no_budget
    seasonal_adjustment_pct: float | None = None


class CategoryForecast(BaseModel):
    category: str
    mtd: float
    baseline: float
    pace: float
    projected: float
    budget: float
    status: str
    seasonal_adjustment_pct: float | None = None


class ForecastResponse(BaseModel):
    year_month: str
    day_of_month: int
    days_in_month: int
    confidence: str       # low | medium | high
    weighting: dict[str, float]
    total: ForecastTotal
    categories: list[CategoryForecast]


@router.get("", response_model=ForecastResponse)
def get_forecast(
    month: str | None = Query(
        None,
        description="Optional year_month (e.g. 2026-05). Defaults to current month.",
        pattern=r"^\d{4}-\d{2}$",
    ),
    user_id: str = Depends(current_user_id),
) -> ForecastResponse:
    result = forecast_lib.forecast_for_user(user_id, year_month=month)
    return ForecastResponse(**result)
