-- Migration 020: new-device / new-location login detection (P016)
--
-- Track the IP and timestamp of the user's last sign-in so the login hook can
-- spot a sign-in from a new IP after a quiet period and send a "new login
-- detected" alert email. Only the most recent IP is kept (a single TEXT column,
-- not a history) — minimal data for the smallest useful signal.
--
-- Both columns are nullable: NULL last_known_ip = no baseline yet (first login),
-- so the first sign-in only seeds the baseline and never alerts.

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS last_known_ip TEXT,
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ;

INSERT INTO schema_migrations (version) VALUES ('020_login_security')
    ON CONFLICT DO NOTHING;
