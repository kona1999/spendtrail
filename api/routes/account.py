"""
/account — self-service account management, incl. GDPR erasure (T011).

DELETE /account permanently erases the authenticated user's data. To guard
against accidental or CSRF-driven deletion, the caller must echo their own
email address in the request body; it must match the account on file.
"""

import math
import os
from datetime import date, datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Body, Depends, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel

from api import audit
from api.deps.auth import current_user_id
from api.errors import APIError
from core.logging import get_logger
from dashboard.supabase_client import get_supabase_admin
from database.connection import get_conn
from database.repos import audit_repo, user_repo
from pipeline import data_export, login_alerts
from pipeline.account_deletion import delete_account

router = APIRouter(prefix="/account", tags=["account"])
logger = get_logger(__name__)

# One full-account export per this window (P010) — building the archive is heavy.
EXPORT_COOLDOWN = timedelta(hours=24)


@router.post("/verify-captcha")
def verify_captcha(token: str = Body(..., embed=True)) -> dict:
    """Verify a Cloudflare Turnstile token server-side during signup.
    Uses CLOUDFLARE_TURNSTILE_SECRET_KEY env var.
    Returns {"success": true} when valid, {"success": false} when invalid.
    If the secret key is not configured (dev), skips verification and returns success.
    """
    secret = os.environ.get("CLOUDFLARE_TURNSTILE_SECRET_KEY", "")
    if not secret:
        return {"success": True}  # Dev mode — no key configured, skip
    try:
        resp = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": secret, "response": token},
            timeout=5,
        )
        data = resp.json()
        return {"success": bool(data.get("success", False))}
    except Exception:
        return {"success": False}


@router.get("/check-email")
def check_email(email: str = Query(...)) -> dict:
    """Public — checks whether a Supabase account exists for the given email.
    Used by the 2-step login flow. Intentionally reveals registration status per UX design.
    Returns exists=None when the admin key is not configured (graceful dev fallback).
    """
    if not email or "@" not in email:
        return {"exists": False, "first_name": ""}
    try:
        admin = get_supabase_admin()
        res = admin.auth.admin.get_user_by_email(email.strip().lower())
        if res and res.user:
            fn = (res.user.user_metadata or {}).get("first_name", "")
            return {"exists": True, "first_name": fn}
        return {"exists": False, "first_name": ""}
    except Exception:
        # Admin key not configured or lookup failed — caller falls back to direct sign-in.
        return {"exists": None, "first_name": ""}


@router.get(
    "/export",
    responses={200: {"content": {"application/zip": {}}}},
)
def export_my_data(user_id: str = Depends(current_user_id)) -> Response:
    """
    GDPR data portability (Article 20) — download everything SpendTrail holds
    about you as a ZIP of JSON files. Rate-limited to once per 24h.
    """
    with get_conn(user_id) as conn:
        last = user_repo.get_last_export_at(conn, user_id)
        if last is not None:
            # last_export_at is TIMESTAMPTZ → tz-aware; compare in UTC.
            elapsed = datetime.now(timezone.utc) - last
            if elapsed < EXPORT_COOLDOWN:
                retry_hours = max(1, math.ceil((EXPORT_COOLDOWN - elapsed).total_seconds() / 3600))
                raise APIError(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"You can export your data once every 24 hours. "
                    f"Try again in about {retry_hours}h.",
                    code="export_rate_limited",
                )
        sections = data_export.gather_user_data(conn, user_id)
        user_repo.touch_last_export_at(conn, user_id)

    audit.record(user_id, audit.EVENT_DATA_EXPORT, {})
    payload = data_export.build_zip(sections)
    filename = f"spendtrail-export-{date.today().isoformat()}.zip"
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/audit/login", status_code=status.HTTP_204_NO_CONTENT)
def record_login(request: Request, user_id: str = Depends(current_user_id)) -> None:
    """
    Record a LOGIN audit event (P011) and run the new-device check (P016). Called
    by the frontend once per browser session after a successful sign-in. Stores
    the client IP only — no other PII.
    """
    ip = request.client.host if request.client else None
    audit.record(user_id, audit.EVENT_LOGIN, {"ip": ip})
    # New-device/location alert — best-effort, must never break the login ping.
    try:
        login_alerts.process_login(user_id, ip)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("login_security_check_failed", error=str(exc))


class AuditEvent(BaseModel):
    id: str
    event_type: str
    metadata: dict = {}
    created_at: str


class AuditLogResponse(BaseModel):
    events: list[AuditEvent]
    total: int
    limit: int
    offset: int


@router.get("/audit-log", response_model=AuditLogResponse)
def get_audit_log(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(current_user_id),
) -> AuditLogResponse:
    """The caller's own audit history, most-recent-first (P011)."""
    with get_conn(user_id) as conn:
        events = audit_repo.list_events(conn, user_id, limit=limit, offset=offset)
        total = audit_repo.count_events(conn, user_id)
    return AuditLogResponse(
        events=[AuditEvent(**e) for e in events],
        total=total,
        limit=limit,
        offset=offset,
    )


class DeleteAccountRequest(BaseModel):
    confirm_email: str


class DeleteAccountResponse(BaseModel):
    deleted: bool
    blobs_deleted: int
    supabase_deleted: bool
    errors: list[str] = []
    message: str


class AccountSettings(BaseModel):
    digest_enabled: bool


@router.get("/settings", response_model=AccountSettings)
def get_settings(user_id: str = Depends(current_user_id)) -> AccountSettings:
    """Return the user's notification/preference settings."""
    with get_conn(user_id) as conn:
        digest_enabled = user_repo.get_digest_enabled(conn, user_id)
    return AccountSettings(digest_enabled=digest_enabled)


@router.patch("/settings", response_model=AccountSettings)
def update_settings(
    body: AccountSettings,
    user_id: str = Depends(current_user_id),
) -> AccountSettings:
    """Update the user's notification/preference settings."""
    with get_conn(user_id) as conn:
        user_repo.set_digest_enabled(conn, user_id, body.digest_enabled)
    return AccountSettings(digest_enabled=body.digest_enabled)


@router.delete("", response_model=DeleteAccountResponse)
def delete_my_account(
    req: DeleteAccountRequest,
    user_id: str = Depends(current_user_id),
) -> DeleteAccountResponse:
    # Verify the confirmation email matches the account on file.
    with get_conn(user_id) as conn:
        info = user_repo.get_auth_info(conn, user_id)
    if not info:
        raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="account_not_found")

    if req.confirm_email.strip().lower() != (info["email"] or "").strip().lower():
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Confirmation email does not match your account email.",
            code="email_mismatch",
        )

    summary = delete_account(user_id)
    if not summary["user_found"]:
        raise APIError(status.HTTP_404_NOT_FOUND, "Account not found", code="account_not_found")
    if not summary["db_deleted"]:
        # The core erasure failed — surface as a server error so it's retried.
        raise APIError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Account deletion failed: " + "; ".join(summary["errors"]),
            code="deletion_failed",
        )

    msg = "Your account and all associated data have been permanently deleted."
    if summary["errors"]:
        # Non-fatal cleanup issues (e.g. a blob or the Supabase auth record).
        msg += " Some auxiliary cleanup had issues; our team has been notified."

    return DeleteAccountResponse(
        deleted=True,
        blobs_deleted=summary["blobs_deleted"],
        supabase_deleted=summary["supabase_deleted"],
        errors=summary["errors"],
        message=msg,
    )
