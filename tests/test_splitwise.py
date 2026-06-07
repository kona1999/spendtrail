"""
Tests for the Splitwise connector (TC06, ADR 0002 D6):
  - expense → owed-share transaction mapping (skip payments/deleted/zero),
  - friend net balance → asset/liability BalanceSnapshot,
  - sync() wiring with an injected fake client,
  - API-key auth validation + registration.

No network — the SplitwiseClient is replaced via the make_client factory seam.
"""

import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.connectors import BalanceKind, get_connector
from pipeline.connectors import splitwise
from pipeline.connectors.base_connector import AuthenticationError


MY_ID = 1


def _expense(**over):
    base = {
        "id": 100,
        "description": "Dinner",
        "cost": "60.0",
        "currency_code": "USD",
        "date": "2026-06-01T12:00:00Z",
        "payment": False,
        "deleted_at": None,
        "users": [
            {"user_id": 1, "paid_share": "60.0", "owed_share": "20.0"},
            {"user_id": 2, "paid_share": "0.0", "owed_share": "40.0"},
        ],
    }
    base.update(over)
    return base


# ------------------------------------------------------------------ #
#  expense_to_transaction                                            #
# ------------------------------------------------------------------ #
def test_expense_maps_owed_share():
    t = splitwise.expense_to_transaction(_expense(), MY_ID)
    assert t is not None
    assert t.amount == 20.0
    assert t.transaction_type == "debit"
    assert t.category_type == "expense"
    assert t.external_id == "splitwise:expense:100"
    assert t.date == date(2026, 6, 1)
    t.validate()


def test_expense_skips_payment():
    assert splitwise.expense_to_transaction(_expense(payment=True), MY_ID) is None


def test_expense_skips_deleted():
    assert splitwise.expense_to_transaction(_expense(deleted_at="2026-06-02T00:00:00Z"), MY_ID) is None


def test_expense_skips_when_user_not_involved():
    exp = _expense(users=[{"user_id": 2, "owed_share": "60.0"}])
    assert splitwise.expense_to_transaction(exp, MY_ID) is None


def test_expense_skips_zero_owed():
    exp = _expense(users=[{"user_id": 1, "owed_share": "0.0"}])
    assert splitwise.expense_to_transaction(exp, MY_ID) is None


def test_expense_handles_nested_user_id():
    exp = _expense(users=[{"user": {"id": 1}, "owed_share": "15.0"}])
    t = splitwise.expense_to_transaction(exp, MY_ID)
    assert t.amount == 15.0


# ------------------------------------------------------------------ #
#  category mapping (Splitwise category → SpendTrail canonical)       #
# ------------------------------------------------------------------ #
@pytest.mark.parametrize("sw_name,expected", [
    ("Dining out", "Food"),
    ("Groceries", "Groceries"),
    ("Taxi", "Travel"),
    ("Gas/fuel", "Travel"),
    ("Electricity", "Utilities"),
    ("Rent", "Utilities"),
    ("Movies", "Entertainment"),
    ("Medical expenses", "Health"),
    ("Clothing", "Shopping"),
    ("General", "Shared"),
])
def test_category_mapping(sw_name, expected):
    t = splitwise.expense_to_transaction(_expense(category={"id": 1, "name": sw_name}), MY_ID)
    assert t.category == expected


def test_category_unknown_falls_back_to_shared():
    t = splitwise.expense_to_transaction(_expense(category={"name": "Quidditch supplies"}), MY_ID)
    assert t.category == "Shared"


def test_category_missing_falls_back_to_shared():
    t = splitwise.expense_to_transaction(_expense(), MY_ID)  # fixture has no category
    assert t.category == "Shared"


def test_raw_splitwise_category_kept_in_metadata():
    t = splitwise.expense_to_transaction(_expense(category={"name": "Dining out"}), MY_ID)
    assert t.metadata.get("splitwise_category") == "Dining out"


# ------------------------------------------------------------------ #
#  friend_to_balances                                                #
# ------------------------------------------------------------------ #
def test_friend_positive_balance_is_asset():
    fr = {"id": 9, "first_name": "Bob", "last_name": "X",
          "balance": [{"currency_code": "USD", "amount": "25.0"}]}
    bals = splitwise.friend_to_balances(fr)
    assert len(bals) == 1
    assert bals[0].kind is BalanceKind.ASSET
    assert bals[0].amount == 25.0
    assert "Bob X" in bals[0].label
    assert bals[0].external_id == "splitwise:friend:9:USD"


def test_friend_negative_balance_is_liability():
    fr = {"id": 9, "first_name": "Bob", "balance": [{"currency_code": "USD", "amount": "-25.0"}]}
    bals = splitwise.friend_to_balances(fr)
    assert bals[0].kind is BalanceKind.LIABILITY
    assert bals[0].amount == 25.0


def test_friend_zero_balance_skipped():
    fr = {"id": 9, "first_name": "Bob", "balance": [{"currency_code": "USD", "amount": "0.0"}]}
    assert splitwise.friend_to_balances(fr) == []


def test_friend_multi_currency():
    fr = {"id": 9, "first_name": "B", "balance": [
        {"currency_code": "USD", "amount": "10"},
        {"currency_code": "EUR", "amount": "-5"},
    ]}
    bals = splitwise.friend_to_balances(fr)
    assert {b.currency for b in bals} == {"USD", "EUR"}


# ------------------------------------------------------------------ #
#  auth + registration                                               #
# ------------------------------------------------------------------ #
def test_registered_and_requires_credentials():
    c = get_connector("splitwise")
    assert c.provider == "splitwise"
    assert c.requires_credentials is True


@pytest.mark.parametrize("bad", [None, "", "   ", {}])
def test_authenticate_requires_key(bad):
    c = splitwise.SplitwiseConnector()
    creds = bad if isinstance(bad, dict) else {"api_key": bad}
    with pytest.raises(AuthenticationError):
        c.authenticate(creds)


def test_sync_before_auth_raises():
    with pytest.raises(AuthenticationError):
        splitwise.SplitwiseConnector().sync("u1")


# ------------------------------------------------------------------ #
#  sync() with an injected fake client                               #
# ------------------------------------------------------------------ #
class _FakeClient:
    def __init__(self, expenses, friends, my_id=MY_ID):
        self._expenses = expenses
        self._friends = friends
        self._my_id = my_id
        self.updated_after = "unset"

    def current_user_id(self):
        return self._my_id

    def expenses(self, updated_after):
        self.updated_after = updated_after
        return self._expenses

    def friends(self):
        return self._friends


def test_sync_builds_transactions_and_balances():
    fake = _FakeClient(
        expenses=[_expense(), _expense(id=101, payment=True)],   # 2nd is a settlement → skipped
        friends=[{"id": 9, "first_name": "Bob", "balance": [{"currency_code": "USD", "amount": "-12.5"}]}],
    )
    c = splitwise.SplitwiseConnector()
    c.authenticate({"api_key": "k"})
    with patch.object(splitwise, "make_client", return_value=fake):
        result = c.sync("u1", cursor="2026-05-01T00:00:00+00:00")

    result.validate()
    assert len(result.transactions) == 1           # payment skipped
    assert result.transactions[0].amount == 20.0
    assert len(result.balances) == 1
    assert result.balances[0].kind is BalanceKind.LIABILITY
    assert result.cursor is not None               # advances watermark
    assert fake.updated_after == "2026-05-01T00:00:00+00:00"   # cursor passed through


def test_sync_first_run_passes_no_updated_after():
    fake = _FakeClient(expenses=[], friends=[])
    c = splitwise.SplitwiseConnector()
    c.authenticate({"api_key": "k"})
    with patch.object(splitwise, "make_client", return_value=fake):
        c.sync("u1", cursor=None)
    assert fake.updated_after is None
