"""
RAG indexer (T035) — turns transactions into embeddings in the pgvector store.

`index_user` does the work (batched embed + upsert) and is callable from the CLI or
the backfill endpoint. `index_new_for_user` is the best-effort write-path hook: it
guards on `embeddings.is_enabled()` and never raises, so a Voyage outage or missing
key can't break a PDF upload or manual entry.

CLI:
    python -m pipeline.rag_indexer <user_id>
"""

import sys

from core.logging import get_logger
from database.connection import get_conn
from database.repos import embedding_repo
from pipeline import embeddings

logger = get_logger(__name__)


def build_document(row: dict) -> str:
    """Compact one-line document for a transaction, e.g.:
    '2026-03-14 | AMAZON MARKETPLACE | Shopping | debit | 84.50'
    """
    date = row.get("date")
    date_str = date.isoformat() if hasattr(date, "isoformat") else str(date)
    desc = str(row.get("description") or "").strip()
    category = str(row.get("category") or "Uncategorized").strip()
    txn_type = str(row.get("transaction_type") or "").strip()
    amount = float(row.get("amount") or 0)
    return f"{date_str} | {desc} | {category} | {txn_type} | {amount:.2f}"


def index_user(user_id: str, batch_size: int = 128) -> dict:
    """
    Embed every not-yet-embedded transaction for a user, in batches.
    Returns {"indexed": N}. Requires embeddings to be configured (caller's job).
    """
    total = 0
    while True:
        with get_conn(user_id) as conn:
            pending = embedding_repo.get_unembedded(conn, user_id, limit=batch_size)
        if not pending:
            break

        docs = [build_document(r) for r in pending]
        vectors = embeddings.embed_documents(docs)
        items = [
            {"transaction_id": r["id"], "content": doc, "embedding": vec}
            for r, doc, vec in zip(pending, docs, vectors)
        ]

        with get_conn(user_id) as conn:
            total += embedding_repo.upsert_embeddings(conn, user_id, items)

        if len(pending) < batch_size:
            break

    logger.info("rag_indexed", user_id=user_id, indexed=total)
    return {"indexed": total}


def index_new_for_user(user_id: str) -> None:
    """Best-effort write-path hook. No-op when RAG is disabled; never raises."""
    if not embeddings.is_enabled():
        return
    try:
        index_user(user_id)
    except Exception as exc:  # noqa: BLE001 — must never break the write path
        logger.warning("rag_index_failed", user_id=user_id, error=str(exc))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python -m pipeline.rag_indexer <user_id>")
        sys.exit(1)
    if not embeddings.is_enabled():
        print("RAG is disabled (set VOYAGE_API_KEY; ensure RAG_ENABLED is not false).")
        sys.exit(1)
    result = index_user(sys.argv[1])
    print(f"Indexed {result['indexed']} transactions for user {sys.argv[1]}.")
