"""
Tests for RAG with pgvector (T035).

Everything is mocked — no real DB, no real Voyage calls. Covers the enable/no-op
gating, document/vector formatting, embedding calls, retrieval SQL, the indexer
batching loop, llm_analyst context assembly, and the /ai/reindex endpoint.
"""

import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from database.repos import embedding_repo
from pipeline import embeddings, rag_indexer

FAKE_USER = "user-rag"


# ──────────────────────────────────────────────────────────────────────────
#  Enable gating (graceful no-op)
# ──────────────────────────────────────────────────────────────────────────
def test_is_enabled_true_with_key(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "vk-test")
    monkeypatch.delenv("RAG_ENABLED", raising=False)
    assert embeddings.is_enabled() is True


def test_is_enabled_false_without_key(monkeypatch):
    monkeypatch.delenv("VOYAGE_API_KEY", raising=False)
    assert embeddings.is_enabled() is False


def test_is_enabled_disabled_flag_overrides_key(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "vk-test")
    monkeypatch.setenv("RAG_ENABLED", "false")
    assert embeddings.is_enabled() is False


# ──────────────────────────────────────────────────────────────────────────
#  Formatting helpers
# ──────────────────────────────────────────────────────────────────────────
def test_vec_literal():
    assert embedding_repo._vec_literal([0.1, 0.2, 0.3]) == "[0.1,0.2,0.3]"


def test_vec_literal_casts_to_float():
    assert embedding_repo._vec_literal([1, 2]) == "[1.0,2.0]"


def test_build_document():
    row = {
        "date": dt.date(2026, 3, 14),
        "description": "AMAZON MARKETPLACE",
        "category": "Shopping",
        "transaction_type": "debit",
        "amount": 84.5,
    }
    assert rag_indexer.build_document(row) == "2026-03-14 | AMAZON MARKETPLACE | Shopping | debit | 84.50"


def test_build_document_handles_missing_category():
    row = {
        "date": dt.date(2026, 1, 1),
        "description": "X",
        "category": None,
        "transaction_type": "debit",
        "amount": 5,
    }
    assert "Uncategorized" in rag_indexer.build_document(row)


# ──────────────────────────────────────────────────────────────────────────
#  Embedding calls (mock Voyage client)
# ──────────────────────────────────────────────────────────────────────────
def test_embed_documents_empty_skips_client():
    with patch("pipeline.embeddings._get_client") as gc:
        assert embeddings.embed_documents([]) == []
        gc.assert_not_called()


def test_embed_documents_uses_document_input_type():
    fake = MagicMock()
    fake.embed.return_value = SimpleNamespace(embeddings=[[0.1, 0.2], [0.3, 0.4]])
    with patch("pipeline.embeddings._get_client", return_value=fake):
        out = embeddings.embed_documents(["a", "b"])
    assert out == [[0.1, 0.2], [0.3, 0.4]]
    assert fake.embed.call_args.kwargs["input_type"] == "document"
    assert fake.embed.call_args.kwargs["output_dimension"] == embeddings.EMBED_DIM


def test_embed_query_uses_query_input_type():
    fake = MagicMock()
    fake.embed.return_value = SimpleNamespace(embeddings=[[0.5, 0.6]])
    with patch("pipeline.embeddings._get_client", return_value=fake):
        out = embeddings.embed_query("where did I spend")
    assert out == [0.5, 0.6]
    assert fake.embed.call_args.kwargs["input_type"] == "query"


# ──────────────────────────────────────────────────────────────────────────
#  Retrieval SQL (mock conn)
# ──────────────────────────────────────────────────────────────────────────
def test_search_similar_shape_and_binding():
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = [
        SimpleNamespace(content="2026-03-14 | AMAZON | Shopping | debit | 84.50", score=0.91),
        SimpleNamespace(content="2026-02-02 | GYM | Health | debit | 30.00", score=0.80),
    ]
    out = embedding_repo.search_similar(conn, FAKE_USER, [0.1, 0.2], k=5)
    assert out[0]["content"].startswith("2026-03-14")
    assert out[0]["score"] == 0.91
    params = conn.execute.call_args.args[1]
    assert params["uid"] == FAKE_USER
    assert params["k"] == 5
    assert params["q"] == "[0.1,0.2]"


def test_count_embeddings():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = SimpleNamespace(n=42)
    assert embedding_repo.count_embeddings(conn, FAKE_USER) == 42


# ──────────────────────────────────────────────────────────────────────────
#  Indexer batching loop
# ──────────────────────────────────────────────────────────────────────────
@patch("pipeline.rag_indexer.embedding_repo")
@patch("pipeline.rag_indexer.embeddings")
@patch("pipeline.rag_indexer.get_conn")
def test_index_user_batches_until_drained(mock_conn, mock_emb, mock_repo):
    mock_conn.return_value.__enter__.return_value = object()
    # First fetch returns a full batch, second returns a partial → loop stops.
    full = [
        {"id": f"t{i}", "date": dt.date(2026, 1, 1), "description": "X",
         "category": "C", "transaction_type": "debit", "amount": 1}
        for i in range(2)
    ]
    partial = [full[0]]
    mock_repo.get_unembedded.side_effect = [full, partial]
    mock_emb.embed_documents.side_effect = lambda docs: [[0.0]] * len(docs)
    mock_repo.upsert_embeddings.side_effect = lambda c, u, items: len(items)

    result = rag_indexer.index_user(FAKE_USER, batch_size=2)

    assert result == {"indexed": 3}
    assert mock_repo.get_unembedded.call_count == 2
    assert mock_emb.embed_documents.call_count == 2


@patch("pipeline.rag_indexer.embedding_repo")
@patch("pipeline.rag_indexer.embeddings")
@patch("pipeline.rag_indexer.get_conn")
def test_index_user_empty_noop(mock_conn, mock_emb, mock_repo):
    mock_conn.return_value.__enter__.return_value = object()
    mock_repo.get_unembedded.return_value = []
    result = rag_indexer.index_user(FAKE_USER)
    assert result == {"indexed": 0}
    mock_emb.embed_documents.assert_not_called()


def test_index_new_for_user_noop_when_disabled():
    with patch("pipeline.rag_indexer.embeddings") as mock_emb, \
         patch("pipeline.rag_indexer.index_user") as mock_index:
        mock_emb.is_enabled.return_value = False
        rag_indexer.index_new_for_user(FAKE_USER)
        mock_index.assert_not_called()


def test_index_new_for_user_swallows_errors():
    with patch("pipeline.rag_indexer.embeddings") as mock_emb, \
         patch("pipeline.rag_indexer.index_user", side_effect=RuntimeError("voyage down")):
        mock_emb.is_enabled.return_value = True
        # Must not raise — write path stays unbroken.
        rag_indexer.index_new_for_user(FAKE_USER)


# ──────────────────────────────────────────────────────────────────────────
#  llm_analyst context assembly
# ──────────────────────────────────────────────────────────────────────────
import pandas as pd  # noqa: E402

from pipeline import llm_analyst  # noqa: E402


def _empty_gold():
    """Patch transaction_repo getters to return empty frames so only RAG matters."""
    return {
        "get_monthly_totals": pd.DataFrame(),
        "get_category_totals": pd.DataFrame(),
        "get_top_merchants": pd.DataFrame(),
        "get_monthly_summary": pd.DataFrame(),
    }


@patch("pipeline.llm_analyst.embedding_repo")
@patch("pipeline.llm_analyst.embeddings")
@patch("pipeline.llm_analyst.transaction_repo")
@patch("pipeline.llm_analyst.get_conn")
def test_build_context_appends_relevant_transactions(mock_conn, mock_tr, mock_emb, mock_erepo):
    mock_conn.return_value.__enter__.return_value = object()
    for name, df in _empty_gold().items():
        getattr(mock_tr, name).return_value = df
    mock_emb.is_enabled.return_value = True
    mock_emb.embed_query.return_value = [0.1, 0.2]
    mock_erepo.search_similar.return_value = [
        {"content": "2026-03-14 | GYM | Health | debit | 30.00", "score": 0.9},
    ]
    ctx = llm_analyst._build_context(FAKE_USER, query="that gym charge")
    assert "Relevant Transactions" in ctx
    assert "GYM" in ctx


@patch("pipeline.llm_analyst.embedding_repo")
@patch("pipeline.llm_analyst.embeddings")
@patch("pipeline.llm_analyst.transaction_repo")
@patch("pipeline.llm_analyst.get_conn")
def test_build_context_no_rag_when_disabled(mock_conn, mock_tr, mock_emb, mock_erepo):
    mock_conn.return_value.__enter__.return_value = object()
    for name, df in _empty_gold().items():
        getattr(mock_tr, name).return_value = df
    mock_emb.is_enabled.return_value = False
    ctx = llm_analyst._build_context(FAKE_USER, query="anything")
    assert "Relevant Transactions" not in ctx
    mock_erepo.search_similar.assert_not_called()


@patch("pipeline.llm_analyst.embedding_repo")
@patch("pipeline.llm_analyst.embeddings")
@patch("pipeline.llm_analyst.transaction_repo")
@patch("pipeline.llm_analyst.get_conn")
def test_build_context_rag_failure_degrades(mock_conn, mock_tr, mock_emb, mock_erepo):
    mock_conn.return_value.__enter__.return_value = object()
    for name, df in _empty_gold().items():
        getattr(mock_tr, name).return_value = df
    mock_emb.is_enabled.return_value = True
    mock_emb.embed_query.side_effect = RuntimeError("voyage down")
    # Must not raise; just no RAG section.
    ctx = llm_analyst._build_context(FAKE_USER, query="x")
    assert "Relevant Transactions" not in ctx


# ──────────────────────────────────────────────────────────────────────────
#  POST /ai/reindex
# ──────────────────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.ai.embedding_repo.count_embeddings", return_value=120)
@patch("api.routes.ai.rag_indexer.index_user", return_value={"indexed": 120})
@patch("api.routes.ai.embeddings.is_enabled", return_value=True)
@patch("api.routes.ai.get_conn")
def test_reindex_happy_path(mock_conn, mock_enabled, mock_index, mock_count, client):
    mock_conn.return_value.__enter__.return_value = object()
    r = client.post("/ai/reindex")
    assert r.status_code == 200
    body = r.json()
    assert body == {"enabled": True, "indexed": 120, "total": 120}


@patch("api.routes.ai.embeddings.is_enabled", return_value=False)
def test_reindex_disabled_returns_503(mock_enabled, client):
    r = client.post("/ai/reindex")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "rag_disabled"


def test_reindex_requires_auth():
    assert TestClient(app).post("/ai/reindex").status_code == 401
