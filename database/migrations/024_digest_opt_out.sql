-- I007: weekly AI digest opt-out flag per user
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS digest_enabled BOOLEAN NOT NULL DEFAULT true;
