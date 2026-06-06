"""
Tests for the crypto exchange connector (TC07, ADR 0002 D6):
  - value_balances pure valuation (stables, pricing, dust, unpriceable),
  - read-only flag + credential validation in authenticate(),
  - sync() balance mapping with an injected fake client.

ccxt is never imported — the client is replaced via the make_client seam.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.connectors import BalanceKind, get_connector
from pipeline.connectors import crypto_exchange as cx
from pipeline.connectors.base_connector import AuthenticationError


# ------------------------------------------------------------------ #
#  value_balances (pure)                                             #
# ------------------------------------------------------------------ #
def _price(mapping):
    return lambda asset: mapping.get(asset.upper())


def test_stablecoins_valued_one_to_one():
    out = cx.value_balances({"USDC": 100, "USDT": 50}, _price({}))
    usd = {r["asset"]: r["usd"] for r in out}
    assert usd == {"USDC": 100.0, "USDT": 50.0}


def test_non_stable_priced_via_ticker():
    out = cx.value_balances({"BTC": 2}, _price({"BTC": 30000.0}))
    assert out[0] == {"asset": "BTC", "amount": 2.0, "usd": 60000.0}


def test_unpriceable_asset_dropped():
    out = cx.value_balances({"SCAM": 10000}, _price({}))
    assert out == []


def test_dust_filtered():
    out = cx.value_balances({"ETH": 0.0000001}, _price({"ETH": 3000.0}))
    assert out == []


def test_zero_and_negative_skipped():
    out = cx.value_balances({"BTC": 0, "ETH": -1}, _price({"BTC": 1, "ETH": 1}))
    assert out == []


def test_sorted_by_usd_desc():
    out = cx.value_balances({"BTC": 1, "USDC": 100}, _price({"BTC": 30000.0}))
    assert [r["asset"] for r in out] == ["BTC", "USDC"]


# ------------------------------------------------------------------ #
#  registration + read-only + auth                                   #
# ------------------------------------------------------------------ #
def test_registered_with_read_only_flag():
    c = get_connector("crypto_exchange")
    assert c.provider == "crypto_exchange"
    assert c.requires_read_only_key is True
    assert c.requires_credentials is True


def test_authenticate_requires_exchange():
    c = cx.CryptoExchangeConnector()
    with pytest.raises(AuthenticationError, match="exchange id"):
        c.authenticate({"api_key": "k", "secret": "s"})


def test_authenticate_requires_key_and_secret():
    c = cx.CryptoExchangeConnector()
    with pytest.raises(AuthenticationError, match="key and secret"):
        c.authenticate({"exchange": "kraken", "api_key": "k"})


def test_authenticate_ok_and_normalizes():
    c = cx.CryptoExchangeConnector()
    c.authenticate({"exchange": "Kraken", "api_key": "k", "secret": "s", "password": "p"})
    assert c._exchange_id == "kraken"
    assert c._password == "p"


def test_sync_before_auth_raises():
    with pytest.raises(AuthenticationError):
        cx.CryptoExchangeConnector().sync("u1")


# ------------------------------------------------------------------ #
#  sync() with a fake client                                         #
# ------------------------------------------------------------------ #
class _FakeClient:
    def __init__(self, totals, prices):
        self._totals = totals
        self._prices = prices

    def total_balances(self):
        return self._totals

    def price_usd(self, asset):
        return self._prices.get(asset.upper())


def test_sync_maps_valued_balances_to_assets():
    fake = _FakeClient({"BTC": 1, "USDC": 250, "SCAM": 999}, {"BTC": 40000.0})
    c = cx.CryptoExchangeConnector()
    c.authenticate({"exchange": "coinbase", "api_key": "k", "secret": "s"})
    with patch.object(cx, "make_client", return_value=fake):
        result = c.sync("u1")

    result.validate()
    # SCAM unpriceable → dropped; BTC + USDC remain
    assert len(result.balances) == 2
    assert all(b.kind is BalanceKind.ASSET for b in result.balances)
    btc = next(b for b in result.balances if "BTC" in b.label)
    assert btc.amount == 40000.0
    assert btc.external_id == "exchange:coinbase:BTC"
    assert result.cursor is None


def test_sync_empty_balances():
    fake = _FakeClient({}, {})
    c = cx.CryptoExchangeConnector()
    c.authenticate({"exchange": "kraken", "api_key": "k", "secret": "s"})
    with patch.object(cx, "make_client", return_value=fake):
        result = c.sync("u1")
    assert result.balances == []
    assert result.is_empty
