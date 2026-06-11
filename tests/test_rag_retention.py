"""
Tests for RAG vector retention (P015).

Covers:
  - embedding_repo.cleanup_orphaned_embeddings issues a scoped DELETE and
    returns the rowcount,
  - retention.purge_old_data runs the cleanup as a safety net after a purge,
    and skips it (with the refresh) when nothing was deleted.

DB is mocked — no Postgres. The FK-cascade behaviour is exercised for real in
tests/integration/test_embeddings_cascade.py.
"""

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from database.repos import embedding_repo
from pipeline import retention


# ------------------------------------------------------------------ #
#  cleanup_orphaned_embeddings                                       #
# ------------------------------------------------------------------ #
def test_cleanup_orphaned_embeddings_deletes_scoped_and_returns_count():
    conn = MagicMock()
    result = MagicMock()
    result.rowcount = 3
    conn.execute.return_value = result

    n = embedding_repo.cleanup_orphaned_embeddings(conn, "user-1")

    assert n == 3
    sql, params = conn.execute.call_args.args[0], conn.execute.call_args.args[1]
    sql = str(sql)
    assert "DELETE FROM transaction_embeddings" in sql
    assert "NOT EXISTS" in sql           # orphan condition
    assert "te.user_id = :uid" in sql    # explicit per-user scope
    assert params == {"uid": "user-1"}


# ------------------------------------------------------------------ #
#  retention wiring                                                  #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


@pytest.fixture
def patched(monkeypatch):
    """Patch get_pipeline_conn + the two repos retention talks to."""
    def _apply(deleted):
        conn = MagicMock()
        del_result = MagicMock()
        del_result.rowcount = deleted
        conn.execute.return_value = del_result

        txn_repo = MagicMock()
        emb_repo = MagicMock()
        emb_repo.cleanup_orphaned_embeddings.return_value = 0
        monkeypatch.setattr(retention, "get_pipeline_conn", _ctx(conn))
        monkeypatch.setattr(retention, "transaction_repo", txn_repo)
        monkeypatch.setattr(retention, "embedding_repo", emb_repo)
        return conn, txn_repo, emb_repo
    return _apply


def test_purge_old_data_runs_cleanup_after_delete(patched):
    _, txn_repo, emb_repo = patched(deleted=5)

    retention.purge_old_data("user-1", months=24)

    emb_repo.cleanup_orphaned_embeddings.assert_called_once()
    assert emb_repo.cleanup_orphaned_embeddings.call_args.args[1] == "user-1"
    txn_repo.refresh_views.assert_called_once()


def test_purge_old_data_skips_cleanup_when_nothing_deleted(patched):
    _, txn_repo, emb_repo = patched(deleted=0)

    retention.purge_old_data("user-1", months=24)

    emb_repo.cleanup_orphaned_embeddings.assert_not_called()
    txn_repo.refresh_views.assert_not_called()
