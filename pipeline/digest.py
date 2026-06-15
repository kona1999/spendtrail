"""
I007 — Weekly AI spending digest.

Generates a short personalised insight email (3 bullets) using Claude over the
user's Gold-layer context, then delivers it via Resend (same pattern as
login_alerts / notification_dispatcher — best-effort, no-op without API keys).

Entry points
------------
generate_digest(user_id)          → {insights: list[str], generated_at: str}
send_digest(user_id, email, insights) → bool  (True = email sent)
run_digest_for_user(user_id)      → dict  (full summary, used by the cron sweep)
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx

from core.logging import get_logger

logger = get_logger(__name__)

_DIGEST_PROMPT = """\
You are SpendTrail's AI analyst writing a brief weekly spending digest for a user.

Based on the financial data provided, write exactly 3 short, specific, actionable
observations about the user's spending over the past 7 days or recent month.

Rules:
- Each observation must be 1–2 sentences maximum.
- Reference actual numbers from the data (amounts, category names, merchants).
- Be helpful and non-judgmental.
- Do NOT repeat table data verbatim — interpret it.
- Do NOT use headers or bullet markers in your output — just 3 plain sentences,
  one per line, separated by a blank line.
- If data is sparse, keep observations general but still grounded in the data.
"""


def generate_digest(user_id: str) -> dict[str, Any]:
    """
    Call Claude with the user's Gold-layer context and return
    {insights: list[str], generated_at: str}.

    Raises RuntimeError if ANTHROPIC_API_KEY is not set.
    """
    from pipeline.llm_analyst import _build_context, _get_client

    context = _build_context(user_id)
    if context == "No financial data available yet.":
        return {
            "insights": ["No spending data is available yet — upload a statement or connect a bank to get started."],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    system = (
        "You are SpendTrail's AI analyst. You have the user's real spending data below.\n\n"
        f"### Financial Data\n\n{context}"
    )

    client = _get_client()
    response = client.messages.create(
        model=os.getenv("DIGEST_MODEL", "claude-haiku-4-5-20251001"),
        max_tokens=400,
        system=system,
        messages=[{"role": "user", "content": _DIGEST_PROMPT}],
    )

    raw = response.content[0].text.strip()
    # Split on blank lines, keep non-empty paragraphs, cap at 3
    paragraphs = [p.strip() for p in raw.split("\n\n") if p.strip()]
    insights = paragraphs[:3] or [raw]

    logger.info(
        "digest_generated",
        user_id=user_id,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
    return {
        "insights": insights,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def send_digest(user_id: str, email: str, insights: list[str]) -> bool:
    """
    Render the HTML digest and deliver via Resend. Returns True on success.
    Best-effort — never raises.
    """
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    if not api_key:
        logger.info("digest_send_suppressed", reason="resend_not_configured")
        return False

    from_addr = os.getenv("NOTIFICATION_FROM", "SpendTrail <noreply@spendtrail.app>")
    subject = "Your SpendTrail weekly spending digest"
    html = _digest_html(insights)

    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": from_addr, "to": [email], "subject": subject, "html": html},
            timeout=8,
        )
        if resp.status_code >= 400:
            logger.warning("digest_send_failed", status=resp.status_code, user_id=user_id)
            return False
        logger.info("digest_sent", user_id=user_id)
        return True
    except Exception as exc:
        logger.warning("digest_send_error", error=str(exc), user_id=user_id)
        return False


def run_digest_for_user(user_id: str) -> dict[str, Any]:
    """
    Generate + send a digest for one user. Returns a summary dict.
    Swallows all errors so the cron sweep can continue.
    """
    from database.connection import get_conn
    from database.repos import user_repo

    try:
        with get_conn(user_id) as conn:
            email = user_repo.get_email(conn, user_id)
            digest_enabled = user_repo.get_digest_enabled(conn, user_id)

        if not digest_enabled:
            return {"user_id": user_id, "skipped": True, "reason": "opted_out"}

        result = generate_digest(user_id)
        sent = send_digest(user_id, email, result["insights"]) if email else False
        return {
            "user_id": user_id,
            "skipped": False,
            "sent": sent,
            "insights": len(result["insights"]),
        }
    except Exception as exc:
        logger.warning("digest_user_error", user_id=user_id, error=str(exc))
        return {"user_id": user_id, "skipped": False, "sent": False, "error": str(exc)}


def _digest_html(insights: list[str]) -> str:
    cards = "".join(
        f"""
        <div style="background:#f7f7fb;border-radius:8px;padding:16px;margin-bottom:12px">
          <p style="margin:0;font-size:15px;color:#1a1a2e;line-height:1.5">{insight}</p>
        </div>
        """
        for insight in insights
    )
    return f"""
<div style="font-family:sans-serif;max-width:560px;margin:auto;color:#1a1a2e">
  <div style="background:#7c6aff;padding:20px 24px;border-radius:12px 12px 0 0">
    <h1 style="margin:0;color:#fff;font-size:22px">📊 Your Weekly Digest</h1>
    <p style="margin:4px 0 0;color:rgba(255,255,255,0.8);font-size:14px">
      AI-generated spending insights from SpendTrail
    </p>
  </div>
  <div style="border:1px solid #e0e0ef;border-top:none;padding:24px;border-radius:0 0 12px 12px">
    <p style="margin:0 0 16px;color:#555;font-size:14px">
      Here's what your spending data says this week:
    </p>
    {cards}
    <div style="text-align:center;margin-top:20px">
      <a href="https://spendtrail.app/dashboard"
         style="background:#7c6aff;color:#fff;padding:10px 24px;border-radius:6px;
                text-decoration:none;font-size:14px;font-weight:600">
        Open SpendTrail →
      </a>
    </div>
    <hr style="border:none;border-top:1px solid #e0e0ef;margin:24px 0 16px">
    <p style="font-size:12px;color:#888;text-align:center">
      You're receiving this because you have weekly digests enabled in SpendTrail.<br>
      <a href="https://spendtrail.app/dashboard/privacy-data"
         style="color:#7c6aff;text-decoration:none">Unsubscribe or manage preferences</a>
    </p>
  </div>
</div>
"""
