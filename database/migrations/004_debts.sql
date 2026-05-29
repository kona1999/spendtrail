-- Migration 004: Debts and EMI tracking (T017)
-- Stores user-maintained debts (home loans, car loans, personal loans, credit
-- card debt, student loans) with per-debt EMI amount and current outstanding
-- balance. Independent from accounts (003) — accounts are positive balances,
-- debts are obligations.

CREATE TABLE IF NOT EXISTS debts (
    id                  UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name                TEXT            NOT NULL,
    debt_type           VARCHAR(15)     NOT NULL DEFAULT 'personal',
    lender              TEXT,
    principal_amount    NUMERIC(14,2)   NOT NULL DEFAULT 0,    -- original loan amount
    current_balance     NUMERIC(14,2)   NOT NULL DEFAULT 0,    -- outstanding right now
    interest_rate_pct   NUMERIC(6,3)    NOT NULL DEFAULT 0,    -- annual %, e.g. 8.250
    emi_amount          NUMERIC(12,2)   NOT NULL DEFAULT 0,    -- monthly installment
    emi_due_day         SMALLINT,                              -- day of month (1-28)
    start_date          DATE,
    tenure_months       SMALLINT,                              -- original loan tenure
    notes               TEXT,
    balance_updated_at  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT now(),

    CONSTRAINT debts_type_check CHECK (
        debt_type IN ('home', 'car', 'personal', 'credit_card', 'student', 'other')
    ),
    CONSTRAINT debts_due_day_range  CHECK (emi_due_day IS NULL OR (emi_due_day BETWEEN 1 AND 28)),
    CONSTRAINT debts_principal_nonneg CHECK (principal_amount >= 0),
    CONSTRAINT debts_balance_nonneg   CHECK (current_balance  >= 0),
    CONSTRAINT debts_rate_nonneg      CHECK (interest_rate_pct >= 0),
    CONSTRAINT debts_emi_nonneg       CHECK (emi_amount       >= 0),
    CONSTRAINT debts_tenure_positive  CHECK (tenure_months IS NULL OR tenure_months > 0)
);

CREATE INDEX IF NOT EXISTS debts_user_idx ON debts (user_id);

ALTER TABLE debts ENABLE ROW LEVEL SECURITY;

CREATE POLICY debts_user_isolation ON debts
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('004_debts')
    ON CONFLICT DO NOTHING;
