"""
T037 — real-DB round trips for the plan column and upload counter.
"""

import pytest

from database.repos import upload_repo, user_repo
from tests.conftest import user_conn

pytestmark = pytest.mark.integration


def test_default_plan_is_free(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        assert user_repo.get_plan(conn, uid) == "free"


def test_set_plan_round_trip(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        user_repo.set_plan(conn, uid, "pro")
    with user_conn(admin_engine, uid) as conn:
        assert user_repo.get_plan(conn, uid) == "pro"


def test_plan_check_constraint_rejects_bad_value(clean_db, make_user, admin_engine):
    uid = make_user()
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):
        with user_conn(admin_engine, uid) as conn:
            user_repo.set_plan(conn, uid, "enterprise")  # not in CHECK (free, pro)


def test_count_uploads_this_month(clean_db, make_user, admin_engine):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        assert upload_repo.count_uploads_this_month(conn, uid) == 0
        upload_repo.create_upload(conn, user_id=uid, bank="amex", statement_month="2026-05")
        upload_repo.create_upload(conn, user_id=uid, bank="chase", statement_month="2026-05")
    with user_conn(admin_engine, uid) as conn:
        assert upload_repo.count_uploads_this_month(conn, uid) == 2
