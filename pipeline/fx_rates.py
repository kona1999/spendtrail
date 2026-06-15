"""
FX rate service (I013).

Fetches daily exchange rates from open.er-api.com (free, no API key required).
Rates are cached once per calendar day to avoid redundant HTTP calls during
a sync run.  Falls back to 1:1 when the rate is unavailable or the network
is unreachable — callers see a warning and the raw amount is stored as-is.
"""

from __future__ import annotations

import os
from datetime import date
from functools import lru_cache
from typing import Any

from core.logging import get_logger

logger = get_logger(__name__)

_BASE_URL = os.getenv("FX_API_URL", "https://open.er-api.com/v6/latest")


@lru_cache(maxsize=10)
def _fetch_rates_cached(base_currency: str, date_key: str) -> dict[str, float]:
    """
    Return {currency_code: rate} where rate means "1 base_currency = rate currency".
    `date_key` (YYYY-MM-DD) is a cache-busting key — one entry per day.
    """
    import requests  # lazy import — not installed in test environments that mock this

    url = f"{_BASE_URL}/{base_currency.upper()}"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        rates = data.get("rates", {})
        if not rates:
            logger.warning("fx_rates_empty", url=url, response=str(data)[:200])
        return {k.upper(): float(v) for k, v in rates.items()}
    except Exception as exc:
        logger.warning("fx_rates_fetch_failed", url=url, error=str(exc))
        return {}


def get_rates(base_currency: str = "USD") -> dict[str, float]:
    """Return today's rates vs `base_currency`.  Cached for the calendar day."""
    return _fetch_rates_cached(base_currency.upper(), date.today().isoformat())


def convert(
    amount: float,
    from_currency: str,
    to_currency: str = "USD",
) -> float:
    """
    Convert `amount` from `from_currency` to `to_currency`.

    Returns the original amount unchanged when:
      - currencies are identical
      - rate is unavailable (network error, unknown currency code)

    The caller should store `amount_original` + `currency_code` before
    normalising, so the raw value is never lost.
    """
    from_c = from_currency.upper()
    to_c   = to_currency.upper()
    if from_c == to_c:
        return amount

    rates = get_rates(to_c)            # rates[X] = "1 to_c = X units"
    rate  = rates.get(from_c)          # e.g. rates["EUR"] = 0.92 when base=USD
    if rate is None or rate == 0:
        logger.warning("fx_rate_missing", from_currency=from_c, to_currency=to_c)
        return amount                  # fall back: treat as 1:1

    # 1 USD = rate EUR  →  1 EUR = 1/rate USD  →  X EUR = X/rate USD
    return round(amount / rate, 4)


def clear_cache() -> None:
    """Evict all cached rate responses (useful in tests)."""
    _fetch_rates_cached.cache_clear()
