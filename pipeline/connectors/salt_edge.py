"""
Salt Edge connector (I013).

Salt Edge (https://www.saltedge.com) provides open banking access for
EU/UK/global institutions via their v6 API.

Auth flow:
  1. POST /salt_edge/link  → creates a Salt Edge customer + connect session,
     returns a consent URL the user visits.
  2. User authorises in the Salt Edge hosted UI.
  3. Salt Edge calls our POST /salt_edge/callback with the connection_id.
  4. We fetch transactions via the Salt Edge Transactions API and store.

Env vars:
  SALT_EDGE_APP_ID   — Salt Edge application App-id (from the dashboard)
  SALT_EDGE_SECRET   — Salt Edge application Secret

Credentials stored per connection:
  {customer_id: str, connection_id: str}
"""

from __future__ import annotations

import os
from datetime import date, timedelta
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

_API_BASE = os.getenv("SALT_EDGE_API_URL", "https://www.saltedge.com/api/v6")
_DEFAULT_LOOKBACK_DAYS = 90


def _headers() -> dict[str, str]:
    app_id = os.getenv("SALT_EDGE_APP_ID", "")
    secret = os.getenv("SALT_EDGE_SECRET", "")
    if not app_id or not secret:
        raise AuthenticationError(
            "SALT_EDGE_APP_ID and SALT_EDGE_SECRET must be set to use the Salt Edge connector."
        )
    return {
        "App-id": app_id,
        "Secret": secret,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


# ── Customer management ───────────────────────────────────────────────

def create_customer(identifier: str) -> str:
    """Create a Salt Edge customer and return the customer_id."""
    resp = requests.post(
        f"{_API_BASE}/customers",
        json={"data": {"identifier": identifier}},
        headers=_headers(),
        timeout=15,
    )
    if resp.status_code == 409:
        # Customer already exists — fetch their id
        r2 = requests.get(
            f"{_API_BASE}/customers/find",
            params={"identifier": identifier},
            headers=_headers(),
            timeout=10,
        )
        r2.raise_for_status()
        return str(r2.json()["data"]["id"])
    resp.raise_for_status()
    return str(resp.json()["data"]["id"])


def create_connect_session(customer_id: str, return_to: str) -> str:
    """Create a connect session and return the consent URL."""
    payload = {
        "data": {
            "customer_id": customer_id,
            "consent": {"scopes": ["account_details", "transactions_details"]},
            "attempt": {"return_to": return_to, "fetch_scopes": ["accounts", "transactions"]},
            "daily_refresh": True,
        }
    }
    resp = requests.post(
        f"{_API_BASE}/connect_sessions/create",
        json=payload,
        headers=_headers(),
        timeout=15,
    )
    resp.raise_for_status()
    return str(resp.json()["data"]["connect_url"])


# ── Transaction normalisation ─────────────────────────────────────────

def _normalise_txn(t: dict, user_currency: str = "USD") -> CanonicalTransaction | None:
    """Map one Salt Edge transaction dict → CanonicalTransaction, returns None to skip."""
    try:
        amount_raw = abs(float(t.get("amount", 0)))
        if amount_raw == 0:
            return None
        currency_raw  = str(t.get("currency_code", "USD")).upper()
        amount_native = convert(amount_raw, currency_raw, user_currency)
        txn_type      = "credit" if float(t.get("amount", 0)) > 0 else "debit"
        return CanonicalTransaction(
            external_id      = str(t["id"]),
            date             = date.fromisoformat(str(t["made_on"])),
            description      = str(t.get("description") or t.get("extra", {}).get("merchant_name") or "Salt Edge txn"),
            amount           = amount_native,
            transaction_type = txn_type,
            currency         = currency_raw,
            category         = t.get("category"),
            metadata         = {"original_amount": amount_raw, "currency": currency_raw},
        )
    except Exception as exc:
        logger.warning("salt_edge_txn_normalise_failed", error=str(exc), txn_id=t.get("id"))
        return None


@register
class SaltEdgeConnector(BaseConnector):
    """
    Salt Edge open banking connector — EU/UK/global institutions.

    Credentials dict: {"customer_id": str, "connection_id": str}
    """

    provider = "salt_edge"
    requires_credentials = True

    def __init__(self) -> None:
        self._customer_id: str | None = None
        self._connection_id: str | None = None
        self._user_currency: str = "USD"

    def authenticate(self, credentials: dict[str, Any]) -> None:
        self._customer_id  = credentials.get("customer_id")
        self._connection_id = credentials.get("connection_id")
        self._user_currency = credentials.get("user_currency", "USD")
        if not self._customer_id or not self._connection_id:
            raise AuthenticationError(
                "Salt Edge credentials must include 'customer_id' and 'connection_id'."
            )

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._connection_id:
            raise SyncError("SaltEdgeConnector not authenticated — call authenticate() first.")

        txns: list[CanonicalTransaction] = []
        next_id = cursor  # Salt Edge uses from_id as the cursor (ascending record id)

        try:
            while True:
                params: dict[str, Any] = {
                    "connection_id": self._connection_id,
                    "per_page": 100,
                }
                if next_id:
                    params["from_id"] = next_id
                elif self.sync_lookback_days:
                    since = (date.today() - timedelta(days=self.sync_lookback_days)).isoformat()
                    params["from_date"] = since

                resp = requests.get(
                    f"{_API_BASE}/transactions",
                    params=params,
                    headers=_headers(),
                    timeout=20,
                )
                resp.raise_for_status()
                data = resp.json()
                records = data.get("data", [])
                for t in records:
                    ct = _normalise_txn(t, self._user_currency)
                    if ct:
                        txns.append(ct)

                # Pagination: Salt Edge returns next_id in meta
                meta_next = data.get("meta", {}).get("next_id")
                if not meta_next or not records:
                    next_cursor = str(records[-1]["id"]) if records else cursor
                    break
                next_id = str(meta_next)

        except requests.HTTPError as exc:
            raise SyncError(f"Salt Edge API error: {exc.response.status_code} — {exc.response.text[:200]}") from exc
        except Exception as exc:
            raise SyncError(f"Salt Edge sync failed: {exc}") from exc

        return SyncResult(transactions=txns, cursor=next_cursor if txns else cursor)

    def revoke(self, credentials: dict[str, Any]) -> None:
        connection_id = credentials.get("connection_id")
        if not connection_id:
            return
        try:
            requests.delete(
                f"{_API_BASE}/connections/{connection_id}",
                headers=_headers(),
                timeout=10,
            )
        except Exception as exc:
            logger.warning("salt_edge_revoke_failed", error=str(exc))
