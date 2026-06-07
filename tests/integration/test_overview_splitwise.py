"""
Overview-tab monthly stats must combine BANK (statement) + SPLITWISE sources.

Seeds a statement batch and a Splitwise connector batch in the same month,
refreshes the Gold materialized views, and asserts the exact data the Overview
tab consumes — monthly_totals, monthly_summary, category_totals, top_merchants —
reflects BOTH sources. Also asserts month isolation (the "current month" filter
the Overview applies excludes other months).

Skips when no local Postgres is reachable (see tests/conftest.py).
"""

import pytest

from database.repos import connection_repo, transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration

CUR = "2026-05"   # "current" month under test
PRIOR = "2026-04"  # a different month, to prove isolation


def _splitwise_txn(ext, date, desc, amount):
    return {
        "external_id": ext,
        "date": date,
        "description": desc,
        "amount": amount,
        "transaction_type": "debit",
        "category": "Shared",
        "category_type": "expense",
        "payment_mode": None,
    }


def _seed(conn, uid):
    # ── Statement (bank) data ──────────────────────────────────────────
    bank = build_silver([
        {"date": f"{CUR}-01", "description": "FOODMART", "amount": 100, "kind": "expense", "category": "Food"},
        {"date": f"{CUR}-03", "description": "METRO BUS", "amount": 30, "kind": "expense", "category": "Travel"},
        {"date": f"{CUR}-25", "description": "ACME PAYROLL", "amount": 2000, "kind": "income", "category": "Salary"},
        {"date": f"{PRIOR}-10", "description": "OLDSHOP", "amount": 70, "kind": "expense", "category": "Shopping"},
    ])
    transaction_repo.insert_silver_batch(conn, uid, None, bank)

    # ── Splitwise (connector) data — needs an owning connection row ─────
    cx = connection_repo.create_connection(
        conn, user_id=uid, provider="splitwise",
        display_name="Test SW", credentials={"api_key": "x"},
    )
    transaction_repo.upsert_connector_batch(conn, uid, cx["id"], "splitwise", [
        _splitwise_txn("sw:1", f"{CUR}-02", "Dinner split", 40),
        _splitwise_txn("sw:2", f"{CUR}-15", "Groceries split", 25),
        _splitwise_txn("sw:3", f"{PRIOR}-05", "Old split", 12),
    ])
    transaction_repo.refresh_views(conn)


def test_overview_monthly_totals_combine_bank_and_splitwise(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        _seed(conn, uid)
        totals = transaction_repo.get_monthly_totals(conn)

    cur = totals[totals["year_month"] == CUR].iloc[0]
    # bank debits (100 + 30) + splitwise debits (40 + 25) = 195
    assert cur["debit"] == 195, f"expected combined debit 195, got {cur['debit']}"
    assert cur["income"] == 2000  # bank salary; splitwise added no income

    prior = totals[totals["year_month"] == PRIOR].iloc[0]
    # bank 70 + splitwise 12 = 82, kept separate from CUR (month isolation)
    assert prior["debit"] == 82


def test_overview_category_summary_includes_splitwise_shared(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        _seed(conn, uid)
        summary = transaction_repo.get_monthly_summary(conn)
        cats = transaction_repo.get_category_totals(conn)

    # monthly_summary: the CUR-month rows must include the Splitwise "Shared" bucket
    cur_rows = summary[summary["year_month"] == CUR]
    cur_by_cat = dict(zip(cur_rows["category"], cur_rows["total_spend"]))
    assert cur_by_cat.get("Shared") == 65, f"Shared should be 40+25=65, got {cur_by_cat.get('Shared')}"
    assert cur_by_cat.get("Food") == 100
    assert cur_by_cat.get("Travel") == 30

    # all-time category totals: Shared = 40+25+12 (incl. prior month) = 77
    cat_map = dict(zip(cats["category"], cats["total_spend"]))
    assert cat_map.get("Shared") == 77


def test_overview_top_merchants_include_splitwise(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        _seed(conn, uid)
        merch = transaction_repo.get_top_merchants(conn)

    names = {str(n).lower() for n in merch["description"]}
    # Connector descriptions are stored as-is (NOT upper-cased like bank/Silver
    # rows), so match case-insensitively. The point: Splitwise merchants surface.
    assert "dinner split" in names, names
    assert "groceries split" in names, names


def test_cashflow_summary_excludes_splitwise_keeps_cash(clean_db, make_user, admin_engine):
    """
    Option 3: Cash Flow = account cash only. cashflow_summary excludes Splitwise
    (accrual) but includes bank + manual (real cash). monthly_summary (Overview)
    still includes Splitwise.
    """
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        _seed(conn, uid)
        # a manual cash expense — must count toward cash flow
        transaction_repo.insert_manual(conn, uid, {
            "date": f"{CUR}-08", "description": "Cash lunch", "amount": 15,
            "category": "Food", "transaction_type": "expense", "payment_mode": "Cash",
        })
        transaction_repo.refresh_views(conn)
        cf = transaction_repo.get_cashflow_summary(conn)
        full = transaction_repo.get_monthly_summary(conn)

    cf_cur = {r.category: r.total_spend for r in cf[cf.year_month == CUR].itertuples()}
    full_cur = {r.category: r.total_spend for r in full[full.year_month == CUR].itertuples()}

    # Cash Flow: bank Food 100 + manual Food 15 = 115; Travel 30; NO Splitwise "Shared".
    assert cf_cur.get("Food") == 115
    assert cf_cur.get("Travel") == 30
    assert "Shared" not in cf_cur, f"Splitwise must be excluded from cash flow, got {cf_cur}"

    # Overview (matview) keeps Splitwise "Shared" AND the manual Food.
    assert full_cur.get("Shared") == 65
    assert full_cur.get("Food") == 115


def test_sweep_enumeration_works_under_rls(clean_db, make_user, admin_engine, runtime_engine):
    """
    Regression for the cron bug (migration 014): the scheduled sweep enumerates
    connection owners with NO app.user_id, under the NOBYPASSRLS runtime role.
    connector_due_user_ids (SECURITY DEFINER) must still return the owner.
    """
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        connection_repo.create_connection(
            conn, user_id=uid, provider="splitwise",
            credentials={"api_key": "x"}, status="active",
        )
    # Sweep path: low-priv runtime role, no app.user_id set.
    with runtime_engine.connect() as conn:
        with conn.begin():
            ids = connection_repo.list_due_user_ids(conn)
    assert uid in ids, "sweep must see the connection owner across RLS"


def test_month_isolation_filter(clean_db, make_user, admin_engine):
    """Mimic the Overview month filter: restricting to CUR excludes PRIOR rows."""
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        _seed(conn, uid)
        summary = transaction_repo.get_monthly_summary(conn)

    # The /api/gold route filters rows by year_month in the selected set.
    cur_only = summary[summary["year_month"].isin({CUR})]
    assert set(cur_only["year_month"]) == {CUR}
    assert (summary["year_month"] == PRIOR).any()  # PRIOR exists in full set…
    assert not (cur_only["year_month"] == PRIOR).any()  # …but is filtered out
