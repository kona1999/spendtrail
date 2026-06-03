-- Migration 009: freemium plan tiers (T037)
-- Adds a per-user plan. Free is the default; Pro unlocks Ask AI, unlimited bank
-- uploads, and exports. Enforcement lives in application code (core/plans.py);
-- this column is the source of truth for "which tier is this user on". T038
-- (Stripe) will flip it via webhook and add customer/subscription columns.

ALTER TABLE users ADD COLUMN IF NOT EXISTS plan TEXT NOT NULL DEFAULT 'free';
ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_updated_at TIMESTAMPTZ;

DO $$ BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_constraint WHERE conname = 'users_plan_check'
    ) THEN
        ALTER TABLE users ADD CONSTRAINT users_plan_check CHECK (plan IN ('free', 'pro'));
    END IF;
END $$;

INSERT INTO schema_migrations (version) VALUES ('009_plans')
    ON CONFLICT DO NOTHING;
