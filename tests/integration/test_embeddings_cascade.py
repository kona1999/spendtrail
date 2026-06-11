"""
P015 — RAG vector retention: real-DB FK cascade + orphan-cleanup safety net.

Deleting a transaction must remove its pgvector embedding (ON DELETE CASCADE,
migration 007). cleanup_orphaned_embeddings is the belt-and-suspenders net for
any path that might ever bypass the cascade.

Skips when no Postgres is reachable, or when the `vector` extension / migration
007 isn't present on the test DB (see conftest).
"""

import uuid

import pytest
from sqlalchemy import text

from database.repos import embedding_repo
from pipeline.embeddings import EMBED_DIM
from tests.conftest import user_conn

pytestmark = pytest.mark.integration


def _insert_txn(conn, uid) -> str:
    tid = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO transactions "
            "(id, user_id, date, description, amount, transaction_type, source, "
            " year, month, year_month, dedup_hash) "
            "VALUES (:id, :uid, '2026-05-01', 'X', 10.0, 'debit', 'bank', "
            " 2026, 5, '2026-05', :dh)"
        ),
        {"id": tid, "uid": uid, "dh": uuid.uuid4().hex},
    )
    return tid


@pytest.fixture
def _require_embeddings(admin_engine):
    """Skip the module if the embeddings table isn't on this DB."""
    with admin_engine.begin() as conn:
        exists = conn.execute(
            text("SELECT to_regclass('public.transaction_embeddings')")
        ).scalar()
    if not exists:
        pytest.skip("transaction_embeddings table absent (migration 007 not applied)")


def test_delete_transaction_cascades_to_embedding(
    _require_embeddings, clean_db, make_user, admin_engine
):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        tid = _insert_txn(conn, uid)
        embedding_repo.upsert_embeddings(conn, uid, [{
            "transaction_id": tid,
            "content": "X 10.0 debit",
            "embedding": [0.0] * EMBED_DIM,
        }])

    with user_conn(admin_engine, uid) as conn:
        assert embedding_repo.count_embeddings(conn, uid) == 1

    # Deleting the transaction must cascade to its embedding.
    with user_conn(admin_engine, uid) as conn:
        conn.execute(text("DELETE FROM transactions WHERE id = :id"), {"id": tid})

    with user_conn(admin_engine, uid) as conn:
        assert embedding_repo.count_embeddings(conn, uid) == 0


def test_cleanup_orphaned_embeddings_noop_when_consistent(
    _require_embeddings, clean_db, make_user, admin_engine
):
    uid = make_user()
    with user_conn(admin_engine, uid) as conn:
        tid = _insert_txn(conn, uid)
        embedding_repo.upsert_embeddings(conn, uid, [{
            "transaction_id": tid,
            "content": "X 10.0 debit",
            "embedding": [0.0] * EMBED_DIM,
        }])

    # No orphans → cleanup removes nothing and leaves the live embedding intact.
    with user_conn(admin_engine, uid) as conn:
        removed = embedding_repo.cleanup_orphaned_embeddings(conn, uid)
        assert removed == 0
        assert embedding_repo.count_embeddings(conn, uid) == 1
