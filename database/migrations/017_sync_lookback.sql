-- Migration 017: per-connection history-depth cap (P009)
--
-- sync_lookback_days bounds how far back a connector's FIRST sync pulls
-- transactions. Plaid's transactions/sync can return years of history on the
-- initial call; holding more than the dashboard uses is unnecessary data
-- exposure (GDPR storage-limitation). The connector filters its first backfill
-- to `today - sync_lookback_days`; subsequent (cursor-based) syncs are
-- incremental and unaffected.
--
-- Convention: 90 (default) / 180 / 365 days, or 0 = "All" (no cap). Only
-- backfilling connectors (Plaid) honor it; balance-only connectors ignore it.

ALTER TABLE connections
    ADD COLUMN IF NOT EXISTS sync_lookback_days INT NOT NULL DEFAULT 90;

INSERT INTO schema_migrations (version) VALUES ('017_sync_lookback')
    ON CONFLICT DO NOTHING;
