-- Migration 003: Accounts table (manual balance tracking)
-- T015 — distinct from card_accounts (002), which holds credit-card statement
-- snapshots. This table is for any account type (checking/savings/credit/other)
-- and stores user-maintained current balances.

CREATE TABLE IF NOT EXISTS accounts (
    id                  UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bank                TEXT            NOT NULL,         -- e.g. 'bofa', 'amex', 'chase'
    account_type        VARCHAR(15)     NOT NULL DEFAULT 'checking',
    last4               VARCHAR(4),                       -- last 4 digits of account number (optional)
    nickname            TEXT,                             -- user-set friendly name
    current_balance     NUMERIC(14,2)   NOT NULL DEFAULT 0,
    balance_updated_at  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT accounts_type_check CHECK (
        account_type IN ('checking', 'savings', 'credit_card', 'investment', 'other')
    ),
    CONSTRAINT accounts_last4_format CHECK (last4 IS NULL OR last4 ~ '^[0-9]{4}$'),
    CONSTRAINT accounts_unique_user_bank_last4 UNIQUE (user_id, bank, last4)
);

CREATE INDEX IF NOT EXISTS accounts_user_idx ON accounts (user_id);

ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;

CREATE POLICY accounts_user_isolation ON accounts
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('003_accounts')
    ON CONFLICT DO NOTHING;
