-- ============================================================================
-- SpendTrail — DB role / RLS posture audit (read-only)
-- Follow-up to T041. Run against the live DB to confirm the isolation posture.
--
-- Usage (needs a temporary firewall rule for your IP on spendtrail-db-1):
--   psql "$AZURE_POSTGRES_URL" -f scripts/db_role_audit.sql
--
-- All queries below are READ-ONLY and safe to run on production. The optional
-- live RLS probe at the bottom is WRITE and is commented out — run it only on a
-- throwaway DB.
-- ============================================================================

\echo '== Role attributes (does the app role bypass RLS?) =='
SELECT rolname, rolsuper, rolbypassrls, rolcanlogin
FROM pg_roles
WHERE rolname IN ('spendtrail_app', 'spendtrail_migrate')
ORDER BY rolname;

\echo ''
\echo '== Role membership (app should be a MEMBER of the owner role, for REFRESH) =='
SELECT m.rolname AS member, g.rolname AS granted_role
FROM pg_auth_members am
JOIN pg_roles m ON m.oid = am.member
JOIN pg_roles g ON g.oid = am.roleid
WHERE m.rolname IN ('spendtrail_app', 'spendtrail_migrate');

\echo ''
\echo '== Ownership + RLS flags on base tables and matviews =='
-- relrowsecurity   = RLS enabled
-- relforcerowsecurity = RLS applies even to the table owner (FORCE)
SELECT c.relname,
       c.relkind,                       -- r=table, m=materialized view
       pg_get_userbyid(c.relowner) AS owner,
       c.relrowsecurity   AS rls_enabled,
       c.relforcerowsecurity AS rls_forced
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'm')
  AND (c.relname LIKE 'mv_%' OR c.relname IN
       ('transactions','budgets','savings_goals','accounts','debts',
        'subscriptions','uploads','ai_usage','transaction_embeddings'))
ORDER BY c.relkind, c.relname;

\echo ''
\echo '== Interpretation =='
\echo 'If spendtrail_app shows rolbypassrls=t OR is treated as owner of the base'
\echo 'tables (directly or via spendtrail_migrate membership), RLS does NOT protect'
\echo 'its base-table reads — isolation then rests entirely on the explicit'
\echo 'user_id filters added in T041. Matviews (relkind=m) never honor RLS, so the'
\echo '5 Gold queries MUST filter explicitly regardless (they do, post-T041).'

-- ============================================================================
-- OPTIONAL live RLS probe — WRITE, throwaway DB only. Confirms empirically
-- whether spendtrail_app is subject to RLS on a base table.
-- ============================================================================
-- BEGIN;
--   INSERT INTO users (id, email, first_name, last_name, currency)
--     VALUES ('11111111-1111-1111-1111-111111111111','a@probe','A','A','USD'),
--            ('22222222-2222-2222-2222-222222222222','b@probe','B','B','USD');
--   INSERT INTO savings_goals (user_id, category, amount, timeframe_months, timeframe_label, start_date)
--     VALUES ('11111111-1111-1111-1111-111111111111','PROBE_A',1,1,'1m', now()),
--            ('22222222-2222-2222-2222-222222222222','PROBE_B',1,1,'1m', now());
--   SET ROLE spendtrail_app;
--   SET app.user_id = '11111111-1111-1111-1111-111111111111';
--   -- Raw, UNFILTERED select. If RLS protects spendtrail_app, this returns ONLY PROBE_A.
--   SELECT category FROM savings_goals;
--   RESET ROLE;
-- ROLLBACK;
