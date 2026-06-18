"""
Worker job-body tests: pipeline.ingest_worker.process_ingest_job (Phase 1).

orchestrator.run_pipeline + get_conn + repo + cache + audit are mocked, so this
exercises the worker's control flow (status transitions, cache/audit on success,
error → re-raise → DLQ) without a DB, Redis, or real parsing.
"""

import uuid
from unittest.mock import MagicMock, patch

import pytest

from pipeline import ingest_worker


def _conn_ctx():
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=MagicMock())
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx


def _job(**kw):
    base = {
        "id": "job-1", "status": "queued", "storage": "local",
        "source_path": "data/inbox/x.pdf", "original_filename": "x.pdf",
        "overwrite": False, "use_azure": False,
        "bank": None, "statement_month": None, "transactions_count": None,
        "duplicate": None, "error": None,
    }
    base.update(kw)
    return base


class TestProcessIngestJob:
    def test_success_marks_done_and_busts_cache(self):
        uid = str(uuid.uuid4())
        result = {
            "bank": "amex", "statement_month": "2026-01",
            "transactions_count": 7, "gold_files": [],
        }
        with patch("pipeline.ingest_worker.get_conn", return_value=_conn_ctx()), \
             patch("pipeline.ingest_worker.ingest_job_repo.get_job", return_value=_job()), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_status") as ss, \
             patch("pipeline.ingest_worker.ingest_job_repo.set_result") as sr, \
             patch("pipeline.ingest_worker.orchestrator.run_pipeline", return_value=result) as rp, \
             patch("pipeline.ingest_worker.gold_cache.invalidate_user") as inv, \
             patch("pipeline.ingest_worker.audit.record") as aud, \
             patch("pipeline.ingest_worker._cleanup"):
            out = ingest_worker.process_ingest_job("job-1", uid)

        assert out["status"] == "done"
        ss.assert_called_once_with(ss.call_args.args[0], "job-1", "running")
        rp.assert_called_once()
        # local storage → pipeline reads the staged path directly
        assert rp.call_args.kwargs["pdf_path"] == "data/inbox/x.pdf"
        inv.assert_called_once_with(uid)
        aud.assert_called_once()
        assert sr.call_args.kwargs["status"] == "done"
        assert sr.call_args.kwargs["transactions_count"] == 7

    def test_duplicate_skips_cache_and_audit(self):
        uid = str(uuid.uuid4())
        result = {
            "bank": "amex", "statement_month": "2026-01",
            "transactions_count": 0, "gold_files": [],
            "duplicate": {"id": "u1", "bank": "amex", "statement_month": "2026-01"},
        }
        with patch("pipeline.ingest_worker.get_conn", return_value=_conn_ctx()), \
             patch("pipeline.ingest_worker.ingest_job_repo.get_job", return_value=_job()), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_status"), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_result") as sr, \
             patch("pipeline.ingest_worker.orchestrator.run_pipeline", return_value=result), \
             patch("pipeline.ingest_worker.gold_cache.invalidate_user") as inv, \
             patch("pipeline.ingest_worker.audit.record") as aud, \
             patch("pipeline.ingest_worker._cleanup"):
            out = ingest_worker.process_ingest_job("job-1", uid)

        assert out["status"] == "done"
        inv.assert_not_called()
        aud.assert_not_called()
        assert sr.call_args.kwargs["duplicate"] == {
            "id": "u1", "bank": "amex", "statement_month": "2026-01"
        }

    def test_missing_job_returns_without_running(self):
        uid = str(uuid.uuid4())
        with patch("pipeline.ingest_worker.get_conn", return_value=_conn_ctx()), \
             patch("pipeline.ingest_worker.ingest_job_repo.get_job", return_value=None), \
             patch("pipeline.ingest_worker.orchestrator.run_pipeline") as rp:
            out = ingest_worker.process_ingest_job("ghost", uid)
        assert out["status"] == "missing"
        rp.assert_not_called()

    def test_failure_marks_error_and_reraises(self):
        uid = str(uuid.uuid4())
        with patch("pipeline.ingest_worker.get_conn", return_value=_conn_ctx()), \
             patch("pipeline.ingest_worker.ingest_job_repo.get_job", return_value=_job()), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_status"), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_result") as sr, \
             patch("pipeline.ingest_worker.orchestrator.run_pipeline", side_effect=RuntimeError("boom")), \
             patch("pipeline.ingest_worker._cleanup") as cleanup:
            with pytest.raises(RuntimeError, match="boom"):
                ingest_worker.process_ingest_job("job-1", uid)

        assert sr.call_args.kwargs["status"] == "error"
        assert "boom" in sr.call_args.kwargs["error"]
        cleanup.assert_called_once()  # cleanup still runs on failure

    def test_azure_storage_downloads_before_running(self):
        uid = str(uuid.uuid4())
        result = {"bank": "amex", "statement_month": "2026-01", "transactions_count": 1, "gold_files": []}
        fake_az = MagicMock()
        with patch("pipeline.ingest_worker.get_conn", return_value=_conn_ctx()), \
             patch("pipeline.ingest_worker.ingest_job_repo.get_job",
                   return_value=_job(storage="azure", source_path="inbox/u/x.pdf")), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_status"), \
             patch("pipeline.ingest_worker.ingest_job_repo.set_result"), \
             patch("pipeline.ingest_worker.orchestrator.run_pipeline", return_value=result) as rp, \
             patch("pipeline.ingest_worker.gold_cache.invalidate_user"), \
             patch("pipeline.ingest_worker.audit.record"), \
             patch("storage.azure_client.AzureStorageClient", return_value=fake_az), \
             patch("pipeline.ingest_worker._cleanup"):
            ingest_worker.process_ingest_job("job-1", uid)

        fake_az.download_to_file.assert_called_once()
        # pipeline runs against the downloaded temp file, not the blob path
        assert rp.call_args.kwargs["pdf_path"] != "inbox/u/x.pdf"
