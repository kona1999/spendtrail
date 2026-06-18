"""
/ingest — PDF/CSV upload, statement listing, statement deletion.

Ingestion runs one of two ways:

  • **Async (Phase 1)** — when INGEST_ASYNC=true and Redis is reachable
    (``pipeline.queue.is_async_enabled()``). The request validates the file +
    plan cap, stages the raw bytes (Azure blob inbox, or local data/inbox when
    Azure isn't configured), records an ingest_jobs row, enqueues an RQ job, and
    returns **202** ``{job_id, status}``. A worker (``python -m pipeline.worker``)
    runs the pipeline off the request path; the client polls GET /ingest/jobs/{id}.

  • **Inline (default / fallback)** — runs the full Bronze→Silver→Gold pipeline
    in the request and returns **200** ``IngestResponse``. This is exactly the
    pre-Phase-1 behaviour and is used whenever async is disabled/unavailable, so
    the single-container deploy keeps working unchanged.
"""

import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api import audit
from api import cache as gold_cache
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from core.logging import get_logger
from database.connection import get_conn
from database.repos import ingest_job_repo, upload_repo, user_repo
from pipeline import orchestrator
from pipeline import queue as ingest_queue


router = APIRouter(prefix="/ingest", tags=["ingest"])
logger = get_logger("spendtrail.ingest")

ALLOWED_EXTENSIONS = (".pdf", ".csv")


class IngestResponse(BaseModel):
    bank: str
    statement_month: str
    transactions_count: int
    gold_views: list[str] = []
    duplicate: dict[str, Any] | None = None


class IngestAccepted(BaseModel):
    job_id: str
    status: str = "queued"


class IngestJobStatus(BaseModel):
    id: str
    status: str
    bank: str | None = None
    statement_month: str | None = None
    transactions_count: int | None = None
    duplicate: dict[str, Any] | None = None
    error: str | None = None


class UploadEntry(BaseModel):
    id: str
    bank: str
    statement_month: str
    transaction_count: int
    uploaded_at: str
    use_azure: bool


class DeleteResponse(BaseModel):
    success: bool
    message: str
    remaining: int | None = None


def _enforce_upload_cap(user_id: str) -> None:
    """Free-plan upload cap (T037). Pro is unlimited. Runs synchronously — fail fast."""
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
        limit = plans.uploads_per_month(plan)
        if limit != plans.UNLIMITED:
            used = upload_repo.count_uploads_this_month(conn, user_id)
            if used >= limit:
                raise APIError(
                    status.HTTP_402_PAYMENT_REQUIRED,
                    f"Free plan is limited to {limit} statement uploads per month "
                    f"({used}/{limit} used). Upgrade to Pro for unlimited uploads.",
                    code="upgrade_required",
                )


def _run_inline(user_id: str, data: bytes, filename: str, overwrite: bool, use_azure: bool) -> IngestResponse:
    """Run the full pipeline in-request (default + async-unavailable fallback)."""
    suffix = os.path.splitext(filename)[1] or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        result = orchestrator.run_pipeline(
            pdf_path=tmp_path,
            use_azure=use_azure,
            overwrite=overwrite,
            user_id=user_id,
        )
    except Exception as exc:
        raise APIError(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Pipeline failed: {exc}", code="pipeline_error")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    if not result.get("duplicate"):
        gold_cache.invalidate_user(user_id)
        audit.record(user_id, audit.EVENT_STATEMENT_UPLOADED, {
            "bank": result.get("bank", ""),
            "statement_month": result.get("statement_month", ""),
            "transactions_count": int(result.get("transactions_count", 0)),
        })

    return IngestResponse(
        bank=result.get("bank", ""),
        statement_month=result.get("statement_month", ""),
        transactions_count=int(result.get("transactions_count", 0)),
        gold_views=list(result.get("gold_files", [])),
        duplicate=result.get("duplicate"),
    )


def _stage_upload(user_id: str, data: bytes, filename: str) -> tuple[str, str]:
    """Stage raw bytes where the worker can read them. Returns (storage, source_path)."""
    ext = os.path.splitext(filename or "")[1] or ".pdf"
    stage_id = uuid.uuid4().hex
    if os.getenv("AZURE_STORAGE_CONNECTION_STRING"):
        from storage.azure_client import AzureStorageClient

        blob_path = f"inbox/{user_id}/{stage_id}{ext}"
        AzureStorageClient().upload_bytes(blob_path, data)
        return "azure", blob_path

    inbox = Path("data/inbox")
    inbox.mkdir(parents=True, exist_ok=True)
    local_path = str(inbox / f"{stage_id}{ext}")
    with open(local_path, "wb") as f:
        f.write(data)
    return "local", local_path


def _enqueue_async(user_id: str, data: bytes, filename: str, overwrite: bool, use_azure: bool) -> JSONResponse:
    """Stage the upload, record a job, enqueue it. Raises on failure → inline fallback."""
    storage, source_path = _stage_upload(user_id, data, filename)
    with get_conn(user_id) as conn:
        job_id = ingest_job_repo.create_job(
            conn, user_id,
            storage=storage,
            source_path=source_path,
            original_filename=filename or "",
            overwrite=overwrite,
            use_azure=use_azure,
        )
    rq_id = ingest_queue.enqueue_ingest(job_id, user_id)
    if rq_id is None:
        # Queue vanished between the readiness check and enqueue — mark the orphan
        # job failed and raise so the caller falls back to inline processing.
        with get_conn(user_id) as conn:
            ingest_job_repo.set_result(conn, job_id, status="error", error="enqueue_failed")
        raise RuntimeError("enqueue returned no job id")
    logger.info("ingest_enqueued", job_id=job_id, storage=storage)
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=IngestAccepted(job_id=job_id).model_dump(),
    )


@router.post("", response_model=None, status_code=status.HTTP_200_OK)
async def ingest_pdf(
    file: UploadFile = File(..., description="Bank statement PDF or CSV"),
    overwrite: bool = Query(False, description="Replace existing statement for same bank+month"),
    use_azure: bool = Query(True),
    user_id: str = Depends(current_user_id),
):
    """
    Ingest a statement. Returns **202** ``IngestAccepted`` in async mode, or
    **200** ``IngestResponse`` when run inline.
    """
    if not file.filename or not any(file.filename.lower().endswith(ext) for ext in ALLOWED_EXTENSIONS):
        raise APIError(status.HTTP_400_BAD_REQUEST, "Only PDF or CSV uploads are supported", code="bad_file_type")

    _enforce_upload_cap(user_id)
    data = await file.read()
    filename = file.filename

    if ingest_queue.is_async_enabled():
        try:
            return _enqueue_async(user_id, data, filename, overwrite, use_azure)
        except Exception as exc:  # staging/enqueue failed — degrade to inline
            logger.warning("ingest_async_failed_fallback_inline", error=str(exc))

    return _run_inline(user_id, data, filename, overwrite, use_azure)


@router.get("/jobs", response_model=list[IngestJobStatus])
def list_jobs(user_id: str = Depends(current_user_id)) -> list[IngestJobStatus]:
    """Recent ingest jobs for the current user (most recent first)."""
    with get_conn(user_id) as conn:
        rows = ingest_job_repo.list_jobs(conn, user_id)
    return [IngestJobStatus(**_public_job(r)) for r in rows]


@router.get("/jobs/{job_id}", response_model=IngestJobStatus)
def get_job(job_id: str, user_id: str = Depends(current_user_id)) -> IngestJobStatus:
    """Poll a single ingest job's status/result."""
    with get_conn(user_id) as conn:
        row = ingest_job_repo.get_job(conn, job_id)
    if row is None:
        raise APIError(status.HTTP_404_NOT_FOUND, "Job not found", code="not_found")
    return IngestJobStatus(**_public_job(row))


def _public_job(row: dict) -> dict:
    """Project a job row to the public status fields (hide storage/source_path)."""
    return {
        "id": row["id"],
        "status": row["status"],
        "bank": row.get("bank"),
        "statement_month": row.get("statement_month"),
        "transactions_count": row.get("transactions_count"),
        "duplicate": row.get("duplicate"),
        "error": row.get("error"),
    }


@router.get("/uploads", response_model=list[UploadEntry])
def list_uploads(user_id: str = Depends(current_user_id)) -> list[UploadEntry]:
    """Return all statements uploaded by the current user."""
    return [UploadEntry(**e) for e in orchestrator.load_manifest(user_id)]


@router.delete("/uploads/{statement_id}", response_model=DeleteResponse)
def delete_statement(statement_id: str, user_id: str = Depends(current_user_id)) -> DeleteResponse:
    result = orchestrator.delete_statement(statement_id, user_id)
    if not result.get("success"):
        raise APIError(status.HTTP_404_NOT_FOUND, result.get("message", "Not found"), code="not_found")
    gold_cache.invalidate_user(user_id)
    audit.record(user_id, audit.EVENT_STATEMENT_DELETED, {"statement_id": statement_id})
    return DeleteResponse(**result)
