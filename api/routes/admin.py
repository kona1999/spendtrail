"""
/admin — token-guarded operational endpoints for scheduled jobs (P012).

These run across ALL users and are invoked by GitHub Actions cron jobs, never by
a browser. They authenticate with the shared CONNECTOR_SYNC_TOKEN secret (see
api.deps.sync_token) rather than a user JWT, and 404 when the token is unset so
they can't be probed.
"""

import hmac

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Header, status

from api.deps.admin_token import verify_admin_token
from api.deps.sync_token import verify_sync_token
from api.errors import APIError
from core.logging import get_logger
from database.connection import get_pipeline_conn
from pipeline import crypto, retention


router = APIRouter(prefix="/admin", tags=["admin"])
logger = get_logger(__name__)


@router.post(
    "/retention/purge",
    response_model=dict,
    dependencies=[Depends(verify_sync_token)],
)
def retention_purge() -> dict:
    """
    Run the data-retention sweep: delete every user's transactions older than
    DATA_RETENTION_MONTHS (default 24) and refresh the Gold views. Returns
    {users, deleted, cutoff}.
    """
    return retention.purge_all()


@router.post(
    "/rotate-encryption-key",
    response_model=dict,
    dependencies=[Depends(verify_admin_token)],
)
def rotate_encryption_key(
    x_new_encryption_key: str | None = Header(default=None),
) -> dict:
    """
    Re-encrypt every stored connector credential from the CURRENTLY-configured
    Fernet key to a new one (P013).

    The new key is supplied in the ``X-New-Encryption-Key`` HEADER, never the
    request body, so it doesn't land in body-level access logs. Guarded by
    ``ADMIN_TOKEN`` (separate from the cron sync token).

    IMPORTANT — this only rewrites the database. AFTER it returns you MUST swap
    the secret store (Key Vault ``SPENDTRAIL-ENCRYPTION-KEY`` /
    ``SPENDTRAIL_ENCRYPTION_KEY``) to the new key and redeploy: until then the
    running process still holds the OLD key and cannot decrypt the rotated rows.
    See docs/ENCRYPTION_AT_REST.md for the full runbook.
    """
    if not x_new_encryption_key or not x_new_encryption_key.strip():
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "Missing X-New-Encryption-Key header.",
            code="missing_new_key",
        )
    new_key = x_new_encryption_key.strip()
    try:
        Fernet(new_key.encode())
    except Exception:
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "X-New-Encryption-Key is not a valid Fernet key "
            "(generate one with Fernet.generate_key()).",
            code="bad_new_key",
        )

    old_key = crypto.current_key()
    if not old_key:
        raise APIError(
            status.HTTP_409_CONFLICT,
            "No current encryption key is configured — nothing to rotate from.",
            code="no_current_key",
        )
    if hmac.compare_digest(old_key, new_key):
        raise APIError(
            status.HTTP_400_BAD_REQUEST,
            "New key is identical to the current key — nothing to rotate.",
            code="same_key",
        )

    try:
        with get_pipeline_conn(None) as conn:
            result = crypto.rotate_credentials_key(conn, old_key, new_key)
    except ValueError as exc:
        # Wrong old key (a row didn't decrypt) — the transaction rolled back.
        raise APIError(status.HTTP_409_CONFLICT, str(exc), code="rotation_failed")

    logger.info("encryption_key_rotated", **result)
    return result
