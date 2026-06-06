"""
Crypto exchange connector (TC07, ADR 0002 D6) — the riskiest connector, since
it custodies an exchange API key.

Auth: a **read-only** API key + secret (+ passphrase for some exchanges) the
user creates on the exchange with trading and withdrawal permissions DISABLED.
`requires_read_only_key = True`; the connector only ever calls read endpoints
(`fetch_balance`, `fetch_ticker`) and never a trade/withdraw method — read-only
by construction. Universal key-scope introspection isn't possible across ccxt's
~100 exchanges, so the guarantee is: loud disclosure (consent.py) + structurally
read-only calls + the user creating a restricted key.

v1 scope: **balances → net worth** only. Each non-dust asset is valued in USD via
spot tickers and emitted as a `BalanceSnapshot` asset. Trade/deposit history
(→ transactions) and cost-basis accounting are deferred (ADR D6).
"""

from __future__ import annotations

from typing import Any, Callable

from core.logging import get_logger
from pipeline.connectors.base_connector import (
    AuthenticationError,
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    SyncError,
    SyncResult,
    register,
)

logger = get_logger(__name__)

# Treated as $1.00 without a ticker lookup.
_STABLES = {"USD", "USDT", "USDC", "DAI", "BUSD", "TUSD", "USDP", "GUSD"}
_MIN_USD_VALUE = 1.0
# Quote currencies tried, in order, when pricing a non-stable asset.
_USD_QUOTES = ("USDT", "USD", "USDC")


def value_balances(totals: dict[str, Any], price_usd: Callable[[str], float | None]) -> list[dict]:
    """
    Pure valuation: map {asset: amount} to [{asset, amount, usd}], dropping dust
    and assets that can't be priced. `price_usd(asset)` returns a USD spot price
    or None. Stablecoins are valued 1:1 without a lookup.
    """
    out: list[dict] = []
    for asset, raw_amt in (totals or {}).items():
        try:
            amount = float(raw_amt or 0)
        except (TypeError, ValueError):
            continue
        if amount <= 0:
            continue
        sym = str(asset).upper()
        if sym in _STABLES:
            usd = amount
        else:
            price = price_usd(asset)
            if not price:
                continue
            usd = amount * float(price)
        if usd < _MIN_USD_VALUE:
            continue
        out.append({"asset": sym, "amount": amount, "usd": round(usd, 2)})
    out.sort(key=lambda r: -r["usd"])
    return out


class ExchangeClient:
    """Read-only ccxt wrapper. Only ever calls fetch_* (never create_order etc.)."""

    def __init__(self, exchange_id: str, api_key: str, secret: str, password: str | None = None):
        import ccxt  # lazy — keeps ccxt out of import for offline tests

        if exchange_id not in getattr(ccxt, "exchanges", []):
            raise AuthenticationError(f"Unsupported exchange '{exchange_id}'.")
        klass = getattr(ccxt, exchange_id)
        cfg = {"apiKey": api_key, "secret": secret, "enableRateLimit": True}
        if password:
            cfg["password"] = password
        self.x = klass(cfg)

    def total_balances(self) -> dict[str, Any]:
        try:
            return self.x.fetch_balance().get("total", {}) or {}
        except Exception as exc:
            self._raise_auth_or_sync(exc, "fetch_balance")

    def price_usd(self, asset: str) -> float | None:
        for quote in _USD_QUOTES:
            try:
                ticker = self.x.fetch_ticker(f"{asset}/{quote}")
                last = ticker.get("last") or ticker.get("close")
                if last:
                    return float(last)
            except Exception:
                continue
        return None

    @staticmethod
    def _raise_auth_or_sync(exc: Exception, op: str):
        name = type(exc).__name__.lower()
        if "auth" in name or "permission" in name or "apikey" in name:
            raise AuthenticationError(f"Exchange rejected the API key ({op}).") from exc
        raise SyncError(f"Exchange {op} failed: {exc}") from exc


def make_client(exchange_id: str, api_key: str, secret: str, password: str | None = None) -> ExchangeClient:
    """Factory seam so tests can inject a fake client."""
    return ExchangeClient(exchange_id, api_key, secret, password)


@register
class CryptoExchangeConnector(BaseConnector):
    provider = "crypto_exchange"
    requires_credentials = True
    requires_read_only_key = True

    def __init__(self) -> None:
        self._exchange_id: str | None = None
        self._api_key: str | None = None
        self._secret: str | None = None
        self._password: str | None = None

    def authenticate(self, credentials: dict[str, Any]) -> None:
        """credentials: {exchange, api_key, secret, password?}. Validated offline;
        the exchange-id and key validity are confirmed on the first ccxt call."""
        creds = credentials or {}
        exchange_id = str(creds.get("exchange", "")).strip().lower()
        api_key = str(creds.get("api_key", "")).strip()
        secret = str(creds.get("secret", "")).strip()
        if not exchange_id:
            raise AuthenticationError("An exchange id is required (e.g. 'coinbase', 'kraken').")
        if not api_key or not secret:
            raise AuthenticationError("A read-only API key and secret are required.")
        self._exchange_id = exchange_id
        self._api_key = api_key
        self._secret = secret
        self._password = (str(creds.get("password")).strip() or None) if creds.get("password") else None

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._exchange_id or not self._api_key:
            raise AuthenticationError("authenticate() must be called before sync()")

        client = make_client(self._exchange_id, self._api_key, self._secret, self._password)
        totals = client.total_balances()
        valued = value_balances(totals, client.price_usd)

        balances = [
            BalanceSnapshot(
                external_id=f"exchange:{self._exchange_id}:{v['asset']}",
                label=f"{v['asset']} ({self._exchange_id})",
                amount=v["usd"],
                kind=BalanceKind.ASSET,
                currency="USD",
                metadata={"exchange": self._exchange_id, "quantity": v["amount"]},
            )
            for v in valued
        ]
        logger.info("crypto_exchange_synced", exchange=self._exchange_id, holdings=len(balances))
        # Stateless snapshot (balances only in v1) → no cursor.
        return SyncResult(balances=balances, cursor=None)
