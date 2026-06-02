# Database Roles, RLS & Per-User Isolation

Follow-up to **T041**, which found and fixed a cross-user data leak in the Gold layer.
This documents how SpendTrail actually isolates users at the database level, why
Row-Level Security (RLS) cannot be the whole story, and what (if anything) to harden.

## The role model in production

The live app connects as **`spendtrail_app`** (verified from the App Service
`AZURE_POSTGRES_URL`). Per `database/schema.sql`, the intended split is:

```
spendtrail_migrate  -- owns the schema objects (tables + matviews), runs migrations
spendtrail_app      -- the app's runtime role; GRANT spendtrail_migrate TO spendtrail_app
```

So `spendtrail_app` is a **member of the owner role**. That membership is what lets the
app run `REFRESH MATERIALIZED VIEW` at runtime (on every ingest/manual write) —
REFRESH requires owner privileges.

## Why RLS can't isolate the Gold layer

Two hard constraints collide:

1. **Materialized views never honor RLS.** Postgres applies RLS to tables only. The five
   `mv_*` Gold views carry a `user_id` column but no policy can filter them.
2. **Refreshing a matview must see *all* users' rows.** The defining query
   (`SELECT … FROM transactions GROUP BY user_id`) runs as the matview owner. Whatever
   role refreshes therefore must **bypass RLS** on `transactions` — otherwise the matview
   would be built from only the current `app.user_id`'s rows (or none).

Because the same `spendtrail_app` connection both refreshes matviews and serves reads, it
must be able to bypass RLS for the refresh. That means **RLS cannot be relied upon as the
isolation mechanism for the app's own queries.**

### Consequence
- `ALTER TABLE … FORCE ROW LEVEL SECURITY` is **not** a safe fix — it would make RLS apply
  to the owner during REFRESH and **break the Gold layer**.
- Isolation must come from **explicit `user_id` filters in the queries themselves.**

## The mechanism we rely on (post-T041)

Every user-scoped read filters explicitly on the GUC that `database.connection.get_conn`
sets via `SET LOCAL app.user_id`:

```sql
WHERE user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
```

T041 added this to the three previously-leaking sites in
`database/repos/transaction_repo.py` (the 5 matview Gold queries + `get_all_transactions`)
and `database/repos/goal_repo.py` (`list_goals`). All other repos (budget, account, debt,
subscription, upload, ai_usage, embedding) already filtered explicitly. This makes
isolation **correct regardless** of whether the app role happens to bypass RLS.

RLS policies remain enabled on the base tables as **defense-in-depth** — a second layer
that holds if a future query forgets its explicit filter *and* runs under an RLS-subject
role. `tests/integration/test_rls_backstop.py` verifies that layer works for a
NOSUPERUSER/NOBYPASSRLS role.

## Recommendation

**Keep the explicit-filter approach as the source of truth; treat RLS as defense-in-depth.**
Do not add `FORCE ROW LEVEL SECURITY` to base tables. No production role change is required —
`spendtrail_app` being a least-privilege role (not a superuser) is already the right posture.

If true base-table RLS enforcement is ever wanted as the *primary* mechanism, the only safe
route is to move matview REFRESH off the app's request connection — e.g. a `SECURITY DEFINER`
maintenance function owned by `spendtrail_migrate`, called by `spendtrail_app` — so the app's
normal connection can be a role that is genuinely subject to RLS. That's a larger change and
not justified while the explicit filters are correct.

## Verify the live posture

Run `scripts/db_role_audit.sql` against the DB (read-only) to confirm:
`spendtrail_app`'s `rolsuper`/`rolbypassrls`, table/matview ownership, and RLS flags.

## ⚠️ Action item: deploy the T041 fix

The T041 explicit-filter fix is merged to `main` and green in CI, but `deploy.yml` is a
**manual** trigger — **production is still running the pre-T041 image**, so the Gold-layer
leak is live until a deploy ships the fix. Low real-world risk today (effectively one user
with data), but **deploy before any second user signs up.**
