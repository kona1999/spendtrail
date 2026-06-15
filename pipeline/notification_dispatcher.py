"""
I006 — Notification dispatcher: budget_breach / large_transaction / low_balance / bill_due.

Works exactly like login_alerts.py (P016):
  - best-effort: no-op when RESEND_API_KEY is unset, never raises into a request
  - records every notification in the `notifications` table (even when email is off)
  - deduplicates: one row per (user, dedup_key) per calendar day via DB unique index

Entry points called by sync_service after each user sync:
  check_and_dispatch(user_id, conn, monthly_summary, all_transactions, accounts, subscriptions)

and from the sync sweep after all users are done (bill_due is account-level, not sync-level):
  check_and_dispatch_bill_due(user_id, conn, subscriptions)
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from typing import Any

import httpx
import pandas as pd

from core.logging import get_logger
from database.repos import notification_repo

logger = get_logger(__name__)

LARGE_TXN_THRESHOLD = float(os.getenv("LARGE_TXN_THRESHOLD", "500"))
LOW_BALANCE_THRESHOLD = float(os.getenv("LOW_BALANCE_THRESHOLD", "200"))
BILL_DUE_DAYS_AHEAD = 3


# ── Email delivery ─────────────────────────────────────────────────────────── #

def _send_email(to: str, subject: str, html: str) -> bool:
    """Send via Resend. Returns True on success, False otherwise. Never raises."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    if not api_key:
        logger.info("notification_email_suppressed", reason="resend_not_configured")
        return False
    from_addr = os.getenv("NOTIFICATION_FROM", "SpendTrail <noreply@spendtrail.app>")
    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": from_addr, "to": [to], "subject": subject, "html": html},
            timeout=8,
        )
        if resp.status_code >= 400:
            logger.warning("notification_send_failed", status=resp.status_code, to=to)
            return False
        return True
    except Exception as exc:
        logger.warning("notification_send_error", error=str(exc))
        return False


# ── HTML templates ─────────────────────────────────────────────────────────── #

def _wrap(body: str) -> str:
    return f"""
<div style="font-family:sans-serif;max-width:540px;margin:auto;color:#1a1a2e">
  <p style="background:#7c6aff;color:#fff;padding:12px 20px;border-radius:8px 8px 0 0;margin:0">
    <strong>SpendTrail</strong>
  </p>
  <div style="border:1px solid #e0e0ef;border-top:none;padding:24px;border-radius:0 0 8px 8px">
    {body}
    <hr style="border:none;border-top:1px solid #e0e0ef;margin:20px 0">
    <p style="font-size:12px;color:#888">
      You're receiving this because you have notifications enabled in SpendTrail.
    </p>
  </div>
</div>
"""


def _budget_breach_html(category: str, actual: float, budget: float, pct: float, severity: str) -> str:
    color = "#e74c3c" if severity == "over" else "#f39c12"
    label = "Over Budget" if severity == "over" else "Near Limit"
    return _wrap(f"""
      <h2 style="margin:0 0 8px;color:{color}">💸 Budget Alert — {category}</h2>
      <p>Your <strong>{category}</strong> spending is <strong style="color:{color}">{label}</strong>
         this month.</p>
      <table style="border-collapse:collapse;width:100%">
        <tr><td style="padding:6px;color:#666">Spent</td>
            <td style="padding:6px;font-weight:bold">${actual:,.2f}</td></tr>
        <tr style="background:#f7f7fb"><td style="padding:6px;color:#666">Budget</td>
            <td style="padding:6px">${budget:,.2f}</td></tr>
        <tr><td style="padding:6px;color:#666">Used</td>
            <td style="padding:6px;color:{color};font-weight:bold">{pct:.0f}%</td></tr>
      </table>
      <p style="margin-top:16px">Review your transactions in
         <a href="https://spendtrail.app" style="color:#7c6aff">SpendTrail</a>.</p>
    """)


def _large_txn_html(merchant: str, amount: float, txn_date: str) -> str:
    return _wrap(f"""
      <h2 style="margin:0 0 8px;color:#7c6aff">🔔 Large Transaction Detected</h2>
      <p>A transaction above your ${LARGE_TXN_THRESHOLD:,.0f} threshold was recorded.</p>
      <table style="border-collapse:collapse;width:100%">
        <tr><td style="padding:6px;color:#666">Merchant</td>
            <td style="padding:6px;font-weight:bold">{merchant}</td></tr>
        <tr style="background:#f7f7fb"><td style="padding:6px;color:#666">Amount</td>
            <td style="padding:6px;color:#e74c3c;font-weight:bold">${amount:,.2f}</td></tr>
        <tr><td style="padding:6px;color:#666">Date</td>
            <td style="padding:6px">{txn_date}</td></tr>
      </table>
      <p style="margin-top:16px">Not you? Check your
         <a href="https://spendtrail.app" style="color:#7c6aff">SpendTrail account</a>.</p>
    """)


def _low_balance_html(account_name: str, balance: float) -> str:
    return _wrap(f"""
      <h2 style="margin:0 0 8px;color:#e74c3c">⚠️ Low Balance Warning</h2>
      <p>Your account <strong>{account_name}</strong> has dropped below
         ${LOW_BALANCE_THRESHOLD:,.0f}.</p>
      <table style="border-collapse:collapse;width:100%">
        <tr><td style="padding:6px;color:#666">Current balance</td>
            <td style="padding:6px;color:#e74c3c;font-weight:bold">${balance:,.2f}</td></tr>
      </table>
      <p style="margin-top:16px">
        <a href="https://spendtrail.app" style="color:#7c6aff">Review in SpendTrail →</a>
      </p>
    """)


def _bill_due_html(name: str, amount: float, due_date: str) -> str:
    return _wrap(f"""
      <h2 style="margin:0 0 8px;color:#f39c12">📅 Bill Due Soon</h2>
      <p><strong>{name}</strong> is due in {BILL_DUE_DAYS_AHEAD} days.</p>
      <table style="border-collapse:collapse;width:100%">
        <tr><td style="padding:6px;color:#666">Amount</td>
            <td style="padding:6px;font-weight:bold">${amount:,.2f}</td></tr>
        <tr style="background:#f7f7fb"><td style="padding:6px;color:#666">Due date</td>
            <td style="padding:6px">{due_date}</td></tr>
      </table>
      <p style="margin-top:16px">
        <a href="https://spendtrail.app" style="color:#7c6aff">View subscriptions →</a>
      </p>
    """)


# ── Per-alert dispatch helpers ─────────────────────────────────────────────── #

def _dispatch(
    conn,
    user_id: str,
    email: str | None,
    ntype: str,
    dedup_key: str,
    subject: str,
    html: str,
    payload: dict[str, Any],
) -> bool:
    """Record + optionally email one notification. Returns True if email was sent."""
    if notification_repo.already_sent_today(conn, user_id, dedup_key):
        return False
    sent = bool(email and _send_email(email, subject, html))
    try:
        notification_repo.record(conn, user_id, ntype, payload, dedup_key, sent=sent)
    except Exception as exc:
        # Dedup index violation = already recorded by a concurrent sweep — ignore.
        logger.info("notification_record_skipped", error=str(exc))
    return sent


# ── Public check functions ─────────────────────────────────────────────────── #

def check_budget_alerts(
    conn,
    user_id: str,
    email: str | None,
    monthly_summary: pd.DataFrame,
) -> int:
    """Check budget thresholds and dispatch. Returns number of emails sent."""
    from pipeline.alerts import get_budget_alerts
    alerts = get_budget_alerts(user_id, monthly_summary=monthly_summary)
    sent = 0
    from datetime import datetime
    ym = datetime.now().strftime("%Y-%m")
    for a in alerts:
        dedup_key = f"budget_breach:{a['category']}:{ym}"
        subject = f"SpendTrail: {a['category']} budget {'over' if a['severity']=='over' else 'near'} limit"
        html = _budget_breach_html(a["category"], a["actual"], a["budget"], a["pct_used"], a["severity"])
        if _dispatch(conn, user_id, email, "budget_breach", dedup_key, subject, html, a):
            sent += 1
    return sent


def check_large_transactions(
    conn,
    user_id: str,
    email: str | None,
    all_transactions: pd.DataFrame,
    since: date | None = None,
) -> int:
    """Dispatch alerts for transactions above LARGE_TXN_THRESHOLD. Returns sent count."""
    if all_transactions.empty or "amount" not in all_transactions.columns:
        return 0
    df = all_transactions.copy()
    df["_date"] = pd.to_datetime(df.get("date", pd.Series(dtype=str)), errors="coerce").dt.date
    cutoff = since or (date.today() - timedelta(days=1))
    df = df[df["_date"] >= cutoff]
    if "transaction_type" in df.columns:
        df = df[df["transaction_type"].str.lower() != "credit"]
    big = df[df["amount"] >= LARGE_TXN_THRESHOLD]
    sent = 0
    for _, row in big.iterrows():
        merchant = str(row.get("merchant") or row.get("description") or "Unknown")
        amount = float(row["amount"])
        txn_date = str(row.get("date", ""))
        txn_id = str(row.get("id") or f"{merchant}:{amount}:{txn_date}")
        dedup_key = f"large_transaction:{txn_id}"
        subject = f"SpendTrail: Large transaction — ${amount:,.2f} at {merchant}"
        html = _large_txn_html(merchant, amount, txn_date)
        if _dispatch(conn, user_id, email, "large_transaction", dedup_key, subject, html,
                     {"merchant": merchant, "amount": amount, "date": txn_date}):
            sent += 1
    return sent


def check_low_balances(
    conn,
    user_id: str,
    email: str | None,
    accounts: list[dict],
) -> int:
    """Dispatch low-balance alerts for checking/savings accounts. Returns sent count."""
    sent = 0
    for acct in accounts:
        if acct.get("account_type") not in ("checking", "savings"):
            continue
        balance = float(acct.get("current_balance") or 0)
        if balance >= LOW_BALANCE_THRESHOLD:
            continue
        name = acct.get("nickname") or f"{acct.get('bank','Account')} ···{acct.get('last4','')}"
        dedup_key = f"low_balance:{acct['id']}"
        subject = f"SpendTrail: Low balance — {name}"
        html = _low_balance_html(name, balance)
        if _dispatch(conn, user_id, email, "low_balance", dedup_key, subject, html,
                     {"account_id": acct["id"], "name": name, "balance": balance}):
            sent += 1
    return sent


def check_bill_due(
    conn,
    user_id: str,
    email: str | None,
    subscriptions: list[dict],
) -> int:
    """Dispatch bill-due alerts for subscriptions due in BILL_DUE_DAYS_AHEAD days. Returns sent count."""
    target = date.today() + timedelta(days=BILL_DUE_DAYS_AHEAD)
    sent = 0
    for sub in subscriptions:
        due_raw = sub.get("next_due_date")
        if not due_raw:
            continue
        due = date.fromisoformat(str(due_raw)) if isinstance(due_raw, str) else due_raw
        if due != target:
            continue
        name = sub.get("name") or sub.get("merchant") or "Subscription"
        amount = float(sub.get("amount") or 0)
        dedup_key = f"bill_due:{sub['id']}:{target.isoformat()}"
        subject = f"SpendTrail: {name} due in {BILL_DUE_DAYS_AHEAD} days"
        html = _bill_due_html(name, amount, target.isoformat())
        if _dispatch(conn, user_id, email, "bill_due", dedup_key, subject, html,
                     {"subscription_id": sub["id"], "name": name, "amount": amount,
                      "due_date": target.isoformat()}):
            sent += 1
    return sent


def check_and_dispatch(
    conn,
    user_id: str,
    email: str | None,
    monthly_summary: pd.DataFrame,
    all_transactions: pd.DataFrame,
    accounts: list[dict],
    subscriptions: list[dict],
) -> dict[str, int]:
    """
    Run all alert checks for one user in a single pass.
    Returns counts per type for logging.
    """
    results: dict[str, int] = {}
    try:
        results["budget_breach"] = check_budget_alerts(conn, user_id, email, monthly_summary)
    except Exception as exc:
        logger.warning("notification_budget_check_error", error=str(exc))
        results["budget_breach"] = 0
    try:
        results["large_transaction"] = check_large_transactions(conn, user_id, email, all_transactions)
    except Exception as exc:
        logger.warning("notification_large_txn_check_error", error=str(exc))
        results["large_transaction"] = 0
    try:
        results["low_balance"] = check_low_balances(conn, user_id, email, accounts)
    except Exception as exc:
        logger.warning("notification_low_balance_check_error", error=str(exc))
        results["low_balance"] = 0
    try:
        results["bill_due"] = check_bill_due(conn, user_id, email, subscriptions)
    except Exception as exc:
        logger.warning("notification_bill_due_check_error", error=str(exc))
        results["bill_due"] = 0

    total = sum(results.values())
    if total:
        logger.info("notifications_dispatched", user_id=user_id, **results)
    return results
