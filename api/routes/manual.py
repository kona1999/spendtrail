"""
/manual — manual (cash/UPI/transfer) income & expense entries.

Wraps pipeline.manual_transactions, which persists to the same transactions
store the pipeline writes to (so manual entries flow into the Gold views and
every downstream analytic). Adding or deleting an entry refreshes those views.
"""

from datetime import date as date_type

import pandas as pd
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from pipeline import manual_transactions as manual
from pipeline.rag_indexer import index_new_for_user


router = APIRouter(prefix="/manual", tags=["manual"])


class ManualMeta(BaseModel):
    income_categories: list[str]
    expense_categories: list[str]
    payment_modes: list[str]


class ManualTxnIn(BaseModel):
    date: date_type
    description: str = Field(min_length=1)
    amount: float = Field(gt=0)
    category: str = Field(min_length=1)
    transaction_type: str  # "income" | "expense"
    payment_mode: str = "Cash"


class ManualTxnOut(BaseModel):
    id: str
    date: str
    description: str
    amount: float
    category: str
    transaction_type: str
    payment_mode: str
    created_at: str


class ManualList(BaseModel):
    transactions: list[ManualTxnOut]
    total_income: float
    total_expense: float


@router.get("/meta", response_model=ManualMeta)
def manual_meta() -> ManualMeta:
    return ManualMeta(
        income_categories=manual.INCOME_CATEGORIES,
        expense_categories=manual.EXPENSE_CATEGORIES,
        payment_modes=manual.PAYMENT_MODES,
    )


def _to_out(row: dict) -> ManualTxnOut:
    def _iso(v) -> str:
        if v is None or v == "":
            return ""
        ts = pd.Timestamp(v)
        return "" if pd.isna(ts) else ts.isoformat()

    return ManualTxnOut(
        id=str(row.get("id", "")),
        date=_iso(row.get("date")),
        description=str(row.get("description", "")),
        amount=float(row.get("amount", 0) or 0),
        category=str(row.get("category", "")),
        transaction_type=str(row.get("transaction_type", "")),
        payment_mode=str(row.get("payment_mode", "")),
        created_at=_iso(row.get("created_at")),
    )


@router.get("", response_model=ManualList)
def list_manual(user_id: str = Depends(current_user_id)) -> ManualList:
    df = manual.load_manual(user_id)
    rows = [] if df.empty else df.to_dict("records")
    # Sort newest first for display.
    rows.sort(key=lambda r: str(r.get("date", "")), reverse=True)
    out = [_to_out(r) for r in rows]
    income = sum(t.amount for t in out if t.transaction_type == "income")
    expense = sum(t.amount for t in out if t.transaction_type == "expense")
    return ManualList(transactions=out, total_income=income, total_expense=expense)


@router.post("", response_model=ManualTxnOut, status_code=status.HTTP_201_CREATED)
def add_manual(payload: ManualTxnIn, user_id: str = Depends(current_user_id)) -> ManualTxnOut:
    if payload.transaction_type not in ("income", "expense"):
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "transaction_type must be 'income' or 'expense'",
            code="bad_transaction_type",
        )
    row = manual.add_transaction(
        user_id=user_id,
        date=payload.date,
        description=payload.description,
        amount=payload.amount,
        category=payload.category,
        transaction_type=payload.transaction_type,
        payment_mode=payload.payment_mode,
    )
    # Embed the new entry for RAG (T035) — best-effort, no-op when disabled.
    index_new_for_user(user_id)
    return _to_out(row)


@router.delete("/{txn_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_manual(txn_id: str, user_id: str = Depends(current_user_id)) -> None:
    if not manual.delete_transaction(user_id, txn_id):
        raise APIError(status.HTTP_404_NOT_FOUND, "Transaction not found", code="not_found")
