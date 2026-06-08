"""
/card-accounts — read-only view of credit card payment data parsed from PDFs.
"""

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.deps.auth import current_user_id
from database.connection import get_conn
from database.repos import card_repo


router = APIRouter(prefix="/card-accounts", tags=["card-accounts"])


class CardAccountOut(BaseModel):
    bank: str
    nickname: str | None
    credit_limit: float | None
    statement_balance: float | None
    min_payment: float | None
    payment_due_date: date | None
    available_credit: float | None
    statement_month: str | None


@router.get("", response_model=list[CardAccountOut])
def list_card_accounts(user_id: str = Depends(current_user_id)) -> list[CardAccountOut]:
    with get_conn(user_id) as conn:
        rows = card_repo.get_card_accounts(conn, user_id)
    return [CardAccountOut(**r) for r in rows]
