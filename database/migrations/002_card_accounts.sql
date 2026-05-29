-- Migration 002: Credit card accounts table
-- Stores per-card latest-statement summary data for the Credit Card Hub.
-- One row per (user, bank) — overwritten on each statement upload.

CREATE TABLE IF NOT EXISTS card_accounts (
    id                  UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bank                TEXT            NOT NULL,          -- e.g. 'amex', 'discover', 'capital_one'
    nickname            TEXT,                              -- user-set friendly name (optional)
    -- Credit limit — parsed from PDF or set manually by the user
    credit_limit        NUMERIC(12,2),
    credit_limit_source VARCHAR(10)     DEFAULT 'manual',  -- 'parsed' | 'manual'
    -- Latest statement snapshot (overwritten each upload)
    statement_balance   NUMERIC(12,2),
    min_payment         NUMERIC(12,2),
    payment_due_date    DATE,
    available_credit    NUMERIC(12,2),
    statement_month     VARCHAR(7),                        -- 'YYYY-MM' of last parsed statement
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT card_accounts_unique UNIQUE (user_id, bank)
);

ALTER TABLE card_accounts ENABLE ROW LEVEL SECURITY;

CREATE POLICY card_accounts_user_isolation ON card_accounts
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('002_card_accounts')
    ON CONFLICT DO NOTHING;
