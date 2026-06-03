# Database Roles, RLS & Per-User Isolation

Follow-up to **T041**, which found and fixed a cross-user data leak in the Gold layer.
This documents how SpendTrail isolates users at the database level, the **role
separation (migration 008)** that makes Row-Level Security (RLS) a genuine second
defense layer, and the production cutover required to activate it.

---

## Findings (audited 2026-06-02 against `spendtrail-db-1`)

The live app connected as **`spendtrail_app`**, and that role:

| Property | Value | Consequence |
|---|---|---|
| `rolbypassrls` | **`true`** | Bypasses **all** RLS unconditionally |
| Owns every base table **and** all 5 matviews | yes | Would bypass RLS via owner-bypass even without the attribute |
| Member of `azure_pg_admin` | yes | Effectively the admin role, not a low-priv app role |
| `rolsuper` | false | — |
| `spendtrail_migrate` (from schema.sql) | **never created** | The intended split was never applied |

**So base-table RLS was a complete no-op in production.** Isolation rested entirely on
the explicit `WHERE user_id = current_setting('app.user_id')::uuid` filters added in T041.
Those filters are correct and tested — but they were the *only* thing standing.

> ⚠️ An earlier version of this doc claimed `spendtrail_app` was "a least-privilege role
> (not a superuser) … already the right posture." That was **wrong**: ownership +
> `BYPASSRLS` mean it bypasses RLS regardless of `rolsuper`. This rewrite corrects it.

---

## Why a single role can never make RLS a real backstop

Two hard constraints collide:

1. **Materialized views never honor RLS.** Postgres applies RLS to tables only. The five
   `mv_*` Gold views carry `user_id` but no policy can filter them → they need explicit filters.
2. **Refreshing a matview must see *all* users' rows.** The defining query
   (`SELECT … FROM transactions GROUP BY user_id`) runs as the matview **owner**. So the
   refreshing role must bypass RLS on `transactions`.

With **one role that owns the tables**, there is no escape: dropping `BYPASSRLS` still leaves
owner-bypass, and `ALTER TABLE … FORCE ROW LEVEL SECURITY` would make the refresh query
(run as that owner) see zero rows → **empty Gold layer**. A genuine backstop *requires*
splitting the privileged refresh path from the runtime path.

---

## The hardened model (migration 008)

```
spendtrail_app      -- PRIVILEGED owner/migrate role. Owns tables + matviews, runs
                       migrations, owns the SECURITY DEFINER refresh function.
                       Keeps BYPASSRLS. Used ONLY by migrations (AZURE_POSTGRES_MIGRATE_URL).

spendtrail_app_rt   -- LEAST-PRIVILEGE runtime role. NOBYPASSRLS, owns nothing, subject
                       to RLS. The live app connects as this (AZURE_POSTGRES_URL).
                       DML on base tables (RLS-scoped) + SELECT on matviews + EXECUTE on
                       refresh_gold_views(). Cannot REFRESH a matview directly.
```

`spendtrail_app_rt` is **not** a member of `spendtrail_app`, so it does not inherit
ownership → RLS genuinely applies to its base-table reads and writes.

### How refresh still works for a low-priv role

`refresh_gold_views()` is a **`SECURITY DEFINER`** function owned by `spendtrail_app`. When
the runtime role calls it, the body runs as the owner — which owns the matviews (so REFRESH
is allowed) and bypasses RLS on `transactions` (so the matview is built from all users'
rows). `database/repos/transaction_repo.refresh_views()` now simply calls
`SELECT refresh_gold_views()`.

**Tradeoff:** the function uses plain `REFRESH MATERIALIZED VIEW` (not `CONCURRENTLY`, which is
illegal inside a function/transaction). Each refresh briefly takes an `ACCESS EXCLUSIVE` lock
on the matview. Acceptable at current scale; revisit if Gold reads start blocking.

### Two connection strings

| Env var | Role | Used by |
|---|---|---|
| `AZURE_POSTGRES_URL` | `spendtrail_app_rt` | the running app (`database/connection.py`) |
| `AZURE_POSTGRES_MIGRATE_URL` | `spendtrail_app` | `python -m database.migrate` (Dockerfile startup) |

`database/migrate.py` prefers `AZURE_POSTGRES_MIGRATE_URL` and falls back to
`AZURE_POSTGRES_URL` — so local/CI (single privileged role) keeps working unchanged.

---

## Defense in depth, post-008

1. **Primary — explicit filters (T041).** Every user-scoped read filters on
   `user_id = NULLIF(current_setting('app.user_id', true), '')::uuid`. Correct *regardless*
   of role privileges; the only mechanism for matviews.
2. **Secondary — base-table RLS (now real).** With `spendtrail_app_rt` being NOBYPASSRLS and
   non-owner, the existing policies actually apply: a query that forgets its explicit filter,
   or a stray cross-user INSERT, is still scoped/rejected by RLS (the policies' `USING`
   defaults to `WITH CHECK`, so writes are covered too).

---

## Test coverage

- `tests/integration/test_db_roles.py` — connects as the real `spendtrail_app_rt` role and
  proves: it does not bypass RLS; raw reads are RLS-scoped; Gold refresh works **only** via
  `refresh_gold_views()`; direct `REFRESH` is denied; a cross-user INSERT is rejected by RLS.
- `tests/integration/test_rls_backstop.py` — generic raw-SELECT RLS proof (read-only role).
- `tests/integration/test_isolation.py` — proves the explicit filters hold even under a
  bypassing (owner) role.

Run locally against a pgvector docker (auto-skips with no DB):

```bash
docker run -d --name spendtrail-test-db -e POSTGRES_DB=spendtrail \
  -e POSTGRES_USER=spendtrail_app -e POSTGRES_PASSWORD=local_dev_password \
  -p 5433:5432 pgvector/pgvector:pg16
AZURE_POSTGRES_URL="postgresql://spendtrail_app:local_dev_password@localhost:5433/spendtrail" \
  DB_REQUIRE_SSL=false python -m pytest -q
```

---

## ✅ Production cutover (COMPLETED 2026-06-03)

Done. Production now connects as `spendtrail_app_rt` (NOBYPASSRLS) — verified live:
`current_user = spendtrail_app_rt`, `rolbypassrls = false`, unscoped reads fail closed,
`refresh_gold_views()` executable. `AZURE_POSTGRES_MIGRATE_URL` (= the `spendtrail_app`
owner string) was added so startup migrations still run with DDL privileges. **RLS is now a
genuine second layer in production.**

> Incident during cutover: the `spendtrail_app_rt` role briefly reverted to `NOLOGIN` mid-cutover
> (most likely a concurrent integration-test run against prod via a shared `.env`, before the
> `_is_local` guard in `tests/conftest.py` was deployed). Re-enabled LOGIN + reset the password,
> re-synced the App Service setting, re-verified. The committed `_is_local` guard now makes the
> integration suite hard-refuse any non-local DB host, so this cannot recur via pytest.

### Steps that were run (kept for reference / rollback)

The steps below were executed (need a temporary firewall rule for your IP on `spendtrail-db-1`):

1. **Apply migration 008 as the owner** (while `AZURE_POSTGRES_URL` still = `spendtrail_app`):
   ```bash
   python -m database.migrate     # creates spendtrail_app_rt (NOLOGIN) + grants + function
   ```
2. **Set a login + password on the runtime role** (pick a strong password):
   ```sql
   ALTER ROLE spendtrail_app_rt WITH LOGIN PASSWORD '<STRONG_RUNTIME_PW>';
   ```
3. **Add the migrate URL** as an App Service setting (the *current* `spendtrail_app` string):
   ```bash
   az webapp config appsettings set -g finance-pipeline-rg -n spendtrail-app --settings \
     AZURE_POSTGRES_MIGRATE_URL="postgresql://spendtrail_app:<PW>@spendtrail-db-1.postgres.database.azure.com:5432/spendtrail?sslmode=require"
   ```
4. **Point the app at the runtime role** — swap `AZURE_POSTGRES_URL`:
   ```bash
   az webapp config appsettings set -g finance-pipeline-rg -n spendtrail-app --settings \
     AZURE_POSTGRES_URL="postgresql://spendtrail_app_rt:<STRONG_RUNTIME_PW>@spendtrail-db-1.postgres.database.azure.com:5432/spendtrail?sslmode=require"
   ```
5. **Restart** and smoke-test: login, upload a statement (ingest + refresh), view dashboards.
6. **Verify** with `scripts/db_role_audit.sql`: the app's live `current_user` should be
   `spendtrail_app_rt` with `rolbypassrls=false`.

**Rollback:** revert `AZURE_POSTGRES_URL` to the `spendtrail_app` string and restart. The
migration is additive (new role/function/grants) and safe to leave in place.

> Note: this cutover also assumes the **T041 explicit-filter fix is deployed** — `deploy.yml`
> is a manual trigger, so confirm production is running a post-T041 image before/with this.
