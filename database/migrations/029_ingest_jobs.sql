-- Async ingestion (Phase 1): job ledger for the RQ-backed ingest worker.
--
-- When INGEST_ASYNC is on, POST /ingest stages the raw upload, inserts one
-- ingest_jobs row (status='queued'), and enqueues process_ingest_job(job_id).
-- The worker advances status queued → running → done/error and records the
-- result so the frontend can poll GET /ingest/jobs/{id}.
--
-- RLS + grants follow the 025_transaction_splits.sql pattern. Migration 008's
-- ALTER DEFAULT PRIVILEGES already grants the runtime role SELECT/INSERT/UPDATE
-- on tables created by later migrations, so no explicit GRANT is needed here.

CREATE TABLE IF NOT EXISTS ingest_jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status              TEXT NOT NULL DEFAULT 'queued'
                            CHECK (status IN ('queued', 'running', 'done', 'error')),
    storage             TEXT NOT NULL DEFAULT 'local',   -- 'azure' | 'local'
    source_path         TEXT NOT NULL,                   -- blob path or local temp path
    original_filename   TEXT NOT NULL DEFAULT '',
    overwrite           BOOLEAN NOT NULL DEFAULT FALSE,
    use_azure           BOOLEAN NOT NULL DEFAULT TRUE,
    bank                TEXT,
    statement_month     TEXT,
    transactions_count  INTEGER,
    duplicate           JSONB,
    error               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE ingest_jobs ENABLE ROW LEVEL SECURITY;

CREATE POLICY ingest_jobs_rls ON ingest_jobs
    USING (user_id = current_setting('app.user_id', true)::uuid);

CREATE INDEX IF NOT EXISTS ingest_jobs_user_created
    ON ingest_jobs (user_id, created_at DESC);
