"""
/subscriptions — user-managed subscription/bill ledger (T019).

Coexists with the read-only auto-detection in pipeline.analytics.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import subscription_repo


router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


class SubscriptionIn(BaseModel):
    name: str = Field(min_length=1)
    merchant: str | None = None
    amount: float = 0.0
    billing_cycle: str = "monthly"
    next_due_date: date | None = None
    category: str | None = None
    status: str = "active"
    notes: str | None = None


class SubscriptionPatch(BaseModel):
    name: str | None = None
    merchant: str | None = None
    amount: float | None = None
    billing_cycle: str | None = None
    next_due_date: date | None = None
    category: str | None = None
    status: str | None = None
    notes: str | None = None


class SubscriptionOut(BaseModel):
    id: str
    name: str
    merchant: str
    amount: float
    billing_cycle: str
    monthly_cost: float
    next_due_date: str | None
    category: str
    status: str
    notes: str
    created_at: str
    updated_at: str


class SubscriptionList(BaseModel):
    subscriptions: list[SubscriptionOut]
    total_monthly_cost: float       # active only
    active_count: int


@router.get("", response_model=SubscriptionList)
def list_subscriptions(
    status_filter: str | None = Query(default=None, alias="status"),
    user_id: str = Depends(current_user_id),
) -> SubscriptionList:
    try:
        with get_conn(user_id) as conn:
            rows = subscription_repo.list_subscriptions(conn, user_id, status=status_filter)
            total = subscription_repo.total_monthly_cost(conn, user_id)
            n_active = subscription_repo.active_count(conn, user_id)
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_subscription")
    return SubscriptionList(
        subscriptions=[SubscriptionOut(**r) for r in rows],
        total_monthly_cost=total,
        active_count=n_active,
    )


@router.post("", response_model=SubscriptionOut, status_code=status.HTTP_201_CREATED)
def create_subscription(
    payload: SubscriptionIn,
    user_id: str = Depends(current_user_id),
) -> SubscriptionOut:
    try:
        with get_conn(user_id) as conn:
            row = subscription_repo.create_subscription(
                conn,
                user_id=user_id,
                name=payload.name,
                merchant=payload.merchant,
                amount=payload.amount,
                billing_cycle=payload.billing_cycle,
                next_due_date=payload.next_due_date,
                category=payload.category,
                status=payload.status,
                notes=payload.notes,
            )
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_subscription")
    return SubscriptionOut(**row)


@router.get("/{subscription_id}", response_model=SubscriptionOut)
def get_subscription(
    subscription_id: str,
    user_id: str = Depends(current_user_id),
) -> SubscriptionOut:
    with get_conn(user_id) as conn:
        row = subscription_repo.get_subscription(conn, user_id, subscription_id)
    if not row:
        raise APIError(status.HTTP_404_NOT_FOUND, "Subscription not found", code="not_found")
    return SubscriptionOut(**row)


@router.patch("/{subscription_id}", response_model=SubscriptionOut)
def patch_subscription(
    subscription_id: str,
    payload: SubscriptionPatch,
    user_id: str = Depends(current_user_id),
) -> SubscriptionOut:
    try:
        with get_conn(user_id) as conn:
            updates = payload.model_dump(exclude_unset=True)
            row = subscription_repo.update_subscription(
                conn, user_id, subscription_id, **updates,
            )
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_subscription")
    if not row:
        raise APIError(status.HTTP_404_NOT_FOUND, "Subscription not found", code="not_found")
    return SubscriptionOut(**row)


@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subscription(
    subscription_id: str,
    user_id: str = Depends(current_user_id),
) -> None:
    with get_conn(user_id) as conn:
        ok = subscription_repo.delete_subscription(conn, user_id, subscription_id)
    if not ok:
        raise APIError(status.HTTP_404_NOT_FOUND, "Subscription not found", code="not_found")
