# SpendTrail — Project Task Board
> Auto-loaded by Claude Code via CLAUDE.md.
> Update checkboxes as tasks complete. Format: `- [x]` = done, `- [ ]` = pending.
> Last updated: 2026-05-28

---

## 📊 Progress Summary

| Sprint   | Total | Done | Remaining |
|----------|-------|------|-----------|
| Sprint 1 | 6     | 6    | 0         |
| Sprint 2 | 10    | 9    | 1         |
| Sprint 3 | 13    | 6    | 7         |
| Sprint 4 | 12    | 1    | 11        |
| Backlog  | 1     | 0    | 1         |
| **Total**| **42**| **21**| **21**    |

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
- [ ] `T007` · **[High]**     · Migrate Streamlit to React frontend
  - **Status (2026-05-29):** ~60% complete. All 9 dashboard tabs ported; home-screen surfaces still pending.
  - **Done:**
    - `web/` scaffold: Vite + React 18 + TS + Tailwind + react-router + @tanstack/react-query + @supabase/supabase-js
    - Supabase auth (email/password + Google OAuth + password reset + OTP magic-link)
    - JWT bearer interceptor on axios → FastAPI
    - API auto-provisions users on first login (`api/deps/auth.py` — was a real bug: Streamlit had this path, FastAPI didn't, so React-first users got 403 `user_unknown`)
    - 3 new API endpoints: `api/routes/analytics.py` (/503020, /health_score), `api/routes/goals.py` (full CRUD)
    - All 9 tabs: Overview, Income vs Exp, Budget, 50/30/20, Cash Flow (Sankey — forced plotly basic→full bundle), Subscriptions, Transactions, Health, Goals
  - **Remaining (in priority order):**
    1. **PDF upload** — file picker + drag-drop, POST to existing `/ingest`. Without this React users can't add new statements. Highest-leverage remaining piece.
    2. **Home panels** — 6 panels modeled after the Subscriptions tab pattern: Accounts (`/accounts`), Debts (`/debts`), Alerts (`/alerts`), Forecast (`/forecast`), Exports (`/exports`), Net Worth (`pipeline/net_worth.py` — may need new `/analytics/net_worth` endpoint). KPI cards + CRUD where applicable.
    3. **Manual entry** — income/expense forms POSTing to manual transactions endpoint (may need new endpoint — existing pipeline is `pipeline/manual_transactions.py`, no API surface yet).
    4. **Currency switching** — wire `localStorage.spendtrail.currencySymbol` to a header dropdown; helpers in `web/src/lib/format.ts` already read it.
    5. **Theme toggle** — light/dark; current Tailwind config has `darkMode: "class"` set up but no UI toggle yet.
  - **Estimated effort to fully close T007:** 2-3 sessions at the current pace.
  - **Blocking nothing.** T024-T026 (Docker/Deploy/CI) are a parallel track, not a prerequisite for finishing T007. Local dev (`npm run dev` + uvicorn) is sufficient until T007 is done.
  - **Once T007 is fully done →** decide ADR 0001 (`docs/adr/0001-deployment-and-ci.md`) and tackle T026 → T024 → T025 in that order. D6 of the ADR (Streamlit's deprecation path) becomes easy to answer at that point: kill the Streamlit deploy at first prod release.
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
> All three blocked on ADR 0001 (`docs/adr/0001-deployment-and-ci.md`) — 6 decisions need locking in before any of these can land safely. Not blocked on T007; can proceed in parallel once decisions are made. Recommended order once unblocked: T026 → T024 → T025.

- [ ] `T024` · **[High]**     · Containerize app with Docker
  - _Blocked on ADR 0001 decisions D1 (platform) + D2 (container shape: single image vs multi-image). Recommended: single image, React `dist/` mounted as FastAPI static, deployed to Azure App Service._
- [ ] `T025` · **[High]**     · Deploy on Azure App Service or GCP Cloud Run
  - _Blocked on ADR 0001 decisions D1 (Azure vs GCP), D4 (secrets), D5 (deploy trigger). DB locality argument favors Azure App Service: every API call touches Postgres, Cloud Run would re-introduce the IP-allowlist trap we hit on 2026-05-28._
- [ ] `T026` · **[High]**     · Setup CI/CD with GitHub Actions
  - _Blocked on ADR 0001 decision D3 (CI scope). User chose pytest-only (no tsc/vite-build/lint) on 2026-05-29; remaining open sub-question is DB strategy for tests (recommended: ephemeral Postgres service container)._
- [ ] `T030` · **[Medium]**   · Cache Gold data in Redis for multi-user performance

### 🤖 LLM Integration
- [ ] `T032` · **[High]**     · Integrate Claude API — install anthropic SDK
- [ ] `T033` · **[High]**     · Build llm_analyst.py — context builder from Gold layer
- [ ] `T034` · **[High]**     · Add Ask AI chat tab to dashboard

---

## 🟡 SPRINT 4 — Polish, Compliance & Monetization

### ✨ Features
- [ ] `T021` · **[Medium]**   · Tax-deductible expense tagging and year-end report
- [x] `T022` · **[Medium]**   · Net worth snapshot — assets vs liabilities
  - _pipeline/net_worth.py aggregates assets (accounts: checking/savings/investment/other) vs liabilities (card_accounts statement balances + debts + manual credit_card accounts). Renders on the Accounts panel: hero card with net worth + assets/liabilities totals + proportion bar, plus side-by-side breakdown lists._

### 🛡️ Compliance
- [ ] `T011` · **[High]**     · GDPR compliance — data deletion on request
- [ ] `T012` · **[High]**     · Privacy policy and consent screens
- [ ] `T013` · **[High]**     · Basic penetration testing — auth bypass, SQL injection

### 🤖 LLM — Advanced
- [ ] `T035` · **[Medium]**   · Implement RAG with pgvector for large datasets
- [ ] `T036` · **[Medium]**   · Add token cost controls and usage tracking per user

### 💰 Monetization
- [ ] `T037` · **[Medium]**   · Define freemium pricing model and feature tiers
- [ ] `T038` · **[Medium]**   · Integrate Stripe for subscription payments
- [ ] `T039` · **[Medium]**   · Build marketing landing page

### 🧪 Testing
- [ ] `T041` · **[High]**     · Integration tests — API and DB round trips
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
