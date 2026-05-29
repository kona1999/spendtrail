"""
SpendTrail — Session management via Supabase JWT.

Replaces the PostgreSQL `sessions` table. The Supabase access token (a JWT)
IS the session — it is stored as the `?t=` URL param and validated on every
page load by calling the Supabase API.

Session lifecycle:
  • create_session()    → stores the access_token as-is (no DB write)
  • validate_session()  → calls supabase.auth.get_user(jwt) to verify
  • refresh_session()   → no-op (Supabase auto-refreshes)
  • delete_session()    → calls supabase.auth.sign_out()

The `sessions` and `login_attempts` tables in PostgreSQL are no longer
used and can be dropped with:
    DROP TABLE IF EXISTS sessions;
    DROP TABLE IF EXISTS login_attempts;
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text

from dashboard.supabase_client import get_supabase
from database.connection import get_conn

# Kept for any code that imports these constants from this module
SESSION_TTL_HOURS = 24 * 7   # informational — Supabase JWT default is 1 hour
IDLE_TIMEOUT_SECS = 5 * 60   # enforced in app.py via last-active check


def create_session(user: dict, token: str = "") -> str:
    """
    Return the Supabase access token as the session identifier.
    `token` is the access_token from sign_in / verify_otp responses.
    No database write — the JWT is self-contained.
    """
    return token


def validate_session(token: str) -> dict | None:
    """
    Validate a Supabase JWT by calling the Supabase API.
    Returns the app user dict on success, None if the token is invalid/expired.

    Also refreshes our local users table from Supabase metadata on first
    visit (handles new accounts created via OTP on other devices).
    """
    if not token:
        return None
    try:
        sb  = get_supabase()
        res = sb.auth.get_user(token)
        if not (res and res.user):
            return None

        supabase_uid = str(res.user.id)

        # Look up by supabase_id first (existing/migrated users keep their
        # original PK; supabase_id column stores the Supabase UUID).
        # Fall back to id match for brand-new users whose PK = Supabase UUID.
        with get_conn(supabase_uid) as conn:
            row = conn.execute(
                text(
                    "SELECT id, email, first_name, last_name, currency "
                    "FROM users "
                    "WHERE supabase_id = :sid OR id::text = :sid "
                    "LIMIT 1"
                ),
                {"sid": supabase_uid},
            ).fetchone()

        if row:
            internal_uid = str(row.id)
            return {
                "id":         internal_uid,
                "email":      row.email,
                "first_name": row.first_name,
                "last_name":  row.last_name,
                "currency":   row.currency,
            }

        # Fallback: first login before _upsert_app_user ran (rare race)
        meta = res.user.user_metadata or {}
        return {
            "id":         supabase_uid,
            "email":      res.user.email or "",
            "first_name": meta.get("first_name", ""),
            "last_name":  meta.get("last_name", ""),
            "currency":   meta.get("currency", "USD"),
        }

    except Exception:
        return None


def refresh_session(token: str) -> None:
    """
    No-op — Supabase JWTs are stateless and auto-refresh on the client side.
    The idle-timeout check is still enforced in app.py via st.session_state.
    """
    pass


def delete_session(token: str) -> None:
    """Sign out from Supabase, invalidating the JWT on the server side."""
    if not token:
        return
    try:
        sb = get_supabase()
        sb.auth.sign_out()
    except Exception:
        pass
