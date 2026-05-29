"""
/alerts — live-computed budget overspend alerts (T016).
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from api.deps.auth import current_user_id
from pipeline import alerts as alert_lib


router = APIRouter(prefix="/alerts", tags=["alerts"])


class Alert(BaseModel):
    category: str
    severity: str          # "near" | "over"
    budget: float
    actual: float
    pct_used: float
    overspend: float
    message: str
    year_month: str


class AlertSummary(BaseModel):
    over: int
    near: int
    total: int


class AlertsResponse(BaseModel):
    year_month: str
    summary: AlertSummary
    alerts: list[Alert]


@router.get("", response_model=AlertsResponse)
def get_alerts(
    month: str | None = Query(
        None,
        description="Optional year_month (e.g. 2026-05). Defaults to current month.",
        pattern=r"^\d{4}-\d{2}$",
    ),
    user_id: str = Depends(current_user_id),
) -> AlertsResponse:
    alerts = alert_lib.get_budget_alerts(user_id, year_month=month)
    summary = alert_lib.summarize_alerts(alerts)
    return AlertsResponse(
        year_month=month or alert_lib._current_year_month(),
        summary=AlertSummary(**summary),
        alerts=[Alert(**a) for a in alerts],
    )
