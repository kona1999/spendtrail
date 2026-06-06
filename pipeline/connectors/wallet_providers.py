"""
On-chain holdings providers for the crypto wallet connector (TC05, ADR 0002 D6).

Resolves a public EVM address into its current token holdings valued in USD.
Pluggable behind `resolve_holdings(address)` so the backend can be swapped
(Zerion default → Covalent / Alchemy) without touching the connector.

Graceful no-op when unconfigured (mirrors pipeline/embeddings.py's Voyage
pattern): with no `WALLET_API_KEY`, `is_enabled()` is False and
`resolve_holdings()` returns `[]` — the connector then reports zero balances
rather than crashing. In prod the key is set in App Service.
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field
from typing import Any

from core.logging import get_logger

logger = get_logger(__name__)

# Hide dust below this USD value so net worth isn't cluttered by spam airdrops.
_MIN_USD_VALUE = 1.0
_DEFAULT_PROVIDER = "zerion"
_ZERION_BASE = "https://api.zerion.io/v1"


@dataclass
class Holding:
    """One token position resolved from an address."""

    symbol: str
    name: str
    quantity: float
    usd_value: float
    chain: str = "ethereum"
    contract: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def stable_id(self, address: str) -> str:
        """Stable external id for upserts: address + chain + contract/symbol."""
        key = self.contract or self.symbol
        return f"{address.lower()}:{self.chain}:{key}".lower()


def provider_name() -> str:
    return os.getenv("WALLET_PROVIDER", _DEFAULT_PROVIDER).strip().lower()


def is_enabled() -> bool:
    """True when a holdings API key is configured."""
    return bool(os.getenv("WALLET_API_KEY"))


def resolve_holdings(address: str) -> list[Holding]:
    """
    Return current holdings for `address`, valued in USD. Empty list when no
    provider key is configured (no-op) or the address holds nothing of value.
    Raises ValueError for an unknown configured provider.
    """
    if not is_enabled():
        logger.info("wallet_provider_disabled", address=address)
        return []
    name = provider_name()
    if name == "zerion":
        return _zerion_holdings(address)
    raise ValueError(f"Unknown WALLET_PROVIDER '{name}'. Supported: zerion")


def _zerion_holdings(address: str) -> list[Holding]:
    """
    Fetch fungible positions from Zerion and map to Holdings.

    Zerion auth is HTTP Basic with the API key as the username and an empty
    password. We request only simple, on-chain fungible positions with a
    non-trivial USD value.
    """
    import httpx  # lazy — keeps httpx out of module import for offline tests

    api_key = os.getenv("WALLET_API_KEY", "")
    token = base64.b64encode(f"{api_key}:".encode()).decode()
    url = f"{_ZERION_BASE}/wallets/{address}/positions/"
    params = {
        "filter[positions]": "only_simple",
        "filter[position_types]": "wallet",
        "currency": "usd",
    }
    try:
        resp = httpx.get(
            url,
            params=params,
            headers={"Authorization": f"Basic {token}", "accept": "application/json"},
            timeout=20.0,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # network / auth / decode — surfaced to the connector
        from pipeline.connectors.base_connector import SyncError
        raise SyncError(f"Zerion request failed: {exc}") from exc

    holdings: list[Holding] = []
    for item in payload.get("data", []):
        attrs = item.get("attributes", {}) or {}
        usd = float(attrs.get("value") or 0)
        if usd < _MIN_USD_VALUE:
            continue
        fung = attrs.get("fungible_info", {}) or {}
        impls = fung.get("implementations", []) or []
        chain = (impls[0].get("chain_id") if impls else None) or "ethereum"
        contract = impls[0].get("address") if impls else None
        holdings.append(
            Holding(
                symbol=(fung.get("symbol") or "?").upper(),
                name=fung.get("name") or fung.get("symbol") or "Unknown",
                quantity=float(attrs.get("quantity_float") or 0),
                usd_value=round(usd, 2),
                chain=str(chain),
                contract=contract,
            )
        )
    return holdings
