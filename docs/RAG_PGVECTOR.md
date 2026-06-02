# RAG with pgvector (T035)

Semantic retrieval over individual transactions, so the **Ask AI** chat can answer
specific questions ("what was that gym charge in February?", "how much at Starbucks?")
that the aggregate-only context can't.

## How it works

1. **Index** — every transaction is turned into a one-line document
   (`date | description | category | type | amount`), embedded with Voyage AI, and
   stored in `transaction_embeddings.embedding` (a `vector(1024)` column).
2. **Retrieve** — at chat time the user's question is embedded and the nearest
   transactions (cosine distance, `<=>`) are fetched, RLS-scoped to that user.
3. **Augment** — the retrieved lines are appended to the LLM context under
   *"Relevant Transactions"*, alongside the existing aggregate summaries.

Code:
- `pipeline/embeddings.py` — Voyage client wrapper (`voyage-3.5-lite`, 1024-dim).
- `database/repos/embedding_repo.py` — the pgvector store (upsert / search / count).
- `pipeline/rag_indexer.py` — batched indexing + the best-effort write-path hook.
- `pipeline/llm_analyst.py` — `_build_context(..., query=...)` adds the RAG section.
- `database/migrations/007_pgvector.sql` — extension, table, HNSW index, RLS.

## Graceful no-op

The whole feature is gated on `embeddings.is_enabled()`. When `VOYAGE_API_KEY` is unset
(or `RAG_ENABLED=false`), indexing and retrieval are skipped and chat falls back to the
aggregate-only context exactly as before — same pattern as Sentry. Retrieval is also
wrapped in try/except, so a Voyage outage degrades gracefully rather than failing a chat.

## Environment variables

| Var | Default | Purpose |
|-----|---------|---------|
| `VOYAGE_API_KEY` | _(unset)_ | Enables RAG. Get one at voyageai.com. |
| `RAG_ENABLED` | `true` | Set `false` to disable even when a key is present. |
| `RAG_TOP_K` | `12` | How many transactions to retrieve per question. |

## Cost

`voyage-3.5-lite` is ~$0.02 / 1M tokens. A transaction document is ~15 tokens, so
indexing 10,000 transactions ≈ 150K tokens ≈ **$0.003**. Indexing is incremental —
only not-yet-embedded rows are processed on each upload. Retrieval embeds one short
query per chat. Negligible next to the Claude generation cost (tracked by T036).

## Azure deploy steps (one-time)

pgvector must be allow-listed before the migration runs:

1. **Allow-list the extension** — Azure Portal → your Postgres Flexible Server →
   *Server parameters* → `azure.extensions` → add **`VECTOR`** → Save (or via CLI:
   `az postgres flexible-server parameter set -g <rg> -s <server> -n azure.extensions -v VECTOR`).
2. **Run the migration** — `python -m database.migrate` (applies `007_pgvector`,
   which runs `CREATE EXTENSION IF NOT EXISTS vector`).
3. **Set secrets** — add `VOYAGE_API_KEY` (and optionally `RAG_TOP_K`) to the App
   Service *Application Settings*.
4. **Backfill existing data** — `POST /ai/reindex` (authenticated) embeds all of a
   user's pre-existing transactions. Idempotent. Also available as a CLI:
   `python -m pipeline.rag_indexer <user_id>`.

## CI

`.github/workflows/test.yml` uses the `pgvector/pgvector:pg16` service image (a drop-in
superset of `postgres:16`) so the migrate step's `CREATE EXTENSION vector` succeeds. The
unit tests themselves mock the DB and Voyage — no live calls.
