-- Migration 005: Subscriptions and recurring bills (T019)
-- User-maintained list of confirmed recurring expenses. Coexists with the
-- auto-detection in pipeline/analytics.py:detect_recurring_expenses — that
-- one is read-only over transaction history, this one is the persistent
-- ledger the user actually manages.

CREATE TABLE IF NOT EXISTS subscriptions (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT            NOT NULL,                -- "Netflix", "Spotify Family"…
    merchant        TEXT,                                    -- billing descriptor on statements
    amount          NUMERIC(12,2)   NOT NULL DEFAULT 0,
    billing_cycle   VARCHAR(10)     NOT NULL DEFAULT 'monthly',
    next_due_date   DATE,
    category        TEXT,                                    -- Food / Entertainment / Utilities…
    status          VARCHAR(10)     NOT NULL DEFAULT 'active',
    notes           TEXT,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ     NOT NULL DEFAULT now(),

    CONSTRAINT subscriptions_cycle_check CHECK (
        billing_cycle IN ('weekly', 'monthly', 'quarterly', 'yearly')
    ),
    CONSTRAINT subscriptions_status_check CHECK (
        status IN ('active', 'paused', 'cancelled')
    ),
    CONSTRAINT subscriptions_amount_nonneg CHECK (amount >= 0)
);

CREATE INDEX IF NOT EXISTS subscriptions_user_status_idx
    ON subscriptions (user_id, status, next_due_date);

ALTER TABLE subscriptions ENABLE ROW LEVEL SECURITY;

CREATE POLICY subscriptions_user_isolation ON subscriptions
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('005_subscriptions')
    ON CONFLICT DO NOTHING;
