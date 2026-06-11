"""
Embedding repository — the pgvector store for transaction RAG (T035).

Embeddings are bound as the pgvector text literal ('[0.1,0.2,...]') and cast with
CAST(:x AS vector) in SQL, so no extra `pgvector` python package is needed — this
works directly through psycopg2. RLS scopes every query to the active user, but
search/upsert also pass user_id explicitly so the (user_id) index is usable and
ownership is enforced belt-and-suspenders.
"""

from typing import Any

from sqlalchemy import text

from pipeline.embeddings import EMBED_MODEL


def _vec_literal(embedding: list[float]) -> str:
    """Format a Python float list as a pgvector literal: '[0.1,0.2,0.3]'."""
    return "[" + ",".join(repr(float(x)) for x in embedding) + "]"


def get_unembedded(conn, user_id: str, limit: int = 128) -> list[dict[str, Any]]:
    """
    Return up to `limit` transactions for this user that have no embedding yet,
    as dicts ready for build_document().
    """
    rows = conn.execute(
        text(
            "SELECT t.id, t.date, t.description, t.amount, t.transaction_type, "
            "       t.category, t.year_month "
            "FROM transactions t "
            "LEFT JOIN transaction_embeddings te ON te.transaction_id = t.id "
            "WHERE t.user_id = :uid AND te.transaction_id IS NULL "
            "ORDER BY t.date DESC "
            "LIMIT :lim"
        ),
        {"uid": user_id, "lim": limit},
    ).fetchall()
    return [
        {
            "id": str(r.id),
            "date": r.date,
            "description": r.description,
            "amount": r.amount,
            "transaction_type": r.transaction_type,
            "category": r.category,
            "year_month": r.year_month,
        }
        for r in rows
    ]


def upsert_embeddings(conn, user_id: str, items: list[dict[str, Any]]) -> int:
    """
    Upsert embeddings. Each item: {transaction_id, content, embedding}.
    Returns the number of rows written. Refreshes content/embedding on conflict.
    """
    if not items:
        return 0
    written = 0
    for it in items:
        conn.execute(
            text(
                "INSERT INTO transaction_embeddings "
                "(transaction_id, user_id, content, embedding, model) "
                "VALUES (:tid, :uid, :content, CAST(:emb AS vector), :model) "
                "ON CONFLICT (transaction_id) DO UPDATE SET "
                "  content = EXCLUDED.content, "
                "  embedding = EXCLUDED.embedding, "
                "  model = EXCLUDED.model, "
                "  created_at = now()"
            ),
            {
                "tid": it["transaction_id"],
                "uid": user_id,
                "content": it["content"],
                "emb": _vec_literal(it["embedding"]),
                "model": EMBED_MODEL,
            },
        )
        written += 1
    return written


def search_similar(
    conn, user_id: str, query_embedding: list[float], k: int = 12
) -> list[dict[str, Any]]:
    """Return the k transactions most similar to the query, with cosine score."""
    rows = conn.execute(
        text(
            "SELECT content, "
            "       1 - (embedding <=> CAST(:q AS vector)) AS score "
            "FROM transaction_embeddings "
            "WHERE user_id = :uid "
            "ORDER BY embedding <=> CAST(:q AS vector) "
            "LIMIT :k"
        ),
        {"q": _vec_literal(query_embedding), "uid": user_id, "k": k},
    ).fetchall()
    return [{"content": r.content, "score": float(r.score)} for r in rows]


def count_embeddings(conn, user_id: str) -> int:
    """Number of embedded transactions for this user."""
    row = conn.execute(
        text(
            "SELECT COUNT(*)::int AS n FROM transaction_embeddings WHERE user_id = :uid"
        ),
        {"uid": user_id},
    ).fetchone()
    return int(row.n) if row else 0


def cleanup_orphaned_embeddings(conn, user_id: str) -> int:
    """
    Delete this user's embeddings whose transaction no longer exists (P015).

    `transaction_embeddings.transaction_id` is ON DELETE CASCADE from
    `transactions` (migration 007), so deleting a transaction — individually or
    in bulk via the retention sweep (P012) — already removes its embedding. This
    is a belt-and-suspenders safety net: it catches any orphan a future code path
    might leave behind if a transaction were ever removed without the cascade
    firing. Normally finds nothing (returns 0).

    Explicit user_id filter (not just RLS) — the prod app role bypasses RLS, so
    isolation must live in the WHERE clause.
    """
    return conn.execute(
        text(
            "DELETE FROM transaction_embeddings te "
            "WHERE te.user_id = :uid "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM transactions t WHERE t.id = te.transaction_id"
            ")"
        ),
        {"uid": str(user_id)},
    ).rowcount
