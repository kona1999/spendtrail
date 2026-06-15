"""
/transactions/{id}/category — inline category correction + ML re-train trigger.
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import correction_repo, transaction_repo
from pipeline import ml_categorizer

router = APIRouter(prefix="/transactions", tags=["categorization"])

VALID_CATEGORIES = [
    "Food", "Travel", "Shopping", "Entertainment",
    "Health", "Utilities", "Finance", "Misc",
    "Income", "Investment", "Savings", "Transfer",
]


class CategoryPatch(BaseModel):
    category: str = Field(..., description="New top-level category")
    sub_category: str = Field(default="", description="Optional sub-category")


class SuggestRequest(BaseModel):
    description: str
    amount: float = 0.0


@router.patch("/{txn_id}/category")
def patch_category(
    txn_id: str,
    body: CategoryPatch,
    user_id: str = Depends(current_user_id),
) -> dict:
    """
    Re-categorise a transaction.  Logs the old→new correction for ML training
    and invalidates the in-process model cache so the next classify call retrains.
    """
    with get_conn(user_id) as conn:
        txn = transaction_repo.get_transaction_by_id(conn, user_id, txn_id)
        if txn is None:
            raise APIError(
                status.HTTP_404_NOT_FOUND,
                f"Transaction {txn_id} not found",
                code="not_found",
            )
        original_category = txn["category"] or "Misc"
        if original_category == body.category and txn.get("sub_category", "") == body.sub_category:
            return {"ok": True, "changed": False}

        transaction_repo.update_category(conn, user_id, txn_id, body.category, body.sub_category)
        correction_repo.log_correction(
            conn,
            user_id=user_id,
            description=txn["description"],
            original_category=original_category,
            corrected_category=body.category,
            transaction_id=txn_id,
        )

    ml_categorizer.invalidate_cache(user_id)
    return {"ok": True, "changed": True, "category": body.category, "sub_category": body.sub_category}


@router.post("/categorize/suggest")
def suggest_category(
    body: SuggestRequest,
    user_id: str = Depends(current_user_id),
) -> dict:
    """
    Return the ML (or rule-based) category suggestion for a free-form description.
    Useful for pre-filling categories on manual entry or connector transactions.
    """
    with get_conn(user_id) as conn:
        corrections = correction_repo.list_corrections(conn, user_id)

    result = ml_categorizer.classify(
        description=body.description,
        user_id=user_id,
        corrections=corrections,
        amount=body.amount,
    )
    return result


@router.get("/corrections/count")
def get_correction_count(user_id: str = Depends(current_user_id)) -> dict:
    """Return how many category corrections this user has logged."""
    with get_conn(user_id) as conn:
        count = correction_repo.count_corrections(conn, user_id)
    return {"count": count, "min_for_ml": ml_categorizer.MIN_CORRECTIONS}
