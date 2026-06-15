"""
Correction repository — stores per-user category corrections that feed the ML categorizer.
"""

from sqlalchemy import text


def log_correction(
    conn,
    user_id: str,
    description: str,
    original_category: str,
    corrected_category: str,
    transaction_id: str | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO user_corrections "
            "(user_id, transaction_id, description, original_category, corrected_category) "
            "VALUES (:uid, :tid, :desc, :orig, :corr)"
        ),
        {
            "uid":  user_id,
            "tid":  transaction_id or None,
            "desc": description,
            "orig": original_category,
            "corr": corrected_category,
        },
    )


def list_corrections(conn, user_id: str) -> list[dict]:
    """Return all corrections for the user — used to train the ML model."""
    rows = conn.execute(
        text(
            "SELECT id, description, original_category, corrected_category, created_at "
            "FROM user_corrections WHERE user_id = :uid ORDER BY created_at"
        ),
        {"uid": user_id},
    ).fetchall()
    return [
        {
            "id":                 str(r[0]),
            "description":        r[1],
            "original_category":  r[2],
            "corrected_category": r[3],
            "created_at":         str(r[4]),
        }
        for r in rows
    ]


def count_corrections(conn, user_id: str) -> int:
    row = conn.execute(
        text("SELECT COUNT(*) FROM user_corrections WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return int(row[0]) if row else 0
