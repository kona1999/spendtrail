"""
/ingest — PDF upload, statement listing, statement deletion.
"""

import os
import tempfile
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from pydantic import BaseModel

from api import audit
from api import cache as gold_cache
from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from database.connection import get_conn
from database.repos import upload_repo, user_repo
from pipeline import orchestrator


router = APIRouter(prefix="/ingest", tags=["ingest"])


class IngestResponse(BaseModel):
    bank: str
    statement_month: str
    transactions_count: int
    gold_views: list[str] = []
    duplicate: dict[str, Any] | None = None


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


@router.post("", response_model=IngestResponse, status_code=status.HTTP_200_OK)
async def ingest_pdf(
    file: UploadFile = File(..., description="Bank statement PDF"),
    overwrite: bool = Query(False, description="Replace existing statement for same bank+month"),
    use_azure: bool = Query(True),
    user_id: str = Depends(current_user_id),
) -> IngestResponse:
    """Run the full Bronze→Silver→Gold pipeline on the uploaded PDF or CSV."""
    ALLOWED_EXTENSIONS = (".pdf", ".csv")
    if not file.filename or not any(file.filename.lower().endswith(ext) for ext in ALLOWED_EXTENSIONS):
        raise APIError(status.HTTP_400_BAD_REQUEST, "Only PDF or CSV uploads are supported", code="bad_file_type")

    # Free-plan upload cap (T037). Pro is unlimited.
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

    # Write to a temp file because the pipeline takes a path, not a stream
    suffix = os.path.splitext(file.filename)[1] or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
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

    # New data in Gold layer — bust the cache for all views.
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
