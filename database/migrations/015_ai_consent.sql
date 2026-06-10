-- Migration 015: track per-user AI data-sharing consent (P001).
--
-- Before a user's financial data is sent to Anthropic's Claude API or
-- Voyage AI for embeddings, they must explicitly acknowledge the disclosure.
-- The timestamp is the audit trail — NULL means never consented.
-- The column is set once by POST /ai/consent and cleared only on account
-- deletion (cascades via the users row delete).

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS ai_consent_at TIMESTAMPTZ DEFAULT NULL;

INSERT INTO schema_migrations (version) VALUES ('015_ai_consent')
    ON CONFLICT DO NOTHING;
