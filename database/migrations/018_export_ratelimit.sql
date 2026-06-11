-- Migration 018: data-portability export rate-limit (P010)
--
-- last_export_at records when the user last downloaded their full-account ZIP
-- export (GDPR Article 20). The /account/export endpoint refuses a second
-- export within 24h of this timestamp — building the whole archive is heavy and
-- a tight loop would be a cheap DoS / scraping vector.

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS last_export_at TIMESTAMPTZ;

INSERT INTO schema_migrations (version) VALUES ('018_export_ratelimit')
    ON CONFLICT DO NOTHING;
