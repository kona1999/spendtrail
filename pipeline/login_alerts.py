"""
Suspicious-login email alerts (P016, Sprint 6 — Privacy First).

If a SpendTrail (Supabase) account is compromised, the user has no signal until
they notice strange transactions. A "new sign-in detected" email gives them a
chance to catch unauthorized access early.

How it fires
------------
The frontend pings ``POST /account/audit/login`` once per browser session after
sign-in (the same hook that records the LOGIN audit event, P011). That endpoint
calls ``process_login(user_id, ip)`` here, which:

  1. reads the user's last-known IP + last-login time (``users``, migration 020),
  2. decides whether this looks like a new device/location (``should_alert``),
  3. updates the baseline to the current sign-in,
  4. sends an alert email if warranted.

We alert only when the IP differs from the last-known one AND the previous login
was more than 24h ago — a fresh sign-in from a new place, not a flaky reconnect
inside an active session. The very first sign-in only seeds the baseline.

Email delivery is best-effort and a **graceful no-op when unconfigured**
(mirrors the Voyage/Sentry pattern): set ``RESEND_API_KEY`` + ``LOGIN_ALERT_FROM``
to actually send. Nothing here ever raises into the login path.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from core.logging import get_logger
from database.connection import get_conn
from database.repos import user_repo

logger = get_logger(__name__)

# Only alert when the previous login is at least this old — avoids noise from
# IP churn (mobile networks, VPN toggles) within an active session.
NEW_LOGIN_WINDOW = timedelta(hours=24)


def should_alert(
    prev_ip: str | None,
    prev_login_at: datetime | None,
    new_ip: str | None,
    *,
    now: datetime | None = None,
) -> bool:
    """
    True when *new_ip* warrants a new-login alert:
      - there is a baseline IP (not the first-ever sign-in),
      - the new IP differs from it,
      - and the previous login was more than NEW_LOGIN_WINDOW ago.
    """
    if not prev_ip or not new_ip or not prev_login_at:
        return False
    if prev_ip == new_ip:
        return False
    now = now or datetime.now(timezone.utc)
    # last_login_at is TIMESTAMPTZ (tz-aware); guard a naive value just in case.
    if prev_login_at.tzinfo is None:
        prev_login_at = prev_login_at.replace(tzinfo=timezone.utc)
    return (now - prev_login_at) > NEW_LOGIN_WINDOW


def notify_new_login(email: str, ip: str | None, when: datetime) -> bool:
    """
    Send the alert email, best-effort. Returns True if a send was made, False on
    no-op (email not configured) or any delivery error. Never raises.

    Uses the Resend transactional-email HTTP API when RESEND_API_KEY is set; the
    same template can be driven by any provider by swapping this function.
    """
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    if not api_key:
        logger.info("login_alert_suppressed", reason="email_provider_unconfigured")
        return False

    from_addr = os.getenv("LOGIN_ALERT_FROM", "SpendTrail <noreply@spendtrail.app>")
    when_str = when.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    subject = "New sign-in to your SpendTrail account"
    body = (
        f"A new sign-in to your SpendTrail account was detected from IP "
        f"{ip or 'an unknown address'} at {when_str}.\n\n"
        "If this was you, no action is needed.\n\n"
        "If this was NOT you, change your password immediately and review your "
        "recent account activity under Settings → Privacy & Data.\n\n"
        "— SpendTrail"
    )
    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": from_addr, "to": [email], "subject": subject, "text": body},
            timeout=8,
        )
        if resp.status_code >= 400:
            logger.warning("login_alert_send_failed", status=resp.status_code)
            return False
        return True
    except Exception as exc:  # pragma: no cover - network defensive
        logger.warning("login_alert_send_error", error=str(exc))
        return False


def process_login(user_id: str, ip: str | None, *, now: datetime | None = None) -> dict[str, Any]:
    """
    Run the new-login check for a sign-in. Best-effort: updates the baseline and
    sends an alert when warranted. Returns a small summary for logging/tests.
    """
    if not ip:
        # No client IP to compare or store — leave the baseline untouched.
        return {"alerted": False, "reason": "no_ip"}

    now = now or datetime.now(timezone.utc)
    with get_conn(user_id) as conn:
        meta = user_repo.get_login_meta(conn, user_id)
    if meta is None:
        return {"alerted": False, "reason": "user_not_found"}

    prev_ip = meta["last_known_ip"]
    alert = should_alert(prev_ip, meta["last_login_at"], ip, now=now)

    # Advance the baseline regardless, so the next sign-in compares against this one.
    with get_conn(user_id) as conn:
        user_repo.update_login_meta(conn, user_id, ip)

    sent = False
    if alert and meta["email"]:
        sent = notify_new_login(meta["email"], ip, now)

    logger.info(
        "login_security_check",
        alerted=bool(alert),
        email_sent=sent,
        new_ip=bool(prev_ip and prev_ip != ip),
    )
    return {"alerted": bool(alert), "email_sent": sent, "new_ip": bool(prev_ip and prev_ip != ip)}
