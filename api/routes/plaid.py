"""
/plaid — Plaid Link token flow (P002).

Two endpoints:
  POST /plaid/link_token       → creates a short-lived Plaid link_token the
                                  frontend passes to react-plaid-link (P003).
  POST /plaid/exchange_token   → swaps a Plaid public_token (from the Link
                                  iframe) for an access_token, encrypts and
                                  stores it in the connections table.

products=["transactions"] ONLY — never "auth", "identity", "investments", or
any payment-capable product. The link_token creation call hard-codes this.
Both endpoints are Pro-gated (connectors are a Pro feature).
"""

import os
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn
from database.repos import connection_repo, user_repo
from pipeline.connectors.plaid import make_client, make_display_name, SyncError

router = APIRouter(prefix="/plaid", tags=["plaid"])
logger = get_logger(__name__)


# ── Plan gate ─────────────────────────────────────────────────────────

def _require_pro(user_id: str = Depends(current_user_id)) -> str:
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
    if not plans.connectors_enabled(plan):
        raise APIError(
            status.HTTP_403_FORBIDDEN,
            "Plaid bank connections are a Pro feature. Upgrade to link your bank.",
            code="upgrade_required",
        )
    return user_id


# ── Schemas ───────────────────────────────────────────────────────────

class LinkTokenResponse(BaseModel):
    link_token: str
    expiration: str


class ExchangeTokenIn(BaseModel):
    public_token: str
    display_name: str | None = None
    consent: bool = False


class ConnectionOut(BaseModel):
    id: str
    provider: str
    display_name: str
    status: str
    has_credentials: bool
    sync_cursor: str | None
    last_synced_at: str | None
    last_error: str | None
    created_at: str
    updated_at: str


# ── Helpers ───────────────────────────────────────────────────────────

def _plaid_configured() -> bool:
    return bool(os.getenv("PLAID_CLIENT_ID") and os.getenv("PLAID_SECRET"))


def _require_plaid_configured() -> None:
    if not _plaid_configured():
        raise APIError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Plaid is not configured on this server (PLAID_CLIENT_ID / PLAID_SECRET missing).",
            code="plaid_not_configured",
        )


# ── Routes ────────────────────────────────────────────────────────────

@router.post("/link_token", response_model=LinkTokenResponse)
def create_link_token(user_id: str = Depends(_require_pro)) -> LinkTokenResponse:
    """
    Create a Plaid link_token for the current user.
    The frontend passes this to react-plaid-link (P003) to open the Plaid iframe.
    products=["transactions"] is hard-coded here; no other product is requested.
    """
    _require_plaid_configured()
    client = make_client()
    try:
        resp = client.link_token_create(user_id)
    except Exception as exc:
        logger.error("plaid_link_token_failed", error=str(exc))
        raise APIError(
            status.HTTP_502_BAD_GATEWAY,
            f"Failed to create Plaid link token: {exc}",
            code="plaid_upstream_error",
        ) from exc

    expiration = resp.expiration
    if hasattr(expiration, "isoformat"):
        expiration = expiration.isoformat()
    else:
        expiration = str(expiration)

    return LinkTokenResponse(link_token=resp.link_token, expiration=expiration)


@router.post("/exchange_token", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
def exchange_token(
    payload: ExchangeTokenIn,
    user_id: str = Depends(_require_pro),
) -> ConnectionOut:
    """
    Exchange a Plaid public_token (from react-plaid-link onSuccess) for an
    access_token + item_id. The access_token is encrypted and stored as a
    'plaid_bank' connection.

    The caller must set consent=true to acknowledge the Plaid data disclosure.
    """
    _require_plaid_configured()

    if not payload.consent:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "You must accept the Plaid data disclosure before linking your bank account.",
            code="consent_required",
        )

    if not payload.public_token or not str(payload.public_token).strip():
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "public_token is required.",
            code="missing_public_token",
        )

    client = make_client()

    # Exchange public_token → access_token + item_id.
    try:
        exchange_resp = client.item_public_token_exchange(payload.public_token)
    except Exception as exc:
        logger.error("plaid_exchange_token_failed", error=str(exc))
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Failed to exchange Plaid public token: {exc}",
            code="plaid_exchange_failed",
        ) from exc

    access_token: str = exchange_resp.access_token
    item_id: str = exchange_resp.item_id

    # Fetch account info for a human-readable display name.
    display_name = payload.display_name
    if not display_name:
        try:
            accounts = client.accounts_balance_get(access_token)
            display_name = make_display_name(accounts)
        except SyncError:
            display_name = "Plaid Bank"

    with get_conn(user_id) as conn:
        row = connection_repo.create_connection(
            conn,
            user_id=user_id,
            provider="plaid_bank",
            display_name=display_name,
            credentials={"access_token": access_token, "item_id": item_id},
        )

    logger.info("plaid_bank_linked", user_id=user_id, item_id=item_id, display_name=display_name)
    return ConnectionOut(**row)
