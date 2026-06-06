"""
Tests for the crypto wallet connector (TC05, ADR 0002 D6):
  - address validation + secret-less linking,
  - holdings → BalanceSnapshot mapping (provider monkeypatched),
  - wallet_providers no-op when WALLET_API_KEY unset,
  - balance_repo replace-all semantics,
  - net_worth surfaces connection balances,
  - sync_service persists balances.

No network, no DB.
"""

import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from database.repos import balance_repo
from pipeline import net_worth
from pipeline.connectors import BalanceKind, BalanceSnapshot, SyncResult, get_connector
from pipeline.connectors import crypto_wallet, sync_service, wallet_providers
from pipeline.connectors.base_connector import AuthenticationError
from pipeline.connectors.wallet_providers import Holding


VALID_ADDR = "0x" + "Ab" * 20   # 40 hex chars


# ------------------------------------------------------------------ #
#  Address validation / connector basics                             #
# ------------------------------------------------------------------ #
def test_connector_registered_and_secretless():
    c = get_connector("crypto_wallet")
    assert c.provider == "crypto_wallet"
    assert c.requires_credentials is False
    assert c.requires_read_only_key is False


@pytest.mark.parametrize("bad", ["", None, "0x123", "not-an-address", "0x" + "z" * 40])
def test_authenticate_rejects_bad_address(bad):
    c = crypto_wallet.CryptoWalletConnector()
    with pytest.raises(AuthenticationError):
        c.authenticate({"address": bad})


def test_authenticate_normalizes_lowercase():
    c = crypto_wallet.CryptoWalletConnector()
    c.authenticate({"address": VALID_ADDR})
    assert c._address == VALID_ADDR.lower()


def test_sync_before_authenticate_raises():
    c = crypto_wallet.CryptoWalletConnector()
    with pytest.raises(AuthenticationError):
        c.sync("u1")


# ------------------------------------------------------------------ #
#  Holdings → BalanceSnapshot                                        #
# ------------------------------------------------------------------ #
def test_sync_maps_holdings_to_asset_balances():
    c = crypto_wallet.CryptoWalletConnector()
    c.authenticate({"address": VALID_ADDR})
    fake = [
        Holding(symbol="eth", name="Ethereum", quantity=1.5, usd_value=4200.0, chain="ethereum"),
        Holding(symbol="usdc", name="USD Coin", quantity=500, usd_value=500.0,
                chain="base", contract="0xUSDC"),
    ]
    with patch.object(wallet_providers, "resolve_holdings", return_value=fake):
        result = c.sync("u1")

    result.validate()
    assert len(result.balances) == 2
    eth = result.balances[0]
    assert eth.kind is BalanceKind.ASSET
    assert eth.amount == 4200.0
    assert "ETH" in eth.label
    assert eth.external_id == f"{VALID_ADDR.lower()}:ethereum:eth"
    assert result.balances[1].external_id.endswith(":base:0xusdc")
    assert result.cursor is None   # stateless snapshot


def test_holding_stable_id_uses_contract_when_present():
    h = Holding(symbol="X", name="X", quantity=1, usd_value=10, chain="polygon", contract="0xABC")
    assert h.stable_id("0xWALLET") == "0xwallet:polygon:0xabc"


# ------------------------------------------------------------------ #
#  Provider no-op                                                    #
# ------------------------------------------------------------------ #
def test_provider_disabled_without_key(monkeypatch):
    monkeypatch.delenv("WALLET_API_KEY", raising=False)
    assert wallet_providers.is_enabled() is False
    assert wallet_providers.resolve_holdings(VALID_ADDR) == []


def test_provider_unknown_name_raises(monkeypatch):
    monkeypatch.setenv("WALLET_API_KEY", "k")
    monkeypatch.setenv("WALLET_PROVIDER", "myprovider")
    with pytest.raises(ValueError, match="Unknown WALLET_PROVIDER"):
        wallet_providers.resolve_holdings(VALID_ADDR)


# ------------------------------------------------------------------ #
#  balance_repo replace-all                                          #
# ------------------------------------------------------------------ #
class _RecordingConn:
    def __init__(self):
        self.calls = []

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))
        r = MagicMock()
        r.rowcount = 1
        return r


def test_replace_deletes_then_inserts():
    conn = _RecordingConn()
    n = balance_repo.replace_connection_balances(
        conn, "u1", "c1",
        [
            {"external_id": "e1", "label": "ETH", "amount": 100.0, "kind": "asset"},
            {"external_id": "e2", "label": "Loan", "amount": 50.0, "kind": "liability"},
        ],
    )
    assert n == 2
    assert "DELETE FROM connection_balances" in conn.calls[0][0]
    assert sum("INSERT INTO connection_balances" in c[0] for c in conn.calls) == 2


def test_replace_empty_just_clears():
    conn = _RecordingConn()
    n = balance_repo.replace_connection_balances(conn, "u1", "c1", [])
    assert n == 0
    assert len(conn.calls) == 1 and "DELETE" in conn.calls[0][0]


def test_replace_rejects_bad_kind():
    conn = _RecordingConn()
    with pytest.raises(ValueError, match="kind"):
        balance_repo.replace_connection_balances(
            conn, "u1", "c1", [{"external_id": "e", "label": "x", "amount": 1, "kind": "sideways"}],
        )


# ------------------------------------------------------------------ #
#  net_worth surfaces connection balances                            #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*a, **k):
        yield yields
    return factory


def test_net_worth_includes_connection_balances():
    with patch.object(net_worth, "get_conn", _ctx(MagicMock())), \
         patch.object(net_worth, "account_repo") as ar, \
         patch.object(net_worth, "card_repo") as cr, \
         patch.object(net_worth, "debt_repo") as dr, \
         patch.object(net_worth, "balance_repo") as br:
        ar.list_accounts.return_value = []
        cr.get_card_accounts.return_value = []
        dr.list_debts.return_value = []
        br.list_balances.return_value = [
            {"label": "ETH (Ethereum)", "amount": 4200.0, "kind": "asset", "provider": "crypto_wallet"},
            {"label": "Owed to Bob", "amount": 50.0, "kind": "liability", "provider": "splitwise"},
        ]
        nw = net_worth.compute_net_worth("u1")

    assert nw["assets_total"] == 4200.0
    assert nw["liabilities_total"] == 50.0
    assert nw["net_worth"] == 4150.0
    assert nw["has_data"] is True
    crypto = [a for a in nw["assets"] if a["source"] == "crypto_wallet"]
    assert crypto and crypto[0]["amount"] == 4200.0


# ------------------------------------------------------------------ #
#  sync_service persists balances                                    #
# ------------------------------------------------------------------ #
def test_sync_service_persists_balances():
    conn = MagicMock()
    meta = {"id": "c1", "provider": "crypto_wallet", "sync_cursor": None, "status": "active"}
    with patch.object(sync_service, "get_conn", _ctx(conn)), \
         patch.object(sync_service, "get_pipeline_conn", _ctx(conn)), \
         patch.object(sync_service, "connection_repo") as crepo, \
         patch.object(sync_service, "transaction_repo") as trepo, \
         patch.object(sync_service, "balance_repo") as brepo, \
         patch.object(sync_service, "get_connector") as gc:
        crepo.get_connection.return_value = meta
        crepo.get_credentials.return_value = {"address": VALID_ADDR}
        trepo.upsert_connector_batch.return_value = {"inserted": 0, "updated": 0}
        connector = MagicMock()
        connector.sync.return_value = SyncResult(
            balances=[BalanceSnapshot("e1", "ETH", 4200.0, BalanceKind.ASSET, as_of=date.today())],
            cursor=None,
        )
        gc.return_value = connector

        out = sync_service.sync_connection("u1", "c1")

    assert out["ok"] is True
    assert out["balances"] == 1
    brepo.replace_connection_balances.assert_called_once()
    # kind passed as the plain string, not the enum repr
    _, args, _ = brepo.replace_connection_balances.mock_calls[0]
    written = args[3]
    assert written[0]["kind"] == "asset"
