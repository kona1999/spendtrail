"""
Tests for the data-retention auto-purge (P012, Sprint 6).

DB is mocked — no Postgres. Covers the cutoff math, the per-user purge, the
global sweep's enumerate→delete→single-refresh shape, and the token-guarded
/admin/retention/purge route.
"""

import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.main import app
from pipeline import retention


# ------------------------------------------------------------------ #
#  Helpers                                                            #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def _dispatch_conn(distinct_user_ids=(), delete_counts=None):
    """
    A conn mock whose .execute dispatches on the SQL text:
      - SELECT DISTINCT ...  -> .fetchall() yields (user_id,) rows
      - DELETE FROM ...      -> .rowcount from delete_counts[params['uid']]
    """
    delete_counts = delete_counts or {}
    conn = MagicMock()

    def execute(stmt, params=None):
        sql = str(stmt)
        res = MagicMock()
        if "DISTINCT" in sql:
            res.fetchall.return_value = [(uid,) for uid in distinct_user_ids]
        elif "DELETE" in sql:
            res.rowcount = delete_counts.get(str(params["uid"]), 0)
        else:
            res.rowcount = 0
        return res

    conn.execute.side_effect = execute
    return conn


@pytest.fixture
def patched(monkeypatch):
    """Patch get_pipeline_conn + transaction_repo in the retention module."""
    def _apply(conn):
        monkeypatch.setattr(retention, "get_pipeline_conn", _ctx(conn))
        txn_repo = MagicMock()
        monkeypatch.setattr(retention, "transaction_repo", txn_repo)
        return txn_repo
    return _apply


# ------------------------------------------------------------------ #
#  retention_months / cutoff_date                                    #
# ------------------------------------------------------------------ #
def test_retention_months_default(monkeypatch):
    monkeypatch.delenv("DATA_RETENTION_MONTHS", raising=False)
    assert retention.retention_months() == 24


def test_retention_months_env_override(monkeypatch):
    monkeypatch.setenv("DATA_RETENTION_MONTHS", "12")
    assert retention.retention_months() == 12


def test_retention_months_bad_env_falls_back(monkeypatch):
    monkeypatch.setenv("DATA_RETENTION_MONTHS", "not-a-number")
    assert retention.retention_months() == 24


def test_retention_months_explicit_override_wins(monkeypatch):
    monkeypatch.setenv("DATA_RETENTION_MONTHS", "12")
    assert retention.retention_months(6) == 6


def test_cutoff_date_subtracts_months():
    assert retention.cutoff_date(24, today=date(2026, 6, 10)) == date(2024, 6, 10)


def test_cutoff_date_disabled_when_zero():
    assert retention.cutoff_date(0, today=date(2026, 6, 10)) is None


def test_cutoff_date_disabled_when_negative():
    assert retention.cutoff_date(-5, today=date(2026, 6, 10)) is None


# ------------------------------------------------------------------ #
#  purge_old_data                                                    #
# ------------------------------------------------------------------ #
def test_purge_old_data_deletes_and_refreshes(patched):
    conn = _dispatch_conn(delete_counts={"u-1": 7})
    txn_repo = patched(conn)

    result = retention.purge_old_data("u-1", months=24)

    assert result == {"user_id": "u-1", "deleted": 7, "cutoff": str(retention.cutoff_date(24))}
    txn_repo.refresh_views.assert_called_once_with(conn)


def test_purge_old_data_skips_refresh_when_nothing_deleted(patched):
    conn = _dispatch_conn(delete_counts={"u-1": 0})
    txn_repo = patched(conn)

    result = retention.purge_old_data("u-1", months=24)

    assert result["deleted"] == 0
    txn_repo.refresh_views.assert_not_called()


def test_purge_old_data_disabled_does_not_touch_db(patched):
    conn = _dispatch_conn()
    txn_repo = patched(conn)

    result = retention.purge_old_data("u-1", months=0)

    assert result == {"user_id": "u-1", "deleted": 0, "cutoff": None}
    conn.execute.assert_not_called()
    txn_repo.refresh_views.assert_not_called()


# ------------------------------------------------------------------ #
#  purge_all (global sweep)                                          #
# ------------------------------------------------------------------ #
def test_purge_all_enumerates_deletes_and_refreshes_once(patched):
    conn = _dispatch_conn(
        distinct_user_ids=["u-1", "u-2", "u-3"],
        delete_counts={"u-1": 4, "u-2": 0, "u-3": 9},
    )
    txn_repo = patched(conn)

    result = retention.purge_all(months=24)

    # u-2 had a row in the cutoff scan but its delete removed 0 (race-safe) — not counted.
    assert result["users"] == 2
    assert result["deleted"] == 13
    assert result["cutoff"] == str(retention.cutoff_date(24))
    # One fleet-wide refresh, not one per user.
    txn_repo.refresh_views.assert_called_once_with(conn)


def test_purge_all_no_users_skips_refresh(patched):
    conn = _dispatch_conn(distinct_user_ids=[])
    txn_repo = patched(conn)

    result = retention.purge_all(months=24)

    assert result == {"users": 0, "deleted": 0, "cutoff": str(retention.cutoff_date(24))}
    txn_repo.refresh_views.assert_not_called()


def test_purge_all_disabled_does_not_touch_db(patched):
    conn = _dispatch_conn()
    txn_repo = patched(conn)

    result = retention.purge_all(months=0)

    assert result == {"users": 0, "deleted": 0, "cutoff": None}
    conn.execute.assert_not_called()
    txn_repo.refresh_views.assert_not_called()


# ------------------------------------------------------------------ #
#  /admin/retention/purge — token-guarded route                     #
# ------------------------------------------------------------------ #
@pytest.fixture
def client():
    return TestClient(app)


def test_purge_route_404_when_token_unset(client, monkeypatch):
    monkeypatch.delenv("CONNECTOR_SYNC_TOKEN", raising=False)
    r = client.post("/admin/retention/purge", headers={"X-Connector-Sync-Token": "anything"})
    assert r.status_code == 404


def test_purge_route_rejects_bad_token(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    r = client.post("/admin/retention/purge", headers={"X-Connector-Sync-Token": "wrong"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "bad_sync_token"


def test_purge_route_rejects_missing_header(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    r = client.post("/admin/retention/purge")
    assert r.status_code == 401


def test_purge_route_ok_with_token(client, monkeypatch):
    monkeypatch.setenv("CONNECTOR_SYNC_TOKEN", "right-token")
    with patch("api.routes.admin.retention") as ret:
        ret.purge_all.return_value = {"users": 2, "deleted": 17, "cutoff": "2024-06-10"}
        r = client.post("/admin/retention/purge", headers={"X-Connector-Sync-Token": "right-token"})
    assert r.status_code == 200
    assert r.json() == {"users": 2, "deleted": 17, "cutoff": "2024-06-10"}
    ret.purge_all.assert_called_once()
