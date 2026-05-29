"""
/debts — debt and EMI tracking (T017).

Mirrors the shape of /accounts. Both endpoints return list + aggregate
totals so the home panel can render the header without a second call.
"""

from datetime import date

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import debt_repo


router = APIRouter(prefix="/debts", tags=["debts"])


class DebtIn(BaseModel):
    name: str = Field(min_length=1)
    debt_type: str = Field(default="personal")
    lender: str | None = None
    principal_amount: float = 0.0
    current_balance: float = 0.0
    interest_rate_pct: float = 0.0
    emi_amount: float = 0.0
    emi_due_day: int | None = Field(default=None, ge=1, le=28)
    start_date: date | None = None
    tenure_months: int | None = Field(default=None, gt=0)
    notes: str | None = None


class DebtPatch(BaseModel):
    name: str | None = None
    debt_type: str | None = None
    lender: str | None = None
    principal_amount: float | None = None
    current_balance: float | None = None
    interest_rate_pct: float | None = None
    emi_amount: float | None = None
    emi_due_day: int | None = Field(default=None, ge=1, le=28)
    start_date: date | None = None
    tenure_months: int | None = Field(default=None, gt=0)
    notes: str | None = None


class DebtOut(BaseModel):
    id: str
    name: str
    debt_type: str
    lender: str
    principal_amount: float
    current_balance: float
    interest_rate_pct: float
    emi_amount: float
    emi_due_day: int | None
    start_date: str | None
    tenure_months: int | None
    notes: str
    balance_updated_at: str
    created_at: str


class DebtList(BaseModel):
    debts: list[DebtOut]
    total_outstanding: float
    total_monthly_emi: float


@router.get("", response_model=DebtList)
def list_debts(user_id: str = Depends(current_user_id)) -> DebtList:
    with get_conn(user_id) as conn:
        rows = debt_repo.list_debts(conn, user_id)
        total_out = debt_repo.total_outstanding(conn, user_id)
        total_emi = debt_repo.total_monthly_emi(conn, user_id)
    return DebtList(
        debts=[DebtOut(**r) for r in rows],
        total_outstanding=total_out,
        total_monthly_emi=total_emi,
    )


@router.post("", response_model=DebtOut, status_code=status.HTTP_201_CREATED)
def create_debt(payload: DebtIn, user_id: str = Depends(current_user_id)) -> DebtOut:
    try:
        with get_conn(user_id) as conn:
            row = debt_repo.create_debt(
                conn,
                user_id=user_id,
                name=payload.name,
                debt_type=payload.debt_type,
                lender=payload.lender,
                principal_amount=payload.principal_amount,
                current_balance=payload.current_balance,
                interest_rate_pct=payload.interest_rate_pct,
                emi_amount=payload.emi_amount,
                emi_due_day=payload.emi_due_day,
                start_date=payload.start_date,
                tenure_months=payload.tenure_months,
                notes=payload.notes,
            )
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_debt")
    return DebtOut(**row)


@router.get("/{debt_id}", response_model=DebtOut)
def get_debt(debt_id: str, user_id: str = Depends(current_user_id)) -> DebtOut:
    with get_conn(user_id) as conn:
        row = debt_repo.get_debt(conn, user_id, debt_id)
    if not row:
        raise APIError(status.HTTP_404_NOT_FOUND, "Debt not found", code="not_found")
    return DebtOut(**row)


@router.patch("/{debt_id}", response_model=DebtOut)
def patch_debt(
    debt_id: str,
    payload: DebtPatch,
    user_id: str = Depends(current_user_id),
) -> DebtOut:
    """
    Update any subset of debt fields. `current_balance` is handled
    separately from update_debt() so balance_updated_at gets stamped.
    """
    try:
        with get_conn(user_id) as conn:
            other_fields = payload.model_dump(exclude_unset=True, exclude={"current_balance"})
            row = None
            if other_fields:
                row = debt_repo.update_debt(conn, user_id, debt_id, **other_fields)
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Debt not found", code="not_found")
            if payload.current_balance is not None:
                row = debt_repo.update_balance(conn, user_id, debt_id, payload.current_balance)
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Debt not found", code="not_found")
            if row is None:
                row = debt_repo.get_debt(conn, user_id, debt_id)
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Debt not found", code="not_found")
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_debt")
    return DebtOut(**row)


@router.delete("/{debt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_debt(debt_id: str, user_id: str = Depends(current_user_id)) -> None:
    with get_conn(user_id) as conn:
        ok = debt_repo.delete_debt(conn, user_id, debt_id)
    if not ok:
        raise APIError(status.HTTP_404_NOT_FOUND, "Debt not found", code="not_found")
