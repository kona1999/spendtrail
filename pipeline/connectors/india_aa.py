"""
India Account Aggregator (AA) connector (I013).

Implements the RBI Account Aggregator (AA) framework, which provides
consent-based financial data sharing across Indian FIPs (HDFC, ICICI, SBI,
Axis, Kotak, and many others).

Auth flow:
  1. POST /india_aa/consent  → creates a consent at the AA (Finvu / Setu / Fi),
     returns a redirect URL for user approval.
  2. User approves consent on the AA's consent manager.
  3. AA calls our POST /india_aa/callback with consent_handle + status.
  4. We perform a data session fetch using the approved consent handle.

Env vars:
  INDIA_AA_URL         — AA endpoint (default: https://api.finvu.in/consentflow)
  INDIA_AA_CLIENT_ID   — Client ID issued by the AA ecosystem
  INDIA_AA_SECRET      — Client Secret

fiSchema transaction format (simplified):
  {txnId, type (DEBIT/CREDIT), mode, amount, currentBalance, transactionTimestamp, narration}

Credentials stored per connection:
  {consent_id: str, consent_handle: str, aa_url: str, fip_ids: list[str]}
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from typing import Any

import requests

from core.logging import get_logger
from pipeline.connectors.base_connector import (
    AuthenticationError,
    BaseConnector,
    CanonicalTransaction,
    SyncError,
    SyncResult,
    register,
)
from pipeline.fx_rates import convert

logger = get_logger(__name__)

_DEFAULT_AA_URL = os.getenv("INDIA_AA_URL", "https://api.finvu.in/consentflow")
_INDIA_CURRENCY = "INR"


def _aa_headers(token: str | None = None) -> dict[str, str]:
    client_id = os.getenv("INDIA_AA_CLIENT_ID", "")
    secret    = os.getenv("INDIA_AA_SECRET", "")
    if not client_id or not secret:
        raise AuthenticationError(
            "INDIA_AA_CLIENT_ID and INDIA_AA_SECRET must be set to use the India AA connector."
        )
    headers = {
        "x-client-id": client_id,
        "x-client-secret": secret,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


# ── Consent management ────────────────────────────────────────────────

def create_consent(
    customer_mobile: str,
    fip_ids: list[str],
    redirect_url: str,
    aa_url: str = _DEFAULT_AA_URL,
) -> dict:
    """
    Create a consent request at the AA.  Returns
    {"consent_id": ..., "redirect_url": ...} on success.
    """
    payload = {
        "header": {
            "rid": str(uuid.uuid4()),
            "ts":  date.today().isoformat() + "T00:00:00Z",
            "channelId": "api",
        },
        "body": {
            "customerId":   customer_mobile,
            "consentTypes": ["TRANSACTIONS", "SUMMARY"],
            "fiTypes":      ["DEPOSIT", "TERM_DEPOSIT"],
            "FIDataRange":  {"from": f"{date.today().year - 1}-01-01T00:00:00Z",
                             "to":   date.today().isoformat() + "T00:00:00Z"},
            "DataFilter": [{"type": "TRANSACTIONAMOUNT", "operator": ">=", "value": "0"}],
            "Purposes": [{"code": "101", "text": "Wealth management service"}],
            "redirectUrl": redirect_url,
            "FIPDetails": [{"FIP": {"id": fid}} for fid in fip_ids],
        },
    }
    resp = requests.post(f"{aa_url}/Consent", json=payload, headers=_aa_headers(), timeout=15)
    resp.raise_for_status()
    data = resp.json().get("body", {})
    return {
        "consent_id":     data.get("ConsentHandle") or data.get("consentId"),
        "consent_handle": data.get("ConsentHandle"),
        "redirect_url":   data.get("redirectUrl", redirect_url),
    }


def fetch_fi_data(consent_handle: str, token: str | None = None, aa_url: str = _DEFAULT_AA_URL) -> list[dict]:
    """
    Perform a FI data session fetch for an approved consent.
    Returns a flat list of transaction dicts (fiSchema format).
    """
    session_id = str(uuid.uuid4())
    payload = {
        "header": {"rid": session_id, "ts": date.today().isoformat() + "T00:00:00Z"},
        "body": {
            "ConsentHandle": consent_handle,
            "DataRange": {"from": f"{date.today().year - 1}-01-01T00:00:00Z",
                          "to":   date.today().isoformat() + "T00:00:00Z"},
        },
    }
    # Create FI data session
    resp = requests.post(f"{aa_url}/FI/request", json=payload, headers=_aa_headers(token), timeout=15)
    resp.raise_for_status()
    session_data = resp.json().get("body", {})
    session_key = session_data.get("sessionId") or session_data.get("SessionId")

    # Fetch data once session is ready (simplified — production needs polling)
    resp2 = requests.post(
        f"{aa_url}/FI/fetch",
        json={"header": {"rid": str(uuid.uuid4())}, "body": {"sessionId": session_key}},
        headers=_aa_headers(token),
        timeout=20,
    )
    resp2.raise_for_status()
    fi_objects = resp2.json().get("body", {}).get("FI", [])

    txns: list[dict] = []
    for fi in fi_objects:
        for txn in fi.get("data", {}).get("Transactions", {}).get("Transaction", []):
            txns.append(txn)
    return txns


# ── fiSchema → CanonicalTransaction ──────────────────────────────────

def _normalise_fi_txn(t: dict, user_currency: str = "USD") -> CanonicalTransaction | None:
    """Map one AA fiSchema transaction → CanonicalTransaction."""
    try:
        amount_raw  = abs(float(t.get("amount", 0)))
        if amount_raw == 0:
            return None
        txn_type    = "debit" if str(t.get("type", "DEBIT")).upper() == "DEBIT" else "credit"
        ts          = str(t.get("transactionTimestamp", date.today().isoformat()))[:10]
        description = str(t.get("narration") or t.get("mode", "AA txn"))
        amount_base = convert(amount_raw, _INDIA_CURRENCY, user_currency)
        return CanonicalTransaction(
            external_id      = str(t.get("txnId") or str(uuid.uuid4())),
            date             = date.fromisoformat(ts),
            description      = description,
            amount           = amount_base,
            transaction_type = txn_type,
            currency         = _INDIA_CURRENCY,
            metadata         = {"original_amount": amount_raw, "currency": _INDIA_CURRENCY,
                                "mode": t.get("mode")},
        )
    except Exception as exc:
        logger.warning("india_aa_txn_normalise_failed", error=str(exc), txn=str(t)[:200])
        return None


@register
class IndiaAAConnector(BaseConnector):
    """
    India Account Aggregator connector — HDFC, ICICI, SBI, Axis, Kotak and others.

    Credentials dict: {consent_handle: str, aa_url: str, user_currency: str}
    """

    provider = "india_aa"
    requires_credentials = True

    def __init__(self) -> None:
        self._consent_handle: str | None = None
        self._aa_url: str = _DEFAULT_AA_URL
        self._user_currency: str = "USD"

    def authenticate(self, credentials: dict[str, Any]) -> None:
        self._consent_handle = credentials.get("consent_handle")
        self._aa_url         = credentials.get("aa_url", _DEFAULT_AA_URL)
        self._user_currency  = credentials.get("user_currency", "USD")
        if not self._consent_handle:
            raise AuthenticationError(
                "India AA credentials must include 'consent_handle'."
            )

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._consent_handle:
            raise SyncError("IndiaAAConnector not authenticated — call authenticate() first.")

        try:
            fi_txns = fetch_fi_data(self._consent_handle, aa_url=self._aa_url)
        except requests.HTTPError as exc:
            raise SyncError(f"India AA API error: {exc.response.status_code} — {exc.response.text[:200]}") from exc
        except Exception as exc:
            raise SyncError(f"India AA sync failed: {exc}") from exc

        txns = [
            ct for t in fi_txns
            if (ct := _normalise_fi_txn(t, self._user_currency)) is not None
        ]
        return SyncResult(transactions=txns, cursor=cursor)
