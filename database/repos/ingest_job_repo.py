"""
Ingest-job repository — tracks async ingestion jobs (Phase 1).

One row per queued upload. `create_job` is called by POST /ingest before
enqueueing; the worker advances it via `set_status`/`set_result`; the frontend
reads it via `get_job`/`list_jobs` while polling.

Every caller passes an RLS-scoped connection (get_conn(user_id)) so the
ingest_jobs_rls policy (migration 029) binds inserts/reads/updates to the
active user. `duplicate` is a small JSONB blob (the duplicate-statement info
returned by the pipeline) — never transaction descriptions or amounts.
"""

import json
from typing import Any

from sqlalchemy import text

_USER_FILTER = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"

_SELECT_COLS = (
    "id, status, storage, source_path, original_filename, overwrite, use_azure, "
    "bank, statement_month, transactions_count, duplicate, error, created_at, updated_at"
)


def create_job(
    conn,
    user_id: str,
    *,
    storage: str,
    source_path: str,
    original_filename: str = "",
    overwrite: bool = False,
    use_azure: bool = True,
) -> str:
    """Insert a queued job and return its id. `conn` must be RLS-scoped to user_id."""
    row = conn.execute(
        text(
            "INSERT INTO ingest_jobs "
            "(user_id, storage, source_path, original_filename, overwrite, use_azure) "
            "VALUES (:uid, :storage, :path, :fname, :ovw, :az) "
            "RETURNING id"
        ),
        {
            "uid": user_id,
            "storage": storage,
            "path": source_path,
            "fname": original_filename,
            "ovw": overwrite,
            "az": use_azure,
        },
    ).fetchone()
    return str(row.id)


def set_status(conn, job_id: str, status: str) -> None:
    """Advance a job's status (e.g. queued → running)."""
    conn.execute(
        text(
            "UPDATE ingest_jobs SET status = :st, updated_at = now() WHERE id = :id"
        ),
        {"st": status, "id": job_id},
    )


def set_result(
    conn,
    job_id: str,
    *,
    status: str,
    bank: str | None = None,
    statement_month: str | None = None,
    transactions_count: int | None = None,
    duplicate: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    """Record the terminal outcome of a job (done or error)."""
    conn.execute(
        text(
            "UPDATE ingest_jobs SET "
            "  status = :st, bank = :bank, statement_month = :sm, "
            "  transactions_count = :cnt, duplicate = CAST(:dup AS jsonb), "
            "  error = :err, updated_at = now() "
            "WHERE id = :id"
        ),
        {
            "st": status,
            "bank": bank,
            "sm": statement_month,
            "cnt": transactions_count,
            "dup": json.dumps(duplicate) if duplicate is not None else None,
            "err": error,
            "id": job_id,
        },
    )


def _row_to_dict(r) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "status": r.status,
        "storage": r.storage,
        "source_path": r.source_path,
        "original_filename": r.original_filename,
        "overwrite": r.overwrite,
        "use_azure": r.use_azure,
        "bank": r.bank,
        "statement_month": r.statement_month,
        "transactions_count": r.transactions_count,
        "duplicate": r.duplicate,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def get_job(conn, job_id: str) -> dict[str, Any] | None:
    """Return one job (RLS-scoped to the caller), or None if not found/owned."""
    r = conn.execute(
        text(f"SELECT {_SELECT_COLS} FROM ingest_jobs WHERE id = :id AND {_USER_FILTER}"),
        {"id": job_id},
    ).fetchone()
    return _row_to_dict(r) if r else None


def list_jobs(conn, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """Most-recent-first page of the caller's own ingest jobs."""
    rows = conn.execute(
        text(
            f"SELECT {_SELECT_COLS} FROM ingest_jobs "
            f"WHERE {_USER_FILTER} ORDER BY created_at DESC LIMIT :lim"
        ),
        {"lim": limit},
    ).fetchall()
    return [_row_to_dict(r) for r in rows]
