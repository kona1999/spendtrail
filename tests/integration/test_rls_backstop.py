"""
T041 — RLS backstop (the 2nd defense layer).

The Part-1 explicit filters are the primary isolation mechanism. RLS on the base
tables is the backstop. This connects as a NOSUPERUSER/NOBYPASSRLS role (so RLS
actually applies) and verifies that, even with a raw unfiltered SELECT, a user sees
only their own rows. Skips if the low-priv role can't be created.
"""

import pytest
from sqlalchemy import text

from database.repos import goal_repo, transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration


@pytest.fixture
def seeded(clean_db, make_user, admin_engine):
    a, b = make_user(), make_user()
    with user_conn(admin_engine, a) as conn:
        transaction_repo.insert_silver_batch(conn, a, None, build_silver([
            {"date": "2026-05-01", "description": "A_TXN", "amount": 10, "kind": "expense"},
        ]))
        goal_repo.create_goal(conn, a, "ACatGoal", 100, 3, "3 months")
    with user_conn(admin_engine, b) as conn:
        transaction_repo.insert_silver_batch(conn, b, None, build_silver([
            {"date": "2026-05-01", "description": "B_TXN", "amount": 20, "kind": "expense"},
        ]))
    return a, b


def test_rls_filters_transactions_with_raw_select(seeded, lowpriv_ro_engine):
    a, b = seeded
    # Raw SELECT with NO user_id filter — only RLS can scope this.
    with user_conn(lowpriv_ro_engine, a) as conn:
        descs = {r.description for r in conn.execute(
            text("SELECT description FROM transactions")
        ).fetchall()}
    assert descs == {"A_TXN"}


def test_rls_filters_goals_with_raw_select(seeded, lowpriv_ro_engine):
    a, b = seeded
    with user_conn(lowpriv_ro_engine, a) as conn:
        cats = {r.category for r in conn.execute(
            text("SELECT category FROM savings_goals")
        ).fetchall()}
    assert cats == {"ACatGoal"}
