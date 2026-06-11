"""
Admin secret guard for privileged maintenance endpoints (P013).

Distinct from `api.deps.sync_token` (the scheduled-sweep secret): key rotation is
a rare, destructive-if-misused operation, so it gets its OWN secret (ADMIN_TOKEN)
that is not shared with the cron jobs. Like the sync token, the endpoint is
treated as nonexistent (404) when ADMIN_TOKEN is unset, so it can't be probed.
"""

import hmac
import os

from fastapi import Header, status

from api.errors import APIError


def verify_admin_token(x_admin_token: str | None = Header(default=None)) -> None:
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected:
        raise APIError(status.HTTP_404_NOT_FOUND, "Not found", code="not_found")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Invalid admin token", code="bad_admin_token")
