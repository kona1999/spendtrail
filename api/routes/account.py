"""
/account — self-service account management, incl. GDPR erasure (T011).

DELETE /account permanently erases the authenticated user's data. To guard
against accidental or CSRF-driven deletion, the caller must echo their own
email address in the request body; it must match the account on file.
"""

import os

import httpx
from fastapi import APIRouter, Body, Depends, Query, status
from pydantic import BaseModel

from api.deps.auth import current_user_id
from api.errors import APIError
from dashboard.supabase_client import get_supabase_admin
from database.connection import get_conn
from database.repos import user_repo
from pipeline.account_deletion import delete_account

router = APIRouter(prefix="/account", tags=["account"])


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


class DeleteAccountRequest(BaseModel):
    confirm_email: str


class DeleteAccountResponse(BaseModel):
    deleted: bool
    blobs_deleted: int
    supabase_deleted: bool
    errors: list[str] = []
    message: str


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
