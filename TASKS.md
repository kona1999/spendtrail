# SpendTrail — Project Task Board
> Auto-loaded by Claude Code via CLAUDE.md.
> Update checkboxes as tasks complete. Format: `- [x]` = done, `- [ ]` = pending.
> Last updated: 2026-07-01

---

## 📊 Progress Summary

| Sprint   | Total | Done | Remaining |
|----------|-------|------|-----------|
| Sprint 1 | 6     | 6    | 0         |
| Sprint 2 | 10    | 10   | 0         |
| Sprint 3 | 13    | 13   | 0         |
| Sprint 4 | 12    | 12   | 0         |
| Sprint 5 | 8     | 8    | 0         |
| Sprint 6 | 16    | 16   | 0         |
| Sprint 7 | 13    | 13   | 0         |
| Sprint 8 | 3     | 3    | 0         |
| Backlog  | 1     | 0    | 1         |
| **Total**| **82**| **81**| **1**     |

---

## 🔴 SPRINT 1 — Foundation & Auth *(Start here)*

### 🗄️ Database
- [x] `T001` · **[Critical]** · Migrate from CSV/JSON flat files to PostgreSQL
- [x] `T002` · **[Critical]** · Design DB schema — users, transactions, budgets, goals

### 🔐 Authentication
- [x] `T003` · **[Critical]** · Replace custom auth with Supabase Auth
- [x] `T004` · **[High]**     · Add OAuth login — Google
- [x] `T008` · **[High]**     · Add password reset flow

### 🛡️ Security
- [x] `T010` · **[Critical]** · Audit PII masking — airtight before public users upload bank statements

---

## 🟠 SPRINT 2 — API Layer, Observability & Mobile

### 🔌 API Layer
- [x] `T005` · **[Critical]** · Build FastAPI layer wrapping pipeline logic
- [x] `T006` · **[High]**     · Expose pipeline endpoints — /ingest, /gold, /budget
  - _api/ package with Supabase JWT auth, /ingest (PDF upload + list + delete), /gold/{view}, /budget GET/PUT + /budget/actuals. 14 endpoint tests passing._

### 🌐 Frontend
- [x] `T007` · **[High]**     · Migrate Streamlit to React frontend
  - **Status (2026-05-29):** ✅ Complete. All 9 dashboard tabs + PDF upload + home panels + manual entry + currency/theme switching ported. React frontend is now feature-complete vs Streamlit.
  - **Done:**
    - `web/` scaffold: Vite + React 18 + TS + Tailwind + react-router + @tanstack/react-query + @supabase/supabase-js
    - Supabase auth (email/password + Google OAuth + password reset + OTP magic-link)
    - JWT bearer interceptor on axios → FastAPI
    - API auto-provisions users on first login (`api/deps/auth.py` — was a real bug: Streamlit had this path, FastAPI didn't, so React-first users got 403 `user_unknown`)
    - 3 new API endpoints: `api/routes/analytics.py` (/503020, /health_score), `api/routes/goals.py` (full CRUD)
    - All 9 tabs: Overview, Income vs Exp, Budget, 50/30/20, Cash Flow (Sankey — forced plotly basic→full bundle), Subscriptions, Transactions, Health, Goals
    - **PDF upload** (📤 Upload tab) — file picker + drag-drop → POST `/ingest` (with duplicate→overwrite prompt), imported-statements list with delete → `/ingest/uploads`. `web/src/tabs/UploadTab.tsx`, `web/src/hooks/useUploads.ts`, api client in `web/src/lib/api.ts`. Mutations invalidate all gold-derived queries (gold/budget-actuals/503020/health_score/goals) so the dashboard refreshes on import/delete.
    - **Home panels** (🏠 Home tab, now the landing tab) — `web/src/tabs/HomeTab.tsx` composing 6 surfaces under `web/src/components/home/`: AlertsStrip (`/alerts`, per-session dismiss), ForecastStrip (`/forecast`, hidden on day 1), NetWorthPanel (new `GET /analytics/net_worth` endpoint wrapping `pipeline/net_worth.compute_net_worth`, assets/liabilities proportion bar + breakdown lists), AccountsPanel + DebtsPanel (full inline CRUD → `/accounts`, `/debts`), ExportsPanel (period selector → blob download of `/exports/transactions.xlsx` + `/exports/summary.pdf` via axios so the JWT is attached). Data layer in `web/src/hooks/useHome.ts`; account/debt mutations invalidate `net_worth`.
    - **Manual entry** (✍️ Manual tab) — new `api/routes/manual.py` (registered in `api/main.py`): `GET /manual/meta` (income/expense categories + payment modes, public — no per-user data), `GET /manual` (list + income/expense totals), `POST /manual`, `DELETE /manual/{id}`, all wrapping `pipeline/manual_transactions.py` which refreshes Gold views on write. Frontend `web/src/tabs/ManualTab.tsx` (expense/income toggle, date/amount/desc/category/payment-mode form, recent-entries list with delete) + `web/src/hooks/useManual.ts` (mutations invalidate all gold-derived queries incl. forecast).
    - **Currency switching** — `web/src/components/CurrencySelect.tsx` header dropdown (USD/INR/EUR/GBP/JPY/AUD/CAD); writes `localStorage.spendtrail.currencySymbol` and lifts the symbol into Dashboard state so the whole tab tree re-renders and every `fmtMoney()` picks up the new symbol.
    - **Theme toggle** — `web/src/components/ThemeToggle.tsx` (light/dark, persisted to `localStorage.spendtrail.theme`, pre-paint script in `index.html` avoids FOUC). Tailwind color tokens converted to CSS variables (`rgb(var(--color-x) / <alpha-value>)`) with light (`:root`) + dark (`.dark`) palettes in `index.css`; hardcoded `rgba(255,255,255,…)` card overlays replaced with a theme-aware `.card-subtle` class so cards stay visible in light mode. Verified both palettes via preview_inspect (dark `#0e1117` / light `#fff`) + light-mode screenshot.
  - **Done →** decide ADR 0001 (`docs/adr/0001-deployment-and-ci.md`) and tackle T026 → T024 → T025 in that order. D6 of the ADR (Streamlit's deprecation path) is now easy to answer: kill the Streamlit deploy at first prod release.
- [x] `T023` · **[High]**     · Mobile-responsive UI
  - _Deferred — superseded by T007 (React frontend). Deep Streamlit mobile work would be discarded by the React port. Mobile UX will be delivered as part of T007 with a mobile-first layout instead of retrofitting Streamlit._

### 🔒 Security
- [x] `T009` · **[Critical]** · Enable HTTPS with SSL — Let's Encrypt
  - _Cert issuance delegated to Azure App Service / GCP Cloud Run (automatic). Added SecurityHeadersMiddleware (HSTS/X-Frame-Options/Referrer-Policy/Permissions-Policy), HTTPSRedirectIfEnabledMiddleware (ENFORCE_HTTPS=true → 301), uvicorn --proxy-headers guidance, docs/DEPLOY_HTTPS.md covering both platforms. 8 tests passing._
- [x] `T014` · **[High]**     · Encrypt data at rest in PostgreSQL
  - _Minimal scope: platform disk encryption documented (Azure/GCP automatic AES-256), TLS to DB enforced at startup (sslmode=require), PGCRYPTO_KEY renamed → APP_ENCRYPTION_KEY with legacy fallback, docs/ENCRYPTION_AT_REST.md covering threat model and key rotation. 10 tests passing. Future: column encryption of email/description deferred (see doc)._

### 🔍 Observability
- [x] `T027` · **[High]**     · Add structured logging across all pipeline modules
  - _structlog with JSON (LOG_FORMAT=json) or console output, contextvars for request_id/user_id/bank, FastAPI middleware echoes X-Request-ID, orchestrator binds pipeline context. 4 tests passing._
- [x] `T028` · **[High]**     · Integrate Sentry for error tracking
  - _core/sentry.py with init_sentry() (no-op without DSN), wired into FastAPI + pipeline + Streamlit, user identification via auth dep. /debug/sentry endpoint behind ENABLE_DEBUG_SENTRY flag. 6 tests passing._
- [x] `T029` · **[High]**     · Add pipeline fault tolerance and retry logic
  - _core/retry.py with tenacity-backed retry_azure (network/5xx/throttle) and retry_db (serialization_failure/deadlock/conn loss) decorators. Azure ops + orchestrator DB transactions wrapped. 14 tests passing._

### 🧪 Testing
- [x] `T031` · **[High]**     · Wire pytest unit tests to real pipeline imports
  - _96 tests passing: masker, analytics, health_score, categorizer_

---

## 🔵 SPRINT 3 — Features, Infrastructure & LLM

### ✨ Missing Features
- [x] `T015` · **[Critical]** · Account balance tracking per user
  - _Minimal scope: accounts table (migration 003), account_repo CRUD + total_net_worth, REST endpoints (GET/POST/PATCH/DELETE /accounts), home-screen 🏦 panel with card grid + inline balance/nickname editing + net worth header. 13 tests passing. Migration applied to live DB._
- [x] `T016` · **[High]**     · Budget overspend alerts and notifications
  - _Live-computed scope: pipeline/alerts.py wraps compute_budget_vs_actual, GET /alerts endpoint, home-screen alerts strip with severity chips + per-session dismiss. 80%/100% thresholds. 10 tests passing. Email notifications deferred._
- [x] `T017` · **[High]**     · Debt and EMI tracking module
  - _Minimal scope: debts table (migration 004 — home/car/personal/credit_card/student/other), debt_repo CRUD + total_outstanding + total_monthly_emi, REST endpoints (GET/POST/PATCH/DELETE /debts), home-screen 💳 panel with outstanding + monthly EMI burden header, per-debt cards, inline edit. 17 tests passing. Migration applied to live DB._
- [x] `T018` · **[High]**     · Month-end spend forecasting
  - _Minimal scope: pipeline/forecast.py with blended (0.6 pace + 0.4 baseline) model, per-category + total projections, confidence buckets (low/medium/high based on day of month), status vs budget (under/pace/over/no_budget). GET /forecast endpoint. Home-screen forecast strip with status-colored projected value and confidence pill (hidden on day 1). 14 tests passing._
- [x] `T019` · **[Medium]**   · Subscription and bill manager UI
  - _Minimal CRUD scope: subscriptions table (migration 005) with billing cycles (weekly/monthly/quarterly/yearly) and status (active/paused/cancelled), subscription_repo with cycle_to_monthly normalization + total_monthly_cost + active_count, REST endpoints (GET with optional status filter, POST/PATCH/DELETE), home-screen 🔁 panel with monthly burden + active count header, per-sub cards with due-date countdown, inline edit. 20 tests passing. Coexists with Tab 6 auto-detection._
- [x] `T020` · **[Medium]**   · Export transactions and summaries to PDF/Excel
  - _Excel + basic PDF scope: pipeline/exporter.py with build_excel_workbook (4 sheets: Transactions / Monthly Summary / Category Totals / Budget vs Actual via openpyxl) and build_pdf_report (one-page report with KPI tiles + top-10 categories + budget tables via reportlab). REST endpoints (GET /exports/transactions.xlsx, GET /exports/summary.pdf) with period filter and streaming response. Home-screen 📥 panel with period selector + preview + build/download buttons. 11 tests passing. Charts deferred (would require kaleido)._

### 🏗️ Infrastructure
> ✅ **ADR 0001 accepted 2026-05-29** (`docs/adr/0001-deployment-and-ci.md`) — all 6 decisions locked. These are now UNBLOCKED. Recommended order: **T026 → T024 → T025**.

- [x] `T024` · **[High]**     · Containerize app with Docker
  - _ADR D1+D2 implemented: **single multi-stage image** (`Dockerfile`) — Stage 1 builds the React SPA (node:20), Stage 2 (python:3.11-slim, non-root) installs deps, copies the app + `web/dist`, and serves it. `api/main.py` gained a `RUN_MODE=prod` switch that prefixes all routers with `/api` and mounts `StaticFiles(html=True)` last as the catch-all; dev (no prefix, Vite serves the SPA) is unchanged. `ENV RUN_MODE=prod` is baked into the image so it's always the prod artifact. `docker-compose.yml` + `scripts/docker_smoke_test.sh` give a local Postgres-backed smoke test; `.env.docker.example` documents required secrets._
  - _**Fixed 3 bugs in the WIP**: (1) CMD ran `python migrate.py` (the one-shot flat-file ETL) → now `python -m database.migrate` (the idempotent schema runner, matching CI); (2) `api/deps/auth.py` + `api/routes/goals.py` import from `dashboard/`, which `.dockerignore` excluded → would `ModuleNotFoundError` at startup; now the two non-UI modules (`supabase_client.py`, `goals_manager.py`) are let through and COPYd while the Streamlit UI stays out; (3) Dockerfile injected `VITE_API_BASE` but the frontend reads `VITE_API_URL` → renamed (Dockerfile + compose)._
  - _Verified at the Python level (prod mode: 42 `/api` routes incl. `/api/health`, SPA mounted, `dashboard/` imports resolve; dev mode unchanged). **Smoke test PASSED** on the user's Mac (Docker 29.5.2) 2026-05-30: `bash scripts/docker_smoke_test.sh` built the image, booted the container (schema migrations ran), and confirmed `/api/health → 200` + `/ → 200` (SPA). Full chain works._
  - _Image trimmed (done): `requirements-prod.txt` is the backend-only subset (drops streamlit/streamlit-plotly-events/plotly, ~100 MB+); Dockerfile installs it instead of `requirements.txt`. Smoke test re-run green on the slimmer image (build ~62s, `/api/health` + `/` → 200). Remaining follow-up (deferred): relocate the two shared modules out of `dashboard/` to drop the legacy coupling._
- [x] `T025` · **[High]**     · Deploy on Azure App Service or GCP Cloud Run
  - _ADR D1/D4/D5 implemented: `.github/workflows/deploy.yml` — `workflow_dispatch` trigger; builds single image with React build args baked in, pushes two tags (`latest` + git SHA) to ACR, deploys the SHA-pinned image to Azure App Service via `azure/webapps-deploy@v3`, polls `/api/health` until 200. `docs/DEPLOY_AZURE.md` covers the full one-time Azure setup: create ACR + App Service Plan + Web App, VNet integration to Postgres, Application Settings for all runtime secrets, GitHub Secrets checklist, and rollback procedure._
- [x] `T026` · **[High]**     · Setup CI/CD with GitHub Actions
  - _`.github/workflows/test.yml` (on push to any branch + PR): pytest-only per ADR D3. Provisions an ephemeral `postgres:16` service container and runs `python -m database.migrate` before `pytest` so the suite is DB-ready and broken migrations are caught in CI. Env: localhost `AZURE_POSTGRES_URL` (TLS check bypassed), `DB_REQUIRE_SSL=false`, throwaway Fernet `APP_ENCRYPTION_KEY`, no `SENTRY_DSN` (Sentry no-op). `requirements-test.txt` adds `pytest` (httpx/sqlalchemy/psycopg2/cryptography already in requirements.txt). **Note:** the whole suite (251 tests, verified green locally in a CI-like env) currently mocks `get_conn` — no test touches a real DB yet, so the Postgres service is future-proofing the ADR decision, not a present need. The migrate step is unverified locally (no Docker here) but the same DDL already applies to the live Azure Postgres._
- [x] `T030` · **[Medium]**   · Cache Gold data in Redis for multi-user performance

### 🤖 LLM Integration
- [x] `T032` · **[High]**     · Integrate Claude API — install anthropic SDK
  - _`anthropic>=0.40` added to requirements.txt + requirements-prod.txt. `ANTHROPIC_API_KEY` set in App Service Application Settings._
- [x] `T033` · **[High]**     · Build llm_analyst.py — context builder from Gold layer
  - _`pipeline/llm_analyst.py`: loads monthly_totals, category_totals, top_merchants, monthly_summary from DB via transaction_repo; builds compact Markdown context (last 6 months totals, top-10 categories, top-10 merchants, 3-month category pivot); calls claude-sonnet-4-6 with finance-analyst system prompt. Returns reply string._
- [x] `T034` · **[High]**     · Add Ask AI chat tab to dashboard
  - _`api/routes/ai.py`: POST /ai/chat (message + history → reply). `web/src/tabs/AskAITab.tsx`: chat UI with message bubbles, 4 starter prompts, loading/error states, auto-scroll. "Ask AI" card added to HomeLauncher core panels._

---

## 🟡 SPRINT 4 — Polish, Compliance & Monetization

### ✨ Features
- [x] `T021` · **[Medium]**   · Tax-deductible expense tagging and year-end report
- [x] `T022` · **[Medium]**   · Net worth snapshot — assets vs liabilities
  - _pipeline/net_worth.py aggregates assets (accounts: checking/savings/investment/other) vs liabilities (card_accounts statement balances + debts + manual credit_card accounts). Renders on the Accounts panel: hero card with net worth + assets/liabilities totals + proportion bar, plus side-by-side breakdown lists._

### 🛡️ Compliance
- [x] `T011` · **[High]**     · GDPR compliance — data deletion on request
  - _`pipeline/account_deletion.py` erases in priority order: Azure blobs (Bronze PDFs + Silver CSVs, collected from upload rows + silver/{uid} prefix sweep) → Postgres users row (ON DELETE CASCADE clears all child tables) → Supabase Auth identity (service-role client). Partial failures recorded, never block financial-PII erasure. `user_repo.delete_user()`/`get_auth_info()`, `supabase_client.get_supabase_admin()`. `DELETE /account` with email-confirmation guard. Frontend: Privacy & Data tab danger zone (type-email-to-confirm → signout). 9 tests. `SUPABASE_SERVICE_ROLE_KEY` set in App Service._
- [x] `T012` · **[High]**     · Privacy policy and consent screens
  - _`web/src/content/PrivacyPolicy.tsx` — GDPR-style policy (who/what/protection/sharing/retention/rights), [placeholders] to fill before launch. Public `/privacy` route + in-app Privacy & Data tab. Signup consent checkbox (blocks account creation until accepted) + persistent footer link on login._
- [x] `T013` · **[High]**     · Basic penetration testing — auth bypass, SQL injection
  - _`tests/test_security_pentest.py` (29 tests, runs in CI): auth bypass (missing/malformed/forged/exception tokens → 401, no-leak sweep across all endpoints), SQL injection (payloads inert via parameterized queries + Gold view whitelist + bound id params), IDOR (OpenAPI scan: no client-supplied user_id in path/query/body; RLS scoping verified). `docs/SECURITY_AUDIT.md` — full posture writeup, no high/critical findings, low-risk follow-ups noted._

### 🤖 LLM — Advanced
- [x] `T035` · **[Medium]**   · Implement RAG with pgvector for large datasets
  - _migration 007 (pgvector extension + `transaction_embeddings` table: `vector(1024)`, HNSW cosine index, RLS-isolated, FK CASCADE from transactions). `pipeline/embeddings.py` (Voyage `voyage-3.5-lite`, graceful no-op when `VOYAGE_API_KEY` unset — mirrors Sentry). `database/repos/embedding_repo.py` (upsert/search_similar via `<=>` + vector-literal binding, no extra pkg/count). `pipeline/rag_indexer.py` (batched `index_user` + best-effort `index_new_for_user` write hook + CLI). Retrieval wired into `llm_analyst._build_context(query=...)` → "Relevant Transactions" section (RAG tokens metered by T036). Write hooks in orchestrator + manual route. Backfill via `POST /ai/reindex` (+ CLI). CI service image → `pgvector/pgvector:pg16`. `voyageai>=0.3` in both requirements. 22 new tests (329 total, all green). `docs/RAG_PGVECTOR.md` covers Azure `azure.extensions` allow-list + deploy/backfill steps. **Deployed 2026-06-02:** VECTOR allow-listed on `spendtrail-db-1`; migration 007 applied on container boot (`migrate && uvicorn`, health 200); `VOYAGE_API_KEY` set in App Service; deploy.yml run succeeded; 104 existing transactions backfilled via `POST /ai/reindex` (`indexed:104, total:104`)._
- [x] `T036` · **[Medium]**   · Add token cost controls and usage tracking per user
  - _migration 006 (ai_usage table — per-call tokens + USD cost, RLS-isolated). `database/repos/ai_usage_repo.py`: per-model pricing map ($/MTok), compute_cost(), record_usage(), monthly_usage() aggregate, AI_MONTHLY_TOKEN_CAP config (default 500k tokens/user/month; 0 disables). `llm_analyst.chat()` returns ChatResult (reply + token counts from response.usage). `api/routes/ai.py`: enforces cap before each call (429 ai_quota_exceeded when exceeded), records usage after, new GET /ai/usage. `AskAITab.tsx`: usage footer (token/cap bar + cost) loads on mount + updates per reply. 15 new tests (266 total). Migration applied to live DB._

### 💰 Monetization
- [x] `T037` · **[Medium]**   · Define freemium pricing model and feature tiers
  - _Free + Pro ($5/mo, $48/yr). Pro-only: Ask AI (RAG), unlimited bank uploads, exports; Free keeps all dashboards/forecasting/net-worth + 3 uploads/mo + a 20k-token AI taste. `core/plans.py` is the single source of truth (limits/catalog, env-tunable). migration 009 (`users.plan` + CHECK). Enforcement reuses existing machinery: plan-aware AI cap (`ai_usage_repo.monthly_token_cap(plan)`), upload cap in `/ingest` (402 `upgrade_required`), exports Pro-gate (`require_pro` → 403). New `GET /plan` (auth: plan+limits+usage) + public `GET /plans` (catalog). Frontend: `usePlan` hook, header `PlanBadge` (Free→Upgrade), public `/pricing` placeholder rendering the catalog (full page=T039, checkout=T038). 24 new tests (373 total green); tsc clean. **⚠️ Incident during dev:** a local pytest run reached PROD via `.env` (firewall open) and applied migrations 008+009 + left two login-enabled test roles in prod; remediated (dropped `spendtrail_test_ro`, set `spendtrail_app_rt` NOLOGIN+no-pw); **prod data confirmed intact**. Hardened `tests/conftest.py` to refuse any non-local DB host (`ALLOW_NONLOCAL_TEST_DB` override). Not deployed yet._
- [x] `T038` · **[Medium]**   · Integrate Stripe for subscription payments
- [x] `T039` · **[Medium]**   · Build marketing landing page

### 🧪 Testing
- [x] `T041` · **[High]**     · Integration tests — API and DB round trips
  - _First real-DB test layer (prior 329 tests all mocked `get_conn`). `tests/conftest.py` harness: auto-skip when no Postgres reachable (fast 3s probe), idempotent migrate, `admin_engine` (superuser — also what `get_conn` uses, mirroring the RLS-bypassing prod app role) + `lowpriv_ro_engine` (NOSUPERUSER/NOBYPASSRLS, for the RLS backstop), `make_user`/`clean_db`/`user_conn`. `pytest.ini` registers `integration` marker. 19 integration tests in `tests/integration/`: db round trips (silver→gold aggregates, dedup, amount/type CHECK, FK cascade), two-user isolation, API round trips (/manual,/budget,/accounts,/gold), RLS backstop. **Security fix folded in (TDD):** found + closed a cross-user Gold-layer leak — `get_all_transactions`, the 5 `mv_*` Gold queries, and `goal_repo.list_goals` isolated by RLS only, but matviews can't carry RLS and the prod app role bypasses RLS (must, to REFRESH), so they leaked across users. Added explicit `WHERE user_id = NULLIF(current_setting('app.user_id',true),'')::uuid` to all 3 sites (RLS kept as 2nd layer). 8 isolation tests failed pre-fix, green post-fix. Full suite: 348 with DB / 329 + 19 skipped without. CI test.yml comment updated; integration suite runs in CI against the pgvector service. **Follow-up flagged:** verify/harden prod DB role privileges (own matviews but keep base-table RLS)._
- [x] `T042` · **[Medium]**   · E2E tests with Playwright — PDF upload to dashboard

---

## 🟣 SPRINT 5 — External Connectors
> ✅ **ADR 0002 accepted 2026-06-05** (`docs/adr/0002-external-connectors.md`) — all 7 decisions locked.
> Build the framework first, then connectors by risk (wallet → Splitwise → exchange).
> Recommended order: **TC01 → TC02 → TC03/TC04 → TC05 → TC06 → TC07 → TC08**.

### 🏗️ Framework (the shared 80%)
- [x] `TC01` · **[High]**     · Connector framework — `pipeline/connectors/base_connector.py` ABC (`authenticate()`, `sync(user_id, since)`)
  - _`pipeline/connectors/` package. `base_connector.py`: canonical output contract (`CanonicalTransaction` — maps to the `transactions` table, positive amount + debit/credit, plus the new `external_id` upsert key; `BalanceSnapshot` — net-worth ledger line for holdings/balances so they aren't double-counted as spend, T022; `SyncResult` envelope with `cursor` watermark for incremental polling). `BaseConnector` ABC (`authenticate()` + `sync(user_id, since)`), `ConnectorError`/`AuthenticationError`/`SyncError`, and a provider registry (`@register` / `get_connector` / `available_providers`) mirroring `pipeline.detector.get_parser`. Framework-only — no network/DB. 32 tests passing (`tests/test_connectors.py`)._
- [x] `TC02` · **[High]**     · Migration 012 — `connections` table (encrypted creds, RLS) + `source`/`external_id` on transactions (upsert key)
  - _`database/migrations/012_connectors.sql`: `connections` table (RLS-isolated, `credentials_enc` holds Fernet ciphertext only, `sync_cursor`/`last_synced_at`/`last_error`, status CHECK active/paused/error/revoked); `transactions` gains `external_id` + `connection_id` (FK ON DELETE CASCADE → unlink removes derived txns, T011); partial UNIQUE index `(user_id, source, external_id) WHERE external_id IS NOT NULL` (bank/manual rows exempt). `pipeline/crypto.py`: `encrypt_str`/`decrypt_str`/`encrypt_json`/`decrypt_json`. `database/repos/connection_repo.py`: CRUD with credential encryption at the app layer — `get_credentials()` is the only decrypt path, `_row_to_dict()` never leaks creds; `update_sync_state()` with ""→clear / msg→record / None→untouched error semantics. `transaction_repo.upsert_connector_batch()`: `ON CONFLICT (user_id, source, external_id) DO UPDATE` so re-syncs update in place; connector dedup_hash derived from `source|external_id`. 21 tests (`tests/test_connections.py`). Full suite 431 passed / 28 skipped. **⚠️ Migration NOT applied to prod** (no local Docker to verify; per the T037 incident, holding for explicit go-ahead — DDL runs on next container boot via `migrate &&` or locally with Docker)._
- [x] `TC03` · **[High]**     · Background sync — `POST /connections/sync` + scheduled job + per-connection "Sync now"
  - _`pipeline/connectors/sync_service.py`: `sync_connection()` reads cursor+creds in a short txn, does the provider call with NO db txn held, then upserts + `refresh_views` + advances cursor in a SERIALIZABLE pipeline txn (mirrors `orchestrator.run_pipeline`); `ConnectorError`/unknown-provider → status='error'+`last_error` (recorded, not raised), success clears it; `sync_user()` (active only) + `sync_all()` global fan-out (enumerates owners via `connection_repo.list_due_user_ids` on a non-RLS pipeline conn, re-enters per-user with RLS). CLI entrypoint `python -m pipeline.connectors.sync_service` for the platform scheduler. `api/routes/connections.py` (registered in `api/main.py`): GET `/connections` (+ linkable providers), POST (link, validates against `KNOWN_PROVIDERS`, creds encrypted by repo), DELETE (cascade unlinks txns, T011), POST `/connections/sync` (sync all mine), POST `/connections/{id}/sync` ("Sync now"). Watermark made symmetric in TC01 (`sync(user_id, cursor)` in ↔ `SyncResult.cursor` out). Balances validated+counted, net-worth persistence deferred to TC05. **Cron wired (2026-06-05):** token-guarded `POST /connections/sync/all` (`verify_sync_token` checks `X-Connector-Sync-Token` vs `CONNECTOR_SYNC_TOKEN` via `hmac.compare_digest`; unset env → 404 so it can't be probed) + `.github/workflows/connector-sync.yml` (6-hourly cron + manual dispatch) which POSTs to the deployed app so no DB/encryption secrets touch CI; `docs/DEPLOY_AZURE.md` documents `CONNECTOR_SYNC_TOKEN` (App Service) + `APP_BASE_URL`/`CONNECTOR_SYNC_TOKEN` (GitHub Secrets). **Migration 012 → applies on next deploy** (container CMD is `python -m database.migrate && uvicorn`; runner is idempotent, discovers `012_connectors.sql` via sorted glob — confirmed, nothing run against prod). 19 tests (`tests/test_connector_sync.py`); full suite 450 passed / 28 skipped. **Remaining follow-ups:** no concrete connector registered yet (TC05–TC07), so sync reports unknown-provider until then; "Sync now" React UI lands with the connector tabs._
- [x] `TC04` · **[Critical]** · Connector security — encrypt creds at rest, account-deletion revocation, consent UI, read-only key enforcement
  - _Creds-at-rest landed in TC02. This task: (1) **Revocation** — `BaseConnector.revoke(credentials)` default no-op hook + `sync_service.revoke_credentials()` (best-effort, False on unknown/failed, never raises); wired into `account_deletion.delete_account` as step 1.5 (revoke upstream grants BEFORE the DB cascade destroys the encrypted creds; `connections_revoked` count; survives errors) and into unlink `DELETE /connections/{id}` (revoke outside the txn, then delete → cascade removes txns). (2) **Consent gate** — `POST /connections` requires `consent:true` (400 `consent_required` otherwise); `pipeline/connectors/consent.py` per-provider disclosures (accesses/stores/stores_secret/read_only/note) exposed at `GET /connections/consent` so enforcement + the eventual UI share one source. (3) **Read-only** — `BaseConnector.requires_read_only_key` flag + the exchange disclosure spells out "create a READ-ONLY key, write access rejected" (TC07 honors the flag in authenticate()). 12 tests (`tests/test_connector_security.py`); full suite 462 passed / 28 skipped. Consent **screen** (React) lands with the connector UI in TC05–TC07; the API gate is enforced now regardless of client._

### 🔌 Connectors (by risk, lowest first)
- [x] `TC05` · **[Medium]**   · Crypto wallet connector — public address → holdings → net worth (no secrets stored)
  - _First concrete connector. `pipeline/connectors/crypto_wallet.py` (`@register` `crypto_wallet`, `requires_credentials=False`): validates a public EVM address (`0x`+40 hex), resolves holdings → USD → `BalanceSnapshot`s (assets, `external_id = addr:chain:contract/symbol`), no transactions, stateless (cursor=None). `pipeline/connectors/wallet_providers.py`: pluggable `resolve_holdings(address)` with **Zerion** default (HTTP Basic, EVM multi-chain, dust filter <$1), graceful no-op when `WALLET_API_KEY` unset (mirrors Voyage pattern); `WALLET_PROVIDER` selects backend. **Balances persistence** (deferred from TC03): migration 013 `connection_balances` (RLS, replace-all per connection, FK CASCADE) + `database/repos/balance_repo.py` (`replace_connection_balances`/`list_balances`); sync engine now persists balances each sync (empty snapshot clears stale, e.g. emptied wallet). **Net worth (T022) wired**: `pipeline/net_worth.py` adds connection balances as a 4th source (assets/liabilities). Registered via `pipeline/connectors/__init__.py` bottom import. Connector consumes httpx (already a dep). 17 tests (`tests/test_crypto_wallet.py`); full suite 479 passed / 28 skipped. **Deploy:** `WALLET_API_KEY` App Service setting + migration 013 documented in `docs/DEPLOY_AZURE.md`; applies on next deploy. **Caveat:** if `WALLET_API_KEY` is unset in prod, a wallet sync resolves to [] and clears that wallet's stored balances — set the key before linking wallets. "Add wallet" React UI + on-chain tx history are follow-ups._
- [x] `TC06` · **[Medium]**   · Splitwise connector — your share → expense, net balance → net-worth receivable/payable
  - _`pipeline/connectors/splitwise.py` (`@register` `splitwise`, `requires_credentials=True`). **Auth: personal API-key paste** (owner decision — no OAuth redirect/callback; reuses the existing encrypted-credential link flow). Emits both kinds: each expense's **owed_share** → `CanonicalTransaction` (debit/expense, `external_id=splitwise:expense:{id}`; skips settlement payments, deleted, and zero-owed); each friend's net balance → `BalanceSnapshot` (positive = friend owes you = asset, negative = liability; per-currency). Incremental via ISO `updated_after` cursor. `SplitwiseClient` (httpx, bearer, 401/403→AuthenticationError) behind a `make_client()` factory seam for test injection; pure `expense_to_transaction`/`friend_to_balances` helpers. 18 tests (`tests/test_splitwise.py`); full suite 497 passed / 28 skipped. **v1 limitation:** an expense deleted upstream after a prior sync is skipped but its already-stored txn isn't removed (upsert has no delete) — follow-up. OAuth + "Connect Splitwise" React UI deferred._
- [x] `TC07` · **[Medium]**   · Crypto exchange connector — `ccxt`, read-only keys; trades → transactions, balances → net worth
  - _`pipeline/connectors/crypto_exchange.py` (`@register` `crypto_exchange`, `requires_credentials=True`, **`requires_read_only_key=True`**). Auth: read-only API key+secret(+password) for any of ccxt's ~100 exchanges; validated offline in `authenticate()`, exchange-id/key confirmed on first ccxt call. **Read-only by construction** — only calls `fetch_balance`/`fetch_ticker`, never a trade/withdraw method (universal key-scope introspection isn't possible across ccxt, so the guarantee is loud consent disclosure + read-only calls + user-restricted key). `value_balances()` pure valuation (stablecoins 1:1, else spot ticker via USDT/USD/USDC, dust <$1 dropped, sorted desc) → `BalanceSnapshot` assets → net worth. `ccxt>=4.3` added to both requirements; **lazily imported** (suite confirmed offline — `ccxt not in sys.modules`). `ExchangeClient` + `make_client()` seam; auth-vs-sync error classification. **v1: balances only** — trade/deposit history → transactions + cost-basis deferred (ADR D6). 13 tests (`tests/test_crypto_exchange.py`); full suite 510 passed / 28 skipped. React UI deferred._

### 💰 Monetization
- [x] `TC08` · **[Low]**      · Plan-gate connectors to Pro (reuse `require_pro`)
  - _`core/plans.py`: `connectors_enabled(plan)` (Pro-only) + added to `plan_limits` (`GET /plan`) and the Pro feature in `public_catalog` ("External connectors — Splitwise & crypto auto-sync"). `api/routes/connections.py`: `require_connectors_pro` dep (403 `upgrade_required` with connector-specific copy) gates the 3 mutating endpoints — `POST /connections` (link), `POST /connections/sync`, `POST /connections/{id}/sync`. **Left open to Free:** `GET /connections`, `GET /connections/consent`, and `DELETE` (so lapsed users can still view/unlink). Sweep also honors the gate — `sync_service.sync_user` skips non-Pro users (covers downgraded accounts the cron would otherwise sync). 6 tests added; full suite 514 passed / 28 skipped._

### 🌐 Frontend
- [x] `TC-UI` · **[Medium]** · Connector React UI — Connections tab
  - _`web/src/tabs/ConnectionsTab.tsx` (Pro-gated via `usePlan`; lists connections with status/last-synced/error chips, "Sync now"/"Sync all"/Unlink, "Add connection" with per-provider credential fields — wallet address / Splitwise key / exchange id+key+secret+passphrase — plus the consent disclosure rendered from `GET /connections/consent` and a required consent checkbox). `web/src/hooks/useConnections.ts` (mutations invalidate connections + net_worth + gold). Types/fns in `web/src/lib/api.ts` (+`connectors` on `PlanInfo.limits`). Routed at `/dashboard/connections`; nav in desktop Sidebar (Manage) + mobile More menu + MobileDashboard switch. `tsc --noEmit` clean; `npm run build` passes. E2E spec deferred (T042 infra)._

> **Open owner call (non-blocking):** consider Plaid/Teller live bank sync before Splitwise/exchange — same framework, likely higher user value. See ADR 0002 D6 strategic note.

---

---

## 🔒 SPRINT 6 — Privacy First (Bank Connectors + No Gaps)
> Primary goal: zero privacy gaps before real bank connections go live.
> Build in order: Tier 1 → Tier 2 → Tier 3 → Tier 4.
> Recommended order within tiers: P001 → P002 → P003 → P004 → P005 → P006 → P007 → P008 → P009 → P010 → P011 → P012 → P013 → P014 → P015 → P016.

---

### 🔴 TIER 1 — Critical (must complete before any real bank connection goes live)

- [x] `P001` · **[Critical]** · AI data disclosure consent — one-time gate before first AI query
  - _Problem: `AskAITab` says "Claude has read your Gold-layer data" but never tells the user their financial data leaves the server to Anthropic's API. Voyage AI (embeddings) is also undisclosed in the UI._
  - _Build: (1) New DB column `users.ai_consent_at TIMESTAMPTZ` (migration 015). (2) `GET /ai/consent-status` → `{consented: bool}`. (3) On first visit to AskAI tab, show a blocking modal listing exactly what data is sent: "Your transaction history, categories, and amounts will be sent to Anthropic's Claude API and Voyage AI to answer your question. Anthropic does not train on API data. You can disable AI features at any time in Settings." — user must click "I understand, continue". (4) Consent stored server-side (not just localStorage) so it's auditable. (5) Add Voyage AI to the privacy policy third-party list._

- [x] `P002` · **[Critical]** · Plaid integration — backend connector + OAuth link token exchange
  - _Problem: There is no way to connect a real bank account without the user handing over their bank password to SpendTrail. That is unacceptable. Plaid handles the bank auth in their own iframe — SpendTrail only ever receives a read-only `access_token`._
  - _Build: (1) `pip install plaid-python`. (2) `pipeline/connectors/plaid.py` — `PlaidConnector(BaseConnector)`, `provider="plaid_bank"`, `requires_read_only_key=True`. `authenticate(creds)` validates `access_token` + `item_id`. `sync(user_id, cursor)` calls `plaid.transactions_sync()` (incremental cursor-based) → `CanonicalTransaction` list + `BalanceSnapshot` for each account. `revoke(creds)` calls `plaid.item_remove()`. (3) `api/routes/plaid.py` — `POST /plaid/link_token` (calls Plaid API, returns `link_token` to frontend; products=["transactions"] ONLY — never "auth" or "identity"), `POST /plaid/exchange_token` (swaps `public_token` → `access_token` + `item_id`, encrypts and stores in connections table). (4) Register in `api/main.py`. (5) Add to `consent.py` DISCLOSURES: accesses=["transaction history", "account balances"], stores=["encrypted Plaid access token", "transactions and balances"], note="SpendTrail connects via Plaid — you log in to your bank in Plaid's interface, never on SpendTrail. SpendTrail requests read-only access and cannot initiate payments."_

- [x] `P003` · **[Critical]** · Plaid Link React UI — OAuth iframe + Connections tab update
  - _Problem: The existing `ConnectionsTab` uses credential form fields (API key paste). Plaid uses an OAuth iframe (`react-plaid-link`) — completely different UX._
  - _Build: (1) `npm install react-plaid-link`. (2) New `web/src/components/PlaidLink.tsx` — calls `GET /plaid/link_token`, opens Plaid Link iframe on success, on `onSuccess(public_token)` calls `POST /plaid/exchange_token`, then invalidates connections query. Shows a consent summary before opening the iframe. (3) Update `ConnectionsTab.tsx` — add "Connect Bank Account" button (Pro-gated) that uses `PlaidLink`. Existing crypto/Splitwise form flow unchanged. (4) Display Plaid-sourced connections with institution name + account mask (e.g. "Chase ••••4242")._

- [x] `P004` · **[Critical]** · Plaid webhook endpoint — signature verification + re-auth alerts
  - _Problem: Plaid sends webhooks when a bank session expires (`LOGIN_REQUIRED`), when new transactions arrive, and when an item has an error. Without this, users with expired bank sessions silently get stale data — and have no idea._
  - _Build: (1) `POST /plaid/webhook` — verify `Plaid-Verification` header using `plaid.webhook_verification_key_get()` + the raw request body (HMAC SHA-256). Reject with 400 if invalid — never process unverified webhooks. (2) Handle `TRANSACTIONS` → `DEFAULT_UPDATE`: trigger a background `sync_connection()` for the affected item. (3) Handle `ITEM` → `ERROR` (`LOGIN_REQUIRED`): set connection status to `error`, set `last_error="LOGIN_REQUIRED"` — surfaces in ConnectionsTab as a "Reconnect" prompt. (4) Handle `ITEM` → `PENDING_EXPIRATION`: set status to `pending_expiration`, show warning in UI. (5) Tests: valid sig → processed; invalid sig → 400; wrong body → 400._

---

### 🟠 TIER 2 — High (before public launch)

- [x] `P005` · **[High]** · Azure Key Vault — move Fernet key out of env vars
  - _Problem: `APP_ENCRYPTION_KEY` is an environment variable. If the App Service configuration is leaked (misconfigured IAM, screenshot, CI log), all stored credentials (Plaid tokens, Splitwise keys, exchange API keys) are decryptable. An env var is a single point of failure._
  - _Build: (1) Create Azure Key Vault `spendtrail-kv` (Terraform or portal). (2) Store `APP_ENCRYPTION_KEY` as a secret in Key Vault. (3) In `pipeline/crypto.py`, if `AZURE_KEY_VAULT_URL` is set: fetch the key from Key Vault using `azure-keyvault-secrets` + `azure-identity` (DefaultAzureCredential — works in App Service via Managed Identity, zero secrets needed). Cache in memory after first fetch. (4) App Service: enable system-assigned Managed Identity, grant it `Key Vault Secrets User` role. Remove `APP_ENCRYPTION_KEY` from App Settings. (5) Fallback: if no Key Vault URL, read from env (keeps local dev working). (6) `docs/DEPLOY_AZURE.md` update._

- [x] `P006` · **[High]** · Log PII scrubbing — strip financial data from structlog output
  - _`core/logging.py`: `PIIScrubber` structlog processor inserted into `shared_processors` before the renderer. Redacts fields named `amount`, `balance`, `description`, `merchant`, `account_number` → `[REDACTED]`; truncates `sql`/`query` to 80 chars; strips card-number patterns (`\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b`) from all string values. 11 new tests in `tests/test_logging.py`; 595 passing._
  - _Problem: `T027` added structlog but error paths may log `description` (merchant names), `amount`, `category`, or raw SQL params that contain financial data. Logs in Azure are visible to anyone with App Service access and potentially to Sentry._
  - _Build: (1) `core/logging.py` — add a `PIIScrubber` structlog processor that: replaces any field named `amount`, `balance`, `description`, `merchant`, `account_number` with `[REDACTED]`; truncates `sql` / `query` fields to the first 80 chars (removes values); strips any string matching a card-number pattern (`\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b`). (2) Insert the scrubber into the processor chain in `core/logging.py` before the renderer. (3) Tests: log a record with a `description` field → `[REDACTED]` in output; log a record with `amount=1234.56` → `[REDACTED]`._

- [x] `P007` · **[High]** · Privacy policy — fill every placeholder, add all third parties
  - _`web/src/content/PrivacyPolicy.tsx`: effective date → June 10, 2026. Third-party list now adds **Zerion** (public wallet address → balances, no private keys), **user-chosen crypto exchange** (read-only API key, no trades/withdrawals), **Sentry** (anonymized stack traces, financial values scrubbed — ties to P006). Voyage AI reworded ("an Anthropic company"). **Data residency:** "All data stored in Microsoft Azure, East US region" added to the Azure line. **Retention:** "Transaction data retained for 24 months from upload date" + per-account erasure on deletion (the 24-month number P012 will enforce). Plaid/Anthropic/Voyage disclosures were already present from P001/P002. Contact email set to `kvm1806@icloud.com` (single `PRIVACY_CONTACT_EMAIL` constant, used in all 3 places). Verified rendered at `/privacy` (public route); `tsc --noEmit` clean._
  - _Problem: `T012` notes "[placeholders] to fill before launch" — never done. Current policy mentions Azure and Anthropic but is missing: Voyage AI (embeddings), Plaid (bank data), Zerion (crypto wallet lookups), ccxt-connected exchanges (user-chosen), Sentry (error traces), and the data residency region._
  - _Build: Update `web/src/content/PrivacyPolicy.tsx`: (1) Third-party section — add Voyage AI ("transaction descriptions sent for semantic search; Anthropic company"), Plaid ("bank credentials handled in Plaid's interface; never seen by SpendTrail"), Zerion ("public wallet addresses queried for balances"), user-chosen crypto exchange ("your exchange API key is used read-only"), Sentry ("anonymized error stack traces"). (2) Data residency: "All data stored in Microsoft Azure, East US region." (3) Retention: "Transaction data retained for 24 months from upload date; deleted on account deletion." (4) Contact: fill in real email address. (5) Effective date: today._

- [x] `P008` · **[High]** · Plaid data scope enforcement — transactions only, never auth/identity
  - _Problem: Plaid supports many "products" — `auth` (can initiate ACH bank transfers), `identity` (returns full name/address/SSN), `investments`, `liabilities`. Requesting only `transactions` is a hard privacy boundary. It must be enforced in code, not just by convention._
  - _Build: (1) In `api/routes/plaid.py` `link_token` creation, hard-code `products=["transactions"]`. Add a CI test that asserts the Plaid client call never passes any other product. (2) In `PlaidConnector.authenticate()`, verify the item's available products list does not include `auth` — if it does, log a warning and refuse sync. (3) Update `consent.py` disclosure for `plaid_bank` to explicitly state: "SpendTrail requests read-only transaction data only. Payment initiation (ACH/wire) access is never requested." (4) Add to privacy policy._

---

### 🟡 TIER 3 — Medium (after launch, before growth)

- [x] `P009` · **[Medium]** · Historical data pull cap — 90 days on first sync, user-adjustable
  - _Migration `017_sync_lookback.sql`: `connections.sync_lookback_days INT NOT NULL DEFAULT 90` (0 = "All"). `connection_repo`: column exposed in `_SELECT_COLS`/`_row_to_dict`, `create_connection(sync_lookback_days=90)`, new `update_lookback_days()` + `_validate_lookback` (allowed {0,90,180,365}). **Enforcement:** `transactions/sync` has no server-side start_date, so `PlaidConnector` caps client-side — `BaseConnector.sync_lookback_days` attr set by `sync_service` from the connection row before `sync()`; `PlaidConnector._first_sync_cutoff()` drops txns older than `today - lookback` **only on the first backfill** (cursor=None); incremental syncs + 0/None ("All") uncapped. **API:** `GET /connections/{id}` (new) + `PATCH /connections/{id}` (new, `ConnectionUpdate`, 400 `bad_lookback` on invalid) both return `sync_lookback_days`; `ConnectionOut` gained the field; `/consent` still wins over `/{id}` (route order). **Frontend:** `HistoryDepth` selector (90d/6mo/1yr/All) per Plaid connection in `ConnectionsTab`, `useUpdateLookback` hook, `updateConnectionLookback`/`LOOKBACK_OPTIONS`/`Connection.sync_lookback_days` in `api.ts`; tsc + build clean. 16 new tests (4 Plaid first-sync caps in `test_plaid.py` + 12 repo/route in `test_connection_lookback.py`); full suite 628 passed / 34 skipped. **Migration 017 applies on next deploy** (additive, idempotent)._
  - _Problem: Plaid's `transactions_sync` on first call can return years of history. Pulling 5 years of transactions when the app only shows 12 months is unnecessary data exposure — more data held = more data at risk._
  - _Build: (1) `connections` table: add `sync_lookback_days INT DEFAULT 90` column (migration 016). (2) `PlaidConnector.sync()` — on first sync (cursor=None), pass `start_date = today - lookback_days` to Plaid. Subsequent syncs are incremental (cursor-based, no date filter needed). (3) `ConnectionsTab` — show a "History depth" setting per connection (90 days / 6 months / 1 year / All). (4) `GET /connections/{id}` returns `sync_lookback_days`. `PATCH /connections/{id}` allows updating it._

- [x] `P010` · **[Medium]** · GDPR data portability — full account export as ZIP
  - _`pipeline/data_export.py`: `gather_user_data(conn, user_id)` pulls 10 sections (user_profile / transactions / manual_entries / accounts / debts / goals / subscriptions / connections / tax_tags / ai_usage) via the existing RLS-scoped repos; `build_zip()` writes one `<name>.json` per section + a README into an in-memory `zipfile`. **Privacy invariants:** connections come from `list_connections` (metadata only — no `credentials_enc`); ai_usage is token counts/cost only (no prompt text); statement card/acct numbers already masked at Silver. `GET /account/export` (`api/routes/account.py`) returns `application/zip` as `spendtrail-export-{date}.zip`. **Rate-limit:** migration `018_export_ratelimit.sql` adds `users.last_export_at`; route returns 429 `export_rate_limited` within 24h (`EXPORT_COOLDOWN`), stamps `touch_last_export_at` on success. `user_repo` gained `get_profile`/`get_last_export_at`/`touch_last_export_at`. **Frontend:** `downloadMyData()` (reuses `downloadBlob` w/ JWT) + `ExportData` section in `PrivacyDataTab`; privacy policy portability bullet updated (P007). 8 tests (`tests/test_data_export.py`); full suite 636 passed / 34 skipped; tsc + build clean. **Migration 018 applies on next deploy** (additive)._
  - _Problem: T011 handles the right to erasure (delete). GDPR Article 20 also requires the right to portability — the user must be able to download everything SpendTrail holds about them in a machine-readable format. The current Excel export only covers transactions._
  - _Build: (1) `GET /account/export` — builds a ZIP in memory containing: `transactions.json` (all transactions), `accounts.json`, `debts.json`, `goals.json`, `subscriptions.json`, `manual_entries.json`, `connections.json` (metadata only — no credentials), `tax_tags.json`, `ai_usage.json` (token counts only), `user_profile.json` (email, plan, created_at). (2) StreamingResponse with `Content-Disposition: attachment; filename="spendtrail-export-{date}.zip"`. (3) Frontend: "Download my data" button in Privacy & Data tab (already exists as a danger-zone section). (4) Rate-limit: 1 export per 24 hours per user._

- [x] `P011` · **[Medium]** · Audit log — immutable record of sensitive data access
  - _Migration `019_audit_events.sql`: `audit_events` (id/user_id/event_type/`metadata JSONB`/created_at), RLS-isolated, FK CASCADE from users. **Append-only at the grant level** — `REVOKE UPDATE, DELETE` from `spendtrail_app_rt` (migration 008 default-grants all DML, so we revoke the mutating ones); the users-cascade still purges on account deletion (runs as constraint owner, T011). `database/repos/audit_repo.py`: `log_event` / `list_events` / `count_events` + 7 event-type constants. `api/audit.py`: best-effort `record(user_id, type, metadata)` — opens its own RLS conn AFTER the action commits and **swallows all errors** so audit never breaks a request. **Instrumented:** AI_QUERY (`ai.py` — model + token count, never prompt/reply text), DATA_EXPORT (`account.py`), STATEMENT_UPLOADED/DELETED (`ingest.py`), CONNECTION_LINKED (`connections.py` + `plaid.py`), CONNECTION_UNLINKED (`connections.py`), LOGIN (new `POST /account/audit/login`, stores client IP only; frontend `AuthContext` calls it once per tab session via `sessionStorage` guard). **`ACCOUNT_DELETED` intentionally omitted** — the audit row would cascade away with the user; it stays in server logs (`account_deletion_complete`). `GET /account/audit-log` paginated (limit 1–200/offset). **Frontend:** `AuditLogPanel` in PrivacyDataTab (react-query, friendly event labels + detail). 10 tests (`tests/test_audit_log.py`); full suite 646 passed / 34 skipped; tsc + build clean. Migration 019 applies on next deploy. **Note:** append-only REVOKE only bites under the prod role-split (test/CI use a superuser role) — same caveat as RLS._
  - _Problem: SpendTrail holds bank-grade financial data. GDPR accountability principle (Art. 5(2)) requires being able to demonstrate what happened to data. Currently there is no record of: who accessed their data, when exports were downloaded, when AI was queried, when connections were linked/unlinked._
  - _Build: (1) Migration 017: `audit_events` table — `id, user_id, event_type, metadata JSONB, created_at`. RLS: users see only their own rows. No UPDATE/DELETE allowed (append-only). (2) `database/repos/audit_repo.py` — `log_event(conn, user_id, event_type, metadata)`. (3) Instrument key actions: `LOGIN` (Supabase Auth hook or on first JWT validation), `DATA_EXPORT` (portability download), `AI_QUERY` (event type + token count — NOT the prompt or reply text), `CONNECTION_LINKED`, `CONNECTION_UNLINKED`, `ACCOUNT_DELETED`, `STATEMENT_UPLOADED`, `STATEMENT_DELETED`. (4) `GET /account/audit-log` → paginated list (user sees their own events). (5) Display in Privacy & Data tab._

- [x] `P012` · **[Medium]** · Data retention auto-purge — 24-month rolling window
  - _`pipeline/retention.py`: `retention_months()` (env `DATA_RETENTION_MONTHS`, default 24, ≤0 disables) + `cutoff_date()` (pandas `DateOffset` month math) + `purge_old_data(user_id)` (per-user primitive: delete txns older than cutoff, refresh Gold views) + `purge_all()` (sweep — enumerates distinct owners with old txns on a non-RLS pipeline conn, deletes per user with explicit `user_id` filter, **one** fleet-wide `refresh_views`). Embeddings cascade via the existing `transaction_embeddings` FK (migration 007); connections untouched. No migration needed. CLI entrypoint mirrors `sync_service`. **Route:** `POST /admin/retention/purge` in new `api/routes/admin.py`, guarded by the shared `verify_sync_token` — extracted `CONNECTOR_SYNC_TOKEN` guard into `api/deps/sync_token.py` (now reused by the connector sweep + retention; `connections.py` imports it, behavior unchanged). **Cron:** `.github/workflows/retention.yml` (monthly, 1st @ 03:30 UTC + manual dispatch) POSTs to the token-guarded endpoint — holds no DB/encryption secrets, reuses `APP_BASE_URL`/`CONNECTOR_SYNC_TOKEN`. Account deletion already erases via cascade — no change. `docs/DEPLOY_AZURE.md` updated (`DATA_RETENTION_MONTHS` knob + retention.yml secrets). 17 tests (`tests/test_retention.py`); full suite 612 passed / 34 skipped. **Not deployed** — DB-free change, applies on next deploy._
  - _Problem: Old transactions and their pgvector embeddings are stored indefinitely. A user who uploads statements for 5 years accumulates data far beyond what the app's 12-month dashboard uses. More data held = more data at risk in a breach._
  - _Build: (1) Config: `DATA_RETENTION_MONTHS=24` (default). (2) `pipeline/retention.py` — `purge_old_data(user_id)`: deletes transactions (+ cascade: embeddings via FK, connector-sourced via FK) older than `DATA_RETENTION_MONTHS`. Logs purge count. (3) Scheduled sweep: add to `connector-sync.yml` (or new `retention.yml`) — runs monthly, calls `POST /admin/retention/purge` (CONNECTOR_SYNC_TOKEN-guarded, same pattern as sync/all). (4) On account deletion: retention already handles this via cascade — no change needed. (5) Disclose retention period in privacy policy (P007 depends on this number)._

---

### 🟢 TIER 4 — Hardening (before scale)

- [x] `P013` · **[Low]** · Fernet key rotation — re-encrypt all credentials without downtime
  - _`pipeline/crypto.py`: `current_key()` (extracted `_resolve_key()` from `_get_fernet`) + `rotate_credentials_key(conn, old_key, new_key)` — selects all `connections.credentials_enc`, decrypts each Fernet token with the old key and re-encrypts the raw bytes with the new (no JSON round-trip, exact plaintext preserved), in the caller's single transaction (all-or-nothing). Idempotent: rows already under the new key are counted `skipped`; a row that decrypts under neither aborts with `ValueError` (no partial rotation). Returns `{rotated, skipped, total}`. **Route:** `POST /admin/rotate-encryption-key` (`api/routes/admin.py`) — new key in the `X-New-Encryption-Key` HEADER (not body → stays out of access logs), guarded by new `api/deps/admin_token.py` `verify_admin_token` (`ADMIN_TOKEN`, **separate** from the sync token; 404 when unset). Validates the new key is a real Fernet key (400), rejects same-as-current (400), runs on `get_pipeline_conn(None)`, 409 on wrong-old-key. **Runbook** added to `docs/ENCRYPTION_AT_REST.md` (generate → set ADMIN_TOKEN → curl rotate → swap secret + redeploy → revoke old; notes the brief sync-only window between rotate and redeploy). `ADMIN_TOKEN` documented in `docs/DEPLOY_AZURE.md`. 11 tests (`tests/test_key_rotation.py`). No migration._

- [x] `P014` · **[Low]** · Credential field masking in ConnectionsTab UI
  - _`web/src/tabs/ConnectionsTab.tsx`: new `CredentialField` component renders every secret field (Splitwise API key, exchange API key/secret/passphrase) masked (`type="password"`) with an eye/eye-off **show/hide toggle** (local state, `tabIndex={-1}`, `autoComplete/autoCorrect=off`, `spellCheck=false`). Wallet address stays plain `text` (it's public). The credential fields were already declared `type:"password"` in `PROVIDER_META`; this adds the reveal toggle the task asked for and routes all fields through the new component. **Saved connections** never display credentials — added a masked `🔑 ••••••••` chip on cards with `has_credentials`, tooltip "stored encrypted and never displayed; unlink and re-link to change them" (the "re-enter to update" UX). Frontend-only, no API change. `tsc --noEmit` clean; `npm run build` passes._

- [x] `P015` · **[Low]** · RAG vector retention — purge embeddings for deleted transactions
  - _`database/repos/embedding_repo.py`: `cleanup_orphaned_embeddings(conn, user_id)` — `DELETE FROM transaction_embeddings WHERE user_id = :uid AND NOT EXISTS (txn)` (explicit user_id scope, not just RLS, since the prod role bypasses RLS); returns rowcount, normally 0. Wired into `pipeline/retention.py` as a safety net after a purge: `purge_old_data` + `purge_all` call it for each user that had deletions (gated alongside the Gold refresh), logging `orphan_embeddings`. **Integration test** (`tests/integration/test_embeddings_cascade.py`): insert txn + embedding → delete txn → embedding gone (FK cascade, migration 007); + cleanup no-ops when consistent (skips if `transaction_embeddings` absent). 3 unit + 2 integration tests (`tests/test_rag_retention.py`). No migration (reuses the existing FK)._

- [x] `P016` · **[Low]** · Suspicious login email alert — notify on new device/location
  - _Migration `020_login_security.sql`: `users.last_known_ip TEXT` + `users.last_login_at TIMESTAMPTZ` (both nullable; NULL IP = no baseline → first sign-in only seeds). `user_repo`: `get_login_meta` (email + ip + last_login_at) / `update_login_meta`. `pipeline/login_alerts.py`: `should_alert(prev_ip, prev_login_at, new_ip)` (alert iff baseline exists, IP changed, AND prev login > 24h ago — avoids in-session IP churn), `notify_new_login` (best-effort email, **graceful no-op when `RESEND_API_KEY` unset** — mirrors Voyage/Sentry; posts to Resend via httpx otherwise), `process_login` (read baseline → decide → advance baseline → send). **Hook:** wired into the existing `POST /account/audit/login` (the once-per-session LOGIN ping from `AuthContext`, P011) — reuses `request.client.host`, no per-request write, wrapped so it never breaks the ping. (Chose the existing login ping over a new `PATCH /account/profile` / per-request write — same effect, far cheaper.) `RESEND_API_KEY`/`LOGIN_ALERT_FROM` documented in `docs/DEPLOY_AZURE.md`. 16 tests (`tests/test_login_alerts.py`); updated the audit-log route test to mock the new call. Migration 020 applies on next deploy. **Deferred:** a Supabase server-side Auth Hook (fires even when the SPA never loads) — the frontend ping covers the normal browser flow._

---

---

## 🟢 SPRINT 7 — Analytics & Engagement
> Primary goal: close the feature gap vs. Mint / YNAB / Copilot / Monarch Money.
> Sourced from a full code-review of pipeline/, api/, database/, and web/src/tabs/.
> Build in sub-sprint order: 7a (quick wins) → 7b (medium) → 7c (depth) → 7d (strategic).

---

### 🔴 SUB-SPRINT 7a — Quick Wins (all wire existing data, ship fast)

- [x] `I001` · **[High]** · Emergency fund ratio — add to health score
  - _Problem: `health_score.py` scores on savings rate, goal adherence, and spend trend only. "Do I have enough saved for an emergency?" is the #1 finance question and is entirely absent._
  - _Build: (1) In `pipeline/health_score.py`, add a 4th component `emergency_fund` (weight suggestion: 20%, rebalance existing three to 30/25/25). (2) Pull liquid savings from `account_repo.list_accounts()` — sum balances where `account_type IN ('checking','savings')`. (3) Pull `avg_monthly_spend` from Gold `monthly_totals` (3-month rolling average of debits). (4) `ratio = liquid_savings / avg_monthly_spend`. Score: ≥6 months → 100, 3–6 → 75, 1–3 → 40, <1 → 10. (5) Expose `emergency_fund_months` in the health score API response so the frontend can show "You have X months of expenses saved." (6) Update `HealthTab.tsx` component breakdown to include the new metric. Tests: mock accounts + gold → verify score contribution._

- [x] `I002` · **[High]** · Debt-to-income ratio — add to health score
  - _Problem: Users with high EMI burdens relative to income get the same health score as debt-free users. The data is already in `debts` and `income_df`._
  - _Build: (1) Add 5th component `debt_to_income` (weight suggestion: 15%, rebalance). (2) `total_monthly_debt = sum(debts.monthly_emi)` via `debt_repo.total_monthly_emi()`. (3) `monthly_income` from `income_df` average (last 3 months). (4) `dti = total_monthly_debt / monthly_income`. Score: <28% → 100, 28–36% → 75, 36–50% → 40, >50% → 10. Clamp to 50 if income data missing (same pattern as current savings rate fallback). (5) Expose `debt_to_income_pct` in API response. (6) `HealthTab.tsx` breakdown card. Tests: various DTI scenarios._

- [x] `I003` · **[High]** · Splitwise cash flow toggle
  - _Problem: `CashFlowTab.tsx` was deliberately patched to exclude Splitwise transactions. For users who split most expenses (rent, groceries, utilities), the Cash Flow tab understates actual spending significantly._
  - _Build: (1) Add a `showShared: boolean` toggle (default off) to `CashFlowTab.tsx` state. (2) When off, filter `source != 'splitwise'` (current behavior). When on, include Splitwise transactions but render their Sankey bars in a distinct color (e.g. `--color-accent` with 60% opacity, dashed border) with a legend chip "Shared expenses included". (3) The Splitwise data already flows into Gold from the connector — no API change needed. (4) Persist the toggle preference to `localStorage`. Tests: verify filter logic in the hook; visual check via screenshot._

- [x] `I004` · **[Medium]** · Streamlit deprecation plan + parity matrix
  - _Problem: Both `dashboard/` (Streamlit) and `web/` (React) are live. Any new feature added to one isn't in the other. No documented parity matrix exists._
  - _Build: (1) Create `docs/STREAMLIT_DEPRECATION.md` with: (a) parity matrix — every Streamlit tab mapped to React equivalent with status Complete / Partial / Missing; (b) freeze notice: "No new features in dashboard/ from Sprint 7 onwards — all work goes into web/"; (c) target: deprecate Streamlit at first paying user or by Sprint 8, whichever comes first. (2) Add a `DEPRECATION_NOTICE` banner to `dashboard/app.py` (shown to any user who lands on the Streamlit URL) pointing to the React app. (3) Update `CLAUDE.md` Common Tasks section to remove Streamlit chart instructions, replacing with React equivalents. No pipeline or API changes._

---

### 🟠 SUB-SPRINT 7b — Medium Effort

- [x] `I005` · **[High]** · Savings & debt-payoff goal types
  - _Problem: `GoalsTab.tsx` and `health_score.py` only handle `spending_limit` goals. YNAB's philosophy is saving toward targets, not just capping spend. Users can't set "Save $5,000 for vacation by December" or "Pay off credit card by March"._
  - _Build: (1) Migration: add `goal_type CHECK IN ('spending_limit','savings_target','debt_payoff')` + `target_amount NUMERIC` + `target_date DATE` + `linked_account_id UUID FK accounts` (for savings_target) + `linked_debt_id UUID FK debts` (for debt_payoff) to `goals` table. (2) `pipeline/goals_analytics.py` (new): `savings_progress(goal, accounts)` → `{current, target, pct, projected_date}`; `debt_payoff_projection(goal, debts)` → `{months_remaining, payoff_date, monthly_required}` using current balance + EMI. (3) `api/routes/goals.py`: update POST/PATCH to accept new fields; GET response includes analytics output. (4) `GoalsTab.tsx`: new goal type selector in the create form; savings goals show a progress bar + projected completion date; debt payoff goals show a paydown curve (simple SVG line chart). (5) `health_score.py`: `goal_adherence` component must weight all three goal types, not just spending limits. Tests: projection math, API round-trips, health score with mixed goal types._

- [x] `I006` · **[High]** · Email notification delivery layer
  - _Problem: `pipeline/alerts.py` computes budget threshold alerts. `login_alerts.py` (P016) already sends email via Resend. But budget/large-transaction alerts are pull-only — users must open the app to see them. Mint and Copilot push these proactively._
  - _Build: (1) Migration: `notifications` table — `(id, user_id, type, channel, payload JSONB, sent_at, read_at, created_at)`. Types: `budget_breach`, `large_transaction`, `low_balance`, `bill_due`. (2) `pipeline/notification_dispatcher.py`: `dispatch_email(user_id, type, payload)` — wraps Resend (reuse P016 pattern, no-op when `RESEND_API_KEY` unset). Renders HTML from templates per type. Records send in `notifications` table. (3) Wire alerts: `POST /connections/sync/all` sweep (TC03) calls `alerts.py` after each user sync → if any alert crosses threshold, dispatch. Bill-due alerts from `subscriptions` table (3 days before `next_due_date`). (4) `GET /notifications` (paginated, mark-read). Frontend: `NotificationsPanel` in HomeTab with unread count badge. Tests: dispatch mocks, dedup (same alert not re-sent within 24h), mark-read._

- [x] `I007` · **[High]** · AI weekly spending digest email *(new — not in original analysis)*
  - _Why: `llm_analyst.py` + RAG + Resend are all built. A weekly personalized insight email is a 10-line cron job — and no indie finance app does LLM-generated digests. Strong retention driver and a Pro-tier differentiator._
  - _Build: (1) `pipeline/digest.py`: `generate_digest(user_id)` — calls `llm_analyst.build_context()` (reuse existing), asks Claude for "top 3 spending observations from the past 7 days in 2 sentences each" (constrained prompt, ~300 tokens). Returns structured `{insights: [...], generated_at}`. (2) `notification_dispatcher.dispatch_digest(user_id, insights)` — renders a clean HTML email (weekly summary header + 3 insight cards). (3) `.github/workflows/digest.yml` — Monday 08:00 UTC, POSTs to a new token-guarded `POST /admin/digest/send-all` (same `verify_sync_token` pattern as retention/sync). (4) User opt-out: `users.digest_enabled BOOLEAN DEFAULT true` (migration). `PATCH /account/settings` to toggle. Frontend: digest toggle in Settings / Privacy tab. (5) Pro-gate: skip free users unless `digest_enabled` override. Tests: mock Claude call, HTML render, cron endpoint auth._

- [x] `I008` · **[Medium]** · Transaction splitting
  - _Problem: Every transaction is atomic — one merchant, one category. A Costco receipt with groceries + electronics distorts category analytics for both. YNAB and Copilot both support splits._
  - _Build: (1) Migration: `transaction_splits (id, transaction_id FK transactions ON DELETE CASCADE, user_id, amount, category, sub_category, note, created_at)`. RLS: `user_id = current_user_id()`. (2) `database/repos/split_repo.py`: `create_splits(conn, transaction_id, splits[])`, `list_splits(conn, transaction_id)`, `delete_splits(conn, transaction_id)`. (3) Gold aggregation: update `transaction_repo.get_all_transactions()` — UNION of (parent rows where no splits exist) + (split rows where splits exist, carrying parent date/merchant). `refresh_views()` already covers the downstream. (4) `api/routes/splits.py`: `GET /transactions/{id}/splits`, `PUT /transactions/{id}/splits` (replace-all, validates amounts sum to parent amount ± $0.01). (5) `TransactionsTab.tsx`: split icon on transaction rows, split editor modal (add/remove split lines, amounts must sum to total). Tests: Gold aggregation with splits, amount validation, cascade delete._

---

### 🟡 SUB-SPRINT 7c — Analytics Depth

- [x] `I009` · **[Medium]** · Seasonality-aware forecasting
  - _Problem: `forecast.py` uses a 3-month rolling average with no year-over-year awareness. December spending is historically 40% higher for most users, but the model treats it like any other month. Users with seasonal spending (holidays, tax season, summer travel) get misleading forecasts._
  - _Build: (1) In `pipeline/forecast.py`, add a third component to the blend: `seasonal_factor = (same_month_last_year_spend / trailing_12_month_avg)`. Blend: `0.5 × pace + 0.3 × 3mo_baseline + 0.2 × seasonal`. If <12 months of history: fall back to current 2-component formula (no `seasonal` weight). (2) Per-category seasonality: compute `seasonal_factor` per category, not just total. (3) Optional: if `prophet` is available (`pip install prophet`, added to requirements optionally), use it for categories with ≥12 months of data — detected at runtime, falls back to formula model if not installed. (4) Expose `seasonal_adjustment_pct` in forecast API response (e.g. "+35% seasonal uplift detected for December"). (5) `ForecastStrip` in HomeTab: show seasonal note when `|seasonal_adjustment_pct| > 15%`. Tests: formula math with/without history, seasonal uplift detection._

- [x] `I010` · **[High]** · Tax classifier pipeline module
  - _Problem: `TaxTab.tsx` exists but has no backing pipeline module. `T021` noted "tax-deductible expense tagging" as done, but looking at the code there is no `tax_classifier.py` or tax-related fields at the Silver layer. The tab shows no real tax logic._
  - _Build: (1) `pipeline/tax_classifier.py`: `classify_transaction(description, category, amount)` → `{tax_deductible: bool, tax_category: str | None, confidence: float}`. Uses keyword + category rules (IRS schedule codes): `medical` → Schedule A medical, `charitable` → Schedule A charitable, `home_office` (if freelance income detected), `business_travel`, `education`. Return `confidence` so borderline cases are flagged for user review. (2) Migration: `transactions.tax_deductible BOOLEAN DEFAULT false`, `transactions.tax_category VARCHAR(50)`. Run classifier on Silver ingestion (in `orchestrator.run_pipeline`). (3) `api/routes/tax.py` (new): `GET /tax/summary` — deductions by category, estimated Schedule A total, year-to-date. (4) `TaxTab.tsx`: render actual deduction summary table + "Estimated deductions" KPI card + unreviewed borderline transactions list. (5) Year-end report: extend `pipeline/exporter.py` `build_pdf_report` with a tax summary page. Tests: classifier rule coverage, Silver ingestion hook, API response._

- [x] `I011` · **[Medium]** · Budget rollover — unspent amount carries forward *(new — not in original analysis)*
  - _Why: YNAB's defining mechanic. If you budget $100 for coffee and spend $70, next month's coffee budget starts at $130. This rewards restraint and eliminates the "use it or lose it" psychology that causes overspending at month-end. The schema change is small._
  - _Build: (1) Migration: `budgets.rollover_enabled BOOLEAN DEFAULT false`, `budgets.rollover_amount NUMERIC DEFAULT 0` (the carried balance, recomputed monthly). (2) `pipeline/budget_manager.py`: add `apply_rollover(user_id, month)` — for each category with `rollover_enabled=true`, compute `(budget - actual)` for the prior month, add to current month's `rollover_amount`. Negative rollover (overspent) reduces next month's effective budget. (3) `compute_budget_vs_actual()`: effective budget = `budget + rollover_amount` when rollover enabled. (4) Rollover sweep: add to the monthly `retention.yml` workflow (or a new `monthly-tasks.yml`). (5) `BudgetTab.tsx`: rollover toggle per category, rollover chip showing "+$X carried from last month" or "−$X overspent last month". Tests: rollover math, negative carry, multi-month accumulation._

---

### 🟢 SUB-SPRINT 7d — Strategic (longer horizon)

- [x] `I012` · **[Low]** · ML categorization feedback loop
  - _Problem: `categorizer.py` uses YAML keyword matching. "SQ*COFFEE SHOP 4821" falls to Misc unless manually overridden. Accuracy on ambiguous merchant names is ~70–80% vs. 95%+ for ML-backed apps (Mint, Copilot, Monarch)._
  - _Build: (1) Migration: `user_corrections (id, user_id, transaction_id FK, original_category, corrected_category, created_at)`. Log whenever a user changes a transaction's category in TransactionsTab. (2) `pipeline/ml_categorizer.py`: `train_user_model(user_id)` — fetch all user transactions (description + manually corrected category), train TF-IDF + logistic regression (`scikit-learn`). Pickle model per user in `data/models/{user_id}/categorizer.pkl` (Azure-synced). (3) `classify_transaction(description)` — if user model exists and `correction_count ≥ 20`, use ML model; else fall back to YAML rules. Confidence threshold: if ML < 0.6, fall back to rules. (4) First-cut alternative (lower effort): nearest-neighbor on existing pgvector embeddings — `embedding_repo.search_similar()` → top-5 already-categorized transactions → majority-vote category. No new ML library needed, just a new `categorizer_repo` query. (5) Retrain trigger: after each user correction batch (>5 new corrections since last train). Tests: rule fallback, correction logging, model selection logic._

- [x] `I013` · **[Low]** · International bank connector — India AA / Salt Edge
  - _Problem: Plaid covers US/CA/UK only. HDFC, ICICI, SBI users are stuck on PDF upload indefinitely. India is a large market and SpendTrail already has parsers for all three banks._
  - _Build: (1) **Salt Edge** (EU/UK/global): `pipeline/connectors/salt_edge.py` (`@register` `salt_edge`). OAuth2 flow — `POST /salt_edge/link` (create customer + connection, return consent URL), `POST /salt_edge/callback` (connection activated webhook). `sync()` calls Salt Edge `/transactions` API → `CanonicalTransaction`. Multi-currency: store raw `currency_code` + `amount_original` on transactions (migration). (2) **India Account Aggregator** (Fi / Perfios / Finvu): `pipeline/connectors/india_aa.py` (`@register` `india_aa`). AA consent flow (Consent Artifact → FIP fetch). Covers HDFC, ICICI, SBI, Axis, Kotak natively. Maps AA `fiSchema` transaction format → `CanonicalTransaction`. (3) Both connectors follow BaseConnector ABC — framework, sync_service, and ConnectionsTab UI work unchanged. (4) `ConnectionsTab.tsx`: bank search/filter by region (US, UK/EU, India). (5) Multi-currency Gold layer: normalize all amounts to user's base currency using daily FX rates (`exchangerate.host` free API, cached daily). Tests: connector contract (CanonicalTransaction shape), FX normalization, AA consent flow mock._

---

## 🟣 SPRINT 8 — Scaling & Reliability
> Primary goal: take SpendTrail from a single-process, single-DB deploy to something that
> stays responsive under load — async work off the request path, visibility into what's slow,
> and read traffic split off the primary DB. All three phases are opt-in / graceful: with the
> new infra unconfigured (no worker, no OTel exporter, no replica) the app behaves exactly as
> the pre-Sprint-8 deploy.
> Build in phase order: S001 (async ingest) → S002 (observability + edge) → S003 (read replica).

- [x] `S001` · **[High]** · Async ingestion worker — RQ on Redis *(Phase 1)*
  - _Problem: PDF ingest ran inline in the request — a multi-statement upload blocked the worker and could time out at the edge. Parsing/enrichment belongs off the request path._
  - _Build: migration `029_ingest_jobs.sql` + `ingest_job_repo` (job rows: queued/started/finished/failed + result). `pipeline/queue.py` (RQ enqueue on Redis), `pipeline/ingest_worker.py` (the actual parse→Bronze→Silver→Gold job), `pipeline/worker.py` (RQ worker entrypoint). `api/routes/ingest.py`: upload now enqueues and returns a job id; **graceful fallback to synchronous ingest when Redis/RQ is unconfigured** (`tests/test_ingest_sync_fallback.py`). `docker-compose.yml` gains a `worker` service; `storage/azure_client.py` helper for the worker; `web/src/lib/api.ts` polls job status. `requirements-prod.txt` += rq/redis. Docs: `docs/ASYNC_INGESTION.md`. Tests: async route, job repo, worker, sync fallback. **Deployed** (commit `78f16d9`)._

- [x] `S002` · **[High]** · OpenTelemetry tracing + global rate limiting *(Phase 2)*
  - _Problem: no request-level visibility into what's slow (DB vs LLM vs parse), and no edge protection — any client could hammer the API. Needed before splitting DB read traffic (S003) so the replica's effect is observable._
  - _Build: `core/tracing.py` (OTel setup — auto-instruments FastAPI + SQLAlchemy + httpx; **no-op when no OTLP exporter endpoint is set**). `api/middleware.py` trace context + `api/ratelimit.py` global limiter, wired in `api/main.py`; `database/connection.py` + `pipeline/worker.py` instrumented. `requirements[-prod].txt` += opentelemetry packages. Docs: `docs/EDGE_AND_OBSERVABILITY.md`. Tests: `test_tracing.py`, `test_ratelimit.py`. **Deployed** (commit `2fda980`)._

- [x] `S003` · **[High]** · Read replica for the Gold read path *(Phase 3)*
  - _Problem: heavy read-only analytics queries (Gold dashboard reads, 50/30/20, health score) compete with OLTP writes on the primary. Route them to a read replica instead._
  - _Build: `database/connection.py` — `_get_read_engine()` + `get_read_conn()`, opt-in via `AZURE_POSTGRES_REPLICA_URL` (sslmode enforced); **unset → full fallback to the primary engine**. `get_read_conn` still `SET LOCAL app.user_id` so RLS scoping is identical on the replica. `api/routes/gold.py` + `api/routes/analytics.py` read paths switched to `get_read_conn`; writes/ingest untouched; Redis cache-aside layer unchanged. Docs: `docs/READ_REPLICA.md` (provisioning + replication-lag/consistency notes). Tests: `test_read_replica.py` (fallback + RLS context) + patch-target updates in gold/cache/pentest tests. **Deployed** (commit `d108ef1`) — replica itself not yet provisioned, so reads currently serve from the primary until `AZURE_POSTGRES_REPLICA_URL` is set._

---

## 📦 BACKLOG

- [ ] `T040` · **[Low]**      · Submit to Product Hunt / AppSumo

---

## 📋 How Claude Code Uses This File

When starting a session:
1. Read this file to find the first unchecked `- [ ]` task in the current sprint
2. Update the Current Status block in CLAUDE.md with that task
3. Begin work on it

When a task is completed:
1. Change `- [ ]` to `- [x]` for that task ID
2. Increment Done and decrement Remaining in the Progress Summary table above
3. Update Current Status in CLAUDE.md to the next pending task
4. If all tasks in a sprint are done — advance Current sprint in CLAUDE.md

---

## 🔗 Related Files

| File                            | Purpose                                    |
|---------------------------------|--------------------------------------------|
| `CLAUDE.md`                     | Full project context — auto-loaded         |
| `docs/charts/charts_catalog.md` | All 12 dashboard charts reference          |
| `tests/`                        | pytest test suite — 87 tests scaffolded    |
| `requirements-test.txt`         | Test dependencies                          |
