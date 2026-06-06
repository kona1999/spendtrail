"""
Crypto wallet connector (TC05, ADR 0002 D6) — the first concrete connector.

Secret-less: the user provides a *public* EVM address (no private key, no API
key of their own). Each sync resolves the address's current holdings to USD via
the configured provider (see wallet_providers) and emits them as
`BalanceSnapshot`s — net-worth assets, not spend. No transactions in v1.

Registered under provider key "crypto_wallet".
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from core.logging import get_logger
from pipeline.connectors import wallet_providers
from pipeline.connectors.base_connector import (
    AuthenticationError,
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    SyncResult,
    register,
)

logger = get_logger(__name__)

# EVM address: 0x followed by 40 hex chars.
_EVM_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


@register
class CryptoWalletConnector(BaseConnector):
    provider = "crypto_wallet"
    requires_credentials = False        # public address, not a secret
    requires_read_only_key = False

    def __init__(self) -> None:
        self._address: str | None = None

    @staticmethod
    def normalize_address(raw: str | None) -> str:
        """Validate + normalize an EVM address. Raises AuthenticationError if invalid."""
        addr = (raw or "").strip()
        if not _EVM_ADDRESS_RE.match(addr):
            raise AuthenticationError(
                "A valid public EVM wallet address is required (0x + 40 hex chars)."
            )
        return addr.lower()

    def authenticate(self, credentials: dict[str, Any]) -> None:
        """`credentials` carries the public address: {"address": "0x..."}."""
        self._address = self.normalize_address((credentials or {}).get("address"))

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._address:
            raise AuthenticationError("authenticate() must be called before sync()")

        holdings = wallet_providers.resolve_holdings(self._address)
        balances = [
            BalanceSnapshot(
                external_id=h.stable_id(self._address),
                label=f"{h.symbol.upper()} ({h.name})",
                amount=h.usd_value,
                kind=BalanceKind.ASSET,
                currency="USD",
                as_of=date.today(),
                metadata={"chain": h.chain, "quantity": h.quantity, "contract": h.contract},
            )
            for h in holdings
        ]
        logger.info(
            "crypto_wallet_synced",
            address=self._address, holdings=len(balances),
            provider=wallet_providers.provider_name(),
        )
        # Stateless full snapshot each run → no resumable cursor.
        return SyncResult(balances=balances, cursor=None)
