"""
/analytics — derived computations over the Gold layer.

Exposes pipeline.analytics pure functions over HTTP so the React frontend
can render the 50/30/20 split, health score, recurring expenses, etc.
"""

import pandas as pd
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from database.connection import get_read_conn
from database.repos import account_repo, debt_repo, goal_repo, transaction_repo
from pipeline import analytics, health_score, net_worth
from pipeline.manual_transactions import get_manual_income


router = APIRouter(prefix="/analytics", tags=["analytics"])


class FiftyThirtyTwentyResponse(BaseModel):
    by_bucket: dict[str, float] = Field(description="Needs/Wants/Savings amounts")
    pct: dict[str, float] = Field(description="Bucket share as % of income (or spend if no income)")
    rule_target: dict[str, float] = Field(description="Canonical 50/30/20 targets")
    category_map: dict[str, str] = Field(description="Category → bucket map")
    total_spend: float
    has_income: bool


@router.get("/503020", response_model=FiftyThirtyTwentyResponse)
def fifty_thirty_twenty(
    months: list[str] | None = Query(None, description="Optional year_month filter"),
    user_id: str = Depends(current_user_id),
) -> FiftyThirtyTwentyResponse:
    with get_read_conn(user_id) as conn:
        monthly_summary = transaction_repo.get_monthly_summary(conn)
        income_summary = transaction_repo.get_income_summary(conn)

    if months:
        if not monthly_summary.empty and "year_month" in monthly_summary.columns:
            monthly_summary = monthly_summary[monthly_summary["year_month"].isin(months)]
        if not income_summary.empty and "year_month" in income_summary.columns:
            income_summary = income_summary[income_summary["year_month"].isin(months)]

    income_total = float(income_summary["total_income"].sum()) if not income_summary.empty else 0.0
    result = analytics.classify_503020(monthly_summary, income_total=income_total)
    return FiftyThirtyTwentyResponse(**result)


class HealthComponent(BaseModel):
    raw: float
    weighted: float
    weight: float


class HealthScoreResponse(BaseModel):
    score: int
    grade: str
    components: dict[str, HealthComponent]
    insights: list[str]
    emergency_fund_months: float = 0.0
    debt_to_income_pct: float = 0.0


@router.get("/health_score", response_model=HealthScoreResponse)
def health_score_endpoint(
    n_months: int = Query(3, ge=1, le=12, description="Window of recent months to score"),
    user_id: str = Depends(current_user_id),
) -> HealthScoreResponse:
    """Composite financial health score over the last `n_months`."""
    with get_read_conn(user_id) as conn:
        monthly_summary = transaction_repo.get_monthly_summary(conn)
        monthly_totals = transaction_repo.get_monthly_totals(conn)
        all_transactions = transaction_repo.get_all_transactions(conn)
        goals = goal_repo.list_goals(conn)
        accounts = account_repo.list_accounts(conn, user_id)
        debts = debt_repo.list_debts(conn, user_id)

    # Income df: manual entries ∪ bank-detected credits (category_type == "income").
    manual_income = get_manual_income(user_id)
    if (
        not all_transactions.empty
        and "category_type" in all_transactions.columns
    ):
        bank_income = all_transactions[all_transactions["category_type"] == "income"].copy()
    else:
        bank_income = pd.DataFrame()

    if manual_income.empty and bank_income.empty:
        income_df = pd.DataFrame(columns=["amount"])
    elif manual_income.empty:
        bank_income["source"] = "bank"
        income_df = bank_income
    elif bank_income.empty:
        income_df = manual_income.copy()
        income_df["source"] = income_df.get("source", "manual")
    else:
        manual_income = manual_income.copy()
        manual_income["source"] = manual_income.get("source", "manual")
        bank_income["source"] = "bank"
        common = sorted(set(manual_income.columns) & set(bank_income.columns))
        income_df = pd.concat(
            [manual_income[common], bank_income[common]],
            ignore_index=True,
        )

    result = health_score.compute_health_score(
        monthly_summary=monthly_summary,
        monthly_totals=monthly_totals,
        goals=goals,
        all_transactions=all_transactions,
        income_df=income_df,
        n_months=n_months,
        accounts=accounts,
        debts=debts,
    )
    return HealthScoreResponse(**result)


class NetWorthEntry(BaseModel):
    name: str
    type: str
    amount: float
    source: str


class NetWorthResponse(BaseModel):
    net_worth: float
    assets_total: float
    liabilities_total: float
    assets: list[NetWorthEntry]
    liabilities: list[NetWorthEntry]
    has_data: bool


@router.get("/net_worth", response_model=NetWorthResponse)
def net_worth_endpoint(user_id: str = Depends(current_user_id)) -> NetWorthResponse:
    """Assets vs liabilities snapshot (T022) aggregated across accounts, cards, and debts."""
    return NetWorthResponse(**net_worth.compute_net_worth(user_id))
