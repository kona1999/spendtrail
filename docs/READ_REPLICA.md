# Read replica for the Gold read path (Phase 3)

Routes the heavy, read-only analytics queries (the Gold dashboard reads) to a **read
replica**, so they stop competing with OLTP writes on the primary. **Opt-in and graceful**:
with no replica configured the read path uses the primary, so the current single-DB deploy is
unchanged.

## How it works

| Piece | File |
|---|---|
| Read engine (falls back to primary) | `database/connection.py` (`_get_read_engine`) |
| Read-only connection (RLS-scoped) | `database/connection.py` (`get_read_conn`) |
| Gold read path | `api/routes/gold.py` (`get_view`) |
| Analytics reads | `api/routes/analytics.py` (50/30/20, health score) |

- `get_read_conn(user_id)` uses `_get_read_engine()`: the replica when
  `AZURE_POSTGRES_REPLICA_URL` is set, else the primary engine. It still calls
  `SET LOCAL app.user_id` so **RLS scoping is identical** on the replica.
- **Writes/ingest are untouched** — they keep using `get_conn` on the primary.
- The Redis cache-aside layer is unchanged: a cache hit never touches the DB at all.

## Environment

| Var | Meaning |
|---|---|
| `AZURE_POSTGRES_REPLICA_URL` | Read-replica connection string with `?sslmode=require`. **Unset → reads use the primary** (full fallback). |

## Provision (Azure Postgres Flexible Server)

1. In the portal/CLI, create a **read replica** of the primary Flexible Server
   (`az postgres flexible-server replica create`).
2. A physical replica is a byte-for-byte copy, so the **schema, RLS policies, and the
   least-privilege runtime role (`spendtrail_app_rt`) all replicate** — `app.user_id` scoping
   works on the replica with no extra setup.
3. Set `AZURE_POSTGRES_REPLICA_URL` on the App Service (use the **runtime** role, same as
   `AZURE_POSTGRES_URL`, with `?sslmode=require`).
4. No migration needed — DDL only ever runs on the primary and replicates down.

## Consistency note (replication lag)

The replica is **eventually consistent** — typically seconds behind. After an ingest the
primary refreshes the Gold matviews and busts the Redis cache; the next dashboard read may hit
a replica that hasn't caught up yet, then caches that result for the TTL. This is acceptable
because these reads are **analytics only** — never used for a write or an authorization
decision. If you ever need read-your-writes for a specific endpoint, route that one back to
`get_conn` (primary).

## Verify

- **Unset** `AZURE_POSTGRES_REPLICA_URL` → `GET /gold/*`, `/analytics/503020`, `/analytics/health_score`
  behave exactly as before (served from the primary).
- **Set** it → the same endpoints read from the replica; confirm via the replica's query stats /
  OTel DB spans (Phase 2) showing the replica host.
