"""
/accounts — manual account balance tracking.

Endpoints:
  GET    /accounts            — list all accounts for the user (+ total net worth)
  POST   /accounts            — create a new account
  GET    /accounts/{id}       — fetch a single account
  PATCH  /accounts/{id}       — update nickname / type / last4 / balance
  DELETE /accounts/{id}       — remove an account
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import account_repo


router = APIRouter(prefix="/accounts", tags=["accounts"])


class AccountIn(BaseModel):
    bank: str = Field(min_length=1)
    account_type: str = Field(default="checking")
    last4: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    nickname: str | None = None
    current_balance: float = 0.0


class AccountPatch(BaseModel):
    nickname: str | None = None
    account_type: str | None = None
    last4: str | None = None  # pass "" to clear
    current_balance: float | None = None


class AccountOut(BaseModel):
    id: str
    bank: str
    account_type: str
    last4: str | None
    nickname: str
    current_balance: float
    balance_updated_at: str
    created_at: str


class AccountList(BaseModel):
    accounts: list[AccountOut]
    total_net_worth: float


@router.get("", response_model=AccountList)
def list_accounts(user_id: str = Depends(current_user_id)) -> AccountList:
    with get_conn(user_id) as conn:
        rows = account_repo.list_accounts(conn, user_id)
        nw = account_repo.total_net_worth(conn, user_id)
    return AccountList(
        accounts=[AccountOut(**r) for r in rows],
        total_net_worth=nw,
    )


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(payload: AccountIn, user_id: str = Depends(current_user_id)) -> AccountOut:
    try:
        with get_conn(user_id) as conn:
            row = account_repo.create_account(
                conn,
                user_id=user_id,
                bank=payload.bank,
                account_type=payload.account_type,
                last4=payload.last4,
                nickname=payload.nickname,
                current_balance=payload.current_balance,
            )
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_account")
    return AccountOut(**row)


@router.get("/{account_id}", response_model=AccountOut)
def get_account(account_id: str, user_id: str = Depends(current_user_id)) -> AccountOut:
    with get_conn(user_id) as conn:
        row = account_repo.get_account(conn, user_id, account_id)
    if not row:
        raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="not_found")
    return AccountOut(**row)


@router.patch("/{account_id}", response_model=AccountOut)
def patch_account(
    account_id: str,
    payload: AccountPatch,
    user_id: str = Depends(current_user_id),
) -> AccountOut:
    try:
        with get_conn(user_id) as conn:
            row = None
            if any(v is not None for v in (payload.nickname, payload.account_type, payload.last4)):
                row = account_repo.update_account(
                    conn, user_id, account_id,
                    nickname=payload.nickname,
                    account_type=payload.account_type,
                    last4=payload.last4,
                )
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="not_found")
            if payload.current_balance is not None:
                row = account_repo.update_balance(conn, user_id, account_id, payload.current_balance)
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="not_found")
            if row is None:
                row = account_repo.get_account(conn, user_id, account_id)
                if not row:
                    raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="not_found")
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_account")
    return AccountOut(**row)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(account_id: str, user_id: str = Depends(current_user_id)) -> None:
    with get_conn(user_id) as conn:
        ok = account_repo.delete_account(conn, user_id, account_id)
    if not ok:
        raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="not_found")
