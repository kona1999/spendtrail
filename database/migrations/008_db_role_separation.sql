-- Migration 008: DB role separation — make base-table RLS a genuine 2nd layer (T041 follow-up)
--
-- BACKGROUND
--   The live app connected as `spendtrail_app`, which (audited 2026-06-02) has
--   rolbypassrls=true AND owns every base table + matview. RLS was therefore a
--   complete no-op in production: isolation rested solely on the explicit
--   `WHERE user_id = current_setting('app.user_id')::uuid` filters added in T041.
--
--   Base-table RLS can only become a real second layer if the app's runtime
--   connection is a role that does NOT bypass RLS and does NOT own the tables.
--   But matview REFRESH must see ALL users' rows (it GROUPs BY user_id), so the
--   refresh has to run under a privileged path. We split the two:
--
--     spendtrail_app      -- PRIVILEGED owner/migrate role (unchanged): owns the
--                            tables + matviews, runs migrations, and owns the
--                            SECURITY DEFINER refresh function below.
--     spendtrail_app_rt   -- NEW least-privilege RUNTIME role: NOBYPASSRLS, owns
--                            nothing, subject to RLS. The live app connects as
--                            this role. It refreshes Gold only via the function.
--
--   This migration is run by the owner role (AZURE_POSTGRES_MIGRATE_URL, falling
--   back to AZURE_POSTGRES_URL). See docs/DB_ROLES.md for the production cutover.

-- ------------------------------------------------------------------ --
--  1. SECURITY DEFINER refresh function                                --
-- ------------------------------------------------------------------ --
-- Runs as its OWNER (the migrating/owner role), which owns the matviews and
-- bypasses RLS on `transactions` — so REFRESH sees all users' rows. The runtime
-- role gets EXECUTE on this and nothing else refresh-related.
--
-- NOTE: plain REFRESH (not CONCURRENTLY) — CONCURRENTLY is illegal inside a
-- function/transaction. This trades a brief ACCESS EXCLUSIVE lock per matview
-- during refresh for the ability to run the refresh as a low-priv caller.
CREATE OR REPLACE FUNCTION refresh_gold_views() RETURNS void
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = public
AS $$
BEGIN
    REFRESH MATERIALIZED VIEW mv_monthly_summary;
    REFRESH MATERIALIZED VIEW mv_category_totals;
    REFRESH MATERIALIZED VIEW mv_top_merchants;
    REFRESH MATERIALIZED VIEW mv_monthly_totals;
    REFRESH MATERIALIZED VIEW mv_income_summary;
END;
$$;

-- A SECURITY DEFINER function is EXECUTE-able by PUBLIC by default — lock it down
-- so only roles we explicitly grant can refresh.
REVOKE ALL ON FUNCTION refresh_gold_views() FROM PUBLIC;

-- ------------------------------------------------------------------ --
--  2. Least-privilege runtime role                                     --
-- ------------------------------------------------------------------ --
-- Created NOLOGIN / no password here so this migration is secret-free and safe
-- to commit + run in CI. The production cutover enables LOGIN with a password
-- out-of-band (ALTER ROLE ... LOGIN PASSWORD ...); see docs/DB_ROLES.md.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'spendtrail_app_rt') THEN
        CREATE ROLE spendtrail_app_rt
            NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
END $$;

-- ------------------------------------------------------------------ --
--  3. Grants for the runtime role                                      --
-- ------------------------------------------------------------------ --
GRANT USAGE ON SCHEMA public TO spendtrail_app_rt;
-- DML on base tables (RLS scopes the user-owned ones); SELECT on matviews.
-- "ALL TABLES" includes views/matviews — the write grants on matviews are inert.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO spendtrail_app_rt;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO spendtrail_app_rt;
-- Gold refresh is allowed ONLY through the SECURITY DEFINER function.
GRANT EXECUTE ON FUNCTION refresh_gold_views() TO spendtrail_app_rt;

-- Cover objects created by future migrations (applies for the migrating role).
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO spendtrail_app_rt;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO spendtrail_app_rt;

INSERT INTO schema_migrations (version) VALUES ('008_db_role_separation')
    ON CONFLICT DO NOTHING;
