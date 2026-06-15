"""
/goals — savings goals and spending caps with computed progress.

Wraps dashboard.goals_manager so the React frontend has parity with the
Streamlit Goals tab. The goals_manager functions are pure (no Streamlit
calls), so importing them here is safe.
"""

import pandas as pd
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import debt_repo, goal_repo, transaction_repo
from dashboard.goals_manager import (
    ALL_CATEGORIES,
    SAVINGS_TARGET_TIMEFRAMES,
    TIMEFRAME_OPTIONS,
    compute_debt_payoff_progress,
    compute_goal_progress,
    compute_savings_progress,
)
from pipeline.manual_transactions import get_manual_income


router = APIRouter(prefix="/goals", tags=["goals"])


class GoalProgress(BaseModel):
    id: str
    goal_type: str
    name: str | None = None
    category: str
    amount: float
    timeframe_months: int
    timeframe_label: str
    start_date: str
    end_date: str
    created_at: str
    actual: float
    remaining: float
    pct_used: float
    status: str
    linked_debt_id: str | None = None
    months_remaining: int | None = None
    payoff_date: str | None = None
    projected_schedule: list[dict] | None = None


class GoalList(BaseModel):
    spending_limits: list[GoalProgress]
    savings_targets: list[GoalProgress]
    debt_payoffs: list[GoalProgress] = []
    summary: dict[str, int] = Field(
        description="Counts: total / on_track / at_risk / savings_targets / debt_payoffs",
    )


class GoalsMeta(BaseModel):
    categories: list[str]
    spending_timeframes: dict[str, int]
    savings_timeframes: dict[str, int]


class SpendingGoalIn(BaseModel):
    category: str
    amount: float = Field(gt=0)
    timeframe_label: str


class SavingsGoalIn(BaseModel):
    name: str = Field(min_length=1)
    amount: float = Field(gt=0)
    timeframe_label: str


class DebtPayoffGoalIn(BaseModel):
    linked_debt_id: str = Field(min_length=1)


def _income_df(conn, user_id: str, all_transactions: pd.DataFrame) -> pd.DataFrame:
    manual = get_manual_income(user_id)
    if not all_transactions.empty and "category_type" in all_transactions.columns:
        bank = all_transactions[all_transactions["category_type"] == "income"].copy()
    else:
        bank = pd.DataFrame()
    if manual.empty and bank.empty:
        return pd.DataFrame(columns=["amount"])
    if manual.empty:
        bank["source"] = "bank"
        return bank
    if bank.empty:
        manual = manual.copy()
        manual["source"] = manual.get("source", "manual")
        return manual
    manual = manual.copy()
    manual["source"] = manual.get("source", "manual")
    bank["source"] = "bank"
    common = sorted(set(manual.columns) & set(bank.columns))
    return pd.concat([manual[common], bank[common]], ignore_index=True)


@router.get("/meta", response_model=GoalsMeta)
def goals_meta() -> GoalsMeta:
    """Allowed categories + timeframe options for the goal-creation forms."""
    return GoalsMeta(
        categories=ALL_CATEGORIES,
        spending_timeframes=TIMEFRAME_OPTIONS,
        savings_timeframes=SAVINGS_TARGET_TIMEFRAMES,
    )


@router.get("", response_model=GoalList)
def list_goals(user_id: str = Depends(current_user_id)) -> GoalList:
    with get_conn(user_id) as conn:
        goals = goal_repo.list_goals(conn)
        all_transactions = transaction_repo.get_all_transactions(conn)
        monthly_totals = transaction_repo.get_monthly_totals(conn)
        income_df = _income_df(conn, user_id, all_transactions)
        debts = debt_repo.list_debts(conn, user_id)

    debt_map = {d["id"]: d for d in debts}

    spending: list[GoalProgress] = []
    savings:  list[GoalProgress] = []
    payoffs:  list[GoalProgress] = []

    for g in goals:
        gtype = g.get("goal_type", "spending_limit")
        if gtype == "savings_target":
            p = compute_savings_progress(g, income_df, monthly_totals)
            savings.append(GoalProgress(**p))
        elif gtype == "debt_payoff":
            debt = debt_map.get(g.get("linked_debt_id", ""))
            if debt:
                p = compute_debt_payoff_progress(g, debt)
                payoffs.append(GoalProgress(**p))
        else:
            p = compute_goal_progress(g, all_transactions)
            spending.append(GoalProgress(**p))

    on_track = sum(1 for p in spending if p.status == "On Track")
    at_risk  = sum(1 for p in spending if p.status in ("Near Limit", "Over Budget"))
    return GoalList(
        spending_limits=spending,
        savings_targets=savings,
        debt_payoffs=payoffs,
        summary={
            "total":          len(spending),
            "on_track":       on_track,
            "at_risk":        at_risk,
            "savings_targets": len(savings),
            "debt_payoffs":   len(payoffs),
        },
    )


@router.post("/spending", response_model=GoalProgress, status_code=status.HTTP_201_CREATED)
def create_spending_goal(
    payload: SpendingGoalIn,
    user_id: str = Depends(current_user_id),
) -> GoalProgress:
    if payload.category not in ALL_CATEGORIES:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown category. Allowed: {ALL_CATEGORIES}",
            code="bad_category",
        )
    if payload.timeframe_label not in TIMEFRAME_OPTIONS:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown timeframe. Allowed: {list(TIMEFRAME_OPTIONS)}",
            code="bad_timeframe",
        )
    with get_conn(user_id) as conn:
        row = goal_repo.create_goal(
            conn,
            user_id=user_id,
            category=payload.category,
            amount=payload.amount,
            timeframe_months=TIMEFRAME_OPTIONS[payload.timeframe_label],
            timeframe_label=payload.timeframe_label,
            goal_type="spending_limit",
        )
        all_transactions = transaction_repo.get_all_transactions(conn)
    return GoalProgress(**compute_goal_progress(row, all_transactions))


@router.post("/savings", response_model=GoalProgress, status_code=status.HTTP_201_CREATED)
def create_savings_goal(
    payload: SavingsGoalIn,
    user_id: str = Depends(current_user_id),
) -> GoalProgress:
    if payload.timeframe_label not in SAVINGS_TARGET_TIMEFRAMES:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown timeframe. Allowed: {list(SAVINGS_TARGET_TIMEFRAMES)}",
            code="bad_timeframe",
        )
    with get_conn(user_id) as conn:
        row = goal_repo.create_goal(
            conn,
            user_id=user_id,
            category="Savings",
            amount=payload.amount,
            timeframe_months=SAVINGS_TARGET_TIMEFRAMES[payload.timeframe_label],
            timeframe_label=payload.timeframe_label,
            goal_type="savings_target",
            name=payload.name,
        )
        all_transactions = transaction_repo.get_all_transactions(conn)
        monthly_totals = transaction_repo.get_monthly_totals(conn)
        income_df = _income_df(conn, user_id, all_transactions)
    return GoalProgress(**compute_savings_progress(row, income_df, monthly_totals))


@router.post("/debt-payoff", response_model=GoalProgress, status_code=status.HTTP_201_CREATED)
def create_debt_payoff_goal(
    payload: DebtPayoffGoalIn,
    user_id: str = Depends(current_user_id),
) -> GoalProgress:
    with get_conn(user_id) as conn:
        debts = debt_repo.list_debts(conn, user_id)
        debt  = next((d for d in debts if d["id"] == payload.linked_debt_id), None)
        if not debt:
            raise APIError(
                status.HTTP_404_NOT_FOUND,
                "Debt not found.",
                code="debt_not_found",
            )
        row = goal_repo.create_goal(
            conn,
            user_id=user_id,
            category="Debt Payoff",
            amount=float(debt.get("current_balance") or 0),
            timeframe_months=0,
            timeframe_label="Until paid off",
            goal_type="debt_payoff",
            name=debt["name"],
            linked_debt_id=payload.linked_debt_id,
        )
    return GoalProgress(**compute_debt_payoff_progress(row, debt))


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: str,
    user_id: str = Depends(current_user_id),
) -> None:
    with get_conn(user_id) as conn:
        goal_repo.delete_goal(conn, user_id, goal_id)
