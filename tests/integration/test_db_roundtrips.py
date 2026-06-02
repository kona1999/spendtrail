"""
T041 — real-DB round trips for the repo layer.

Exercises actual SQL: inserts, materialized-view refresh + aggregate correctness,
constraints, and FK cascade. Skips when no Postgres is reachable (see conftest).
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from database.repos import budget_repo, goal_repo, transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration


# ──────────────────────────────────────────────────────────────────────────
#  Manual transaction round trip
# ──────────────────────────────────────────────────────────────────────────
def test_manual_insert_then_read(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        transaction_repo.insert_manual(conn, uid, {
            "date": "2026-05-10", "description": "Lunch", "amount": 12.5,
            "category": "Food", "transaction_type": "expense", "payment_mode": "Cash",
        })
    with user_conn(admin_engine, uid) as conn:
        df = transaction_repo.get_manual_transactions(conn, uid)
    assert len(df) == 1
    assert df.iloc[0]["description"] == "Lunch"
    assert float(df.iloc[0]["amount"]) == 12.5


# ──────────────────────────────────────────────────────────────────────────
#  Silver insert → Gold refresh → aggregate correctness
# ──────────────────────────────────────────────────────────────────────────
def test_silver_to_gold_aggregates(clean_db, make_user, admin_engine):
    uid = make_user()
    silver = build_silver([
        {"date": "2026-05-01", "description": "FOODMART", "amount": 100, "kind": "expense", "category": "Food"},
        {"date": "2026-05-02", "description": "FOODMART", "amount": 50,  "kind": "expense", "category": "Food"},
        {"date": "2026-05-03", "description": "BUSCO",    "amount": 30,  "kind": "expense", "category": "Travel"},
        {"date": "2026-05-25", "description": "ACME PAYROLL", "amount": 2000, "kind": "income", "category": "Salary"},
    ])
    with user_conn(admin_engine, uid) as conn:
        inserted = transaction_repo.insert_silver_batch(conn, uid, None, silver)
    assert inserted == 4

    with user_conn(admin_engine, uid) as conn:
        transaction_repo.refresh_views(conn)

    with user_conn(admin_engine, uid) as conn:
        cats = transaction_repo.get_category_totals(conn)
        totals = transaction_repo.get_monthly_totals(conn)

    cat_map = {r["category"]: r["total_spend"] for _, r in cats.iterrows()}
    assert cat_map["Food"] == 150
    assert cat_map["Travel"] == 30
    assert "Salary" not in cat_map  # income is not a spend category

    row = totals[totals["year_month"] == "2026-05"].iloc[0]
    assert row["debit"] == 180     # 100 + 50 + 30
    assert row["income"] == 2000


def test_dedup_on_reinsert(clean_db, make_user, admin_engine):
    uid = make_user()
    silver = build_silver([
        {"date": "2026-05-01", "description": "FOODMART", "amount": 100, "kind": "expense"},
    ])
    with user_conn(admin_engine, uid) as conn:
        first = transaction_repo.insert_silver_batch(conn, uid, None, silver)
    with user_conn(admin_engine, uid) as conn:
        second = transaction_repo.insert_silver_batch(conn, uid, None, silver)
    assert first == 1
    assert second == 0  # ON CONFLICT (user_id, dedup_hash) DO NOTHING


# ──────────────────────────────────────────────────────────────────────────
#  Constraints
# ──────────────────────────────────────────────────────────────────────────
def _raw_insert_txn(conn, uid, *, amount=10.0, ttype="debit"):
    conn.execute(
        text(
            "INSERT INTO transactions "
            "(id, user_id, date, description, amount, transaction_type, source, "
            " year, month, year_month, dedup_hash) "
            "VALUES (:id, :uid, '2026-05-01', 'X', :amt, :tt, 'bank', "
            " 2026, 5, '2026-05', :dh)"
        ),
        {"id": str(uuid.uuid4()), "uid": uid, "amt": amount, "tt": ttype,
         "dh": uuid.uuid4().hex},
    )


def test_amount_must_be_positive(clean_db, make_user, admin_engine):
    uid = make_user()
    with pytest.raises(IntegrityError):
        with user_conn(admin_engine, uid) as conn:
            _raw_insert_txn(conn, uid, amount=0)


def test_transaction_type_check(clean_db, make_user, admin_engine):
    uid = make_user()
    with pytest.raises(IntegrityError):
        with user_conn(admin_engine, uid) as conn:
            _raw_insert_txn(conn, uid, ttype="foo")  # short but not debit/credit


# ──────────────────────────────────────────────────────────────────────────
#  FK cascade — deleting the user clears all child rows
# ──────────────────────────────────────────────────────────────────────────
def test_user_delete_cascades(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        transaction_repo.insert_silver_batch(conn, uid, None, build_silver([
            {"date": "2026-05-01", "description": "X", "amount": 5, "kind": "expense"},
        ]))
        budget_repo.upsert_budget(conn, uid, "Food", 200)
        goal_repo.create_goal(conn, uid, "Food", 100, 3, "3 months")

    with admin_engine.begin() as conn:
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": uid})

    with admin_engine.begin() as conn:
        for table in ("transactions", "savings_goals", "budgets"):
            n = conn.execute(
                text(f"SELECT COUNT(*) FROM {table} WHERE user_id = :id"), {"id": uid}
            ).scalar()
            assert n == 0, f"{table} not cascaded"
