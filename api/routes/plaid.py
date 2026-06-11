"""
/plaid — Plaid Link token flow (P002/P003/P004).

Endpoints:
  POST /plaid/link_token       → creates a short-lived Plaid link_token the
                                  frontend passes to react-plaid-link (P003).
  POST /plaid/exchange_token   → swaps a Plaid public_token (from the Link
                                  iframe) for an access_token, encrypts and
                                  stores it in the connections table.
  POST /plaid/webhook          → receives Plaid event webhooks; verifies the
                                  Plaid-Verification JWT before processing.

products=["transactions"] ONLY — never "auth", "identity", "investments", or
any payment-capable product. The link_token creation call hard-codes this.
Link/exchange endpoints are Pro-gated. The webhook endpoint is public (Plaid
calls it directly) but rejects any request with an invalid signature.
"""

import hashlib
import hmac
import os

import jwt as pyjwt
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel

from jwt.algorithms import ECAlgorithm

from api import audit
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn, get_pipeline_conn
from database.repos import connection_repo, user_repo
from pipeline.connectors.plaid import make_client, make_display_name, SyncError
from pipeline.connectors.sync_service import sync_connection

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
            plaid_item_id=item_id,
        )

    logger.info("plaid_bank_linked", user_id=user_id, item_id=item_id, display_name=display_name)
    audit.record(user_id, audit.EVENT_CONNECTION_LINKED, {"provider": "plaid_bank"})
    return ConnectionOut(**row)


# ── Webhook ───────────────────────────────────────────────────────────

def _verify_plaid_webhook(raw_body: bytes, verification_header: str | None) -> None:
    """
    Verify the Plaid-Verification JWT.

    Plaid signs a JWT whose claims include a SHA-256 hash of the raw request
    body. We:
      1. Decode the JWT header (no sig check yet) to get the key_id.
      2. Fetch the matching JWK from Plaid's key endpoint.
      3. Verify the JWT signature using that JWK.
      4. Compare the body hash in the claims with SHA-256(raw_body).

    Raises APIError(400) on any verification failure so the caller never
    processes an unverified webhook.
    """
    if not verification_header:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Missing Plaid-Verification header.",
            code="webhook_missing_signature",
        )

    # Step 1 — extract key_id from JWT header without verifying the signature.
    try:
        unverified_header = pyjwt.get_unverified_header(verification_header)
        key_id = unverified_header.get("kid")
    except Exception:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Malformed Plaid-Verification JWT.",
            code="webhook_invalid_signature",
        )

    if not key_id:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Plaid-Verification JWT missing key id.",
            code="webhook_invalid_signature",
        )

    # Step 2 — fetch the JWK from Plaid.
    try:
        client = make_client()
        jwk_resp = client.webhook_verification_key_get(key_id)
        jwk = jwk_resp.key
    except Exception as exc:
        logger.error("plaid_webhook_key_fetch_failed", error=str(exc))
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Could not fetch Plaid webhook verification key.",
            code="webhook_key_fetch_failed",
        ) from exc

    # Step 3 — verify JWT signature using the JWK.
    try:
        public_key = ECAlgorithm.from_jwk({
            "kty": jwk.key_type,
            "crv": jwk.crv,
            "x": jwk.x,
            "y": jwk.y,
        })
        import datetime as _dt
        claims = pyjwt.decode(
            verification_header,
            public_key,
            algorithms=["ES256"],
            options={"require": ["iat", "request_body_sha256"]},
            leeway=_dt.timedelta(seconds=300),
        )
    except pyjwt.ExpiredSignatureError:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Plaid-Verification JWT has expired.",
            code="webhook_expired_signature",
        )
    except Exception as exc:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Plaid-Verification JWT signature invalid.",
            code="webhook_invalid_signature",
        ) from exc

    # Step 4 — compare body hash.
    claimed_hash: str = claims.get("request_body_sha256", "")
    actual_hash = hashlib.sha256(raw_body).hexdigest()
    if not hmac.compare_digest(claimed_hash, actual_hash):
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Plaid webhook body hash mismatch.",
            code="webhook_body_mismatch",
        )


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def plaid_webhook(request: Request) -> dict:
    """
    Receive Plaid webhook events.

    Verifies the Plaid-Verification JWT before processing any event.
    Handles:
      TRANSACTIONS / DEFAULT_UPDATE  → trigger background sync
      ITEM / ERROR (LOGIN_REQUIRED)  → set connection status=error
      ITEM / PENDING_EXPIRATION      → set connection status=pending_expiration
    """
    raw_body = await request.body()
    verification_header = request.headers.get("Plaid-Verification")

    _verify_plaid_webhook(raw_body, verification_header)

    try:
        import json as _json
        payload = _json.loads(raw_body)
    except Exception:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Webhook body is not valid JSON.",
            code="webhook_invalid_body",
        )

    webhook_type = payload.get("webhook_type", "")
    webhook_code = payload.get("webhook_code", "")
    item_id = payload.get("item_id", "")

    logger.info(
        "plaid_webhook_received",
        webhook_type=webhook_type,
        webhook_code=webhook_code,
        item_id=item_id,
    )

    if not item_id:
        return {"status": "ignored", "reason": "no item_id"}

    # Locate the connection by item_id using a pipeline (cross-user) connection.
    with get_pipeline_conn(None) as pipeline_conn:
        found = connection_repo.find_by_plaid_item_id(pipeline_conn, item_id)

    if not found:
        logger.warning("plaid_webhook_unknown_item", item_id=item_id)
        return {"status": "ignored", "reason": "unknown item_id"}

    owner_user_id, connection_id = found

    if webhook_type == "TRANSACTIONS" and webhook_code == "DEFAULT_UPDATE":
        # Trigger a background sync so new transactions appear promptly.
        import threading
        t = threading.Thread(
            target=sync_connection,
            args=(owner_user_id, connection_id),
            daemon=True,
        )
        t.start()
        logger.info("plaid_webhook_sync_triggered", connection_id=connection_id)
        return {"status": "ok", "action": "sync_triggered"}

    if webhook_type == "ITEM":
        if webhook_code == "ERROR":
            error_code = payload.get("error", {}).get("error_code", "UNKNOWN")
            with get_conn(owner_user_id) as conn:
                connection_repo.update_sync_state(
                    conn,
                    owner_user_id,
                    connection_id,
                    status="error",
                    last_error=error_code,
                )
            logger.info(
                "plaid_webhook_item_error",
                connection_id=connection_id,
                error_code=error_code,
            )
            return {"status": "ok", "action": "status_set_error"}

        if webhook_code == "PENDING_EXPIRATION":
            with get_conn(owner_user_id) as conn:
                connection_repo.update_sync_state(
                    conn,
                    owner_user_id,
                    connection_id,
                    status="pending_expiration",
                    last_error=None,
                )
            logger.info("plaid_webhook_pending_expiration", connection_id=connection_id)
            return {"status": "ok", "action": "status_set_pending_expiration"}

    return {"status": "ignored", "reason": f"unhandled {webhook_type}/{webhook_code}"}
