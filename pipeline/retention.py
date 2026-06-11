"""
Data retention auto-purge (P012, Sprint 6 — Privacy First).

A rolling retention window: transactions older than DATA_RETENTION_MONTHS are
deleted, so SpendTrail never holds financial data longer than it discloses
(privacy policy P007 states 24 months). Less data held = less data at risk in a
breach — the GDPR storage-limitation principle (Art. 5(1)(e)).

What gets purged
----------------
Every transaction row with `date` older than the cutoff, regardless of source
(bank, manual, or connector). Deleting a transaction cascades to:
  - its pgvector embedding (transaction_embeddings, ON DELETE CASCADE, migration 007)
As a safety net (P015) we also run `cleanup_orphaned_embeddings` after a purge,
so any embedding that somehow outlives its transaction is swept too.
Connections themselves are NOT touched — only the derived transaction rows age
out; a live bank link keeps producing fresh ones.

Account deletion (T011) already erases everything via the users-row cascade, so
no retention logic is needed there.

Entry points
------------
- ``purge_old_data(user_id)`` — one user. The documented primitive.
- ``purge_all()``            — global sweep (cron). Enumerates owners on a
                               non-RLS pipeline connection, deletes per user,
                               then refreshes the Gold views once.

Config
------
DATA_RETENTION_MONTHS   months to keep (default 24; <= 0 disables purging).
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import text

from core.logging import get_logger
from database.connection import get_pipeline_conn
from database.repos import embedding_repo, transaction_repo

logger = get_logger(__name__)

_DEFAULT_RETENTION_MONTHS = 24


def retention_months(override: int | None = None) -> int:
    """Months of transaction history to retain. <= 0 means 'never purge'."""
    if override is not None:
        return override
    try:
        return int(os.getenv("DATA_RETENTION_MONTHS", str(_DEFAULT_RETENTION_MONTHS)))
    except (TypeError, ValueError):
        return _DEFAULT_RETENTION_MONTHS


def cutoff_date(months: int | None = None, *, today: date | None = None) -> date | None:
    """
    The oldest date to keep: transactions strictly before this are purged.
    Returns None when retention is disabled (months <= 0) so callers skip the
    delete entirely. Month arithmetic via pandas DateOffset (handles 24 months,
    Feb 29, etc. correctly).
    """
    n = retention_months(months)
    if n <= 0:
        return None
    base = pd.Timestamp(today or date.today())
    return (base - pd.DateOffset(months=n)).date()


def _delete_old_for_user(conn, user_id: str, cutoff: date) -> int:
    """Delete one user's transactions strictly older than `cutoff`. Returns rowcount.

    Explicit user_id filter (not just RLS) — the prod app role bypasses RLS, so
    isolation must be in the WHERE clause. Embeddings cascade via FK.
    """
    return conn.execute(
        text("DELETE FROM transactions WHERE user_id = :uid AND date < :cutoff"),
        {"uid": str(user_id), "cutoff": cutoff},
    ).rowcount


def purge_old_data(user_id: str, months: int | None = None) -> dict[str, Any]:
    """
    Purge a single user's expired transactions and refresh their Gold views.
    No-op (deleted=0) when retention is disabled.
    """
    cutoff = cutoff_date(months)
    if cutoff is None:
        logger.info("retention_purge_disabled", user_id=user_id)
        return {"user_id": user_id, "deleted": 0, "cutoff": None}

    with get_pipeline_conn(user_id) as conn:
        deleted = _delete_old_for_user(conn, user_id, cutoff)
        orphans = 0
        if deleted:
            orphans = embedding_repo.cleanup_orphaned_embeddings(conn, user_id)
            transaction_repo.refresh_views(conn)

    logger.info(
        "retention_purge", user_id=user_id, deleted=deleted,
        orphan_embeddings=orphans, cutoff=str(cutoff),
    )
    return {"user_id": user_id, "deleted": deleted, "cutoff": str(cutoff)}


def purge_all(months: int | None = None) -> dict[str, Any]:
    """
    Global scheduled sweep (cron entrypoint). Deletes expired transactions for
    every user that has any, then refreshes the Gold matviews once for the whole
    fleet. Per-user counts are logged; the summary carries the totals.
    """
    cutoff = cutoff_date(months)
    if cutoff is None:
        logger.info("retention_sweep_disabled")
        return {"users": 0, "deleted": 0, "cutoff": None}

    with get_pipeline_conn(None) as conn:
        user_ids = [
            str(r[0])
            for r in conn.execute(
                text("SELECT DISTINCT user_id FROM transactions WHERE date < :cutoff"),
                {"cutoff": cutoff},
            ).fetchall()
        ]
        logger.info("retention_sweep_start", users=len(user_ids), cutoff=str(cutoff))

        users_affected = 0
        total_deleted = 0
        for uid in user_ids:
            n = _delete_old_for_user(conn, uid, cutoff)
            if n:
                users_affected += 1
                total_deleted += n
                orphans = embedding_repo.cleanup_orphaned_embeddings(conn, uid)
                logger.info(
                    "retention_purge", user_id=uid, deleted=n,
                    orphan_embeddings=orphans, cutoff=str(cutoff),
                )

        if total_deleted:
            transaction_repo.refresh_views(conn)

    summary = {"users": users_affected, "deleted": total_deleted, "cutoff": str(cutoff)}
    logger.info("retention_sweep_done", **summary)
    return summary


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint for the scheduler
    import json

    from dotenv import load_dotenv

    from core.logging import configure_logging
    from core.sentry import init_sentry

    load_dotenv()
    configure_logging()
    init_sentry(component="retention")
    print(json.dumps(purge_all(), indent=2))
