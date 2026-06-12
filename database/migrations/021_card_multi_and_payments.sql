-- Migration 021: Multi-card-per-bank support + payment recording
--
-- 1. Drop the (user_id, bank) unique constraint so a user can have two Amex cards.
-- 2. Replace it with a functional unique index on (user_id, bank, COALESCE(nickname, ''))
--    — same bank + no nickname still resolves to one "default" slot (backward-compatible).
-- 3. Add amount_paid + payment_recorded_at to track in-app payment entries.

ALTER TABLE card_accounts DROP CONSTRAINT IF EXISTS card_accounts_unique;

ALTER TABLE card_accounts
    ADD COLUMN IF NOT EXISTS amount_paid        NUMERIC(12,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS payment_recorded_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS card_accounts_bank_nick_idx
    ON card_accounts (user_id, bank, COALESCE(nickname, ''));

INSERT INTO schema_migrations (version) VALUES ('021_card_multi_and_payments')
    ON CONFLICT DO NOTHING;
