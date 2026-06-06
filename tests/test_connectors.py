"""
Tests for the external-connector framework (TC01, ADR 0002).

Covers the canonical output contract (CanonicalTransaction / BalanceSnapshot /
SyncResult validation), the BaseConnector ABC, and the provider registry.
No network, no DB — this is the framework contract only.
"""

import sys
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.connectors import base_connector as bc
from pipeline.connectors import (
    AuthenticationError,
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    CanonicalTransaction,
    ConnectorError,
    SyncError,
    SyncResult,
    available_providers,
    get_connector,
    register,
)


# ------------------------------------------------------------------ #
#  CanonicalTransaction                                               #
# ------------------------------------------------------------------ #
def _good_txn(**over):
    base = dict(
        external_id="ext-1",
        date=date(2026, 6, 1),
        description="Dinner split",
        amount=42.50,
        transaction_type="debit",
    )
    base.update(over)
    return CanonicalTransaction(**base)


def test_transaction_valid_passes():
    assert _good_txn().validate() is not None


def test_transaction_defaults():
    t = _good_txn()
    assert t.currency == "USD"
    assert t.category is None
    assert t.metadata == {}


@pytest.mark.parametrize("bad", [0, -1, -0.01])
def test_transaction_non_positive_amount_rejected(bad):
    with pytest.raises(ValueError, match="positive"):
        _good_txn(amount=bad).validate()


def test_transaction_empty_external_id_rejected():
    with pytest.raises(ValueError, match="external_id"):
        _good_txn(external_id="  ").validate()


def test_transaction_empty_description_rejected():
    with pytest.raises(ValueError, match="description"):
        _good_txn(description="").validate()


def test_transaction_bad_type_rejected():
    with pytest.raises(ValueError, match="transaction_type"):
        _good_txn(transaction_type="spend").validate()


def test_transaction_bad_category_type_rejected():
    with pytest.raises(ValueError, match="category_type"):
        _good_txn(category_type="wishlist").validate()


def test_transaction_category_type_none_ok():
    assert _good_txn(category_type=None).validate()


def test_transaction_non_numeric_amount_rejected():
    with pytest.raises(ValueError, match="numeric"):
        _good_txn(amount="lots").validate()


# ------------------------------------------------------------------ #
#  BalanceSnapshot                                                    #
# ------------------------------------------------------------------ #
def _good_bal(**over):
    base = dict(
        external_id="0xabc",
        label="ETH wallet",
        amount=1234.0,
        kind=BalanceKind.ASSET,
    )
    base.update(over)
    return BalanceSnapshot(**base)


def test_balance_valid_passes():
    assert _good_bal().validate()


def test_balance_zero_amount_ok():
    assert _good_bal(amount=0).validate()


def test_balance_negative_amount_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        _good_bal(amount=-5).validate()


def test_balance_kind_string_normalized_to_enum():
    b = _good_bal(kind="liability").validate()
    assert b.kind is BalanceKind.LIABILITY


def test_balance_bad_kind_rejected():
    with pytest.raises(ValueError, match="kind"):
        _good_bal(kind="sideways").validate()


def test_balance_empty_label_rejected():
    with pytest.raises(ValueError, match="label"):
        _good_bal(label="").validate()


# ------------------------------------------------------------------ #
#  SyncResult                                                         #
# ------------------------------------------------------------------ #
def test_sync_result_empty_default():
    r = SyncResult()
    assert r.is_empty
    assert r.cursor is None
    assert r.validate() is r


def test_sync_result_validates_children():
    r = SyncResult(transactions=[_good_txn(), _good_txn(amount=-1)])
    with pytest.raises(ValueError):
        r.validate()


def test_sync_result_not_empty_with_balance():
    r = SyncResult(balances=[_good_bal()])
    assert not r.is_empty


# ------------------------------------------------------------------ #
#  BaseConnector ABC                                                  #
# ------------------------------------------------------------------ #
def test_cannot_instantiate_abstract_base():
    with pytest.raises(TypeError):
        BaseConnector()


def test_incomplete_subclass_cannot_instantiate():
    class HalfDone(BaseConnector):
        provider = "halfdone"

        def authenticate(self, credentials):  # missing sync()
            pass

    with pytest.raises(TypeError):
        HalfDone()


def test_concrete_subclass_works():
    class Dummy(BaseConnector):
        provider = "dummy_local"

        def authenticate(self, credentials):
            self._creds = credentials

        def sync(self, user_id, since=None):
            return SyncResult(transactions=[_good_txn()], cursor="c1")

    c = Dummy()
    c.authenticate({"k": "v"})
    out = c.sync("user-123")
    assert out.cursor == "c1"
    assert out.validate()
    assert "dummy_local" in repr(c)


def test_error_hierarchy():
    assert issubclass(AuthenticationError, ConnectorError)
    assert issubclass(SyncError, ConnectorError)


# ------------------------------------------------------------------ #
#  Registry                                                           #
# ------------------------------------------------------------------ #
@pytest.fixture(autouse=True)
def _isolate_registry():
    """Snapshot and restore the module-level registry around each test."""
    saved = dict(bc._REGISTRY)
    try:
        yield
    finally:
        bc._REGISTRY.clear()
        bc._REGISTRY.update(saved)


def test_register_and_get():
    @register
    class Reg1(BaseConnector):
        provider = "reg1"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    assert "reg1" in available_providers()
    inst = get_connector("reg1")
    assert isinstance(inst, Reg1)


def test_register_returns_class():
    class Reg2(BaseConnector):
        provider = "reg2"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    assert register(Reg2) is Reg2


def test_register_requires_provider():
    class NoProvider(BaseConnector):
        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    with pytest.raises(ValueError, match="provider"):
        register(NoProvider)


def test_register_rejects_duplicate_provider():
    @register
    class First(BaseConnector):
        provider = "dupe"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    class Second(BaseConnector):
        provider = "dupe"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    with pytest.raises(ValueError, match="already registered"):
        register(Second)


def test_register_same_class_twice_is_idempotent():
    @register
    class Idem(BaseConnector):
        provider = "idem"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    # Re-registering the exact same class must not raise.
    assert register(Idem) is Idem


def test_register_rejects_non_connector():
    class NotAConnector:
        provider = "nope"

    with pytest.raises(TypeError):
        register(NotAConnector)


def test_get_unknown_provider_raises():
    with pytest.raises(KeyError, match="No connector registered"):
        get_connector("does_not_exist")


def test_available_providers_sorted():
    @register
    class Zeb(BaseConnector):
        provider = "zeb"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    @register
    class Alp(BaseConnector):
        provider = "alp"

        def authenticate(self, credentials):
            pass

        def sync(self, user_id, since=None):
            return SyncResult()

    provs = available_providers()
    assert provs == sorted(provs)
    assert {"alp", "zeb"} <= set(provs)
