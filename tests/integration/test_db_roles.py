"""
T041 follow-up — production DB role separation (migration 008).

These tests connect as the REAL production runtime role ``spendtrail_app_rt``
(NOBYPASSRLS, owns nothing) and prove the hardened model:

  * the runtime role does NOT bypass RLS;
  * base-table reads are RLS-scoped even with a raw, unfiltered SELECT;
  * Gold matviews can be refreshed by the low-priv role ONLY through the
    SECURITY DEFINER ``refresh_gold_views()`` function, and that refresh still
    sees ALL users' rows (built in the owner's context);
  * the runtime role CANNOT REFRESH a matview directly (not the owner);
  * a cross-user INSERT is rejected by the RLS WITH CHECK.

Seeding is done via ``admin_engine`` (the privileged owner role, bypasses RLS),
mirroring how the pipeline ingests data. Skips when no DB / role is available.
"""

import uuid

import pytest
from sqlalchemy import text

from database.repos import transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration


@pytest.fixture
def two_users(clean_db, make_user, admin_engine):
    a, b = make_user(), make_user()
    with user_conn(admin_engine, a) as conn:
        transaction_repo.insert_silver_batch(conn, a, None, build_silver([
            {"date": "2026-05-01", "description": "A_TXN", "amount": 10, "kind": "expense"},
        ]))
    with user_conn(admin_engine, b) as conn:
        transaction_repo.insert_silver_batch(conn, b, None, build_silver([
            {"date": "2026-05-01", "description": "B_TXN", "amount": 20, "kind": "expense"},
        ]))
    return a, b


def test_runtime_role_does_not_bypass_rls(runtime_engine):
    with runtime_engine.connect() as conn:
        row = conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )).mappings().one()
    assert row["rolsuper"] is False
    assert row["rolbypassrls"] is False


def test_runtime_reads_are_rls_scoped(two_users, runtime_engine):
    a, _ = two_users
    # Raw SELECT, NO user_id filter — only RLS can scope this for the runtime role.
    with user_conn(runtime_engine, a) as conn:
        descs = {r.description for r in conn.execute(
            text("SELECT description FROM transactions")
        ).fetchall()}
    assert descs == {"A_TXN"}


def test_runtime_refreshes_gold_via_security_definer(two_users, runtime_engine):
    a, _ = two_users
    with user_conn(runtime_engine, a) as conn:
        # The low-priv role refreshes Gold only via the SECURITY DEFINER function.
        transaction_repo.refresh_views(conn)
        # The matview was built in the owner's context, so it holds BOTH users' rows...
        total = conn.execute(text("SELECT count(*) FROM mv_top_merchants")).scalar()
        # ...while the T041 explicit filter scopes the runtime read to user A only.
        scoped = conn.execute(text(
            "SELECT count(*) FROM mv_top_merchants "
            "WHERE user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
        )).scalar()
    assert total == 2
    assert scoped == 1


def test_runtime_cannot_refresh_matview_directly(runtime_engine):
    with runtime_engine.begin() as conn:
        with pytest.raises(Exception) as exc:
            conn.execute(text("REFRESH MATERIALIZED VIEW mv_top_merchants"))
    assert "must be owner" in str(exc.value).lower()


def test_runtime_cross_user_insert_blocked_by_rls(two_users, runtime_engine):
    a, b = two_users
    # Acting as user A, try to insert a row owned by user B — RLS WITH CHECK must reject.
    with pytest.raises(Exception) as exc:
        with user_conn(runtime_engine, a) as conn:
            conn.execute(
                text(
                    "INSERT INTO transactions "
                    "(id, user_id, date, description, amount, transaction_type, source, "
                    " year, month, year_month, category_type, dedup_hash) "
                    "VALUES (:id, :other, '2026-05-02', 'X', 5, 'debit', 'bank', "
                    " 2026, 5, '2026-05', 'expense', :dh)"
                ),
                {"id": str(uuid.uuid4()), "other": b, "dh": uuid.uuid4().hex},
            )
    assert "row-level security" in str(exc.value).lower()
