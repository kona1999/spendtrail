"""
/india_aa — India Account Aggregator link flow (I013).

POST /india_aa/consent   → creates a consent request at the AA (Finvu/Setu),
                            returns a redirect URL for user approval.
POST /india_aa/callback  → AA calls this after user approves; stores connection
                            and triggers an initial sync.
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from api import audit
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn
from database.repos import connection_repo, user_repo
from pipeline.connectors.india_aa import create_consent
from pipeline.connectors.sync_service import sync_connection

router = APIRouter(prefix="/india_aa", tags=["india_aa"])
logger = get_logger(__name__)


def _require_pro(user_id: str = Depends(current_user_id)) -> str:
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
    if not plans.connectors_enabled(plan):
        raise APIError(
            status.HTTP_403_FORBIDDEN,
            "India AA connections are a Pro feature. Upgrade to link your bank.",
            code="upgrade_required",
        )
    return user_id


class IndiaAAConsentRequest(BaseModel):
    mobile: str
    fip_ids: list[str] = ["HDFC-FIP", "ICICI-FIP", "SBI-FIP"]
    redirect_url: str = ""
    consent: bool = False


class IndiaAAConsentResponse(BaseModel):
    consent_id: str
    redirect_url: str


class IndiaAACallbackPayload(BaseModel):
    consent_handle: str
    status: str = "ACTIVE"
    display_name: str | None = None


@router.post("/consent", response_model=IndiaAAConsentResponse)
def consent(
    body: IndiaAAConsentRequest,
    user_id: str = Depends(_require_pro),
) -> IndiaAAConsentResponse:
    """
    Step 1: initiate an AA consent for the user's Indian bank accounts.
    Returns the consent URL the user must visit to approve.
    """
    if not body.consent:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "You must acknowledge the consent disclosure before connecting.",
            code="consent_required",
        )
    if not body.mobile:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Mobile number is required for India AA consent.",
            code="mobile_required",
        )

    callback_base = "https://spendtrail.app"
    redirect = body.redirect_url or f"{callback_base}/api/india_aa/callback"

    try:
        result = create_consent(
            customer_mobile=body.mobile,
            fip_ids=body.fip_ids,
            redirect_url=redirect,
        )
    except Exception as exc:
        logger.error("india_aa_consent_failed", error=str(exc), user_id=user_id)
        raise APIError(
            status.HTTP_502_BAD_GATEWAY,
            f"India AA consent creation failed: {exc}",
            code="india_aa_error",
        ) from exc

    return IndiaAAConsentResponse(
        consent_id=result["consent_id"],
        redirect_url=result["redirect_url"],
    )


@router.post("/callback")
def callback(
    body: IndiaAACallbackPayload,
    user_id: str = Depends(current_user_id),
) -> dict:
    """
    Step 2: AA redirects/POSTs here with the consent handle after approval.
    We store the connection and trigger an initial data fetch.
    """
    if body.status.upper() != "ACTIVE":
        logger.info("india_aa_callback_non_active", status=body.status, user_id=user_id)
        return {"ok": False, "status": body.status}

    credentials = {"consent_handle": body.consent_handle}
    with get_conn(user_id) as conn:
        conn_row = connection_repo.create_connection(
            conn,
            user_id=user_id,
            provider="india_aa",
            display_name=body.display_name or "India AA",
            credentials=credentials,
        )
        conn_id = conn_row["id"]

    audit.record(
        event_type="CONNECTION_LINKED",
        user_id=user_id,
        metadata={"provider": "india_aa", "connection_id": conn_id},
    )

    try:
        summary = sync_connection(user_id, conn_id)
    except Exception as exc:
        logger.warning("india_aa_initial_sync_failed", error=str(exc), user_id=user_id)
        summary = {"error": str(exc)}

    return {"ok": True, "connection_id": conn_id, "sync": summary}
