"""
RQ job body for async ingestion (Phase 1).

`process_ingest_job(job_id, user_id)` runs the *exact* same work the synchronous
POST /ingest used to do inline — download the staged upload, run the
Bronze→Silver→Gold pipeline, bust the Gold cache, write the audit event — but off
the request path. It advances the ingest_jobs row (queued→running→done/error) so
the frontend can poll, and re-raises on failure so RQ files the job in its
FailedJobRegistry (the dead-letter queue).

`user_id` is passed alongside `job_id` so the worker can open an RLS-scoped
connection (get_conn(user_id)) to read/update the job — the runtime DB role is
NOBYPASSRLS, so it can only see rows for the active user.
"""

import os
import shutil
import tempfile

from api import audit
from api import cache as gold_cache
from core.logging import get_logger
from database.connection import get_conn
from database.repos import ingest_job_repo
from pipeline import orchestrator

logger = get_logger("spendtrail.ingest_worker")


def _minimal_duplicate(dup: dict | None) -> dict | None:
    """Shrink the pipeline's duplicate row to the {id,bank,statement_month} the UI needs."""
    if not dup:
        return None
    return {
        "id": str(dup.get("id", "")),
        "bank": dup.get("bank", ""),
        "statement_month": dup.get("statement_month", ""),
    }


def _cleanup(workdir: str, job: dict, staged_azure: bool) -> None:
    """Remove the downloaded temp dir and the staged source (blob or inbox file)."""
    shutil.rmtree(workdir, ignore_errors=True)
    try:
        if staged_azure:
            from storage.azure_client import AzureStorageClient

            AzureStorageClient().delete_blob_by_path(job["source_path"])
        elif os.path.exists(job["source_path"]):
            os.unlink(job["source_path"])
    except Exception:  # cleanup is best-effort — never fail the job over it
        logger.warning("ingest_staging_cleanup_failed", job_id=job.get("id"))


def process_ingest_job(job_id: str, user_id: str) -> dict:
    """Run the pipeline for one queued upload. Re-raises on failure (→ RQ DLQ)."""
    with get_conn(user_id) as conn:
        job = ingest_job_repo.get_job(conn, job_id)
        if job is None:
            logger.warning("ingest_job_missing", job_id=job_id)
            return {"status": "missing", "job_id": job_id}
        ingest_job_repo.set_status(conn, job_id, "running")

    staged_azure = job["storage"] == "azure"
    workdir = tempfile.mkdtemp(prefix="ingest_")
    try:
        if staged_azure:
            from storage.azure_client import AzureStorageClient

            fname = job["original_filename"] or "statement.pdf"
            local_path = os.path.join(workdir, os.path.basename(fname))
            AzureStorageClient().download_to_file(job["source_path"], local_path)
        else:
            # Local staging: the file is already on disk (compose / in-process worker).
            local_path = job["source_path"]

        result = orchestrator.run_pipeline(
            pdf_path=local_path,
            use_azure=job["use_azure"],
            overwrite=job["overwrite"],
            user_id=user_id,
        )

        dup = _minimal_duplicate(result.get("duplicate"))
        if not dup:
            # New data landed — bust the Gold cache + audit (mirrors the old sync route).
            gold_cache.invalidate_user(user_id)
            audit.record(
                user_id,
                audit.EVENT_STATEMENT_UPLOADED,
                {
                    "bank": result.get("bank", ""),
                    "statement_month": result.get("statement_month", ""),
                    "transactions_count": int(result.get("transactions_count", 0)),
                },
            )

        with get_conn(user_id) as conn:
            ingest_job_repo.set_result(
                conn,
                job_id,
                status="done",
                bank=result.get("bank", ""),
                statement_month=result.get("statement_month", ""),
                transactions_count=int(result.get("transactions_count", 0)),
                duplicate=dup,
            )
        logger.info(
            "ingest_job_done",
            job_id=job_id,
            count=int(result.get("transactions_count", 0)),
            duplicate=bool(dup),
        )
        return {"status": "done", "job_id": job_id}

    except Exception as exc:
        logger.exception("ingest_job_failed", job_id=job_id)
        try:
            with get_conn(user_id) as conn:
                ingest_job_repo.set_result(conn, job_id, status="error", error=str(exc)[:500])
        except Exception:
            logger.exception("ingest_job_status_update_failed", job_id=job_id)
        raise  # surface to RQ → FailedJobRegistry (dead-letter queue)
    finally:
        _cleanup(workdir, job, staged_azure)
