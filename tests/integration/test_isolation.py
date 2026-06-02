"""
T041 — cross-user isolation at the repo layer (the security regression tests).

Two users with overlapping months/data; every getter must return ONLY the active
user's rows. The 3 leak sites (get_all_transactions, the 5 matview Gold queries,
goal_repo.list_goals) FAIL here before the Part-1 fix and PASS after it.

The harness connects as the connection-string role (superuser in CI/local docker),
which BYPASSES RLS — mirroring the prod app role that must bypass RLS to REFRESH
matviews. So these tests prove isolation comes from explicit user_id filters, not RLS.
"""

import pytest

from database.repos import goal_repo, transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration


def _seed(engine, uid, *, merchant, exp_cat, exp_amt, inc_cat, inc_amt):
    with user_conn(engine, uid) as conn:
        transaction_repo.insert_silver_batch(conn, uid, None, build_silver([
            {"date": "2026-05-05", "description": merchant, "amount": exp_amt,
             "kind": "expense", "category": exp_cat},
            {"date": "2026-05-25", "description": f"{merchant}_PAY", "amount": inc_amt,
             "kind": "income", "category": inc_cat},
        ]))


@pytest.fixture
def two_users(clean_db, make_user, admin_engine):
    a = make_user()
    b = make_user()
    _seed(admin_engine, a, merchant="FOODMART", exp_cat="Food", exp_amt=100,
          inc_cat="SalaryA", inc_amt=1000)
    _seed(admin_engine, b, merchant="TRAVELCO", exp_cat="Travel", exp_amt=200,
          inc_cat="SalaryB", inc_amt=3000)
    with user_conn(admin_engine, a) as conn:
        transaction_repo.refresh_views(conn)
    return a, b, admin_engine


def test_all_transactions_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        df = transaction_repo.get_all_transactions(conn)
    descs = set(df["description"])
    assert "FOODMART" in descs
    assert "TRAVELCO" not in descs and "TRAVELCO_PAY" not in descs


def test_category_totals_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        cats = set(transaction_repo.get_category_totals(conn)["category"])
    assert "Food" in cats
    assert "Travel" not in cats


def test_monthly_summary_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        cats = set(transaction_repo.get_monthly_summary(conn)["category"])
    assert cats == {"Food"}


def test_top_merchants_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        merchants = set(transaction_repo.get_top_merchants(conn)["description"])
    assert "FOODMART" in merchants
    assert "TRAVELCO" not in merchants


def test_monthly_totals_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        totals = transaction_repo.get_monthly_totals(conn)
    row = totals[totals["year_month"] == "2026-05"].iloc[0]
    assert row["debit"] == 100      # only A's expense, not 100 + 200
    assert row["income"] == 1000    # only A's income, not 1000 + 3000


def test_income_summary_isolated(two_users):
    a, b, eng = two_users
    with user_conn(eng, a) as conn:
        cats = set(transaction_repo.get_income_summary(conn)["category"])
    assert "SalaryA" in cats
    assert "SalaryB" not in cats


def test_goals_isolated(clean_db, make_user, admin_engine):
    a = make_user()
    b = make_user()
    with user_conn(admin_engine, a) as conn:
        goal_repo.create_goal(conn, a, "GoalCatA", 100, 3, "3 months")
    with user_conn(admin_engine, b) as conn:
        goal_repo.create_goal(conn, b, "GoalCatB", 200, 6, "6 months")
    with user_conn(admin_engine, a) as conn:
        cats = {g["category"] for g in goal_repo.list_goals(conn)}
    assert cats == {"GoalCatA"}
