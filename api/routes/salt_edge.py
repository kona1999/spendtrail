"""
/salt_edge — Salt Edge open-banking link flow (I013).

POST /salt_edge/link      → creates a Salt Edge customer + connect session,
                             returns the consent URL for the frontend to redirect to.
POST /salt_edge/callback  → Salt Edge calls this after the user authorises;
                             stores the connection and triggers an initial sync.
"""

import os

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from api import audit
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn
from database.repos import connection_repo, user_repo
from pipeline.connectors import salt_edge as se_connector
from pipeline.connectors.sync_service import sync_connection

router = APIRouter(prefix="/salt_edge", tags=["salt_edge"])
logger = get_logger(__name__)


def _require_pro(user_id: str = Depends(current_user_id)) -> str:
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
    if not plans.connectors_enabled(plan):
        raise APIError(
            status.HTTP_403_FORBIDDEN,
            "Salt Edge connections are a Pro feature. Upgrade to link your bank.",
            code="upgrade_required",
        )
    return user_id


class SaltEdgeLinkRequest(BaseModel):
    display_name: str = "Salt Edge"
    return_to: str = ""
    consent: bool = False


class SaltEdgeLinkResponse(BaseModel):
    connect_url: str
    customer_id: str


class SaltEdgeCallbackPayload(BaseModel):
    connection_id: str
    customer_id: str
    stage: str = "success"
    display_name: str | None = None


@router.post("/link", response_model=SaltEdgeLinkResponse)
def link(body: SaltEdgeLinkRequest, user_id: str = Depends(_require_pro)) -> SaltEdgeLinkResponse:
    """
    Step 1: create (or re-use) a Salt Edge customer for this SpendTrail user,
    open a connect session, and return the URL the user should visit.
    """
    if not body.consent:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "You must acknowledge the consent disclosure before connecting.",
            code="consent_required",
        )
    callback_url = os.getenv(
        "SALT_EDGE_CALLBACK_URL",
        os.getenv("APP_BASE_URL", "https://spendtrail.app") + "/api/salt_edge/callback",
    )
    return_to = body.return_to or os.getenv(
        "APP_BASE_URL", "https://spendtrail.app"
    ) + "/dashboard/connections"

    try:
        customer_id = se_connector.create_customer(f"spendtrail_{user_id}")
        connect_url = se_connector.create_connect_session(customer_id, return_to)
    except Exception as exc:
        logger.error("salt_edge_link_failed", error=str(exc), user_id=user_id)
        raise APIError(
            status.HTTP_502_BAD_GATEWAY,
            f"Salt Edge link failed: {exc}",
            code="salt_edge_error",
        ) from exc

    return SaltEdgeLinkResponse(connect_url=connect_url, customer_id=customer_id)


@router.post("/callback")
def callback(
    body: SaltEdgeCallbackPayload,
    user_id: str = Depends(current_user_id),
) -> dict:
    """
    Step 2: Salt Edge POSTs here after the user authorises.  We store the
    connection (encrypted) and trigger an initial sync.
    """
    if body.stage != "success":
        logger.info("salt_edge_callback_non_success", stage=body.stage, user_id=user_id)
        return {"ok": False, "stage": body.stage}

    credentials = {
        "customer_id":    body.customer_id,
        "connection_id":  body.connection_id,
    }
    with get_conn(user_id) as conn:
        conn_row = connection_repo.create_connection(
            conn,
            user_id=user_id,
            provider="salt_edge",
            display_name=body.display_name or "Salt Edge",
            credentials=credentials,
        )
        conn_id = conn_row["id"]

    audit.record(
        event_type="CONNECTION_LINKED",
        user_id=user_id,
        metadata={"provider": "salt_edge", "connection_id": conn_id},
    )

    try:
        summary = sync_connection(user_id, conn_id)
    except Exception as exc:
        logger.warning("salt_edge_initial_sync_failed", error=str(exc), user_id=user_id)
        summary = {"error": str(exc)}

    return {"ok": True, "connection_id": conn_id, "sync": summary}
