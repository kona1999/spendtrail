"""
SpendTrail — Authentication backend (Supabase Auth).

Supabase handles:
  • Email OTP delivery          (no SMTP configuration needed)
  • Password hashing            (bcrypt — never exposed to our code)
  • Brute-force / rate limiting (built into GoTrue)
  • JWT session tokens          (validated via get_user())

This module is a thin wrapper that:
  1. Delegates credential operations to Supabase Auth
  2. Syncs the Supabase user UUID into our local `users` table (for app
     data like currency preference, name, etc.)
  3. Exposes the same function signatures as the old custom-auth module
     so call-sites in home_ui.py need minimal changes.
"""

import base64
import json
import os
import secrets
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text

from database.connection import get_conn
from database.repos import budget_repo
from dashboard.supabase_client import get_supabase


# ------------------------------------------------------------------ #
#  INTERNAL HELPERS                                                    #
# ------------------------------------------------------------------ #

def _random_password() -> str:
    """Generate a cryptographically random password for OTP-only accounts."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^"
    return "".join(secrets.choice(alphabet) for _ in range(24))


def _decode_jwt_payload(jwt_token: str) -> dict:
    """
    Decode the unverified payload of a JWT.

    Signature verification is intentionally skipped — the token was just
    issued to us over HTTPS by Supabase's auth server, so the claims are
    trusted. We only need to read them to distinguish session types
    (e.g. password-recovery vs OAuth login).
    """
    try:
        payload_b64 = jwt_token.split(".")[1]
        padded      = payload_b64 + "=" * (-len(payload_b64) % 4)
        return json.loads(base64.urlsafe_b64decode(padded))
    except Exception:
        return {}


def is_recovery_session(access_token: str) -> bool:
    """
    True if the Supabase session was created via the password-recovery flow.

    Supabase stamps the JWT's `amr` (Authentication Method Reference) claim
    with `[{"method": "recovery", ...}]` for sessions minted from a reset
    link, so we can distinguish them from regular OAuth / password / OTP
    sessions even when the URL params don't carry the hint.
    """
    claims = _decode_jwt_payload(access_token)
    for entry in claims.get("amr") or []:
        if isinstance(entry, dict) and entry.get("method") == "recovery":
            return True
    return False


def _sb_user_to_dict(sb_user) -> dict:
    """Normalise a Supabase User object to SpendTrail's internal user dict.

    Handles both email/password signup metadata (first_name / last_name keys)
    and Google OAuth metadata (full_name or name key set by Google).
    """
    meta = sb_user.user_metadata or {}

    # Standard fields set during email/password signup
    first_name = meta.get("first_name", "")
    last_name  = meta.get("last_name",  "")

    # Google OAuth provides full_name / name instead
    if not (first_name or last_name):
        full_name = meta.get("full_name") or meta.get("name", "")
        if full_name:
            parts      = full_name.strip().split(" ", 1)
            first_name = parts[0]
            last_name  = parts[1] if len(parts) > 1 else ""

    return {
        "id":         str(sb_user.id),
        "email":      sb_user.email or "",
        "first_name": first_name,
        "last_name":  last_name,
        "mobile":     meta.get("mobile", ""),
        "currency":   meta.get("currency", "USD"),
    }


def _get_internal_user(conn, sb_user) -> dict:
    """
    Fetch the user row from our PostgreSQL users table, matched by
    supabase_id (migrated users keep their original PK) or email.

    This ensures the returned user dict always carries the INTERNAL UUID
    (used as foreign key in transactions / uploads / budgets), never the
    Supabase UUID — so RLS and data queries work correctly on first login
    without waiting for a browser refresh.
    """
    row = conn.execute(
        text(
            "SELECT id, email, first_name, last_name, currency "
            "FROM users "
            "WHERE supabase_id = :sid OR email = :email "
            "LIMIT 1"
        ),
        {"sid": str(sb_user.id), "email": sb_user.email},
    ).fetchone()
    if row:
        return {
            "id":         str(row.id),
            "email":      row.email,
            "first_name": row.first_name or "",
            "last_name":  row.last_name  or "",
            "mobile":     "",
            "currency":   row.currency or "USD",
        }
    # Fallback for brand-new users not yet in DB (shouldn't happen normally)
    return _sb_user_to_dict(sb_user)


def _upsert_app_user(
    conn,
    sb_user,
    *,
    first_name: str,
    last_name: str,
    mobile: str,
    currency: str,
) -> None:
    """
    Keep our `users` table in sync with Supabase.

    Design:
    • NEW users  → id = supabase UUID, supabase_id = supabase UUID
    • EXISTING users (email conflict, legacy UUID as PK) →
        primary key (id) is LEFT UNCHANGED to avoid breaking FK chains
        (uploads, transactions, budgets all reference users.id).
        supabase_id is set to the Supabase UUID so validate_session()
        can find the row by Supabase UUID.

    COALESCE preserves existing name if the incoming value is empty
    (first OTP login before the user filled in their profile).
    """
    fn = first_name.strip().title() if first_name.strip() else None
    ln = last_name.strip().title()  if last_name.strip()  else None
    sid = str(sb_user.id)
    conn.execute(
        text(
            "INSERT INTO users (id, email, first_name, last_name, currency, supabase_id) "
            "VALUES (:id, :email, :fn, :ln, :cur, :sid) "
            "ON CONFLICT (email) DO UPDATE SET "
            "  supabase_id = EXCLUDED.supabase_id, "
            "  first_name  = COALESCE(NULLIF(EXCLUDED.first_name, ''), users.first_name), "
            "  last_name   = COALESCE(NULLIF(EXCLUDED.last_name,  ''), users.last_name), "
            "  currency    = EXCLUDED.currency"
        ),
        {
            "id":    sid,           # used only on INSERT (new users)
            "email": sb_user.email,
            "fn":    fn or "",
            "ln":    ln or "",
            "cur":   currency or "USD",
            "sid":   sid,
        },
    )


# ------------------------------------------------------------------ #
#  GOOGLE OAUTH                                                        #
# ------------------------------------------------------------------ #

def get_google_oauth_url(redirect_to: str) -> dict:
    """
    Generate a Supabase Google OAuth URL (PKCE flow).

    The supabase-py singleton internally stores the PKCE code_verifier
    so it can be retrieved later by handle_oauth_callback().

    Prerequisites (one-time Supabase Dashboard setup):
      1. Authentication → Providers → Google → enable, paste Client ID + Secret
      2. Authentication → URL Configuration → add redirect_to to Redirect URLs

    Returns {success, url} or {success, message}.
    """
    sb = get_supabase()
    try:
        res = sb.auth.sign_in_with_oauth({
            "provider": "google",
            "options": {
                "redirect_to":  redirect_to,
                "scopes":       "openid email profile",
                "query_params": {"access_type": "offline", "prompt": "select_account"},
            },
        })
        return {"success": True, "url": res.url}
    except Exception as exc:
        return {"success": False, "message": str(exc)}


def handle_oauth_callback(code: str) -> dict:
    """
    Exchange the PKCE auth code returned by Supabase after Google OAuth.

    Called from home_ui._check_oauth_callback() when ?code= is detected in
    the URL query params on the redirect-back page load.

    Returns {success, user, token} on success, {success, message} on failure.
    """
    sb = get_supabase()
    try:
        res = sb.auth.exchange_code_for_session({"auth_code": code})
    except Exception as exc:
        return {"success": False, "message": str(exc)}

    if not (res and res.session):
        return {"success": False, "message": "OAuth exchange failed — please try again."}

    sb_meta = _sb_user_to_dict(res.user)

    # Transaction 1: upsert the user row and commit.
    # Must commit BEFORE seeding budgets so the FK (budgets.user_id → users.id) resolves.
    with get_conn() as conn:
        _upsert_app_user(
            conn, res.user,
            first_name=sb_meta["first_name"],
            last_name=sb_meta["last_name"],
            mobile=sb_meta["mobile"],
            currency=sb_meta["currency"],
        )

    # Transaction 2: resolve the actual internal id (may differ from Supabase UUID when
    # an existing email/password account was linked), then seed budgets idempotently.
    with get_conn() as conn:
        user = _get_internal_user(conn, res.user)
        budget_repo.seed_default_budgets(conn, user["id"])

    return {
        "success": True,
        "user":    user,
        "token":   res.session.access_token,
    }


# ------------------------------------------------------------------ #
#  REGISTRATION                                                        #
# ------------------------------------------------------------------ #

def register_user(
    first_name: str,
    last_name: str,
    email: str,
    mobile: str = "",
    password: str | None = None,
    currency: str = "USD",
) -> dict:
    """
    Register a new user via Supabase Auth, then upsert into our users table.

    • OTP-only accounts (no password) get a random secure password assigned
      by us — they can never use it because they log in via OTP only.
    • Returns {success, message, user?}.

    Note: Supabase sends a confirmation email on sign-up by default.
    To skip confirmation (recommended for personal/dev use), go to
    Supabase Dashboard → Auth → Settings → disable "Enable email confirmations".
    """
    sb    = get_supabase()
    email = email.strip().lower()

    try:
        res = sb.auth.sign_up({
            "email":    email,
            "password": password or _random_password(),
            "options": {
                "data": {
                    "first_name": first_name.strip().title(),
                    "last_name":  last_name.strip().title(),
                    "mobile":     mobile,
                    "currency":   currency,
                }
            },
        })
    except Exception as exc:
        msg = str(exc).lower()
        if "already registered" in msg or "already been registered" in msg:
            return {"success": False, "message": "This email is already registered."}
        return {"success": False, "message": f"Sign-up error: {exc}"}

    if not res.user:
        return {"success": False, "message": "Sign-up failed — please try again."}

    # Upsert into our PostgreSQL users table and seed default budgets
    with get_conn() as conn:
        _upsert_app_user(
            conn, res.user,
            first_name=first_name, last_name=last_name,
            mobile=mobile, currency=currency,
        )
        budget_repo.seed_default_budgets(conn, str(res.user.id))

    return {
        "success": True,
        "message": "Account created!",
        "user":    _sb_user_to_dict(res.user),
    }


# ------------------------------------------------------------------ #
#  OTP LOGIN  (email — Supabase delivers the code)                    #
# ------------------------------------------------------------------ #

def send_otp_email(to_email: str, otp: str = "", first_name: str = "") -> dict:
    """
    Trigger a Supabase OTP for the given email address.

    `otp` and `first_name` are kept as keyword args for backward compatibility
    with call-sites that still pass them — they are ignored (Supabase generates
    and sends the 6-digit code automatically).

    Supabase OTP default expiry: 1 hour (configurable in Auth → Settings).
    """
    sb = get_supabase()
    try:
        sb.auth.sign_in_with_otp({
            "email": to_email.strip().lower(),
            "options": {
                # Redirect back to our Streamlit app after clicking the link.
                # During local dev this is port 8507; update for production.
                "email_redirect_to": os.getenv("APP_URL", "http://localhost:8507"),
            },
        })
        return {"success": True, "message": f"OTP sent to {to_email}"}
    except Exception as exc:
        return {"success": False, "message": str(exc)}


def verify_otp_code(email: str, token: str) -> dict:
    """
    Verify a 6-digit Supabase email OTP.
    Returns {success, user, token} on success, {success, message} on failure.
    `token` in the response is the Supabase JWT access token — used as the
    session identifier stored in `?t=` URL params.
    """
    sb = get_supabase()
    try:
        res = sb.auth.verify_otp({
            "email": email.strip().lower(),
            "token": token.strip(),
            "type":  "email",
        })
    except Exception as exc:
        return {"success": False, "message": str(exc)}

    if not (res and res.session):
        return {"success": False, "message": "Invalid or expired OTP — please request a new one."}

    sb_meta = _sb_user_to_dict(res.user)
    with get_conn() as conn:
        _upsert_app_user(
            conn, res.user,
            first_name=sb_meta["first_name"], last_name=sb_meta["last_name"],
            mobile=sb_meta["mobile"], currency=sb_meta["currency"],
        )
        user = _get_internal_user(conn, res.user)

    return {
        "success": True,
        "user":    user,
        "token":   res.session.access_token,
    }


# ------------------------------------------------------------------ #
#  PASSWORD LOGIN                                                      #
# ------------------------------------------------------------------ #

def verify_password_login(identifier: str, password: str) -> dict:
    """
    Sign in with email + password via Supabase.
    Returns {success, user, token} on success, {success, message} on failure.
    """
    sb = get_supabase()
    try:
        res = sb.auth.sign_in_with_password({
            "email":    identifier.strip().lower(),
            "password": password,
        })
    except Exception as exc:
        msg = str(exc).lower()
        if "invalid login" in msg or "invalid credentials" in msg or "email not confirmed" in msg:
            return {"success": False, "message": "Incorrect email or password."}
        return {"success": False, "message": str(exc)}

    if not (res and res.session):
        return {"success": False, "message": "Sign-in failed — please try again."}

    sb_meta = _sb_user_to_dict(res.user)
    with get_conn() as conn:
        _upsert_app_user(
            conn, res.user,
            first_name=sb_meta["first_name"], last_name=sb_meta["last_name"],
            mobile=sb_meta["mobile"], currency=sb_meta["currency"],
        )
        user = _get_internal_user(conn, res.user)

    return {
        "success": True,
        "user":    user,
        "token":   res.session.access_token,
    }


# ------------------------------------------------------------------ #
#  PASSWORD RESET                                                      #
# ------------------------------------------------------------------ #

def send_password_reset_email(email: str) -> dict:
    """
    Send a 6-digit OTP to the email for password-reset verification.

    Supabase's reset_password_for_email uses implicit flow and returns the
    session in the URL fragment — which Streamlit cannot read server-side.
    Reusing the existing OTP mechanism avoids all fragment/PKCE complexity
    while giving the same security guarantee (proves email ownership).
    """
    return send_otp_email(email.strip().lower())


def activate_recovery_session(access_token: str, refresh_token: str) -> dict:
    """
    Restore a Supabase recovery session from the implicit-flow tokens that
    `reset_password_for_email` puts in the URL fragment.

    Unlike OAuth/OTP flows, the password-reset endpoint does NOT send a PKCE
    code_challenge, so Supabase returns #access_token=...&type=recovery in
    the fragment instead of ?code=. JavaScript reads the fragment and passes
    the tokens here as query params so Python can restore the session.
    """
    sb = get_supabase()
    try:
        res = sb.auth.set_session(access_token, refresh_token)
    except Exception as exc:
        return {"success": False, "message": str(exc)}
    if not (res and res.user):
        return {"success": False, "message": "Invalid recovery session — please request a new link."}
    return {"success": True, "email": res.user.email or ""}


def update_password(new_password: str) -> dict:
    """
    Set a new password on the currently authenticated Supabase user, then
    sign the recovery session out so the user must log in fresh with the
    new credentials. This avoids leaving a stale recovery session live.
    """
    sb = get_supabase()
    try:
        sb.auth.update_user({"password": new_password})
    except Exception as exc:
        return {"success": False, "message": str(exc)}

    try:
        sb.auth.sign_out()
    except Exception:
        pass

    return {"success": True, "message": "Password updated — please sign in with your new password."}


# ------------------------------------------------------------------ #
#  USER LOOKUP                                                         #
# ------------------------------------------------------------------ #

def find_user(identifier: str) -> dict | None:
    """
    Look up a user by email in our PostgreSQL users table.
    Used before sending OTP to confirm the account exists.
    Returns the app user dict or None.
    """
    email = identifier.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            text("SELECT id, email, first_name, last_name, currency FROM users WHERE email = :e"),
            {"e": email},
        ).fetchone()
    if not row:
        return None
    return {
        "id":         str(row.id),
        "email":      row.email,
        "first_name": row.first_name,
        "last_name":  row.last_name,
        "currency":   row.currency,
    }


# ------------------------------------------------------------------ #
#  STUBS — brute-force helpers                                         #
#  Supabase handles rate-limiting internally; these are no-ops kept   #
#  for API compatibility with existing call-sites in home_ui.py.      #
# ------------------------------------------------------------------ #

def check_lockout(identifier: str) -> tuple[bool, int]:
    """No-op — Supabase manages rate-limiting."""
    return False, 0


def record_failed_attempt(identifier: str) -> tuple[bool, int]:
    """No-op — Supabase manages rate-limiting."""
    return False, 0


def clear_failed_attempts(identifier: str) -> None:
    """No-op — Supabase manages rate-limiting."""
    pass


def generate_otp() -> str:
    """
    Deprecated — Supabase generates the OTP internally.
    Kept for import compatibility; returns empty string.
    """
    return ""
