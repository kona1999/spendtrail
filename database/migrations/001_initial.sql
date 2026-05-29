-- SpendTrail — PostgreSQL Schema
-- Replaces all file-based storage (JSON, CSV, YAML).
-- Run as spendtrail_migrate role.

-- ------------------------------------------------------------------ --
--  MIGRATION TRACKING                                                  --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT        PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ --
--  USERS                                                               --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS users (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email            TEXT        NOT NULL,
    mobile_encrypted TEXT,
    first_name       TEXT        NOT NULL,
    last_name        TEXT        NOT NULL,
    currency         VARCHAR(3)  NOT NULL DEFAULT 'USD',
    password_hash    TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_email_unique UNIQUE (email)
);

-- ------------------------------------------------------------------ --
--  LOGIN ATTEMPTS (brute-force protection)                             --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS login_attempts (
    identifier    TEXT        PRIMARY KEY,
    attempt_count INT         NOT NULL DEFAULT 0,
    last_attempt  TIMESTAMPTZ,
    locked_until  TIMESTAMPTZ
);

-- ------------------------------------------------------------------ --
--  SESSIONS                                                            --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS sessions (
    token          TEXT        PRIMARY KEY,
    user_id        UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_snapshot  JSONB       NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at     TIMESTAMPTZ NOT NULL,
    last_active    TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON sessions (expires_at);

-- ------------------------------------------------------------------ --
--  UPLOADS (statement manifest)                                        --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS uploads (
    id                UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bank              TEXT        NOT NULL,
    statement_month   VARCHAR(7)  NOT NULL,
    silver_filename   TEXT,
    azure_bronze_blob TEXT,
    azure_silver_blob TEXT,
    transaction_count INT         NOT NULL DEFAULT 0,
    uploaded_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    use_azure         BOOLEAN     NOT NULL DEFAULT false,
    CONSTRAINT uploads_unique_statement UNIQUE (user_id, bank, statement_month)
);

ALTER TABLE uploads ENABLE ROW LEVEL SECURITY;
CREATE POLICY uploads_user_isolation ON uploads
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- ------------------------------------------------------------------ --
--  TRANSACTIONS (Silver + Gold columns merged)                         --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS transactions (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    statement_id     UUID         REFERENCES uploads(id) ON DELETE CASCADE,
    date             DATE         NOT NULL,
    description      TEXT         NOT NULL,
    amount           NUMERIC(12,2) NOT NULL,
    transaction_type VARCHAR(6)   NOT NULL,
    source           TEXT         NOT NULL DEFAULT 'bank',
    year             SMALLINT     NOT NULL,
    month            SMALLINT     NOT NULL,
    month_name       VARCHAR(12),
    week             SMALLINT,
    year_month       VARCHAR(7)   NOT NULL,
    category         TEXT,
    sub_category     TEXT,
    category_type    VARCHAR(10),
    payment_mode     TEXT,
    dedup_hash       VARCHAR(32)  NOT NULL,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT transactions_amount_positive   CHECK (amount > 0),
    CONSTRAINT transactions_type_check        CHECK (transaction_type IN ('debit', 'credit')),
    CONSTRAINT transactions_category_type_check CHECK (category_type IN ('income', 'expense', 'movement')),
    CONSTRAINT transactions_dedup             UNIQUE (user_id, dedup_hash)
);

CREATE INDEX IF NOT EXISTS transactions_user_month_idx  ON transactions (user_id, year_month);
CREATE INDEX IF NOT EXISTS transactions_user_cat_idx    ON transactions (user_id, category);
CREATE INDEX IF NOT EXISTS transactions_user_desc_idx   ON transactions (user_id, description);
CREATE INDEX IF NOT EXISTS transactions_statement_idx   ON transactions (statement_id);

ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
CREATE POLICY transactions_user_isolation ON transactions
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- ------------------------------------------------------------------ --
--  SAVINGS GOALS                                                       --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS savings_goals (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    goal_type         VARCHAR(20)  NOT NULL DEFAULT 'spending_cap',
    name              TEXT,
    category          TEXT         NOT NULL,
    amount            NUMERIC(12,2) NOT NULL,
    timeframe_months  SMALLINT     NOT NULL,
    timeframe_label   TEXT         NOT NULL,
    start_date        DATE         NOT NULL,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT savings_goals_amount_positive CHECK (amount > 0)
);

ALTER TABLE savings_goals ENABLE ROW LEVEL SECURITY;
CREATE POLICY savings_goals_user_isolation ON savings_goals
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- ------------------------------------------------------------------ --
--  BUDGETS (per-user — replaces shared config/budgets.yaml)            --
-- ------------------------------------------------------------------ --
CREATE TABLE IF NOT EXISTS budgets (
    id            UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID          NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category      TEXT          NOT NULL,
    monthly_limit NUMERIC(12,2) NOT NULL DEFAULT 0,
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT budgets_unique_user_category UNIQUE (user_id, category)
);

ALTER TABLE budgets ENABLE ROW LEVEL SECURITY;
CREATE POLICY budgets_user_isolation ON budgets
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- ------------------------------------------------------------------ --
--  MATERIALIZED VIEWS (Gold layer)                                     --
-- ------------------------------------------------------------------ --

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_monthly_summary AS
SELECT user_id, year_month, category, sub_category,
       SUM(amount) AS total_spend
FROM transactions
WHERE category_type = 'expense'
GROUP BY user_id, year_month, category, sub_category
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_monthly_summary_uidx
    ON mv_monthly_summary (user_id, year_month, category, sub_category);


CREATE MATERIALIZED VIEW IF NOT EXISTS mv_category_totals AS
SELECT user_id, category,
       SUM(amount) AS total_spend
FROM transactions
WHERE category_type = 'expense'
GROUP BY user_id, category
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_category_totals_uidx
    ON mv_category_totals (user_id, category);


CREATE MATERIALIZED VIEW IF NOT EXISTS mv_top_merchants AS
SELECT user_id, description,
       SUM(amount)  AS total_spend,
       COUNT(*)     AS transaction_count,
       RANK() OVER (PARTITION BY user_id ORDER BY SUM(amount) DESC) AS rnk
FROM transactions
WHERE category_type = 'expense'
GROUP BY user_id, description
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_top_merchants_uidx
    ON mv_top_merchants (user_id, description);


CREATE MATERIALIZED VIEW IF NOT EXISTS mv_monthly_totals AS
SELECT user_id, year_month,
       SUM(amount) FILTER (WHERE transaction_type = 'debit')  AS debit,
       SUM(amount) FILTER (WHERE transaction_type = 'credit') AS credit,
       SUM(amount) FILTER (WHERE category_type    = 'income') AS income
FROM transactions
GROUP BY user_id, year_month
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_monthly_totals_uidx
    ON mv_monthly_totals (user_id, year_month);


CREATE MATERIALIZED VIEW IF NOT EXISTS mv_income_summary AS
SELECT user_id, year_month, category,
       SUM(amount) AS total_income
FROM transactions
WHERE category_type = 'income'
GROUP BY user_id, year_month, category
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_income_summary_uidx
    ON mv_income_summary (user_id, year_month, category);


-- ------------------------------------------------------------------ --
--  ROLES AND GRANTS                                                    --
-- ------------------------------------------------------------------ --
-- Run these after creating the roles in Azure:
--
--   CREATE ROLE spendtrail_app  WITH LOGIN PASSWORD '...';
--   CREATE ROLE spendtrail_migrate WITH LOGIN PASSWORD '...' CREATEROLE;
--   GRANT spendtrail_migrate TO spendtrail_app;
--
--   GRANT CONNECT ON DATABASE spendtrail TO spendtrail_app;
--   GRANT USAGE ON SCHEMA public TO spendtrail_app;
--   GRANT SELECT, INSERT, UPDATE, DELETE
--       ON ALL TABLES IN SCHEMA public TO spendtrail_app;
--   GRANT SELECT ON mv_monthly_summary, mv_category_totals,
--       mv_top_merchants, mv_monthly_totals, mv_income_summary
--       TO spendtrail_app;

INSERT INTO schema_migrations (version) VALUES ('001_initial')
    ON CONFLICT DO NOTHING;

-- ------------------------------------------------------------------ --
--  SUPABASE AUTH MIGRATION (added after initial schema)               --
-- ------------------------------------------------------------------ --
-- Stores the Supabase Auth UUID alongside the internal PK.
-- Existing users keep their original id (PK unchanged, FK chains intact).
-- New users get id = supabase_id = Supabase UUID.
ALTER TABLE users ADD COLUMN IF NOT EXISTS supabase_id UUID UNIQUE;
