"""
/transactions/{id}/splits — read and replace transaction splits (I008).

A split divides one transaction across multiple categories. PUT is replace-all:
send the complete set of desired splits; all existing ones are deleted and
replaced atomically. Send an empty list to remove all splits.

Validation: the sum of split amounts must equal the parent amount ± $0.01.
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import text

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import split_repo

router = APIRouter(prefix="/transactions", tags=["splits"])

ALLOWED_CATEGORIES = [
    "Food", "Travel", "Shopping", "Entertainment",
    "Health", "Utilities", "Finance", "Misc",
]


class SplitIn(BaseModel):
    amount: float = Field(gt=0)
    category: str = Field(default="Misc")
    sub_category: str = Field(default="")
    note: str = Field(default="")


class SplitOut(BaseModel):
    id: str
    transaction_id: str
    amount: float
    category: str
    sub_category: str
    note: str
    created_at: str | None


class SplitList(BaseModel):
    transaction_id: str
    splits: list[SplitOut]


@router.get("/{transaction_id}/splits", response_model=SplitList)
def get_splits(
    transaction_id: str,
    user_id: str = Depends(current_user_id),
) -> SplitList:
    with get_conn(user_id) as conn:
        splits = split_repo.list_splits(conn, transaction_id)
    return SplitList(transaction_id=transaction_id, splits=splits)


@router.put("/{transaction_id}/splits", response_model=SplitList)
def replace_splits(
    transaction_id: str,
    splits: list[SplitIn],
    user_id: str = Depends(current_user_id),
) -> SplitList:
    """
    Replace all splits for the transaction. Empty list = remove all splits.
    When non-empty, the split amounts must sum to the parent transaction amount ±$0.01.
    """
    with get_conn(user_id) as conn:
        # Verify the transaction belongs to this user.
        row = conn.execute(
            text("SELECT id, amount FROM transactions WHERE id = :id AND user_id = :uid"),
            {"id": transaction_id, "uid": user_id},
        ).fetchone()
        if not row:
            raise APIError(status.HTTP_404_NOT_FOUND, "Transaction not found", code="not_found")

        if splits:
            parent_amount = float(row.amount)
            split_total = sum(s.amount for s in splits)
            if abs(split_total - parent_amount) > 0.01:
                raise APIError(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    f"Split amounts ({split_total:.2f}) must equal the transaction "
                    f"amount ({parent_amount:.2f}) ± $0.01.",
                    code="split_amount_mismatch",
                )

        new_splits = split_repo.replace_splits(
            conn,
            user_id,
            transaction_id,
            [s.model_dump() for s in splits],
        )

    return SplitList(transaction_id=transaction_id, splits=new_splits)
