"""
Upload (statement manifest) repository.
Replaces data/manifests/{user_id}.json file operations in pipeline/orchestrator.py.
"""

import uuid
from datetime import datetime

from sqlalchemy import text


def create_upload(
    conn,
    user_id: str,
    bank: str,
    statement_month: str,
    silver_filename: str = "",
    azure_bronze_blob: str = "",
    azure_silver_blob: str = "",
    transaction_count: int = 0,
    use_azure: bool = False,
) -> dict:
    """Insert a new upload manifest row and return it as a dict."""
    uid = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO uploads "
            "(id, user_id, bank, statement_month, silver_filename, "
            " azure_bronze_blob, azure_silver_blob, transaction_count, use_azure) "
            "VALUES "
            "(:id, :uid, :bank, :sm, :sf, :ab, :as_, :tc, :ua) "
            "ON CONFLICT (user_id, bank, statement_month) DO UPDATE "
            "SET silver_filename   = EXCLUDED.silver_filename, "
            "    azure_bronze_blob = EXCLUDED.azure_bronze_blob, "
            "    azure_silver_blob = EXCLUDED.azure_silver_blob, "
            "    transaction_count = EXCLUDED.transaction_count, "
            "    use_azure         = EXCLUDED.use_azure, "
            "    uploaded_at       = now()"
        ),
        {
            "id":   uid,
            "uid":  user_id,
            "bank": bank,
            "sm":   statement_month,
            "sf":   silver_filename,
            "ab":   azure_bronze_blob,
            "as_":  azure_silver_blob,
            "tc":   transaction_count,
            "ua":   use_azure,
        },
    )
    # Re-fetch to get the actual id (may differ if ON CONFLICT updated existing row)
    row = conn.execute(
        text(
            "SELECT id, bank, statement_month, silver_filename, azure_bronze_blob, "
            "azure_silver_blob, transaction_count, uploaded_at, use_azure "
            "FROM uploads WHERE user_id = :uid AND bank = :bank AND statement_month = :sm"
        ),
        {"uid": user_id, "bank": bank, "sm": statement_month},
    ).fetchone()
    return _row_to_dict(row)


def list_uploads(conn, user_id: str) -> list:
    """Return all uploads for user as a list of dicts (same shape as old manifest)."""
    rows = conn.execute(
        text(
            "SELECT id, bank, statement_month, silver_filename, azure_bronze_blob, "
            "azure_silver_blob, transaction_count, uploaded_at, use_azure "
            "FROM uploads WHERE user_id = :uid ORDER BY statement_month DESC"
        ),
        {"uid": user_id},
    ).fetchall()
    return [_row_to_dict(r) for r in rows]


def count_uploads_this_month(conn, user_id: str) -> int:
    """Number of statements this user uploaded in the current calendar month (T037)."""
    row = conn.execute(
        text(
            "SELECT COUNT(*)::int AS n FROM uploads "
            "WHERE user_id = :uid AND uploaded_at >= date_trunc('month', now())"
        ),
        {"uid": user_id},
    ).fetchone()
    return int(row.n) if row else 0


def count_uploads_by_bank(conn, user_id: str, bank: str) -> int:
    """Count remaining uploads for a specific bank."""
    row = conn.execute(
        text("SELECT COUNT(*)::int AS n FROM uploads WHERE user_id = :uid AND bank = :bank"),
        {"uid": user_id, "bank": bank},
    ).fetchone()
    return int(row.n) if row else 0


def find_duplicate(conn, user_id: str, bank: str, statement_month: str) -> dict | None:
    """Return upload entry if the same bank+month already exists, else None."""
    row = conn.execute(
        text(
            "SELECT id, bank, statement_month, silver_filename, azure_bronze_blob, "
            "azure_silver_blob, transaction_count, uploaded_at, use_azure "
            "FROM uploads WHERE user_id = :uid AND bank = :bank AND statement_month = :sm"
        ),
        {"uid": user_id, "bank": bank, "sm": statement_month},
    ).fetchone()
    return _row_to_dict(row) if row else None


def delete_upload(conn, statement_id: str) -> None:
    """Delete an upload row (CASCADE removes associated transactions)."""
    conn.execute(
        text("DELETE FROM uploads WHERE id = :id"),
        {"id": statement_id},
    )


def latest_statement_year_months(conn, user_id: str) -> list[str]:
    """
    Return the distinct year_months covered by the most-recently-uploaded
    statement (sorted ascending). Used to keep the dashboard's "Latest month"
    filter from clipping a credit-card statement that straddles two calendar
    months (e.g. an April-cycle statement that has charges on May 1-7).

    Returns [] if the user has no uploads or the latest upload has no
    transactions linked yet.
    """
    row = conn.execute(
        text(
            "SELECT id FROM uploads WHERE user_id = :uid "
            "ORDER BY uploaded_at DESC LIMIT 1"
        ),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return []
    rows = conn.execute(
        text(
            "SELECT DISTINCT year_month FROM transactions "
            "WHERE user_id = :uid AND statement_id = :sid "
            "ORDER BY year_month"
        ),
        {"uid": user_id, "sid": str(row.id)},
    ).fetchall()
    return [r.year_month for r in rows]


def _row_to_dict(row) -> dict:
    return {
        "id":               str(row.id),
        "bank":             row.bank,
        "statement_month":  row.statement_month,
        "silver_filename":  row.silver_filename or "",
        "azure_bronze_blob": row.azure_bronze_blob or "",
        "azure_silver_blob": row.azure_silver_blob or "",
        "transaction_count": row.transaction_count,
        "uploaded_at":      row.uploaded_at.isoformat(),
        "use_azure":        row.use_azure,
    }
