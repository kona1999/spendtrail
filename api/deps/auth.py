"""
Supabase JWT auth dependency.

Validates the bearer token by calling Supabase's GoTrue `get_user(token)`
endpoint (which verifies signature + expiry server-side), then resolves
the internal users.id used by all downstream tables and RLS policies.

Falls back to local JWT signature verification when SUPABASE_JWT_SECRET
is set — useful when the API runs in environments where the Supabase
HTTP endpoint is unreachable (or to cut a network hop per request).
"""

import os
from functools import lru_cache

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import text
from structlog.contextvars import bind_contextvars

from api.errors import APIError
from core.sentry import identify_user
from dashboard.supabase_client import get_supabase
from database.connection import get_conn


def _parse_bearer(authorization: str | None) -> str:
    if not authorization:
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Missing Authorization header", code="missing_auth")
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Invalid Authorization header", code="bad_auth_header")
    return parts[1]


@lru_cache(maxsize=1024)
def _internal_user_id_for(sb_user_id: str, email: str) -> str | None:
    """Resolve Supabase UUID → internal users.id, provisioning on first login."""
    with get_conn() as conn:
        row = conn.execute(
            text(
                "SELECT id FROM users "
                "WHERE supabase_id = :sid OR email = :email "
                "LIMIT 1"
            ),
            {"sid": sb_user_id, "email": email},
        ).fetchone()
        if row:
            return str(row.id)
        # First-login provisioning. Mirrors dashboard.auth._upsert_app_user but
        # only inserts when no row exists — Streamlit handles the upsert path
        # when both code paths run side by side.
        if not email:
            return None
        conn.execute(
            text(
                "INSERT INTO users (id, email, first_name, last_name, currency, supabase_id) "
                "VALUES (:id, :email, '', '', 'USD', :sid) "
                "ON CONFLICT (email) DO UPDATE SET supabase_id = EXCLUDED.supabase_id"
            ),
            {"id": sb_user_id, "email": email, "sid": sb_user_id},
        )
        row = conn.execute(
            text("SELECT id FROM users WHERE email = :email LIMIT 1"),
            {"email": email},
        ).fetchone()
        return str(row.id) if row else None


def _verify_token(token: str) -> dict:
    """Return decoded claims dict {sub, email, ...} or raise APIError."""
    secret = os.getenv("SUPABASE_JWT_SECRET")
    if secret:
        try:
            return jwt.decode(
                token, secret, algorithms=["HS256"], audience="authenticated"
            )
        except jwt.PyJWTError as exc:
            raise APIError(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {exc}", code="invalid_token")

    # Network-verified path: ask Supabase to validate the bearer token.
    try:
        sb = get_supabase()
        res = sb.auth.get_user(token)
    except Exception as exc:
        raise APIError(status.HTTP_401_UNAUTHORIZED, f"Token validation failed: {exc}", code="invalid_token")
    if not (res and res.user):
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", code="invalid_token")
    return {"sub": str(res.user.id), "email": res.user.email or ""}


def current_user_id(authorization: str | None = Header(default=None)) -> str:
    """
    FastAPI dependency — returns the internal users.id for the bearer token.
    Use as: `user_id: str = Depends(current_user_id)` in route signatures.
    """
    token = _parse_bearer(authorization)
    claims = _verify_token(token)
    sb_uid = str(claims.get("sub") or "")
    email = str(claims.get("email") or "")
    if not sb_uid:
        raise APIError(status.HTTP_401_UNAUTHORIZED, "Token missing subject", code="invalid_token")

    internal_id = _internal_user_id_for(sb_uid, email)
    if not internal_id:
        raise APIError(status.HTTP_403_FORBIDDEN, "User not provisioned in SpendTrail", code="user_unknown")
    bind_contextvars(user_id=internal_id)
    identify_user(internal_id, email=email)
    return internal_id
