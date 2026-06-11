"""
Shared secret guard for token-protected, non-user-scoped endpoints.

Used by the scheduled sweeps that run across ALL users (connector sync,
retention purge). These are invoked by GitHub Actions cron jobs, never by a
browser, so they authenticate with a shared secret instead of a user JWT.

The token lives only in App Service config + the CI secret that calls the
endpoint. When CONNECTOR_SYNC_TOKEN is unset the endpoint is treated as
nonexistent (404) so it can't be probed.
"""

import hmac
import os

from fastapi import Header, status

from api.errors import APIError


def verify_sync_token(x_connector_sync_token: str | None = Header(default=None)) -> None:
    expected = os.getenv("CONNECTOR_SYNC_TOKEN", "").strip()
    if not expected:
        raise APIError(status.HTTP_404_NOT_FOUND, "Not found", code="not_found")
    if not x_connector_sync_token or not hmac.compare_digest(x_connector_sync_token, expected):
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Invalid sync token", code="bad_sync_token")
