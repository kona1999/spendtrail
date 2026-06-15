-- Migration 026: budget rollover (I011)
-- Adds opt-in rollover mechanics to the budgets table.
-- rollover_enabled: user can toggle per-category
-- rollover_amount:  carry-forward computed by apply_rollover() (positive = credit,
--                  negative = overspent, so effective budget = monthly_limit + rollover_amount)

ALTER TABLE budgets
    ADD COLUMN IF NOT EXISTS rollover_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS rollover_amount  NUMERIC(12, 2) NOT NULL DEFAULT 0;

INSERT INTO schema_migrations (version) VALUES ('026_budget_rollover')
    ON CONFLICT DO NOTHING;
