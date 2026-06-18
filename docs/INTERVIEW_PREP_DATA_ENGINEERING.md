# SpendTrail — Data Engineering Interview Prep

> Grounded in the actual codebase (read, not assumed). Where something is **not**
> built, it's labelled clearly so you never over-claim in an interview.
> Each major section is split into: **(A) What's actually built**,
> **(B) How to say it in an interview**, **(C) Production improvements**.

**One-line truth to anchor everything:** SpendTrail is *not* a simple "type-in-your-expense"
CRUD app. It's a **personal-finance data platform** that ingests messy bank-statement
PDFs and live bank/crypto feeds, runs them through a **Medallion (Bronze→Silver→Gold)
pipeline** on **PostgreSQL**, and serves analytics through a **FastAPI** backend to a
**React** frontend. That makes it a genuinely strong *data engineering* story.

---

## 0. Quick Facts (memorize these numbers)

| Fact | Value |
|---|---|
| Backend | **FastAPI** (Python 3.11), ~40k LOC Python |
| Frontend | **React 18 + TypeScript + Tailwind** (17 tabs); legacy **Streamlit** UI frozen |
| Database | **PostgreSQL** (Supabase Auth + Azure Postgres Flexible Server) |
| Schema | **28 SQL migrations** (`database/migrations/001`–`028`) |
| Architecture | **Medallion**: Bronze (raw PDF in Azure Blob) → Silver (parsed/masked/dedup `transactions` table) → Gold (**materialized views**) |
| Ingestion sources | Bank-statement **PDFs/CSV** (10 banks) + **connectors**: Plaid, Salt Edge, India Account Aggregator, Splitwise, crypto wallet/exchange |
| Security | Supabase **JWT** auth, **Row-Level Security** on every table, **Fernet encryption at rest**, Azure **Key Vault**, TLS enforced, PII scrubbing in logs |
| Analytics | 50/30/20, recurring-spend detection, budget vs actual, health score, forecasting, **RAG + LLM "Ask AI"** (pgvector + Voyage embeddings + Anthropic) |
| Caching | **Redis** cache-aside on the Gold read path |
| Tests | **829 test functions** across 62 files |
| CI/CD | **GitHub Actions**: test, deploy (Docker single image), + scheduled crons (connector sync, weekly digest, data retention) |

---

## 1. Project Overview

### (A) What's actually built
- A multi-tenant web app where a user uploads **bank statement PDFs** (Amex, Bank of America checking/savings/credit, Chase, Discover, Citi, Zolve, HDFC, ICICI, SBI, Apple Card CSV) **or** links live accounts (Plaid for US/CA banks, Salt Edge for UK/EU, India Account Aggregator, Splitwise, crypto).
- The system **parses, cleans, masks PII, de-duplicates, categorizes**, stores into Postgres, then **aggregates** into monthly/category/merchant summaries shown as charts (Plotly) and a natural-language **"Ask AI"** assistant.
- Extras: budgets, savings goals, debts, subscription/recurring detection, tax-deductible tagging, financial health score, multi-currency (FX normalization), GDPR data export, audit log.

### (B) How to say it in an interview

> **"Tell me about your SpendTrail project."**
>
> "SpendTrail is a personal-finance data platform I built end to end. The core problem
> is that everyone's financial data is scattered — PDF statements from different banks,
> credit cards, crypto wallets — and every bank's PDF format is different and messy.
> SpendTrail ingests all of that, runs it through a Bronze–Silver–Gold pipeline like a
> proper data warehouse, and turns it into clean, de-duplicated, categorized transactions
> that power dashboards and even an AI assistant you can ask 'how much did I spend on food
> last month?'.
>
> Technically it's a FastAPI backend over PostgreSQL with row-level security for
> multi-tenancy, a React frontend, and an ingestion layer that handles both PDF parsing
> and live API connectors like Plaid. I treated it as a data-engineering problem first —
> reliable ingestion, data quality, deduplication, and an aggregation layer — and a web app
> second."

Telugu-in-English version (for your own comfort, to internalize):
> "Basically prathi okkari bank data different formats lo untundi — PDF statements,
> credit cards, crypto. SpendTrail ee data antha oka choteki techi, clean chesi,
> categorize chesi, dashboards lo chupistundi. Nenu deenni mundu oka data pipeline laga
> design chesa — ingestion, validation, dedup, aggregation — tarvata web app laga."

### Who the users are
Individuals who want one consolidated view of spending across multiple banks/cards/crypto,
without manually entering every transaction. Solo-built, self-serve SaaS (free + Pro plans, Stripe billing).

### What problem it solves
1. **Fragmentation** — data lives in many banks/formats.
2. **Manual effort** — nobody wants to type every transaction.
3. **No insight** — raw statements don't tell you "you spend 40% on Wants."
4. **Privacy** — financial data is sensitive; it's encrypted and isolated per user.

### Real-world business use case
This is exactly the pattern behind Mint / YNAB / Plaid-powered fintech apps and, more
broadly, **any company that ingests messy external data, standardizes it, and serves
analytics** — which is the daily job of a data engineer.

### (C) Production improvements
Multi-account households, real-time alerts, a proper warehouse for cross-user analytics
(see §13). For the *intro answer*, keep it to the platform story above.

---

## 2. Data Engineering Perspective (layer mapping)

This is the section interviewers love. Map SpendTrail onto the standard pipeline layers:

| DE Layer | In SpendTrail (actual code) |
|---|---|
| **Source** | Bank statement PDFs/CSV, Plaid/Salt Edge/India-AA/Splitwise/crypto APIs, manual entries |
| **Ingestion** | `POST /ingest` (PDF upload) + connector `sync_service.py` (API pull). `pipeline/detector.py` identifies the bank; `pipeline/parsers/` extracts rows |
| **Bronze (raw)** | Raw PDF stored as-is in **Azure Blob Storage** (`storage/azure_client.py`) |
| **Validation / normalization** | `pipeline/transformer.py` `bronze_to_silver()`: drop null/zero, normalize, **mask PII**, **dedup**; connector `CanonicalTransaction.validate()` |
| **API layer** | **FastAPI** (`api/routes/*.py`) — 25+ routers, all behind Supabase JWT + RLS |
| **Storage (Silver)** | PostgreSQL `transactions` table (one clean, typed, de-duplicated row per txn) |
| **Transformation / categorization** | `pipeline/categorizer.py`, `tax_classifier.py`, `ml_categorizer.py`, FX in `fx_rates.py` |
| **Aggregation (Gold)** | **Materialized views** `mv_monthly_summary`, `mv_category_totals`, `mv_top_merchants`, `mv_monthly_totals`, `mv_income_summary` |
| **Analytics / reporting** | `pipeline/analytics.py` (50/30/20, recurring), `health_score.py`, `forecast.py`, RAG `llm_analyst.py` |
| **Serving / consumption** | `GET /gold/{view}` (Redis-cached) → React charts; `Ask AI` chat |

### How to say it

> "When a user adds data — whether they upload a statement or it comes in from Plaid — that's
> my **source**. The FastAPI **ingestion layer** takes it in, the transformer **validates and
> cleans** it, and it lands in Postgres as Silver-layer transactions. Then I **aggregate** into
> Gold-layer materialized views — monthly spend, category totals, top merchants — and the
> dashboard reads those pre-computed views. So raw, messy input becomes a clean serving layer,
> exactly like a Bronze–Silver–Gold warehouse."

Telugu flavor:
> "User oka expense/statement add chesthe, adi raw data laga start avutundi (source).
> Backend API daanni ingest chesi, validate chesi, database lo store chestundi (Silver).
> Tarvata monthly, category-wise reports laga aggregate chesi dashboard lo chupistundi (Gold)."

---

## 3. Architecture

### (A) What's actually built

```
                 ┌─────────────────────────────────────────────┐
   USER (browser)│  React 18 + TS + Tailwind SPA  (web/src)    │
                 │  17 tabs, Plotly charts, Ask-AI chat        │
                 └───────────────┬─────────────────────────────┘
                                 │ HTTPS, Bearer JWT
                                 ▼
                 ┌─────────────────────────────────────────────┐
                 │  FastAPI  (api/main.py)                      │
                 │  • Supabase JWT auth  (api/deps/auth.py)     │
                 │  • Middleware: security headers, HTTPS,      │
                 │    request-id, CORS                          │
                 │  • 25+ routers (api/routes/*)                │
                 └───────┬───────────────────────┬─────────────┘
                         │                        │
          ingestion path │                        │ read path
                         ▼                        ▼
        ┌────────────────────────┐   ┌────────────────────────────┐
        │ Pipeline               │   │ Gold read  (api/routes/gold)│
        │ orchestrator.run_      │   │  Redis cache-aside →         │
        │ pipeline()             │   │  materialized views          │
        │ detect→parse→Silver→   │   └──────────────┬──────────────┘
        │ categorize→INSERT→     │                  │
        │ REFRESH Gold           │                  │
        └─────────┬──────────────┘                  │
                  │                                  │
                  ▼                                  ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ PostgreSQL (Azure Flexible Server / Supabase)                  │
   │  • transactions (Silver)   • mv_* (Gold matviews)             │
   │  • Row-Level Security on every table                          │
   │  • pgvector transaction_embeddings (RAG)                      │
   │  • audit_events (append-only)                                 │
   └──────────────────────────────────────────────────────────────┘
                  │
                  ▼
   ┌──────────────────────┐   ┌──────────────────────────────────┐
   │ Azure Blob (Bronze)  │   │ External APIs (connectors)        │
   │ raw PDF statements   │   │ Plaid / Salt Edge / India-AA /    │
   └──────────────────────┘   │ Splitwise / crypto + Anthropic +  │
                              │ Voyage + Stripe + Resend          │
                              └──────────────────────────────────┘
```

**Simple linear version (say this one out loud):**
```
User → React frontend → FastAPI → Auth (JWT) → Validation/Business Logic
     → PostgreSQL (Silver) → Aggregation (Gold materialized views)
     → Redis cache → Dashboard / AI insights
```

**Frontend:** React SPA in `web/src` (tabs in `web/src/tabs/`). Calls `/api/*`. The old
Streamlit UI (`dashboard/`) is **frozen** as of Sprint 7 — all new UI is React.

**Backend:** FastAPI app (`api/main.py`). Single-image deploy: in prod, FastAPI serves the
built React `dist/` and the API under `/api/*`; in dev, Vite proxies `/api`. Routers per
domain (`ingest`, `gold`, `budget`, `accounts`, `connections`, `ai`, `analytics`, `tax`, etc.).

**Auth flow:** Supabase issues a JWT on login. Every protected route depends on
`current_user_id` (`api/deps/auth.py`), which calls Supabase `get_user(token)` to verify the
token server-side, then resolves the **internal `users.id`** (provisioning on first login).
That id is injected into Postgres as `app.user_id` for RLS.

**How frontend & backend communicate:** REST/JSON over HTTPS, `Authorization: Bearer <jwt>`.
Errors come back as `{"error": {"code": ..., "message": ...}}` (`api/errors.py`).

**How data is stored/retrieved:** Writes go through SQLAlchemy repos
(`database/repos/*`). Reads of analytics hit Redis first, then the Gold materialized views.

### (B) How to say it
> "It's a three-tier architecture — React SPA, a FastAPI service, and PostgreSQL — but the
> interesting part is the pipeline inside the backend. Ingestion and serving are separate
> paths: ingestion runs detect→parse→clean→insert→refresh, and serving reads pre-aggregated
> materialized views through a Redis cache. Auth is Supabase JWT, and every database query is
> scoped to the user via Postgres row-level security."

### (C) Production improvements
- Split ingestion into an **async worker** (queue) instead of doing parsing inline in the request (§8/§9).
- Put the API behind an **API gateway / WAF**, add **OpenTelemetry** tracing.
- Separate read replicas for the Gold read path.

---

## 4. Database Design

### (A) What's actually built — PostgreSQL, 28 migrations

**Core tables (`001_initial.sql` and onward):**

- **`users`** — `id UUID PK`, `email UNIQUE`, `supabase_id UUID UNIQUE`, names, `currency`, `mobile_encrypted`. Bridges Supabase Auth UUID ↔ internal PK.
- **`transactions`** (the heart — Silver layer):
  - `id UUID PK`, `user_id FK→users`, `statement_id FK→uploads`, `connection_id FK→connections`
  - `date`, `description`, `amount NUMERIC(12,2)`, `transaction_type` ('debit'/'credit')
  - derived: `year`, `month`, `month_name`, `week`, `year_month` (denormalized for fast grouping)
  - `category`, `sub_category`, `category_type` ('income'/'expense'/'movement'), `payment_mode`
  - `source` ('bank'/'manual'/connector name), `external_id`, `currency_code`, `amount_original`, `tax_deductible`, `tax_category`
  - **`dedup_hash VARCHAR(32)`** with `UNIQUE(user_id, dedup_hash)`
  - **CHECK constraints**: `amount > 0`, `transaction_type IN ('debit','credit')`, `category_type IN ('income','expense','movement')`
- **`uploads`** — statement manifest; `UNIQUE(user_id, bank, statement_month)` so the same statement can't be ingested twice.
- **`connections`** — one row per linked external account; `credentials_enc` holds **Fernet ciphertext only**; `sync_cursor` (incremental watermark), `status`, `last_error`, `last_synced_at`.
- **`budgets`** — `UNIQUE(user_id, category)`. **`savings_goals`**, **`accounts`**, **`card_accounts`**, **`debts`**, **`subscriptions`**, **`transaction_splits`**, **`user_corrections`** (ML feedback), **`notifications`**.
- **`transaction_embeddings`** (`007_pgvector.sql`) — `embedding vector(1024)`, **HNSW index** for cosine ANN search (RAG).
- **`audit_events`** (`019`) — **append-only** (runtime role has SELECT+INSERT, UPDATE/DELETE revoked).
- **`login_attempts`** — brute-force lockout. **`sessions`** — token sessions.

**Gold layer = materialized views** (not tables): `mv_monthly_summary`, `mv_category_totals`,
`mv_top_merchants` (uses `RANK() OVER (PARTITION BY user_id ...)`), `mv_monthly_totals`
(uses `FILTER (WHERE ...)`), `mv_income_summary`. Each has a **UNIQUE index** so they can be
refreshed `CONCURRENTLY`.

**Keys / relationships:**
- PKs are `UUID gen_random_uuid()`.
- FKs everywhere with **`ON DELETE CASCADE`** — delete a user → all their data cascades; delete a statement → its transactions go; delete a transaction → its embedding + splits go.

**Indexing (actual):**
- `transactions (user_id, year_month)`, `(user_id, category)`, `(user_id, description)`, `(statement_id)`
- Partial unique `transactions (user_id, source, external_id) WHERE external_id IS NOT NULL` (connector upsert key)
- HNSW on embeddings; `audit_events (user_id, created_at DESC)`; `sessions (expires_at)`.

**Why designed this way:**
- One wide `transactions` table (Silver) with **denormalized date parts** (`year_month`, `month_name`) so grouping for charts is index-friendly and cheap — classic analytics denormalization.
- Gold as **materialized views** = pre-computed aggregates, refreshed after each ingest, so dashboard reads are O(rows-in-view), not full re-aggregation.
- **RLS on every table** = multi-tenant isolation enforced at the DB, not just app code.

### (B) Interview answer — "Can you explain your database design?"
> "It's PostgreSQL, modeled around a medallion architecture. The center is a wide
> `transactions` table that's my Silver layer — one clean, typed row per transaction, with
> denormalized date columns like `year_month` so analytics grouping is fast. Around it I have
> users, uploads, budgets, goals, connections, and so on, all linked by UUID foreign keys with
> cascade deletes. The Gold layer is a set of materialized views — monthly summary, category
> totals, top merchants — that I refresh after every ingest, so the dashboard reads
> pre-aggregated data. Every table has row-level security so a query physically can't return
> another user's rows. And I prevent duplicates with a `dedup_hash` plus a unique constraint."

**Follow-ups:**
- **Why this database?** "Financial data is relational and needs strong consistency and
  constraints — `NUMERIC` for money, CHECK constraints, transactions, foreign keys. Postgres
  also gave me materialized views, RLS, and pgvector for the AI feature, all in one engine,
  so I didn't need a separate vector DB."
- **How would you optimize it?** "Partition `transactions` by month or by user, add covering
  indexes for the exact group-by columns, move heavy aggregation to incremental refresh, and
  add read replicas for the dashboard path. Today I rely on per-user indexes plus the Redis
  cache."
- **Millions of records?** "The schema already isolates per user and indexes on
  `(user_id, year_month)`. At millions of rows per user I'd **partition** `transactions` by
  `year_month` (range partitioning) so each query touches only relevant partitions, and switch
  Gold to **incremental** materialized-view refresh instead of full refresh."
- **Partition/index?** "Range-partition on `year_month`, sub-partition or index on `user_id`.
  Most queries filter `user_id` + a month range, which maps perfectly to that."
- **Avoid duplicate transactions?** "Two mechanisms. For statements I compute an MD5
  `dedup_hash` of `date|UPPER(description)|amount` and have a `UNIQUE(user_id, dedup_hash)`
  constraint with `INSERT ... ON CONFLICT DO NOTHING`. For connector feeds, which re-send the
  same record on every sync, I upsert on `(user_id, source, external_id)` so a re-sync updates
  in place instead of duplicating."

### (C) Production improvements
- **Table partitioning** + **incremental matview refresh** (or roll Gold into summary tables updated by triggers/CDC).
- Move analytics to a real **OLAP store** for cross-user reporting (§9, §13).
- Add **audit/lineage columns** consistently (`updated_at`, `source_run_id`).

---

## 5. Data Flow (end-to-end)

### (A) What's actually built — the statement path (`pipeline/orchestrator.run_pipeline`)
1. User uploads a PDF → `POST /ingest` (`api/routes/ingest.py`). File type checked (`.pdf`/`.csv`), free-plan upload cap enforced, written to a temp file.
2. `detect_bank()` reads the first pages and matches keywords in `config/bank_formats.yaml` → bank key.
3. The matching **parser** (`pipeline/parsers/`) extracts raw rows = **Bronze** (raw PDF also stored in Azure Blob).
4. `bronze_to_silver()`: drop null date/amount, drop `amount <= 0`, normalize text, **mask PII** (`masker.py`), **deduplicate**, add derived date columns. `_correct_direction()` fixes debit/credit using description regexes.
5. `categorize_dataframe()` assigns category/sub-category; `tax_classifier` pre-tags deductibles.
6. In a **SERIALIZABLE** transaction (`get_pipeline_conn`): create the `uploads` row, then `insert_silver_batch()` with `ON CONFLICT (user_id, dedup_hash) DO NOTHING`.
7. After commit, **refresh Gold** materialized views; index new rows into pgvector for RAG.
8. Bust the Redis cache for that user; write an `audit_events` row.
9. Dashboard calls `GET /gold/{view}` → Redis (or matview) → React Plotly charts.

The **connector path** (`sync_service.sync_connection`) mirrors this but pulls from an API,
normalizes to `CanonicalTransaction`, validates, and **upserts** on `(user_id, source, external_id)`.

### (B) Interview answer — "Explain the end-to-end data flow."
> "Take a PDF upload. It hits `POST /ingest`. I detect which bank it is, pick the right parser,
> and extract raw rows — that's Bronze, and I also keep the original PDF in blob storage. Then
> the transformer cleans it: drops bad rows, masks account numbers, fixes debit/credit
> direction, de-duplicates with a hash, and adds date columns — that's Silver, which I insert
> into the `transactions` table inside a SERIALIZABLE transaction so concurrent uploads can't
> create duplicates. After the insert commits, I refresh the Gold materialized views and bust
> the cache. When the user opens the dashboard, it reads those Gold views through Redis and
> renders charts. Live bank feeds follow the same shape but upsert by the provider's record id
> so re-syncs don't duplicate."

Telugu version:
> "User oka statement upload chesthe → API daanni accept chesi, ye bank ani detect chesi,
> parse chestundi (Bronze). Tarvata clean + mask + dedup chesi `transactions` table lo
> insert chestundi (Silver). Insert ayyaka Gold views refresh avtai, cache clear avtundi.
> User dashboard open chesthe Gold views nunchi charts chupistundi."

### (C) Production improvements
Make ingestion **asynchronous**: `/ingest` accepts the file, drops a job on a queue, returns
202; a worker parses and loads; the UI polls or gets pushed status. Removes slow PDF parsing
from the request path.

---

## 6. APIs and Backend Logic

### (A) What's actually built
- **FastAPI**, 25+ routers under `api/routes/`. Examples:
  - `POST /ingest`, `GET /ingest/uploads`, `DELETE /ingest/uploads/{id}`
  - `GET /gold/{view}` (monthly_summary, category_totals, top_merchants, monthly_totals, income_summary, all_transactions, cashflow_summary, splitwise_summary)
  - `/budget`, `/goals`, `/accounts`, `/debts`, `/subscriptions`, `/manual`, `/tax`, `/forecast`, `/analytics`, `/alerts`, `/notifications`
  - `/connections`, `/plaid`, `/salt_edge`, `/india_aa` (link/callback/sync)
  - `/ai` (RAG chat), `/billing` (Stripe), `/account` (export, audit log, delete), `/exports`, `/admin` (token-guarded sweeps)
- **Request/response:** Pydantic models (e.g. `IngestResponse`, `UploadEntry`) → typed JSON, auto OpenAPI docs at `/docs`.
- **CRUD:** through SQLAlchemy repos (`database/repos/*`), one repo per domain.
- **Error handling:** raise `APIError(status, message, code=...)`; a global handler returns `{"error":{"code","message"}}`. An unhandled-exception handler logs and returns a generic 500 (no internals leaked).
- **Validation:** Pydantic at the edge + DB CHECK/UNIQUE constraints + `CanonicalTransaction.validate()` for connectors.
- **AuthZ:** every protected route uses `Depends(current_user_id)` (Supabase JWT) and runs queries with RLS scoping. Admin routes use a separate `ADMIN_TOKEN`; cron routes use a `sync_token`.
- **Business logic:** plan caps (free vs Pro uploads), rate limits (export 1/24h), brute-force lockout, FX conversion, dedup/upsert.

### (B) Interview answers
- **"What APIs did you build?"** "A REST API in FastAPI — ingest endpoints for statements,
  read endpoints for the Gold analytics views, plus CRUD for budgets, goals, accounts, debts,
  subscriptions, connectors, and an AI chat endpoint. Everything's typed with Pydantic and
  documented via OpenAPI."
- **"How does the backend handle expense creation?"** "Two paths. Manual entry inserts a
  single row through the transaction repo with a dedup hash. Statement upload runs the whole
  pipeline. Both end with `INSERT ... ON CONFLICT DO NOTHING` so retries are safe."
- **"How do you validate incoming data?"** "Layered: Pydantic validates the request shape,
  the transformer validates business rules (positive amount, valid date, direction), and the
  database enforces CHECK and UNIQUE constraints as the last line of defense."
- **"How do you handle API errors?"** "A custom `APIError` for expected failures returns a
  structured code+message; a catch-all handler logs the stack trace and returns a generic 500
  so we never leak internals. Transient infra errors are retried with backoff."
- **"How would you secure these APIs?"** (see §10) "JWT auth, RLS, HTTPS enforced, security
  headers, CORS locked in prod, secrets in Key Vault, rate limiting."
- **"How would you make APIs scalable?"** "Stateless service so I can run N replicas behind a
  load balancer, Redis caching on reads, pagination on list endpoints, and move heavy work to
  async workers."

### (C) Production improvements
Add request **rate limiting** globally (currently per-feature), **pagination** on
`all_transactions`, **API versioning** (`/v1`), idempotency keys on mutating endpoints, and
contract tests against the OpenAPI schema.

---

## 7. Data Quality and Validation

### (A) What's actually built
- **Required/type/date/amount validation:** `bronze_to_silver()` coerces dates (`errors="coerce"`), drops null date/amount, drops `amount <= 0`. `CanonicalTransaction.validate()` enforces non-empty `external_id`/`description`, numeric **positive** amount, valid `transaction_type`/`category_type`.
- **Category validation:** category map (`config/categories.yaml` + `categorizer.py`); DB CHECK on `category_type`.
- **Duplicate prevention:** MD5 `dedup_hash` + `UNIQUE(user_id, dedup_hash)`; connector upsert on `(user_id, source, external_id)`; statement-level `UNIQUE(user_id, bank, statement_month)`.
- **DB constraints as guardrails:** `amount > 0`, `transaction_type IN (...)`, `category_type IN (...)`, `last4 ~ '^[0-9]{4}$'`, NOT NULL on key columns.
- **Null handling:** nullable category fields default to `None`; transformer drops rows it can't trust.
- **Direction correction:** `_correct_direction()` regex fixes mislabeled debit/credit (fixes a real cross-page parser bug — great story, see §15).
- **Logging:** structured logging (`structlog`) with a **PII scrubber** that redacts amount/description/account fields and truncates SQL; Sentry for errors.

### (B) Interview answer — "How did you ensure data quality?"
> "Defense in depth across three layers. At ingestion the transformer drops rows with no date
> or non-positive amount, normalizes text, and masks account numbers. In the middle, connector
> records go through an explicit `validate()` contract — positive amount, valid direction,
> required fields. And the database is the final guardrail: CHECK constraints on amount and
> type, NOT NULLs, and unique constraints for deduplication. On top of that I have a regex pass
> that corrects debit/credit direction for banks whose PDFs lose section context across pages,
> which was a real bug I found and fixed."

### (C) Production improvements (say "not built yet, but…")
- **Schema/expectation validation** with **Great Expectations** or **Pandera** (row-count
  deltas, null-rate thresholds, amount distribution checks) as a gate before load.
- A **quarantine table** for rejected rows instead of silently dropping them, with a
  reconciliation report ("parsed 102 rows, loaded 100, quarantined 2 — here's why").
- **Data reconciliation** against statement totals (sum of parsed debits == statement's stated total).
- Consistent **audit columns** (`ingested_at`, `source_run_id`) for lineage.
- **Monitoring of failed records** with alerting on parse-failure rate per bank.

---

## 8. Reliability and Resilience

### (A) What's actually built
- **Error handling:** structured `APIError` + global catch-all; connector failures are
  **recorded not swallowed** — a `ConnectorError` flips the connection to `status='error'`
  with `last_error`, and the sweep continues past it.
- **Retry logic:** `core/retry.py` — `tenacity` decorators `retry_db` and `retry_azure`,
  exponential backoff (0.5→8s, 5 attempts), only for transient errors (network, deadlock,
  serialization failures), **not** for auth/404/bad-request.
- **DB transactions:** writes are transactional (`get_conn` commits on success, rolls back on
  exception); the pipeline uses **SERIALIZABLE** isolation so concurrent uploads can't double-insert.
- **Idempotency:** `ON CONFLICT DO NOTHING` (statements) and upsert (connectors) make retries safe.
- **Network outside the txn:** `sync_service` reads cursor+creds in a short txn, does the slow
  API call with **no** DB transaction held, then writes results — avoids long-held locks.
- **Best-effort side-effects:** audit logging and cache invalidation never break a request (errors swallowed).
- **Backups/recovery:** Azure Postgres provides managed backups; raw PDFs in Bronze blob mean
  Silver/Gold can be **rebuilt by re-running the pipeline** — Bronze is the recovery source of truth.
- **Logging/monitoring:** structlog JSON logs + **Sentry**; retries logged as `event="retry"`.

### (B) Interview answers
- **"How would you make this reliable?"** "It already is in several ways: transactional writes,
  SERIALIZABLE isolation to prevent duplicate inserts, idempotent upserts so retries are safe,
  exponential-backoff retries for transient infra errors, and connector failures recorded on
  the row instead of crashing the whole sweep. Raw statements are kept in Bronze so I can
  always rebuild downstream layers."
- **"What if the DB insert fails?"** "The transaction rolls back — nothing partial is written.
  If it's transient (deadlock, serialization failure) the `retry_db` decorator restarts the
  whole transaction with backoff. If it's permanent, the request returns a structured 500 and
  it's logged to Sentry."
- **"What if an API/connector fails?"** "For connectors, the failure is caught, the connection
  is marked `error` with the message, and the scheduled sweep moves on to the next connection
  — one bad bank doesn't block the others."
- **"How would you recover lost/failed transactions?"** "Bronze is durable in blob storage, so
  I re-run the pipeline for that statement. Because loads are idempotent, re-running can't create
  duplicates. For connectors I keep a `sync_cursor` watermark so I can replay from the last
  successful point."
- **"How would you design for production?"** "Async ingestion via a queue, a dead-letter queue
  for poison messages, health checks + autoscaling, alerting on error rates, and scheduled
  matview refresh decoupled from the request."

### (C) Production improvements
Circuit breakers around third-party APIs, a **dead-letter queue**, scheduled **backup
verification/restore drills**, and SLOs + alerting (error rate, p95 latency, sync success rate).

---

## 9. Scalability

### (A) What's actually built
- **Stateless FastAPI** → horizontally scalable behind a load balancer; **single-image** Docker deploy.
- **Connection pooling** (`pool_size=5, max_overflow=10, pool_pre_ping=True`).
- **Redis cache-aside** on the Gold read path (one cache entry per view per user; month filter applied in app so cache isn't fragmented).
- **Materialized views** = pre-aggregation, so dashboard reads don't re-scan raw transactions.
- **Per-user indexes** on `(user_id, year_month)` etc.
- **Batch processing:** `insert_silver_batch` / `upsert_connector_batch` insert sets of rows.
- **Scheduled / async-ish processing:** GitHub Actions **cron** jobs run the connector sweep, weekly digest, and data-retention purge off the request path.

### (B) Interview answers
- **"How would you scale this?"** "The API is stateless, so step one is just more replicas
  behind a load balancer with the DB connection pool tuned. Reads are already cached in Redis
  and served from materialized views. The next bottleneck is ingestion, which I'd move to async
  workers."
- **"1 million users?"** "Partition `transactions` (by `user_id` hash and/or `year_month`),
  add read replicas for the dashboard, scale the API horizontally, and move Gold to incremental
  refresh. For cross-user analytics I'd offload to a warehouse so OLTP isn't competing with
  heavy scans."
- **"Large transaction history?"** "Range-partition by month and only refresh the affected
  partitions/aggregates; archive cold partitions to cheaper storage."
- **"Optimize dashboard queries?"** "They already read pre-aggregated matviews through Redis.
  Beyond that: covering indexes matching the exact group-bys, and pagination on the raw list."
- **"Separate OLTP and OLAP?"** "Today it's one Postgres doing both. In production I'd keep
  Postgres as the OLTP store and stream changes (CDC/Debezium or scheduled extracts) into an
  OLAP warehouse — Snowflake/BigQuery/Synapse — where analytics and ML run without touching the
  transactional DB."

**Current vs production-scale design (good framing to volunteer):**

| Concern | Current | Production-scale |
|---|---|---|
| Ingestion | Inline in request (SERIALIZABLE txn) | Queue + async workers, DLQ |
| Aggregation | Full matview refresh after each ingest | Incremental refresh / CDC-driven summary tables |
| Analytics store | Same Postgres (OLTP) | Separate OLAP warehouse |
| Scheduling | GitHub Actions cron | Airflow/Prefect/Dagster |
| Caching | Redis cache-aside | + CDN for static, query result cache |
| Scaling unit | 1 container | Autoscaled replicas + read replicas + partitioning |

### (C) Production improvements
Kafka/queue ingestion, warehouse + dbt models, incremental loads, partitioning — detailed in §13.

---

## 10. Security

### (A) What's actually built (this project is unusually strong here)
- **Authentication:** Supabase JWT, verified server-side via `get_user(token)` (handles HS256→ECC key rotation).
- **Authorization / user isolation:** **Row-Level Security on every user table**. The app
  sets `SET LOCAL app.user_id = :uid` per transaction; policies enforce
  `user_id = current_setting('app.user_id')`. Plus a **second layer**: a least-privilege
  runtime DB role (`spendtrail_app_rt`, `NOBYPASSRLS`, owns nothing) so RLS is a real
  boundary, not a no-op (migration `008`).
- **Encryption at rest:** **Fernet** (AES-128-CBC + HMAC) for connector credentials and
  sensitive fields; keys come from **Azure Key Vault** (`core/key_vault.py`) with env fallback;
  prod **refuses to auto-generate** an ephemeral key.
- **Encryption in transit:** DB connection **must** use `sslmode=require`+ (`_assert_ssl_enforced`); HTTPS-redirect middleware; security-headers middleware.
- **PII masking:** account/card numbers masked to last 4 at the Silver layer (`masker.py`); **log PII scrubber** redacts amounts/descriptions/account numbers and card-number patterns.
- **Secrets management:** Key Vault + env; `.env` git-ignored; secrets never logged.
- **SQL-injection prevention:** all queries are **parameterized** (SQLAlchemy `text()` with bound params) — no string interpolation of user input.
- **Input sanitization:** Pydantic + transformer + DB constraints.
- **CORS:** open in dev, locked via `API_CORS_ORIGINS` in prod.
- **Brute-force protection:** `login_attempts` with lockout; **suspicious-login email** alerts on new IP.
- **Audit log:** append-only `audit_events` (logins, exports, AI queries, link/unlink, upload/delete) — UPDATE/DELETE revoked from the runtime role.
- **GDPR:** data export (`/account/export`, rate-limited), account deletion (cascade), data-retention auto-purge, privacy policy.

### (B) Interview answers
- **"How did you secure the project?"** "Auth is Supabase JWT verified server-side. Isolation
  is Postgres row-level security on every table, backed by a least-privilege DB role so it's a
  genuine second layer, not just app-side filtering. Sensitive data is Fernet-encrypted at rest
  with keys in Azure Key Vault, TLS is enforced on the DB connection and over HTTP, account
  numbers are masked at the Silver layer, and logs are scrubbed of PII. Queries are fully
  parameterized, and I keep an append-only audit log of sensitive actions."
- **"How do you ensure one user can't see another's expenses?"** "Two ways. Every query runs
  with `app.user_id` set and RLS policies filter on it at the database level — even a buggy
  query physically can't return another user's rows. And the app connects as a role that can't
  bypass RLS. So isolation doesn't depend on me remembering a `WHERE user_id = ...` in every
  query."
- **"How do you protect sensitive financial data?"** "Masking at Silver, Fernet encryption for
  credentials and sensitive fields, Key Vault for the keys, TLS in transit, PII-scrubbed logs,
  and a retention policy that auto-purges old data."
- **"What security improvements would you add?"** "MFA, field-level encryption for more
  columns, automated key rotation on a schedule (the rotation function exists — I'd automate
  it), pen-testing, and a WAF/rate-limiter at the edge."

### (C) Production improvements
MFA, automated key rotation, secret scanning in CI, WAF + global rate limiting, RLS coverage
tests in CI, and SOC2-style access reviews.

---

## 11. Analytics and Reporting

### (A) What's actually built
- **Gold views:** monthly spend by category, all-time category totals, top merchants (ranked),
  monthly debit/credit/income totals, income by source.
- **Computed analytics (`pipeline/analytics.py` etc.):**
  - **50/30/20** (`classify_503020`) — Needs/Wants/Savings via `BUCKET_MAP`.
  - **Recurring/subscription detection** (`detect_recurring_expenses`) — merchants in ≥2 months with low coefficient of variation in amount.
  - **Budget vs actual** (`budget_manager.compute_budget_vs_actual`).
  - **Financial health score** (`health_score.py`), **forecasting** (`forecast.py`), **net worth** (`net_worth.py`).
  - **Cash-flow Sankey**, income-vs-expense, net savings over time (React tabs).
- **AI / RAG:** transactions embedded (Voyage `voyage-3.5-lite`, 1024-dim) into pgvector; "Ask AI" embeds the question, retrieves nearest RLS-scoped transactions, and grounds an Anthropic LLM answer (`llm_analyst.py`, `rag_indexer.py`).
- **ML categorization:** TF-IDF + logistic regression (`ml_categorizer.py`) with a `user_corrections` feedback loop.

### (B) Interview answer — "How does SpendTrail generate insights from raw expense data?"
> "Raw statements come in as messy text. I clean and categorize them into the Silver
> transactions table, then aggregate into Gold materialized views — monthly spend, category
> totals, top merchants. On top of Gold I run pure-Python analytics: a 50/30/20 needs-vs-wants
> split, recurring-subscription detection by looking for merchants that repeat monthly with
> stable amounts, budget-vs-actual, and a health score. The most advanced part is the AI
> assistant: I embed every transaction into a vector store and do retrieval-augmented
> generation, so a user can literally ask 'what were my biggest expenses last month' and get a
> grounded answer."

Maps to DE layers: **Raw** (Bronze PDF) → **Cleaned** (Silver `transactions`) →
**Aggregated** (Gold matviews) → **Serving** (Redis + `/gold`) → **Dashboard** (React/Plotly + AI).

### (C) Production improvements
Pre-compute more metrics as scheduled jobs, add cohort/trend analytics in a warehouse, and
add anomaly detection ("you spent 3× your usual on dining this week").

---

## 12. ETL / ELT Mapping

### (A) What's actually built — it's a hybrid, lean toward ETL with ELT-style Gold
- **Extract:** PDF/CSV upload or connector API pull.
- **Transform:** in Python *before* load — parse, clean, mask, dedup, categorize, FX-normalize.
- **Load:** into the Postgres `transactions` table (Silver).
- **Then ELT-style:** the **Gold layer is computed *inside* the database** as materialized
  views (transformation runs in SQL after data is loaded) — that's the "T after L" of ELT.

So: **ETL** from source → Silver, and **ELT** from Silver → Gold.

### (B) Interview answer — "Is your project ETL or ELT? How?"
> "It's a hybrid, and I can point to exactly where each is. From source to Silver it's ETL — I
> transform in Python first (parse the PDF, clean, mask PII, deduplicate, categorize) and then
> load clean rows into Postgres. From Silver to Gold it's ELT — the data's already loaded, and I
> transform it inside the database using materialized views with SQL aggregations. If I were
> scaling this, I'd push it fully toward ELT: load raw transactions first, then transform in the
> warehouse with dbt models building reporting marts."

**Improved ELT version (say as the future state):**
1. Land **raw** transactions (and even raw parsed rows) in a lake/warehouse.
2. Transform **in-warehouse** with dbt (staging → intermediate → marts).
3. Build **reporting marts** (monthly/category/merchant).
4. Serve dashboard metrics from the marts (or a serving cache).

### (C) Production improvements
dbt for the Silver→Gold transforms, incremental models, and a lake for raw retention (§13).

---

## 13. Production Data Engineering Improvements

For each: **what it is**, **why**, and **how to say it**. (None of these are built — present as roadmap.)

1. **Message queue / event ingestion (Kafka/Azure Event Hubs/SQS).**
   *What:* statements/sync events become messages; workers consume them.
   *Why:* decouples slow PDF parsing from the request; smooths spikes; enables retries/DLQ.
   *Say:* "I'd put a queue between upload and processing so ingestion is async and resilient."

2. **Workflow orchestration (Airflow/Prefect/Dagster).**
   *What:* replace GitHub Actions cron with a real scheduler + DAGs + retries + backfills.
   *Why:* visibility, dependencies, SLAs, lineage.
   *Say:* "Today the connector sweep and retention jobs run on GitHub Actions cron; I'd graduate
   them to Airflow DAGs for retries, backfills, and monitoring."

3. **dbt for transformations.**
   *What:* model Silver→Gold as version-controlled, tested SQL.
   *Why:* testable, documented, incremental, reusable.
   *Say:* "My materialized views become dbt models with built-in tests like not-null and unique."

4. **Cloud data warehouse (Snowflake/BigQuery/Redshift/Synapse).**
   *Why:* separate OLAP from OLTP; cross-user analytics without hurting the app DB.

5. **Data lake for raw transactions.**
   *Why:* cheap, durable, replayable raw zone (today Bronze is just the PDF in blob).

6. **Monitoring & alerting (Prometheus/Grafana, OpenTelemetry).** *Why:* SLOs, latency, sync success.
7. **Audit logs / lineage** — partially built (`audit_events`); extend with column-level lineage.
8. **Data-quality framework (Great Expectations / Pandera).** *Why:* gate loads on expectations, quarantine bad rows.
9. **CI/CD** — *built* (GitHub Actions test + deploy); would add staging + blue/green.
10. **Docker** — *built* (single-image Dockerfile + docker-compose).
11. **Cloud deployment** — *built* (Azure App Service, single image).
12. **RBAC** — partially built (DB role separation, admin token); would add app-level roles.
13. **Reporting marts** — Gold matviews today; would become dbt marts in a warehouse.
14. **Incremental loading** — *partially* built (connector `sync_cursor` watermark, plan lookback cap); would extend to incremental matview refresh + warehouse incremental models.

**How to frame the whole list:** "I built a vertical slice of a data platform — ingestion,
quality, a medallion warehouse, and serving — and I know exactly how each piece graduates to
production scale: a queue for ingestion, Airflow for orchestration, dbt + a warehouse for
transforms, and a data-quality framework as a gate."

---

## 14. Interview Questions & Answers (40+)

### Basic Project Questions
1. **Tell me about SpendTrail.** → See §1(B).
2. **Why did you build it?** "I wanted one place that consolidates spending across banks,
   cards, and crypto, and I wanted to learn data engineering hands-on — ingestion, data
   quality, a medallion warehouse, and serving — on a problem I actually care about."
3. **What problem does it solve?** "Financial data is fragmented and messy; SpendTrail unifies,
   cleans, and turns it into insights automatically instead of manual spreadsheet work."
4. **Who are the users?** "Individuals who bank across multiple institutions and want
   automatic, private spending analytics."
5. **What's the business value?** "It's the Mint/Plaid pattern — ingest external financial data,
   standardize it, monetize insights via a free/Pro model with Stripe."
6. **What did you personally build?** "All of it — the FastAPI backend, the Postgres schema and
   migrations, the parsing/ETL pipeline, the connectors, the React frontend, and the AI layer."

### Architecture Questions
7. **Explain the architecture.** → §3.
8. **Why this design?** "Separation of concerns: a thin React client, a FastAPI service holding
   business logic and the pipeline, and Postgres as the system of record. Ingestion and serving
   are deliberately separate paths."
9. **How does frontend talk to backend?** "REST/JSON over HTTPS with a Bearer JWT; structured
   error envelopes."
10. **Why FastAPI?** "Async, fast, Pydantic validation, and auto OpenAPI docs — ideal for a
    typed API."
11. **Why Medallion architecture?** "It cleanly separates raw (Bronze), clean (Silver), and
    aggregated (Gold), so I can rebuild downstream layers from raw and reason about data quality
    at each stage."
12. **Monolith or microservices?** "A modular monolith — one FastAPI service with clear module
    boundaries (routes/repos/pipeline). For this scale that's the right call; I'd split out the
    ingestion worker first if I needed to scale."

### Database Questions
13. **Explain your schema.** → §4(B).
14. **How do you store transactions?** "A wide Silver `transactions` table with typed columns,
    denormalized date parts for fast grouping, and a dedup hash with a unique constraint."
15. **How do you optimize queries?** "Per-user composite indexes, pre-aggregated materialized
    views, and a Redis cache on the read path."
16. **Primary/foreign keys?** "UUID PKs, FKs everywhere with ON DELETE CASCADE for clean
    multi-tenant deletes."
17. **Why Postgres over NoSQL?** "Money needs ACID, constraints, and relational joins; Postgres
    also gave me materialized views, RLS, and pgvector in one engine."
18. **How do you handle money values?** "`NUMERIC(12,2)` — never floats — with a CHECK that
    amount is positive; direction is a separate `transaction_type` column."
19. **Materialized views vs tables for Gold?** "Views let Postgres own the aggregation logic and
    refresh atomically; I add unique indexes so I can refresh CONCURRENTLY."

### Data Engineering Questions
20. **Where's the ETL?** → §12.
21. **How does data flow?** → §5.
22. **How do you ensure data quality?** → §7.
23. **How would you build analytics at scale?** → §9 / §13.
24. **What's your Bronze/Silver/Gold?** "Bronze = raw PDF in blob; Silver = cleaned, masked,
    de-duplicated transactions; Gold = aggregated materialized views."
25. **How do you handle schema changes?** "Numbered SQL migrations (001–028) tracked in a
    `schema_migrations` table, applied by a migrate role; idempotent with `IF NOT EXISTS`."
26. **Batch or streaming?** "Batch today — per-upload and scheduled connector sweeps. I'd add
    streaming with a queue if I needed near-real-time."
27. **How do you handle late/duplicate data?** "Idempotent loads — dedup hash for statements,
    upsert-by-external-id for connectors — so replays and re-syncs are safe."
28. **What's your watermark/incremental strategy?** "Connectors store a `sync_cursor`; I only
    pull since the last cursor, and there's a configurable historical lookback cap."

### API Questions
29. **What APIs did you build?** → §6.
30. **How do you validate requests?** "Pydantic at the edge, business rules in the transformer,
    DB constraints as the last line."
31. **How do you handle errors?** "Structured `APIError` codes for expected failures, a
    catch-all that logs and returns a safe 500, and retries for transient infra errors."
32. **How do you paginate / filter?** "Gold views accept a `months` filter; I'd add cursor
    pagination on the raw transaction list for scale."
33. **How is the API documented?** "Auto-generated OpenAPI/Swagger at `/docs` from the Pydantic
    models."

### Scalability Questions
34. **How would you scale this?** → §9.
35. **What if users 100×?** "Stateless API replicas, read replicas, partition transactions,
    incremental Gold refresh, and offload analytics to a warehouse."
36. **Large data volume?** "Range-partition by month, archive cold partitions, incremental
    loads."
37. **Optimize dashboard queries?** "They already hit cached materialized views; next is
    covering indexes and pagination."
38. **OLTP vs OLAP separation?** "Keep Postgres for OLTP, stream changes into a warehouse for
    OLAP via CDC or scheduled extracts."

### Security Questions
39. **How do you secure user data?** → §10.
40. **How do you prevent one user seeing another's data?** "Postgres row-level security on every
    table plus a non-bypassing DB role — isolation is enforced in the database, not just app
    code."
41. **How do you protect financial data?** "Fernet encryption at rest with Key-Vault-managed
    keys, PII masking at Silver, TLS in transit, scrubbed logs, and an append-only audit trail."
42. **SQL injection?** "Every query is parameterized through SQLAlchemy — no string
    concatenation of user input."
43. **Secrets?** "Azure Key Vault with env fallback; `.env` git-ignored; prod refuses to run
    with a missing/ephemeral encryption key."

### Production Readiness Questions
44. **What would you improve?** → §13.
45. **How would you deploy it?** "It's already containerized as a single image and deployed via
    a GitHub Actions pipeline to Azure App Service; I'd add a staging environment and blue/green."
46. **How would you monitor it?** "Sentry + structured JSON logs today; I'd add metrics,
    tracing, and SLO-based alerting on error rate, latency, and sync success."
47. **How do you test it?** "829 test functions across 62 files, including integration tests
    that prove RLS isolation and the FK cascade behavior, run in CI on every push."

---

## 15. STAR Stories

**1. Technical challenge — cross-page PDF parsing bug.**
- **S:** Bank of America statements split a transaction section across PDF pages; the parser lost section context, so every row on later pages was tagged `debit`.
- **T:** Fix mislabeled direction without forcing users to re-upload thousands of statements.
- **A:** Built `_correct_direction()` in the transformer — regex patterns for unambiguous credit (PAYROLL, DIRECT DEPOSIT, REFUND…) and debit (POS PURCHASE, ATM WITHDRAWAL…), applied at Silver→Gold build time so it corrects existing data transparently, and only overrides when exactly one pattern matches.
- **R:** Income/expense splits became correct retroactively, all 50/30/20 and cash-flow charts fixed, no re-upload required, covered by tests.

**2. Database design decision — multi-tenant isolation.**
- **S:** Multi-user financial app; a single missed `WHERE user_id=...` could leak another person's finances.
- **T:** Make isolation systemic, not per-query discipline.
- **A:** Enabled **Row-Level Security** on every table with `app.user_id` set per transaction, *and* (migration 008) introduced a least-privilege runtime DB role that can't bypass RLS and owns nothing, with Gold refresh allowed only via a SECURITY DEFINER function.
- **R:** Isolation is enforced at the database layer as a real second line of defense; integration tests assert a user can't read another user's rows.

**3. Performance optimization — dashboard read path.**
- **S:** Dashboards re-aggregating raw transactions on every load would get slow as history grows.
- **T:** Make analytics reads fast and cheap.
- **A:** Pre-aggregated Gold as **materialized views** with unique indexes (refreshable CONCURRENTLY), refreshed after each ingest, and added **Redis cache-aside** in `/gold` (one entry per view, month filter applied in app to avoid cache fragmentation).
- **R:** Dashboard reads hit cache/pre-computed views instead of scanning raw data; cache is busted precisely on new ingests.

**4. Bug fixed — duplicate transactions on connector re-sync.**
- **S:** Connectors (e.g. Plaid) re-send the same records on every sync; the original dedup hash (date|desc|amount) could both false-collide distinct records and duplicate updated ones.
- **T:** Make re-syncs idempotent and correct.
- **A:** Added `external_id` + a **partial unique index** `(user_id, source, external_id)` and switched connector loads to `INSERT ... ON CONFLICT ... DO UPDATE` (upsert), keyed by the provider's stable id.
- **R:** Re-syncs update in place instead of duplicating; bank/manual rows (NULL external_id) are exempt from the index.

**5. Scalability improvement (proposed).**
- **S:** PDF parsing runs inline in the upload request; fine for one user, a bottleneck at scale.
- **T:** Remove slow work from the request path.
- **A (plan):** Accept the upload, enqueue a job (Kafka/SQS), return 202; a worker parses and loads idempotently; UI polls status; orchestrate with Airflow.
- **R (expected):** Faster perceived uploads, spike resilience, retries/DLQ for poison files.

**6. Security improvement — encryption key handling.**
- **S:** Connector credentials and sensitive fields are encrypted with Fernet, but an ephemeral key would silently destroy data on restart.
- **T:** Manage keys safely across environments.
- **A:** Pulled keys from **Azure Key Vault** via Managed Identity with env fallback, made **prod refuse to auto-generate** a key, and wrote a byte-level **key-rotation** function (re-encrypt old→new in one atomic transaction).
- **R:** No plaintext keys in app settings; safe rotation runbook; prod can't boot into a data-losing state.

**7. Data-quality issue — silent bad rows.**
- **S:** Some parsed rows had null dates or non-positive amounts.
- **T:** Keep garbage out of analytics.
- **A:** Layered validation — transformer drops null-date/zero-amount rows and coerces types; connectors enforce a `validate()` contract; DB CHECK/UNIQUE constraints as the final guardrail.
- **R:** Gold analytics only ever see clean, positive, correctly-typed transactions. (*Improvement to mention:* a quarantine table + reconciliation report so dropped rows are observable, not silent.)

**8. Production-readiness — testing & CI.**
- **S:** Solo project handling money — regressions are expensive.
- **T:** Ship confidently.
- **A:** Built 829 tests including integration tests that prove RLS isolation and FK-cascade cleanup; wired GitHub Actions to run tests on push and deploy a single Docker image; added scheduled jobs for connector sync, weekly digest, and data-retention purge.
- **R:** Every change is gated by CI; sensitive behaviors (isolation, cascade, retention) are covered.

---

## 16. Resume Bullet Points

### Version 1 — Simple
- Built **SpendTrail**, a full-stack personal-finance app (FastAPI + React + PostgreSQL) that ingests bank-statement PDFs and live bank feeds and turns them into spending analytics.
- Designed a **Bronze→Silver→Gold data pipeline** that parses, cleans, de-duplicates, and aggregates transactions.
- Implemented **secure multi-tenant access** with JWT auth and PostgreSQL row-level security.
- Added an **AI assistant** answering natural-language questions about a user's spending.
- Wrote **800+ automated tests** and a GitHub Actions CI/CD pipeline with Docker deployment.

### Version 2 — Strong Data Engineering
- Architected a **Medallion (Bronze/Silver/Gold) data platform** on PostgreSQL: raw statements in Azure Blob (Bronze), a cleaned/masked/de-duplicated `transactions` table (Silver), and **materialized-view reporting marts** refreshed per ingest (Gold).
- Built a resilient **ingestion layer** for 10+ bank PDF formats plus API connectors (Plaid, Salt Edge, India Account Aggregator, Splitwise, crypto), with **idempotent loads** (dedup-hash unique constraints + upsert-by-external-id) and **incremental sync** via cursor watermarks.
- Engineered **data-quality controls** end to end: type/null/amount/direction validation, a canonical-record validation contract, and DB-level CHECK/UNIQUE constraints; multi-currency normalization via a daily FX cache.
- Implemented **reliability patterns**: SERIALIZABLE pipeline transactions, exponential-backoff retries (tenacity) for transient DB/Azure failures, network-outside-transaction connector syncs, and recoverable raw layer.
- Delivered **security & compliance**: row-level security with a non-bypassing least-privilege DB role, Fernet **encryption at rest** with Azure Key Vault, enforced TLS, PII masking + log scrubbing, append-only audit log, and GDPR export/retention.
- Optimized the serving layer with **Redis cache-aside** over pre-aggregated views and **per-user composite indexing**; added **pgvector + RAG** (Voyage embeddings + Anthropic) for natural-language analytics.
- Established **engineering rigor**: 829 automated tests (incl. RLS-isolation and cascade integration tests) and GitHub Actions CI/CD with containerized single-image deployment and scheduled batch jobs.

---

## 17. Final Interview Pitch

### 30-second
> "SpendTrail is a personal-finance data platform I built end to end. It ingests messy
> bank-statement PDFs and live bank and crypto feeds, runs them through a Bronze–Silver–Gold
> pipeline on PostgreSQL — cleaning, masking, de-duplicating, and aggregating — and serves
> analytics and an AI assistant through a FastAPI backend and React frontend. It's fully
> multi-tenant with row-level security and encryption at rest, and it's got 800+ tests and a
> CI/CD pipeline. I treated it as a data-engineering problem first: reliable ingestion, data
> quality, and a warehouse-style serving layer."

### 60-second
> "SpendTrail solves a real problem — financial data is scattered across banks, cards, and
> crypto in messy, inconsistent formats. I built a platform that ingests all of it, both
> bank-statement PDFs and live API feeds like Plaid, and standardizes it.
>
> Architecturally it's a Medallion pipeline on PostgreSQL: raw statements land in Azure Blob as
> Bronze, then I parse, clean, mask PII, de-duplicate and categorize into a Silver transactions
> table, and aggregate into Gold materialized views for monthly spend, categories, and top
> merchants. A FastAPI backend serves those through a Redis cache to a React dashboard, and
> there's an AI assistant built on pgvector RAG that answers spending questions in plain
> English.
>
> On the data-engineering side I focused on the things that actually matter in production:
> idempotent loads so re-syncs never duplicate, validation at three layers plus database
> constraints, SERIALIZABLE transactions and retry logic for reliability, and security via
> row-level security and encryption at rest. It has 800+ tests and a Dockerized CI/CD pipeline.
>
> If I scaled it, I'd move ingestion to a queue with async workers, orchestrate with Airflow,
> and push transforms into dbt on a cloud warehouse to separate OLTP from OLAP."

### 2-minute (detailed)
> "SpendTrail is a personal-finance data platform — think the Mint or Plaid pattern. The core
> problem is that everyone's financial data is fragmented and messy: different banks, different
> PDF layouts, credit cards, crypto wallets, all in formats that don't talk to each other. I
> wanted one system that ingests all of it and turns it into clean, trustworthy insights.
>
> I designed it as a data pipeline first. It follows a Medallion architecture on PostgreSQL.
> Raw bank-statement PDFs go into Azure Blob storage as the Bronze layer — that's my durable,
> replayable source of truth. A detector identifies which of ten-plus banks the statement is
> from and picks the right parser. Then a transformer cleans the data into Silver: it drops bad
> rows, normalizes text, masks account numbers down to the last four digits, fixes debit-credit
> direction with a regex pass — which actually fixed a real cross-page parsing bug — and
> de-duplicates using a hash with a unique constraint. Clean rows land in a wide transactions
> table with denormalized date columns so analytics grouping is fast. From there, the Gold
> layer is a set of materialized views — monthly summaries, category totals, ranked top
> merchants — that I refresh after every ingest.
>
> Besides PDFs, there's a connector framework: Plaid for US banks, Salt Edge for Europe, India's
> Account Aggregator, Splitwise, and crypto. Those pull from APIs incrementally using a cursor
> watermark and upsert by the provider's record id, so re-syncs are idempotent.
>
> The backend is FastAPI with 25-plus routers; the frontend is React. Everything is multi-tenant
> with PostgreSQL row-level security backed by a least-privilege database role, so user isolation
> is enforced in the database, not just in my code. Sensitive data is Fernet-encrypted at rest
> with keys in Azure Key Vault, TLS is enforced, logs are PII-scrubbed, and there's an
> append-only audit log. Reads go through a Redis cache, and there's an AI assistant using
> pgvector retrieval-augmented generation.
>
> For reliability I use SERIALIZABLE transactions on the pipeline, exponential-backoff retries
> for transient failures, and I keep network calls outside DB transactions. It has 829 automated
> tests, including integration tests that prove isolation and cascade behavior, and a GitHub
> Actions CI/CD pipeline that deploys a single Docker image to Azure.
>
> If I were taking it to large scale, I know exactly the moves: a message queue and async
> workers for ingestion, Airflow for orchestration, dbt and a cloud warehouse to separate
> analytical from transactional workloads, table partitioning, and a data-quality framework like
> Great Expectations. So it's a complete vertical slice of a data platform, and I can talk
> through how every layer graduates to production."

---

### Honest "not-built-yet" list (so you never get caught out)
Say "future improvement" for: Kafka/queue ingestion, Airflow/Prefect orchestration, dbt,
a cloud data warehouse, a data lake (Bronze is just blob today), Great Expectations / formal
data-quality gates, a quarantine/reconciliation table, OpenTelemetry tracing/metrics, MFA,
automated key rotation, and table partitioning. Everything else in this doc is in the code.
