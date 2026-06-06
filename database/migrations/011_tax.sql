-- Migration 011: tax-deductible tagging (T021)
-- Adds opt-in tax flags to transactions so users can build a year-end report.
-- tax_category: one of the predefined strings enforced by the app (not a DB CHECK
-- so future categories don't require a migration).

ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS tax_deductible BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS tax_category   TEXT;

-- Fast lookup for year-end report queries.
CREATE INDEX IF NOT EXISTS transactions_tax_idx
    ON transactions (user_id, tax_deductible, date)
    WHERE tax_deductible = TRUE;

INSERT INTO schema_migrations (version) VALUES ('011_tax')
    ON CONFLICT DO NOTHING;
