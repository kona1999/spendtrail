-- Migration 007: RAG with pgvector (T035)
-- Adds semantic retrieval over individual transactions. Each transaction gets one
-- embedding stored in transaction_embeddings; at chat time the user's question is
-- embedded and the nearest transactions are retrieved (RLS-scoped) to ground the
-- LLM answer. Embeddings are produced by Voyage AI (voyage-3.5-lite, 1024-dim) in
-- application code (pipeline/embeddings.py) — this table is just the vector store.
--
-- Azure note: the `vector` extension must be allow-listed in the
-- `azure.extensions` server parameter on the Flexible Server BEFORE this runs.
-- See docs/RAG_PGVECTOR.md.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS transaction_embeddings (
    transaction_id  UUID         PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
    user_id         UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content         TEXT         NOT NULL,
    embedding       vector(1024) NOT NULL,
    model           TEXT         NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Find-unembedded join filters on user_id; keep it indexed.
CREATE INDEX IF NOT EXISTS transaction_embeddings_user_idx
    ON transaction_embeddings (user_id);

-- Approximate nearest-neighbour search by cosine distance (the <=> operator).
-- HNSW can be built on an empty table (unlike ivfflat, which needs data first).
CREATE INDEX IF NOT EXISTS transaction_embeddings_hnsw_idx
    ON transaction_embeddings USING hnsw (embedding vector_cosine_ops);

ALTER TABLE transaction_embeddings ENABLE ROW LEVEL SECURITY;

CREATE POLICY transaction_embeddings_user_isolation ON transaction_embeddings
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('007_pgvector')
    ON CONFLICT DO NOTHING;
