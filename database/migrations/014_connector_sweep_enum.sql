-- Migration 014: fix the connector scheduled-sweep enumeration under RLS.
--
-- The runtime app role is NOBYPASSRLS (migration 008 role separation). The
-- scheduled sweep, sync_service.sync_all(), enumerates connection owners with NO
-- app.user_id set (it has no single user context) — so the RLS policy on
-- `connections` filtered it to ZERO rows, silently disabling the 6-hourly cron.
-- The per-user "Sync now" path was unaffected (it sets app.user_id).
--
-- Fix: a SECURITY DEFINER function that runs as its owner (the table owner, who
-- bypasses non-forced RLS) and returns ONLY the distinct owner user_ids — no row
-- data. The runtime role gets EXECUTE, but never BYPASSRLS. The per-user sync
-- that follows still re-enters with RLS via get_conn(user_id).

CREATE OR REPLACE FUNCTION connector_due_user_ids(p_statuses text[])
RETURNS SETOF uuid
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT DISTINCT user_id FROM connections WHERE status = ANY(p_statuses);
$$;

GRANT EXECUTE ON FUNCTION connector_due_user_ids(text[]) TO PUBLIC;

INSERT INTO schema_migrations (version) VALUES ('014_connector_sweep_enum')
    ON CONFLICT DO NOTHING;
