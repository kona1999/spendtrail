-- Migration 006: AI usage tracking and cost controls (T036)
-- One row per /ai/chat call. Records token counts and the computed USD cost so
-- per-user monthly usage can be aggregated for budget enforcement and billing.
-- The monthly cap itself is enforced in application code (api/routes/ai.py),
-- read from AI_MONTHLY_TOKEN_CAP — this table is the source of truth for "how
-- much has this user spent this month".

CREATE TABLE IF NOT EXISTS ai_usage (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model           TEXT            NOT NULL,
    input_tokens    INTEGER         NOT NULL DEFAULT 0,
    output_tokens   INTEGER         NOT NULL DEFAULT 0,
    cost_usd        NUMERIC(12,6)   NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),

    CONSTRAINT ai_usage_tokens_nonneg CHECK (
        input_tokens >= 0 AND output_tokens >= 0
    ),
    CONSTRAINT ai_usage_cost_nonneg CHECK (cost_usd >= 0)
);

-- Hot path is "sum this user's usage for the current month", so index on
-- (user_id, created_at).
CREATE INDEX IF NOT EXISTS ai_usage_user_created_idx
    ON ai_usage (user_id, created_at);

ALTER TABLE ai_usage ENABLE ROW LEVEL SECURITY;

CREATE POLICY ai_usage_user_isolation ON ai_usage
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('006_ai_usage')
    ON CONFLICT DO NOTHING;
