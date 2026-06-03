# SpendTrail — Project Task Board
> Auto-loaded by Claude Code via CLAUDE.md.
> Update checkboxes as tasks complete. Format: `- [x]` = done, `- [ ]` = pending.
> Last updated: 2026-05-28

---

## 📊 Progress Summary

| Sprint   | Total | Done | Remaining |
|----------|-------|------|-----------|
| Sprint 1 | 6     | 6    | 0         |
| Sprint 2 | 10    | 10   | 0         |
| Sprint 3 | 13    | 12   | 1         |
| Sprint 4 | 12    | 8    | 4         |
| Backlog  | 1     | 0    | 1         |
| **Total**| **42**| **35**| **7**     |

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
- [ ] `T030` · **[Medium]**   · Cache Gold data in Redis for multi-user performance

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
- [ ] `T021` · **[Medium]**   · Tax-deductible expense tagging and year-end report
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
- [ ] `T038` · **[Medium]**   · Integrate Stripe for subscription payments
- [ ] `T039` · **[Medium]**   · Build marketing landing page

### 🧪 Testing
- [x] `T041` · **[High]**     · Integration tests — API and DB round trips
  - _First real-DB test layer (prior 329 tests all mocked `get_conn`). `tests/conftest.py` harness: auto-skip when no Postgres reachable (fast 3s probe), idempotent migrate, `admin_engine` (superuser — also what `get_conn` uses, mirroring the RLS-bypassing prod app role) + `lowpriv_ro_engine` (NOSUPERUSER/NOBYPASSRLS, for the RLS backstop), `make_user`/`clean_db`/`user_conn`. `pytest.ini` registers `integration` marker. 19 integration tests in `tests/integration/`: db round trips (silver→gold aggregates, dedup, amount/type CHECK, FK cascade), two-user isolation, API round trips (/manual,/budget,/accounts,/gold), RLS backstop. **Security fix folded in (TDD):** found + closed a cross-user Gold-layer leak — `get_all_transactions`, the 5 `mv_*` Gold queries, and `goal_repo.list_goals` isolated by RLS only, but matviews can't carry RLS and the prod app role bypasses RLS (must, to REFRESH), so they leaked across users. Added explicit `WHERE user_id = NULLIF(current_setting('app.user_id',true),'')::uuid` to all 3 sites (RLS kept as 2nd layer). 8 isolation tests failed pre-fix, green post-fix. Full suite: 348 with DB / 329 + 19 skipped without. CI test.yml comment updated; integration suite runs in CI against the pgvector service. **Follow-up flagged:** verify/harden prod DB role privileges (own matviews but keep base-table RLS)._
- [ ] `T042` · **[Medium]**   · E2E tests with Playwright — PDF upload to dashboard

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
