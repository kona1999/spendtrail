-- Migration 019: append-only audit log (P011)
--
-- An immutable record of sensitive data access for the GDPR accountability
-- principle (Art. 5(2)): logins, data exports, AI queries, connection link/
-- unlink, and statement upload/delete. Metadata is a small JSONB blob — it
-- NEVER contains transaction descriptions, amounts, AI prompt/reply text, or
-- credentials (only counts, ids, provider names, ip).
--
-- Append-only: the runtime role (spendtrail_app_rt, migration 008) gets
-- SELECT+INSERT but NOT UPDATE/DELETE, so a compromised app cannot rewrite or
-- erase history. The FK ON DELETE CASCADE from users still purges a user's rows
-- on account deletion (T011) — cascade runs as the constraint owner, not the
-- runtime role, so REVOKE DELETE doesn't block it.

CREATE TABLE IF NOT EXISTS audit_events (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type  TEXT         NOT NULL,
    metadata    JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_events_user_created_idx
    ON audit_events (user_id, created_at DESC);

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY audit_events_user_isolation ON audit_events
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- Append-only enforcement. Migration 008's ALTER DEFAULT PRIVILEGES auto-grants
-- all DML on new tables to the runtime role, so we revoke the mutating ones.
REVOKE UPDATE, DELETE ON audit_events FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'spendtrail_app_rt') THEN
        REVOKE UPDATE, DELETE ON audit_events FROM spendtrail_app_rt;
        GRANT SELECT, INSERT ON audit_events TO spendtrail_app_rt;
    END IF;
END $$;

INSERT INTO schema_migrations (version) VALUES ('019_audit_events')
    ON CONFLICT DO NOTHING;
