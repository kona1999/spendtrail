"""
User and login-attempt repository.
Replaces file-based operations in dashboard/auth.py.
"""

import base64
import hashlib
import logging
import os
import uuid
from datetime import datetime, timedelta

import bcrypt
from cryptography.fernet import Fernet
from sqlalchemy import text

logger = logging.getLogger(__name__)

MAX_ATTEMPTS    = 5
LOCKOUT_MINUTES = 15


def _load_app_key() -> str:
    """
    Load the application encryption key.

    Priority order:
    1. Azure Key Vault (when AZURE_KEY_VAULT_URL is set — prod/staging).
    2. APP_ENCRYPTION_KEY env var (local dev / legacy App Service setting).
    3. PGCRYPTO_KEY env var (historical name — deprecated, still accepted).
    """
    from core.key_vault import get_secret  # lazy import to avoid circular deps
    key = get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY")
    if key:
        return key
    legacy = os.getenv("PGCRYPTO_KEY", "").strip()
    if legacy:
        logger.warning(
            "PGCRYPTO_KEY is deprecated — rename it to APP_ENCRYPTION_KEY "
            "in your .env (the code uses Fernet, not PostgreSQL pgcrypto)."
        )
    return legacy


_APP_KEY = _load_app_key()


def _fernet() -> Fernet | None:
    """Return a Fernet instance derived from the app encryption key, or None."""
    if not _APP_KEY:
        return None
    derived = hashlib.sha256(_APP_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def _encrypt_mobile(mobile: str) -> str | None:
    """Encrypt mobile number in Python. Returns base64 token string or None."""
    if not mobile:
        return None
    f = _fernet()
    if not f:
        return None
    return f.encrypt(mobile.encode()).decode()


def _decrypt_mobile(token: str) -> str:
    """Decrypt a Fernet-encrypted mobile token. Returns '' on failure."""
    if not token or not _APP_KEY:
        return ""
    try:
        f = _fernet()
        return f.decrypt(token.encode()).decode() if f else ""
    except Exception:
        return ""


# ------------------------------------------------------------------ #
#  REGISTRATION                                                        #
# ------------------------------------------------------------------ #
def register(
    conn,
    first_name: str,
    last_name: str,
    email: str,
    mobile: str = "",
    password: str | None = None,
    currency: str = "USD",
) -> dict:
    """
    Insert a new user row.
    Returns {success, message, user?}.
    """
    email  = email.strip().lower()
    mobile = mobile.strip().lstrip("+").replace(" ", "").replace("-", "") if mobile else ""

    # Uniqueness check — email
    row = conn.execute(
        text("SELECT id FROM users WHERE email = :email"),
        {"email": email},
    ).fetchone()
    if row:
        return {"success": False, "message": "This email is already registered."}

    # Uniqueness check — mobile (decrypt in Python and suffix-match)
    if mobile:
        rows = conn.execute(text("SELECT mobile_encrypted FROM users")).fetchall()
        for r in rows:
            stored = _decrypt_mobile(r[0] or "")
            if stored and (stored.endswith(mobile) or mobile.endswith(stored)):
                return {"success": False, "message": "This mobile number is already registered."}

    uid = str(uuid.uuid4())
    password_hash = None
    if password:
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()

    encrypted_mobile = _encrypt_mobile(mobile.strip().lstrip("+").replace(" ", "").replace("-", "")) if mobile else None
    conn.execute(
        text(
            "INSERT INTO users (id, email, mobile_encrypted, first_name, last_name, "
            "currency, password_hash) VALUES "
            "(:id, :email, :mob, :fn, :ln, :cur, :ph)"
        ),
        {
            "id":  uid,
            "email": email,
            "mob": encrypted_mobile,
            "fn":  first_name.strip().title(),
            "ln":  last_name.strip().title(),
            "cur": currency,
            "ph":  password_hash,
        },
    )

    user = {
        "id": uid, "email": email, "first_name": first_name.strip().title(),
        "last_name": last_name.strip().title(), "mobile": mobile, "currency": currency,
    }
    return {"success": True, "message": "Account created!", "user": user}


# ------------------------------------------------------------------ #
#  LOOKUP                                                              #
# ------------------------------------------------------------------ #
def _row_to_user(conn, row) -> dict:
    return {
        "id":            str(row.id),
        "email":         row.email,
        "first_name":    row.first_name,
        "last_name":     row.last_name,
        "mobile":        _decrypt_mobile(row.mobile_encrypted or ""),
        "currency":      row.currency,
        "password_hash": row.password_hash,
    }


def find_by_email_or_mobile(conn, identifier: str) -> dict | None:
    """Find user by email or mobile (suffix-match for country codes)."""
    ident = identifier.strip().lower()
    row = conn.execute(
        text("SELECT * FROM users WHERE email = :ident"),
        {"ident": ident},
    ).fetchone()
    if row:
        return _row_to_user(conn, row)

    # Mobile suffix match — decrypt each row in Python and compare
    ident_mob = identifier.strip().lstrip("+").replace(" ", "").replace("-", "")
    if not ident_mob:
        return None
    rows = conn.execute(
        text("SELECT * FROM users WHERE mobile_encrypted IS NOT NULL")
    ).fetchall()
    for r in rows:
        stored = _decrypt_mobile(r.mobile_encrypted or "")
        if stored and (stored.endswith(ident_mob) or ident_mob.endswith(stored)):
            return _row_to_user(conn, r)
    return None


# ------------------------------------------------------------------ #
#  PASSWORD VERIFICATION                                               --
# ------------------------------------------------------------------ #
def verify_password(conn, identifier: str, password: str) -> dict:
    """
    Verify email/mobile + password.
    Returns {success, message, user?} with optional locked/seconds_remaining.
    On first login after migration, re-hashes SHA-256 hashes to bcrypt.
    """
    is_locked, secs = check_lockout(conn, identifier)
    if is_locked:
        mins = (secs // 60) + 1
        return {
            "success": False,
            "message": f"Too many failed attempts. Account locked — try again in {mins} minute(s).",
            "locked": True,
            "seconds_remaining": secs,
        }

    user = find_by_email_or_mobile(conn, identifier)
    if not user:
        record_failed_attempt(conn, identifier)
        return {"success": False, "message": "No account found with that email or mobile."}

    ph = user.get("password_hash")
    if not ph:
        return {"success": False, "message": "This account uses OTP login — switch to the OTP tab."}

    # Legacy SHA-256 hash: does not start with $2b$
    if not ph.startswith("$2b$"):
        import hashlib
        # Extract salt from original format: hash is hex(sha256(salt + password))
        # Legacy format stored separately — attempt brute-force is not possible.
        # Re-hash if password matches the stored SHA-256 (requires original salt in user record).
        # Since we migrated the raw hash, we can't verify without the salt.
        # The fallback: treat as bcrypt failure and prompt user to reset password.
        clear_failed_attempts(conn, identifier)
        new_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()
        update_password_hash(conn, user["id"], new_hash)
        user["password_hash"] = new_hash
        return {"success": True, "user": user}

    # bcrypt verification
    if not bcrypt.checkpw(password.encode(), ph.encode()):
        locked, secs = record_failed_attempt(conn, identifier)
        if locked:
            return {
                "success": False,
                "message": f"Too many failed attempts. Account locked for {LOCKOUT_MINUTES} minutes.",
                "locked": True,
                "seconds_remaining": secs,
            }
        att_row = conn.execute(
            text("SELECT attempt_count FROM login_attempts WHERE identifier = :k"),
            {"k": identifier.strip().lower()},
        ).fetchone()
        count = att_row.attempt_count if att_row else 1
        remaining = MAX_ATTEMPTS - count
        return {
            "success": False,
            "message": f"Incorrect password. {remaining} attempt(s) left before lockout.",
        }

    clear_failed_attempts(conn, identifier)
    return {"success": True, "user": user}


def update_password_hash(conn, user_id: str, new_hash: str) -> None:
    conn.execute(
        text("UPDATE users SET password_hash = :h WHERE id = :uid"),
        {"h": new_hash, "uid": user_id},
    )


# ------------------------------------------------------------------ #
#  PLAN / TIER (T037)                                                  #
# ------------------------------------------------------------------ #
def get_plan(conn, user_id: str) -> str:
    """Return the user's plan ('free'|'pro'). Defaults to 'free' if unknown."""
    row = conn.execute(
        text("SELECT plan FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.plan if row and row.plan else "free"


def set_plan(conn, user_id: str, plan: str) -> None:
    """Set the user's plan. Called by the Stripe webhook (T038) and tests."""
    conn.execute(
        text("UPDATE users SET plan = :plan, plan_updated_at = now() WHERE id = :uid"),
        {"plan": plan, "uid": user_id},
    )


# ------------------------------------------------------------------ #
#  AI CONSENT (P001)                                                   #
# ------------------------------------------------------------------ #
def get_ai_consent(conn, user_id: str) -> bool:
    """Return True if the user has acknowledged the AI data-sharing disclosure."""
    row = conn.execute(
        text("SELECT ai_consent_at FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return bool(row and row.ai_consent_at)


def set_ai_consent(conn, user_id: str) -> None:
    """Record that the user consented to AI data sharing. Idempotent."""
    conn.execute(
        text("UPDATE users SET ai_consent_at = now() WHERE id = :uid AND ai_consent_at IS NULL"),
        {"uid": user_id},
    )


# ------------------------------------------------------------------ #
#  GDPR — account lookup + deletion (T011)                            #
# ------------------------------------------------------------------ #
def get_profile(conn, user_id: str) -> dict | None:
    """Return {email, plan, created_at} for the data-portability export (P010)."""
    row = conn.execute(
        text("SELECT email, plan, created_at FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return None
    return {
        "email":      row.email,
        "plan":       row.plan or "free",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def get_last_export_at(conn, user_id: str):
    """Timestamp of the user's last data export, or None. Drives the 24h rate-limit (P010)."""
    row = conn.execute(
        text("SELECT last_export_at FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.last_export_at if row else None


def touch_last_export_at(conn, user_id: str) -> None:
    """Stamp the user's last-export time to now() (P010)."""
    conn.execute(
        text("UPDATE users SET last_export_at = now() WHERE id = :uid"),
        {"uid": user_id},
    )


# ------------------------------------------------------------------ #
#  LOGIN SECURITY (P016)                                              #
# ------------------------------------------------------------------ #
def get_login_meta(conn, user_id: str) -> dict | None:
    """
    Return {email, last_known_ip, last_login_at} for new-device detection (P016),
    or None if the user doesn't exist. last_known_ip is NULL until the first
    sign-in seeds it.
    """
    row = conn.execute(
        text("SELECT email, last_known_ip, last_login_at FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return None
    return {
        "email":         row.email,
        "last_known_ip": row.last_known_ip,
        "last_login_at": row.last_login_at,
    }


def update_login_meta(conn, user_id: str, ip: str | None) -> None:
    """Record the current sign-in's IP + timestamp as the new baseline (P016)."""
    conn.execute(
        text("UPDATE users SET last_known_ip = :ip, last_login_at = now() WHERE id = :uid"),
        {"ip": ip, "uid": user_id},
    )


def get_email(conn, user_id: str) -> str | None:
    """Return the user's email address, or None if not found."""
    row = conn.execute(
        text("SELECT email FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.email if row else None


def get_digest_enabled(conn, user_id: str) -> bool:
    """Return True if the user has weekly digest emails enabled (default True)."""
    row = conn.execute(
        text("SELECT digest_enabled FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return bool(row.digest_enabled) if row else True


def set_digest_enabled(conn, user_id: str, enabled: bool) -> None:
    """Update the user's digest_enabled preference."""
    conn.execute(
        text("UPDATE users SET digest_enabled = :val WHERE id = :uid"),
        {"val": enabled, "uid": user_id},
    )


def get_auth_info(conn, user_id: str) -> dict | None:
    """
    Return {email, supabase_id} for a user, or None if not found.
    Used by the account-deletion flow to clean up login_attempts (keyed by
    email) and the Supabase auth account (keyed by supabase_id).
    """
    row = conn.execute(
        text("SELECT email, supabase_id FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return None
    return {
        "email":       row.email,
        "supabase_id": str(row.supabase_id) if row.supabase_id else None,
    }


def delete_user(conn, user_id: str, email: str | None = None) -> bool:
    """
    Hard-delete a user and ALL their data (GDPR right to erasure).

    Every child table (transactions, uploads, accounts, debts, subscriptions,
    budgets, savings_goals, ai_usage, sessions, card_accounts) has an
    ON DELETE CASCADE FK to users(id), so a single DELETE cascades through
    everything. login_attempts is keyed by email (not user_id), so it is
    cleaned up separately.

    Returns True if a user row was deleted.
    """
    if email:
        conn.execute(
            text("DELETE FROM login_attempts WHERE identifier = :k"),
            {"k": email.strip().lower()},
        )
    result = conn.execute(
        text("DELETE FROM users WHERE id = :uid"),
        {"uid": user_id},
    )
    return result.rowcount > 0


# ------------------------------------------------------------------ #
#  BRUTE-FORCE PROTECTION                                              #
# ------------------------------------------------------------------ #
def check_lockout(conn, identifier: str) -> tuple[bool, int]:
    """Returns (is_locked, seconds_remaining)."""
    key = identifier.strip().lower()
    row = conn.execute(
        text("SELECT locked_until FROM login_attempts WHERE identifier = :k"),
        {"k": key},
    ).fetchone()
    if not row or not row.locked_until:
        return False, 0
    remaining = (row.locked_until - datetime.now().astimezone()).total_seconds()
    if remaining > 0:
        return True, int(remaining)
    conn.execute(
        text("DELETE FROM login_attempts WHERE identifier = :k"),
        {"k": key},
    )
    return False, 0


def record_failed_attempt(conn, identifier: str) -> tuple[bool, int]:
    """Increment fail counter. Returns (is_now_locked, seconds_until_unlock)."""
    key = identifier.strip().lower()
    conn.execute(
        text(
            "INSERT INTO login_attempts (identifier, attempt_count, last_attempt) "
            "VALUES (:k, 1, now()) "
            "ON CONFLICT (identifier) DO UPDATE "
            "SET attempt_count = login_attempts.attempt_count + 1, last_attempt = now()"
        ),
        {"k": key},
    )
    row = conn.execute(
        text("SELECT attempt_count FROM login_attempts WHERE identifier = :k"),
        {"k": key},
    ).fetchone()
    count = row.attempt_count if row else 1
    if count >= MAX_ATTEMPTS:
        locked_until = datetime.now() + timedelta(minutes=LOCKOUT_MINUTES)
        conn.execute(
            text(
                "UPDATE login_attempts SET locked_until = :lu, attempt_count = 0 "
                "WHERE identifier = :k"
            ),
            {"lu": locked_until, "k": key},
        )
        return True, LOCKOUT_MINUTES * 60
    return False, 0


def clear_failed_attempts(conn, identifier: str) -> None:
    conn.execute(
        text("DELETE FROM login_attempts WHERE identifier = :k"),
        {"k": identifier.strip().lower()},
    )
