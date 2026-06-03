"""
/plan & /plans — freemium tier info (T037).

- GET /plan   (auth)   current user's plan + limits + this-month usage; powers the
                        in-app plan badge and gating CTAs.
- GET /plans  (public) the published tier catalog for the pricing / landing page (T039).
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.deps.auth import current_user_id
from core import plans
from database.connection import get_conn
from database.repos import ai_usage_repo, upload_repo, user_repo

router = APIRouter(tags=["plan"])


class PlanUsage(BaseModel):
    uploads_this_month: int
    ai_tokens_this_month: int


class PlanInfo(BaseModel):
    plan: str
    limits: dict
    usage: PlanUsage


@router.get("/plan", response_model=PlanInfo)
def get_plan(user_id: str = Depends(current_user_id)) -> PlanInfo:
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
        uploads = upload_repo.count_uploads_this_month(conn, user_id)
        ai = ai_usage_repo.monthly_usage(conn, user_id, plan)
    return PlanInfo(
        plan=plan,
        limits=plans.plan_limits(plan),
        usage=PlanUsage(
            uploads_this_month=uploads,
            ai_tokens_this_month=ai["total_tokens"],
        ),
    )


@router.get("/plans")
def list_plans() -> dict:
    """Public tier catalog — no auth (like /manual/meta)."""
    return {"plans": plans.public_catalog()}
