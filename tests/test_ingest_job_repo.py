"""
Unit tests for ingest_job_repo + pipeline.queue gating (Phase 1, async ingestion).

These mock the DB connection (MagicMock) so they need no live database, matching
the repo-unit-test style in tests/test_splits.py.
"""

import uuid
from unittest.mock import MagicMock

from database.repos import ingest_job_repo


def _job_row(**kw) -> MagicMock:
    r = MagicMock()
    r.id = kw.get("id", str(uuid.uuid4()))
    r.status = kw.get("status", "queued")
    r.storage = kw.get("storage", "local")
    r.source_path = kw.get("source_path", "data/inbox/x.pdf")
    r.original_filename = kw.get("original_filename", "x.pdf")
    r.overwrite = kw.get("overwrite", False)
    r.use_azure = kw.get("use_azure", True)
    r.bank = kw.get("bank", None)
    r.statement_month = kw.get("statement_month", None)
    r.transactions_count = kw.get("transactions_count", None)
    r.duplicate = kw.get("duplicate", None)
    r.error = kw.get("error", None)
    r.created_at = None
    r.updated_at = None
    return r


class TestIngestJobRepo:
    def test_create_job_returns_id(self):
        conn = MagicMock()
        row = MagicMock()
        row.id = "abc-123"
        conn.execute.return_value.fetchone.return_value = row

        jid = ingest_job_repo.create_job(
            conn, "u1", storage="local", source_path="p", original_filename="f.pdf"
        )
        assert jid == "abc-123"
        conn.execute.assert_called_once()

    def test_get_job_none_when_missing(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        assert ingest_job_repo.get_job(conn, "nope") is None

    def test_get_job_maps_row(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = _job_row(
            id="j1", status="done", bank="amex", statement_month="2026-01",
            transactions_count=3,
        )
        d = ingest_job_repo.get_job(conn, "j1")
        assert d["id"] == "j1"
        assert d["status"] == "done"
        assert d["bank"] == "amex"
        assert d["transactions_count"] == 3
        assert d["created_at"] is None  # None-safe isoformat branch

    def test_set_status_executes_update(self):
        conn = MagicMock()
        ingest_job_repo.set_status(conn, "j1", "running")
        conn.execute.assert_called_once()

    def test_set_result_serializes_duplicate(self):
        conn = MagicMock()
        ingest_job_repo.set_result(
            conn, "j1", status="done", bank="amex", duplicate={"id": "u1"}
        )
        conn.execute.assert_called_once()
        # the bound param for duplicate must be a JSON string, not a dict
        params = conn.execute.call_args.args[1]
        assert params["dup"] == '{"id": "u1"}'

    def test_set_result_error_dup_none(self):
        conn = MagicMock()
        ingest_job_repo.set_result(conn, "j1", status="error", error="boom")
        params = conn.execute.call_args.args[1]
        assert params["dup"] is None
        assert params["err"] == "boom"

    def test_list_jobs_maps_rows(self):
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [_job_row(id="a"), _job_row(id="b")]
        out = ingest_job_repo.list_jobs(conn, "u1")
        assert [j["id"] for j in out] == ["a", "b"]


class TestQueueGating:
    def test_is_async_enabled_false_by_default(self, monkeypatch):
        import pipeline.queue as q
        monkeypatch.setattr(q, "_connection", None)
        monkeypatch.delenv("INGEST_ASYNC", raising=False)
        assert q.is_async_enabled() is False
        assert q.get_queue() is None
        assert q.enqueue_ingest("j1", "u1") is None

    def test_is_async_enabled_false_when_flag_off_with_redis(self, monkeypatch):
        import pipeline.queue as q
        monkeypatch.setattr(q, "_connection", None)
        monkeypatch.setattr(q, "_REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("INGEST_ASYNC", "false")
        assert q.is_async_enabled() is False
