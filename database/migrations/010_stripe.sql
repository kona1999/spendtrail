-- Migration 010: Stripe billing (T038)
-- Adds Stripe customer + subscription tracking to users.
-- The webhook handler (api/routes/billing.py) writes these columns and flips
-- users.plan accordingly.

ALTER TABLE users ADD COLUMN IF NOT EXISTS stripe_customer_id    TEXT UNIQUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS stripe_subscription_id TEXT UNIQUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_status   TEXT;

INSERT INTO schema_migrations (version) VALUES ('010_stripe')
    ON CONFLICT DO NOTHING;
