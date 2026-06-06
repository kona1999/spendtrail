"""
/connections — link, list, unlink external connectors, and trigger sync
(TC03, ADR 0002).

Linking stores credentials encrypted (connection_repo). Sync is exposed two
ways: per-connection "Sync now" (`POST /connections/{id}/sync`) and "sync all
mine" (`POST /connections/sync`). The global scheduled sweep is a separate CLI
(`python -m pipeline.connectors.sync_service`), not an HTTP route, so it never
depends on a user's bearer token.

Plan-gating to Pro is deliberately deferred to TC08.
"""

import hmac
import os

from fastapi import APIRouter, Depends, Header, status
from pydantic import BaseModel, Field

from api import cache as gold_cache
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn
from database.repos import connection_repo, user_repo
from pipeline.connectors import KNOWN_PROVIDERS, consent as consent_disclosures
from pipeline.connectors import AuthenticationError, ConnectorError, get_connector
from pipeline.connectors import sync_service


router = APIRouter(prefix="/connections", tags=["connections"])
logger = get_logger(__name__)


def require_connectors_pro(user_id: str = Depends(current_user_id)) -> str:
    """Gate connector linking + sync to Pro (ADR 0002, TC08). 403 for Free users."""
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
    if not plans.connectors_enabled(plan):
        raise APIError(
            status.HTTP_403_FORBIDDEN,
            "External connectors (Splitwise & crypto) are a Pro feature. "
            "Upgrade to link accounts and auto-sync.",
            code="upgrade_required",
        )
    return user_id


def verify_sync_token(x_connector_sync_token: str | None = Header(default=None)) -> None:
    """
    Guard the scheduled-sweep endpoint with a shared secret instead of a user
    JWT (the sweep runs across all users). The token lives only in App Service
    config + the CI secret that calls it. When CONNECTOR_SYNC_TOKEN is unset the
    endpoint is treated as nonexistent (404) so it can't be probed.
    """
    expected = os.getenv("CONNECTOR_SYNC_TOKEN", "").strip()
    if not expected:
        raise APIError(status.HTTP_404_NOT_FOUND, "Not found", code="not_found")
    if not x_connector_sync_token or not hmac.compare_digest(x_connector_sync_token, expected):
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Invalid sync token", code="bad_sync_token")


class ConnectionIn(BaseModel):
    provider: str = Field(min_length=1)
    display_name: str | None = None
    # Opaque per-provider credentials (OAuth token, read-only API key, public
    # address). Encrypted at rest; never returned by any endpoint.
    credentials: dict | None = None
    # Explicit acknowledgement of the provider's data disclosure (TC04). The
    # endpoint refuses to link without it.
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


class ConnectionList(BaseModel):
    connections: list[ConnectionOut]
    providers: list[str]            # providers available to link


class SyncSummary(BaseModel):
    results: list[dict]
    ok: int
    failed: int


def _verify_link_credentials(provider: str, credentials: dict | None) -> None:
    try:
        connector = get_connector(provider)
        connector.authenticate(credentials or {})
        connector.verify()
    except AuthenticationError as exc:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"{exc} Check the {provider} credential and try linking again.",
            code="bad_connector_credentials",
        )
    except ConnectorError as exc:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Could not verify {provider} credentials: {exc}",
            code="connector_verification_failed",
        )
    except KeyError:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Provider '{provider}' is not implemented yet.",
            code="unknown_provider",
        )


@router.get("", response_model=ConnectionList)
def list_connections(user_id: str = Depends(current_user_id)) -> ConnectionList:
    with get_conn(user_id) as conn:
        rows = connection_repo.list_connections(conn, user_id)
    return ConnectionList(
        connections=[ConnectionOut(**r) for r in rows],
        providers=list(KNOWN_PROVIDERS),
    )


@router.get("/consent", response_model=list[dict])
def consent_disclosures_route(user_id: str = Depends(current_user_id)) -> list[dict]:
    """Per-provider data-handling disclosures the user must accept before linking (TC04)."""
    return consent_disclosures.all_disclosures()


@router.post("", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
def create_connection(
    payload: ConnectionIn,
    user_id: str = Depends(require_connectors_pro),
) -> ConnectionOut:
    if payload.provider not in KNOWN_PROVIDERS:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown provider '{payload.provider}'. Supported: {list(KNOWN_PROVIDERS)}",
            code="unknown_provider",
        )
    if not payload.consent:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "You must accept the data disclosure before linking this connection.",
            code="consent_required",
        )
    _verify_link_credentials(payload.provider, payload.credentials)
    try:
        with get_conn(user_id) as conn:
            row = connection_repo.create_connection(
                conn,
                user_id=user_id,
                provider=payload.provider,
                display_name=payload.display_name,
                credentials=payload.credentials,
            )
    except ValueError as exc:
        raise APIError(status.HTTP_400_BAD_REQUEST, str(exc), code="bad_connection")
    return ConnectionOut(**row)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(
    connection_id: str,
    user_id: str = Depends(current_user_id),
) -> None:
    """
    Unlink a connection. Best-effort upstream token revocation first (while the
    credential still exists), then delete — its connector-sourced transactions
    cascade away (T011).
    """
    # Read provider + creds, then revoke OUTSIDE the txn (no network call held
    # inside a DB transaction).
    meta = None
    creds = None
    with get_conn(user_id) as conn:
        meta = connection_repo.get_connection(conn, user_id, connection_id)
        if meta:
            try:
                creds = connection_repo.get_credentials(conn, user_id, connection_id)
            except Exception as exc:
                logger.warning(
                    "connector_unlink_credential_read_failed",
                    user_id=user_id,
                    connection_id=connection_id,
                    provider=meta["provider"],
                    error=str(exc),
                )
    if meta:
        try:
            sync_service.revoke_credentials(meta["provider"], creds)
        except Exception as exc:
            logger.warning(
                "connector_unlink_revoke_failed",
                user_id=user_id,
                connection_id=connection_id,
                provider=meta["provider"],
                error=str(exc),
            )

    with get_conn(user_id) as conn:
        ok = connection_repo.delete_connection(conn, user_id, connection_id)
    if not ok:
        raise APIError(status.HTTP_404_NOT_FOUND, "Connection not found", code="not_found")
    gold_cache.invalidate_user(user_id)


@router.post("/sync", response_model=SyncSummary)
def sync_all_mine(user_id: str = Depends(require_connectors_pro)) -> SyncSummary:
    """Sync every active connection owned by the current user."""
    results = sync_service.sync_user(user_id)
    ok = sum(1 for r in results if r.get("ok"))
    return SyncSummary(results=results, ok=ok, failed=len(results) - ok)


@router.post("/sync/all", response_model=dict, dependencies=[Depends(verify_sync_token)])
def sync_all_users() -> dict:
    """
    Global scheduled sweep across ALL users' active connections. Token-guarded
    (not user-scoped) — invoked by the GitHub Actions cron, never the browser.
    Distinct 3-segment path so it can't be shadowed by /connections/{id}/sync.
    """
    return sync_service.sync_all()


@router.post("/{connection_id}/sync", response_model=dict)
def sync_one(
    connection_id: str,
    user_id: str = Depends(require_connectors_pro),
) -> dict:
    """"Sync now" for a single connection."""
    try:
        return sync_service.sync_connection(user_id, connection_id)
    except KeyError:
        raise APIError(status.HTTP_404_NOT_FOUND, "Connection not found", code="not_found")
