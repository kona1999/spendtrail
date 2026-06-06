# SpendTrail — Complete Project Documentation

> **Audience:** technical interviewers, new developers, stakeholders, and the author preparing for interviews / walkthroughs / system-design discussions.
> **Scope:** the entire SpendTrail codebase as of **June 2026** — React SPA, FastAPI service, PostgreSQL data layer, the Medallion ingestion pipeline, the Claude-powered AI analyst + pgvector RAG, freemium plans, compliance/GDPR, infrastructure/deploy, and the legacy Streamlit dashboard.
> **Status snapshot:** 35 / 42 tasks complete. Sprint 1 ✅, Sprint 2 ✅, Sprint 3 (12/13 — only Redis caching left), Sprint 4 (8/12). 336 test functions across 23 unit files + 6 real-DB integration files.
> **How to read this:** Sections 1–4 = elevator + architecture. Sections 5–12 = deep technical reference. Sections 13–16 = interview-oriented. Sections 17–20 = forward-looking + summary.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Product Vision](#2-product-vision)
3. [System Architecture Overview](#3-system-architecture-overview)
4. [Technology Stack](#4-technology-stack)
5. [Detailed Feature Breakdown](#5-detailed-feature-breakdown)
6. [Authentication and Authorization](#6-authentication-and-authorization)
7. [Database Documentation](#7-database-documentation)
8. [API Documentation](#8-api-documentation)
9. [Security Architecture](#9-security-architecture)
10. [Performance Optimizations](#10-performance-optimizations)
11. [Error Handling Strategy](#11-error-handling-strategy)
12. [Design Patterns Used](#12-design-patterns-used)
13. [Development Journey](#13-development-journey)
14. [Key Technical Decisions](#14-key-technical-decisions)
15. [Skills Demonstrated](#15-skills-demonstrated)
16. [Interview Preparation](#16-interview-preparation)
17. [Pending Features](#17-pending-features)
18. [Technical Debt](#18-technical-debt)
19. [Future Roadmap](#19-future-roadmap)
20. [Complete Project Summary](#20-complete-project-summary)

> **What changed since the previous edition of this doc** (highlights): an **AI "Ask AI" analyst** (Claude `claude-sonnet-4-6`) grounded in the user's Gold data; **RAG semantic search** over transactions via **Voyage embeddings + pgvector/HNSW**; **per-user token accounting + monthly cost caps**; a **freemium Free/Pro plan model** with real enforcement (upload caps, export gating, plan-aware AI caps); **GDPR account erasure**, a **privacy policy**, and a **pen-test suite**; **database role separation** that turns Postgres RLS into a genuine second isolation layer; **real-DB integration tests** plus a **cross-user Gold-layer leak fix**; an **Azure App Service deploy pipeline**; a **full SPA routing overhaul** (URL routes + sidebar + profile menu) and a **purpose-built mobile UI**; and an **auth change** (Supabase rotated to ECC P-256, so verification is now network-only).

---

## 1. Executive Summary

### What SpendTrail Is

**SpendTrail** is a personal-finance tracking, analytics, and **AI-assistant** platform. A user uploads their **bank and credit-card statement PDFs**; SpendTrail parses them, masks any sensitive data, categorizes every transaction, and turns the raw statements into an interactive dashboard — category breakdowns, income-vs-expense trends, budgets with overspend alerts, a 50/30/20 view, cash-flow Sankey diagrams, savings goals, debt/EMI tracking, subscription management, net-worth snapshots, month-end forecasting, and a financial-health score. On top of that, an **"Ask AI" analyst** (Anthropic Claude, grounded in the user's own data via Retrieval-Augmented Generation) answers free-form questions about their spending.

It is built around the **Medallion data architecture** (Bronze → Silver → Gold) on top of **Azure PostgreSQL** (with the **pgvector** extension for semantic search), with a **FastAPI** service exposing the pipeline + AI over HTTP, a **React 18 + TypeScript** single-page app as the primary UI (desktop sidebar layout + a purpose-built mobile UI), and a legacy **Streamlit** dashboard retained as a local dev/inspection tool. It is a **freemium product**: a Free tier and a **Pro tier ($5/mo, $48/yr)** that unlocks the full AI analyst, unlimited uploads, and exports.

### The Business Problem It Solves

Most people have their financial life fragmented across multiple banks and cards. The raw data — bank statements — is locked inside PDFs that are tedious to read and impossible to analyze in aggregate. Commercial aggregators (Mint, etc.) require linking live bank credentials via screen-scraping or open-banking APIs, which many users distrust and which is unavailable for many banks (especially in India).

SpendTrail solves this with a **PDF-first, credentials-free** model: the user supplies the statement PDFs they already receive by email, and SpendTrail does the parsing, categorization, analytics, and AI Q&A without ever holding bank login credentials.

### Target Users

- **Privacy-conscious individuals** who won't link bank credentials to an aggregator.
- **Multi-bank, multi-currency users** (USD/INR/EUR/GBP/JPY/AUD/CAD; US + Indian banks).
- **People who want to actively budget** — budgets, 50/30/20, savings goals, overspend alerts, and an AI coach, not just passive reporting.

### Why It Was Built

It began as a single-file Streamlit dashboard for the author's own finances and evolved — deliberately, sprint by sprint — into a production-shaped multi-tenant SaaS with an AI assistant: real authentication, a relational database with per-user isolation enforced at two layers, an HTTP API, a modern responsive SPA, RAG-grounded LLM Q&A, freemium monetization scaffolding, GDPR compliance, containerized deployment to Azure, CI, and observability.

### Core Business Objectives

1. Turn opaque statement PDFs into actionable spending insight with zero manual data entry.
2. Be trustworthy with sensitive financial data (PII masking, encryption, **two-layer** per-user isolation, GDPR erasure).
3. Be genuinely multi-bank and multi-currency.
4. Move users from passive tracking to active improvement (budgets, goals, alerts, health score, **AI coaching**).
5. Monetize sustainably via a freemium model with a clear Pro upgrade path.

### Key Features Offered

PDF statement ingestion (9+ banks) · automatic categorization · spend analytics (12 charts across the dashboard) · budgets + overspend alerts · 50/30/20 classification · savings & spending goals · debt/EMI tracking · subscription manager · net-worth snapshot · month-end forecasting · financial-health score · manual income/expense entry · **AI "Ask AI" analyst (Claude + RAG)** · Excel/PDF export (Pro) · multi-currency · light/dark theme · **responsive desktop + mobile UIs** · **freemium Free/Pro plans** · **GDPR self-service data export/deletion**.

### Value Summary

| Lens | Value |
|---|---|
| **Business** | A defensible privacy-first niche (PDF-based, no credential linking); a live freemium model (Free/Pro, $5/mo) with enforced gating; an AI differentiator; multi-region (US + India) reach. |
| **User** | One dashboard for all accounts, no credential sharing, actionable nudges, and a natural-language AI that answers questions about *their* money. |
| **Technical** | A clean Medallion pipeline, a pure/testable analytics core reused by two frontends, **two-layer multi-tenant security** (Postgres RLS as a real backstop + explicit user filters), RAG over pgvector, 336 tests incl. real-DB integration + pen-tests, containerized + CI'd + deployable to Azure. |

---

## 2. Product Vision

### Project Goals

- **Be the analytics + AI layer on top of statements you already have.** No Plaid, no bank credentials.
- **Be trustworthy enough to host other people's bank statements** — masking, encryption, two-layer isolation, and GDPR erasure are first-class.
- **Graduate from a personal script to a real, monetizable product** without rewrites — each sprint hardens one axis (data, auth, API, UI, infra, observability, AI, compliance, monetization).

### Expected Outcomes

- A deployable, multi-tenant web app where any user can sign up, upload statements, and get analytics + AI answers within seconds, on desktop or mobile.
- A natural-language assistant that answers questions about the user's spending, grounded in their real data (RAG).
- A freemium SaaS with Free/Pro tiers and a Stripe-based checkout (Stripe wiring is the remaining monetization task, T038).

### User Journey (real-world use case)

1. **Sign up / log in** (email+password, Google OAuth, or magic link via Supabase).
2. **Upload a statement PDF** in the Upload page. SpendTrail auto-detects the bank, parses, masks PII, categorizes, stores, refreshes Gold, and (if RAG is enabled) embeds the new transactions for semantic search. Free users get a monthly upload cap; Pro is unlimited.
3. The **Home/dashboard** greets the user with alerts (over-budget categories), a month-end forecast, net worth, accounts, debts, subscriptions, and exports.
4. The user **explores analytics** across the dashboard pages — Overview, Income vs Expenses, Budget, 50/30/20, Cash Flow, Subscriptions, Transactions, Health, Goals.
5. The user **asks the AI** ("How much did I spend on food last month vs the month before?") in the **Ask AI** page; Claude answers using aggregated Gold context + the most semantically-relevant individual transactions.
6. The user **sets budgets and goals**, gets **alerts**, tracks **debts and subscriptions**, **exports** (Pro), or **exports/deletes all their data** (GDPR) from the Privacy & Data page.

### Business Impact

SpendTrail demonstrates a full SaaS lifecycle: a privacy-first wedge (PDF parsing) into a crowded market, an AI differentiator, real monetization scaffolding (freemium + enforced gating), compliance (GDPR), and a credible deploy story. For the author, it is a portfolio-grade demonstration of full-stack + data + cloud + security + LLM/RAG engineering.

---

## 3. System Architecture Overview

```
                         ┌─────────────────────────────────────────┐
                         │            Supabase (GoTrue)             │
                         │   email/pw · Google OAuth · magic link   │
                         │   (JWTs now signed with ECC P-256)       │
                         └───────────────┬─────────────────────────┘
                                         │ JWT (access_token)
                                         ▼
┌───────────────────┐ /api/* ┌──────────────────────────────────────────────┐
│  React SPA (web/) │───────▶│              FastAPI service (api/)            │
│ Vite · Tailwind   │ axios  │  15 routers → Depends(current_user_id) →       │
│ react-router URLs │◀───────│  pipeline / repos                              │
│ desktop sidebar + │  JSON  │  middleware: request-id · security headers ·   │
│ mobile UI · Plotly│        │  HTTPS · structlog · Sentry · exc handlers     │
└───────────────────┘        │  RUN_MODE=prod → serves web/dist (SPA) at /    │
┌───────────────────┐        └───┬───────────────┬───────────────┬───────────┘
│ Streamlit (local) │────────────┘               │               │
│   dashboard/      │  imports same pure pipeline │               │
└───────────────────┘                             │               │
                                                  ▼               ▼
   ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
   │  Azure Blob Storage  │   │  Anthropic Claude API │   │   Voyage AI (embed)   │
   │  Bronze raw PDFs +   │   │  claude-sonnet-4-6    │   │   voyage-3.5-lite     │
   │  Silver CSV snapshots│   │  (Ask AI analyst)     │   │   1024-dim vectors     │
   └──────────────────────┘   └──────────────────────┘   └──────────────────────┘
                                                  │               │
                                                  ▼               ▼
                       ┌────────────────────────────────────────────────────────┐
                       │           Azure PostgreSQL 16 (+ pgvector)               │
                       │  users(+plan), transactions, budgets, goals, accounts,   │
                       │  debts, subscriptions, card_accounts, uploads, sessions, │
                       │  login_attempts, ai_usage, transaction_embeddings        │
                       │  + 5 Gold materialized views                             │
                       │  RLS per user_id  ·  runtime role NOBYPASSRLS (backstop) │
                       │  REFRESH via SECURITY DEFINER refresh_gold_views()       │
                       └────────────────────────────────────────────────────────┘
```

**Medallion data flow:** `PDF → Bronze (raw blob) → Silver (parsed, masked, per-statement rows) → Gold (aggregated materialized views)`, with an **AI/RAG sidecar**: each transaction is optionally embedded into a pgvector store for semantic retrieval at chat time.

A defining architectural choice remains: **the pipeline analytics modules are pure functions** (no I/O, no UI). Both FastAPI routes and the Streamlit dashboard call them identically, so two frontends coexist without logic duplication.

### Frontend Layer

- **Framework:** React 18 + TypeScript, bundled with **Vite 5**, styled with **Tailwind CSS 3**.
- **Routing strategy (overhauled):** **react-router-dom v6 with real URL routes**, not an in-memory tab strip. Public routes: `/login`, `/privacy`, `/pricing`. Everything under a `RequireAuth` + `DashboardLayout` shell at `/dashboard/*` (e.g. `/dashboard/overview`, `/dashboard/ai`, `/dashboard/budget`, `/dashboard/privacy-data`). Deep links survive hard refresh because the prod server serves `index.html` for unknown paths (see `SPAStaticFiles`).
- **Layout:** `pages/DashboardLayout.tsx` renders a **`Sidebar`** (nav links with lucide icons), a **`ProfileMenu`** (avatar, theme toggle, currency select, plan badge, sign-out), and a global **`MonthSelector`** whose value is lifted into a layout context so every page can read the selected months. On small screens, `useIsMobile()` swaps in a **purpose-built mobile UI** (`mobile/MobileDashboard`, `BottomTabBar`, `MobileHome`, `MobileMore`).
- **Folder structure** (`web/src/`):
  - `pages/` — `Login`, `Privacy`, `Pricing`, `DashboardLayout`, `DashboardHome`.
  - `tabs/` — page bodies: `HomeTab`, `OverviewTab`, `IncomeExpenseTab`, `BudgetTab`, `FiftyThirtyTwentyTab`, `CashFlowTab`, `SubscriptionsTab`, `TransactionsTab`, `HealthTab`, `GoalsTab`, `UploadTab`, `ManualTab`, **`AskAITab`**, **`PrivacyDataTab`**.
  - `components/` — `Sidebar`, `ProfileMenu`, `PlanBadge`, `KpiCard`, `MonthSelector`, `CurrencySelect`, `ThemeToggle`, `Brand`, `RequireAuth`, `Plot`/`PlotImpl` (lazy Plotly), plus `components/home/` panels (`AlertsStrip`, `ForecastStrip`, `NetWorthPanel`, `AccountsPanel`, `DebtsPanel`, `ExportsPanel`, `HomeLauncher`).
  - `mobile/` — `MobileDashboard`, `BottomTabBar`, `MobileHome`, `MobileMore`.
  - `hooks/` — React Query hooks (`useGold`, `useBudget`, `useHome`, `useUploads`, `useManual`, `useSubscriptions`, **`usePlan`**, **`useIsMobile`**).
  - `lib/` — `api.ts` (typed axios client + every endpoint wrapper), `supabase.ts`, `format.ts`, `palette.ts`, `useTheme.ts`.
  - `content/` — `PrivacyPolicy.tsx` (the rendered policy text).
  - `contexts/AuthContext.tsx` — Supabase session provider.
- **State management:** **TanStack React Query** for all server state (caching, invalidation, refetch). UI state (selected months, currency symbol, theme) lives in React state + `localStorage`. `usePlan()` caches the plan/limits/usage with a 60s `staleTime`.
- **Authentication handling:** `AuthContext` subscribes to Supabase `onAuthStateChange`; an **axios request interceptor** attaches `Authorization: Bearer <jwt>` to every call. File downloads (Excel/PDF) and the GDPR export stream as blobs through axios so the JWT applies.

### Backend Layer

- **Service:** one **FastAPI** app (`api/main.py`) wrapping the pipeline + DB repos + AI behind HTTP.
- **Routers (15):** `ingest`, `gold`, `budget`, `accounts`, `alerts`, `debts`, `forecast`, `subscriptions`, `exports`, `analytics`, `goals`, `manual`, **`ai`**, **`account`** (self-service incl. GDPR delete), **`plan`** (+ public `/plans`). Each is an `APIRouter(prefix=...)` with Pydantic models.
- **Business logic:** lives in `pipeline/` (pure) and `database/repos/` (data access). Routes stay thin: authenticate → validate → **enforce plan limits** → call pipeline/repo → shape response.
- **Data validation:** Pydantic models on every request/response, plus DB-level `CHECK`/`UNIQUE`/regex constraints.
- **Error handling:** custom `APIError(status, message, code)` + centralized handlers returning `{"error": {"code", "message"}}`.
- **Dev/Prod routing switch:** `RUN_MODE=prod` prefixes routers with `/api` and mounts the React `dist/` via a custom **`SPAStaticFiles`** (falls back to `index.html` on 404 so SPA deep links work). Dev keeps routers at root; Vite proxies `/api → :8000`.

### Database Layer

- **Technology:** **PostgreSQL 16** (Azure Flexible Server) with the **`vector` (pgvector)** extension.
- **Schema:** Silver + Gold columns collapsed into one `transactions` table, plus feature tables (`users` with a `plan` column, `sessions`, `login_attempts`, `uploads`, `budgets`, `savings_goals`, `card_accounts`, `accounts`, `debts`, `subscriptions`), the **AI tables** (`ai_usage`, `transaction_embeddings`), and five Gold **materialized views**.
- **Two-layer isolation:** every feature table has RLS keyed on `app.user_id`; the **production app now connects as a least-privilege runtime role (`spendtrail_app_rt`, `NOBYPASSRLS`)** so base-table RLS is a *real* backstop, while Gold queries also carry explicit `WHERE user_id = …` filters (matviews can't carry RLS). Migrations run as the privileged owner role.
- **Gold refresh:** via a `SECURITY DEFINER` function `refresh_gold_views()` so the low-privilege runtime role can trigger a refresh that still sees all users' rows.
- **Indexes:** composite `(user_id, year_month/category/description)` on transactions; unique indexes per materialized view (for `REFRESH … CONCURRENTLY` in the legacy path); `(user_id, created_at)` on `ai_usage`; `(user_id)` + an **HNSW cosine index** on `transaction_embeddings`.
- **Access:** Repository pattern (`database/repos/*`); context-managed singleton engine that `SET LOCAL app.user_id` per transaction.

### Infrastructure Layer

- **Hosting:** **Azure App Service for Containers** (ADR 0001 — Postgres locality over GCP Cloud Run).
- **Container:** single **multi-stage Docker image** — Stage 1 builds the React SPA on `node:20`; Stage 2 (`python:3.11-slim`, non-root `appuser`) installs the backend-only deps (`requirements-prod.txt`), copies the app + `web/dist`, and serves API (`/api`) + SPA (`/`) from one uvicorn process.
- **CI:** GitHub Actions `test.yml` runs pytest on every push/PR against an **ephemeral `postgres:16`** with migrations applied.
- **Deploy (T025):** GitHub Actions `deploy.yml` — manual `workflow_dispatch`; builds the image (GHA layer cache), pushes `latest` + `<git-sha>` tags to **Azure Container Registry**, and deploys the SHA-pinned image to **Azure App Service** via `azure/login` + `azure/webapps-deploy`. Setup documented in `docs/DEPLOY_AZURE.md`.
- **Environment management:** `.env` (backend), `web/.env` (`VITE_*` build-time), `.env.docker` (compose); prod secrets in App Service Application Settings; deploy secrets in GitHub Secrets.
- **Security config:** TLS-to-DB enforced at startup, security-header + HTTPS-redirect middleware, HSTS, Supabase JWT auth, two-layer RLS, Sentry, structured logging.

---

## 4. Technology Stack

For each technology: why chosen, alternatives, benefits, limitations, real-world value.

### Python 3.11
- **Why:** the data/ingestion domain (PDF parsing, pandas) is Python-native; pins to 3.11 for `match`, typing, speed.
- **Alternatives:** Node (weaker PDF/data ecosystem); Go (no pandas/pdfplumber).
- **Benefits:** unrivaled data/PDF libs; one language across pipeline, API, AI, Streamlit.
- **Limitations:** GIL; runtime type errors (mitigated by Pydantic + 336 tests).
- **Value:** the analytics core is written once and reused by both frontends.

### FastAPI
- **Why:** async ASGI, Pydantic validation, dependency injection, auto OpenAPI docs.
- **Alternatives:** Flask, Django REST, Node/Express.
- **Benefits:** typed models, `Depends(current_user_id)` centralizes auth + RLS, `/docs` for free.
- **Value:** thin typed controllers; plan-enforcement composes cleanly via dependencies (`require_pro`).

### React 18 + TypeScript
- **Why:** the forward-looking UI; scales far better than Streamlit; types catch API drift.
- **Alternatives:** staying on Streamlit (rejected, ADR D6); Vue/Svelte.
- **Benefits:** rich interactivity, URL routing, responsive desktop + mobile, huge ecosystem.
- **Value:** production-grade UX; `tsc --noEmit` lint gate.

### Vite + Tailwind CSS
- **Why:** fast dev/HMR + utility-first themeable styling (light/dark via CSS variables).
- **Benefits:** instant dev server, code-split builds (vendor chunking + lazy Plotly), design tokens.
- **Value:** small initial bundle; themeable UI without hardcoded colors.

### TanStack React Query
- **Why:** server-state caching/invalidation is the dominant state concern.
- **Benefits:** caching, background refetch, **targeted invalidation** (an ingest/manual mutation invalidates gold/budget/503020/health/goals/forecast queries; plan badge revalidates after gated actions).
- **Value:** the dashboard stays consistent after uploads/edits with minimal code.

### Plotly (react-plotly.js / plotly.js-dist-min)
- **Why:** the dashboard's 12 charts incl. Sankey.
- **Limitations:** large bundle — mitigated by lazy-loading + vendor-splitting.
- **Value:** consistent charts across both UIs.

### PostgreSQL 16 + pgvector
- **Why:** relational integrity, materialized views (Gold), **Row-Level Security** (isolation), and **pgvector** for semantic search.
- **Alternatives:** MongoDB (rejected — financial data is relational), a separate vector DB (rejected — pgvector keeps vectors next to the data, under the same RLS).
- **Benefits:** RLS, MVs, `CHECK`/`UNIQUE`, `SECURITY DEFINER` functions, HNSW ANN index, cosine distance (`<=>`).
- **Value:** the security, analytics, *and* RAG models all lean directly on Postgres.

### SQLAlchemy (Core)
- **Why:** engine/pooling + parameterized `text()` SQL without a heavyweight ORM.
- **Benefits:** pooling, transaction context managers, `SET LOCAL` for RLS, SERIALIZABLE for ingest, per-role engines in tests.
- **Value:** precise control over transactions and the RLS handshake; pgvector literals bound as text + `CAST(:x AS vector)` (no extra driver needed).

### Supabase Auth (GoTrue)
- **Why:** outsource auth (email/pw, Google OAuth, reset, magic link) and get signed JWTs.
- **Note:** Supabase **rotated JWT signing from HS256 → ECC P-256**; the API therefore verifies tokens **only via network `get_user()`** now (the local HS256 fast-path was removed).
- **Benefits:** OAuth + JWT out of the box; users auto-provision on first login; admin API used for GDPR auth-record deletion.
- **Limitations:** a Supabase outage affects login + token verification.
- **Value:** production auth without owning password storage or OAuth.

### Anthropic Claude (`claude-sonnet-4-6`)
- **Why:** powers the **Ask AI** analyst; strong reasoning over structured financial context.
- **Alternatives:** OpenAI/others — Claude chosen for quality + the author's tooling.
- **Benefits:** grounded answers from injected Gold + RAG context; SDK exposes token usage for cost accounting.
- **Limitations:** external cost + latency — mitigated by per-user token caps + plan gating; errors (auth/billing/rate-limit) mapped to clear user messages.
- **Value:** the headline differentiator — natural-language Q&A over the user's own money.

### Voyage AI embeddings (`voyage-3.5-lite`, 1024-dim)
- **Why:** Anthropic has no embeddings API; Voyage is its recommended partner. Cheap (~$0.02/MTok), 1024-dim matches the `vector(1024)` column.
- **Benefits:** semantic retrieval of the most relevant transactions per question.
- **Limitations:** another external dep — **graceful no-op** when `VOYAGE_API_KEY` is unset (chat falls back to aggregate-only context); `RAG_ENABLED=false` force-disables.
- **Value:** lets the AI answer *specific* questions ("that big Amazon charge") not just aggregates.

### pdfplumber (+ bank parsers)
- **Why:** extract text/tables from native statement PDFs.
- **Limitations:** scanned PDFs need future OCR; per-bank quirks need dedicated parsers.
- **Value:** the credentials-free ingestion model rests on this.

### pandas + numpy
- **Why:** the transform + analytics lingua franca.
- **Value:** pure, testable analytics functions feeding both UIs and the AI context builder.

### structlog · Sentry · tenacity
- **structlog:** JSON/console logs with `contextvars` (`request_id`/`user_id`/`bank`).
- **Sentry:** error tracking across API/pipeline/Streamlit; no-op without a DSN; user identified in the auth dependency.
- **tenacity:** `retry_azure` (network/5xx/throttle) + `retry_db` (SERIALIZABLE `40001`, deadlock `40P01`, connection family), exponential backoff, max 5 attempts.

### Docker (multi-stage) · GitHub Actions · Azure Container Registry / App Service
- **Why:** reproducible single-artifact deploy; CI on every push; manual workflow-dispatch deploy to Azure with SHA-pinned, rollback-friendly images.
- **Value:** one container = one deploy = one rollback; broken migrations caught in CI.

### openpyxl + reportlab
- **Why:** Excel workbook export (4 sheets) and one-page PDF report (`pipeline/exporter.py`). **Pro-gated.**

### Streamlit (legacy)
- **Status:** decommissioned from prod (ADR D6); local-only inspection tool. Two non-UI modules (`supabase_client`, `goals_manager`) are still imported by the API and shipped in the image.

---

## 5. Detailed Feature Breakdown

Each feature: **Business Requirement → Functional Flow → Technical Design → Frontend → Backend → Database → Security → Challenges → Why this design.**

### 5.1 PDF Statement Ingestion (the core)

- **Business requirement:** turn statement PDFs into structured, categorized transactions with no manual entry and no bank credentials.
- **Functional flow:** user drops a PDF → bank auto-detected → parsed, PII masked, categorized → stored → Gold views refresh → (if RAG enabled) new transactions embedded → dashboard updates. Duplicate (same bank+month) prompts overwrite. **Free users are capped at N uploads/month (default 3); Pro is unlimited.**
- **Technical design:** `pipeline/orchestrator.run_pipeline()` runs Bronze (raw PDF → Azure Blob) → detect (`detector.detect_bank`) → parse (`parsers/`) → `bronze_to_silver` (clean + mask) → `silver_to_gold` (direction correction + categorization) → **SERIALIZABLE** insert (`transaction_repo.insert_silver_batch`, `ON CONFLICT DO NOTHING` dedup) → refresh materialized views **after commit** → best-effort `rag_indexer.index_new_for_user()`.
- **Frontend:** `tabs/UploadTab.tsx` + `hooks/useUploads.ts` → `POST /ingest`; mutations invalidate gold-derived queries.
- **Backend:** `api/routes/ingest.py` — checks the **plan upload cap (402 `upgrade_required`)**, writes to a temp file, calls the orchestrator, returns bank/month/count; `GET /ingest/uploads`, `DELETE /ingest/uploads/{id}`.
- **Database:** `uploads` (unique `user_id+bank+statement_month`) + `transactions` (unique `user_id+dedup_hash`).
- **Security:** PII masked at Silver; `source_file` stripped before Azure upload; RLS scopes everything.
- **Challenges:** MV refresh must run **after** the SERIALIZABLE transaction commits (else it reads a pre-insert snapshot → empty views); serialization conflicts → `@retry_db` restarts the whole transaction; **a bank-detection bug (Chase misdetected as Amex) was fixed**.
- **Why:** SERIALIZABLE + dedup hash = no duplicate transactions even under concurrency; Bronze-on-Azure keeps an immutable raw copy.

### 5.2 Spend Analytics Dashboard (12 charts)

- **Business requirement:** make spending legible at a glance.
- **Functional flow:** user picks months (global `MonthSelector`, value shared via layout context) → each page renders charts from Gold.
- **Technical design:** analytics read the five Gold materialized views via `transaction_repo` query functions (each carrying an explicit `WHERE user_id` filter — see §9); charts render through a lazy-loaded Plotly wrapper.
- **Frontend:** `OverviewTab`, `IncomeExpenseTab`, `CashFlowTab` (Sankey), `TransactionsTab`, etc.; `hooks/useGold.ts`.
- **Backend:** `GET /gold/{view}` (month filter) + `GET /gold/views`.
- **Database:** `mv_monthly_summary`, `mv_category_totals`, `mv_top_merchants`, `mv_monthly_totals`, `mv_income_summary`.

### 5.3 Budgets + Overspend Alerts
- **Backend:** `GET/PUT /budget`, `GET /budget/actuals`, `GET /alerts` (`pipeline/budget_manager.py` + `pipeline/alerts.py`). Thresholds: near ≥80%, over ≥100%.
- **Frontend:** `BudgetTab`, `hooks/useBudget`, `components/home/AlertsStrip` (per-session dismiss).
- **Database:** `budgets` (unique `user_id+category`).

### 5.4 50/30/20 Classification
- `analytics.classify_503020()` maps categories via `BUCKET_MAP`; Savings = income − spend (clamped). `GET /analytics/503020`; `FiftyThirtyTwentyTab`.

### 5.5 Savings & Spending Goals
- `GET /goals`, `GET /goals/meta`, `POST /goals/spending`, `POST /goals/savings`, `DELETE /goals/{id}`. Table `savings_goals`. `GoalsTab`.

### 5.6 Financial Health Score
- `pipeline/health_score.compute_health_score()` blends savings rate (0.40), goal adherence (0.30), spend trend (0.30) → 0–100 + A–F grade + components + insights. `GET /analytics/health_score?n_months=3`; `HealthTab`.

### 5.7 Month-End Forecasting
- `pipeline/forecast.py` blends 0.6 × pace + 0.4 × baseline; confidence by day-of-month; status vs budget. `GET /forecast`; `ForecastStrip` (hidden on day 1).

### 5.8 Account Balance & Net Worth
- `/accounts` CRUD + `GET /analytics/net_worth` (`pipeline/net_worth.py` — assets vs liabilities). Tables `accounts`, `card_accounts`. `AccountsPanel`, `NetWorthPanel`.

### 5.9 Debt / EMI Tracking
- `/debts` CRUD; `total_outstanding`, `total_monthly_emi`. Table `debts`. `DebtsPanel`.

### 5.10 Subscription Manager
- `/subscriptions` CRUD with status filter; cycle→monthly normalization. Table `subscriptions`. `SubscriptionsTab`.

### 5.11 Manual Income/Expense Entry
- `/manual` (`/meta`, list, create, delete) → `pipeline/manual_transactions.py`; refreshes Gold. `ManualTab`.

### 5.12 Export to Excel / PDF (Pro)
- `GET /exports/transactions.xlsx` (4 sheets, openpyxl), `GET /exports/summary.pdf` (KPI tiles + tables, reportlab), streamed with period filter. **Gated by the `require_pro` dependency (403 `upgrade_required` for Free).** `ExportsPanel` (blob download with JWT).

### 5.13 AI "Ask AI" Analyst (T032–T034) + RAG (T035)

- **Business requirement:** let users ask free-form questions about their spending and get specific, grounded, actionable answers.
- **Functional flow:** user types a question in the **Ask AI** page → backend builds a compact Markdown context from the Gold layer (last-6-month totals, top-10 categories, top-10 merchants, last-3-month category pivot) **plus the top-K semantically-relevant individual transactions** (RAG) → Claude answers → reply + token usage shown (footer: "12,400 / 500,000 tokens this month · $0.04").
- **Technical design:**
  - `pipeline/llm_analyst.py` — `chat(user_id, message, history)`: builds context (`_build_context`), prepends a finance-analyst system prompt + the user's data, calls Claude `claude-sonnet-4-6` (max 1024 tokens), maps Anthropic errors (auth/permission/billing/rate-limit) to clear `RuntimeError` messages, returns a `ChatResult` with `input_tokens`/`output_tokens`.
  - **RAG:** `pipeline/embeddings.py` (Voyage `voyage-3.5-lite`, 1024-dim; `is_enabled()` gate) + `pipeline/rag_indexer.py` (`index_user` batched embed+upsert; `index_new_for_user` best-effort write-path hook that never raises) + `database/repos/embedding_repo.py` (pgvector `get_unembedded` / `upsert_embeddings` / `search_similar` via cosine `<=>` / `count_embeddings`). Retrieval is best-effort: any failure degrades to aggregate-only context.
- **Frontend:** `tabs/AskAITab.tsx` (chat UI, message history, usage footer) → `POST /ai/chat`; `GET /ai/usage`.
- **Backend:** `api/routes/ai.py` — `POST /ai/chat` (enforces the **plan-aware monthly token cap before spending**; 429 `ai_quota_exceeded` when over; records usage after), `GET /ai/usage`, `POST /ai/reindex` (backfill embeddings; 503 if RAG disabled). External AI failure → 503 `ai_unavailable`.
- **Database:** `transaction_embeddings` (`vector(1024)`, HNSW cosine index, RLS) + `ai_usage` (token + cost rows, RLS).
- **Security:** RLS scopes both retrieval and usage; embeddings + chat both pass `user_id` explicitly (belt-and-suspenders); the system prompt instructs the model not to fabricate when data is sparse.
- **Challenges:** keeping context compact (token budget); making the whole feature degrade gracefully when keys are absent; ensuring RAG retrieval is RLS-scoped so one user can never retrieve another's transactions.
- **Why:** pgvector keeps vectors beside the data under the same RLS; Voyage because Anthropic has no embeddings API; best-effort indexing so AI never breaks a core upload.

### 5.14 Per-User AI Token Accounting & Cost Caps (T036)
- **Business requirement:** AI calls cost real money — cap spend per user and make it visible.
- **Technical design:** `database/repos/ai_usage_repo.py` — `compute_cost(model, in, out)` using a per-model `$/MTok` price table (Sonnet 3/15, Opus 15/75, Haiku 1/5; default Sonnet), `record_usage`, and `monthly_usage` (aggregates the current calendar month, returns requests/tokens/cost/cap/remaining/over_cap). The cap is **plan-aware**: Pro = `AI_MONTHLY_TOKEN_CAP` (default 500k), Free = `AI_FREE_TOKEN_CAP` (default 20k); `0` disables enforcement.
- **Backend:** enforced in `POST /ai/chat` before each call; surfaced via `GET /ai/usage` and the plan endpoint.
- **Database:** `ai_usage` (`(user_id, created_at)` index for the monthly sum).

### 5.15 Freemium Plans — Free / Pro (T037)
- **Business requirement:** monetize via a Free tier + a Pro tier ($5/mo, $48/yr) that unlocks the full AI, unlimited uploads, and exports.
- **Technical design:** `core/plans.py` is the **single source of truth** — `is_pro`, `normalize`, `ai_token_cap`, `uploads_per_month` (`UNLIMITED` for Pro), `exports_enabled`, `ai_enabled`, `plan_limits`, and `public_catalog` (the marketing catalog). Limits are env-tunable (`AI_MONTHLY_TOKEN_CAP`, `AI_FREE_TOKEN_CAP`, `PLAN_FREE_UPLOADS`).
- **Enforcement points:** uploads → `ingest.py` (402); exports → `exports.require_pro` (403); AI cap → `ai.py` + `ai_usage_repo` (plan-aware, 429).
- **Backend:** `GET /plan` (auth — current plan + limits + this-month usage) and `GET /plans` (public catalog, like `/manual/meta`).
- **Database:** migration 009 adds `users.plan` (`CHECK IN ('free','pro')`, default `free`) + `plan_updated_at`. **Stripe (T038) will flip the plan via webhook** and add customer/subscription columns.
- **Frontend:** `hooks/usePlan.ts`, `components/PlanBadge.tsx` (Pro pill / "Upgrade" link), `pages/Pricing.tsx`.

### 5.16 GDPR Compliance — Erasure, Export, Privacy (T011–T013)
- **Account deletion ("right to erasure"):** `pipeline/account_deletion.py` hard-deletes in priority order — (1) Azure blobs (Bronze PDFs + Silver CSVs; paths read from upload rows + a `silver/{user_id}` prefix sweep), (2) the Postgres `users` row (every child table cascades via `ON DELETE CASCADE`; `login_attempts` cleaned by email), (3) the Supabase Auth identity (admin API). Order is deliberate: financial PII destroyed before the auth record; partial failures are recorded, never hostage to the auth step.
- **Backend:** `DELETE /account` (`api/routes/account.py`) requires the caller to **echo their own email** (`confirm_email`) to guard against accidental/CSRF deletion; returns a summary (`blobs_deleted`, `supabase_deleted`, errors).
- **Privacy policy + data page:** public `/privacy` route (`pages/Privacy.tsx` + `content/PrivacyPolicy.tsx`) and an in-app **`PrivacyDataTab`** (`/dashboard/privacy-data`) for self-service export/deletion.
- **Pen-test suite (T013):** `tests/test_security_pentest.py` + `docs/SECURITY_AUDIT.md` (auth-bypass, SQL-injection, isolation checks).

### 5.17 Multi-Currency, Theming, Responsive UI
- **Currency:** `CurrencySelect` (in the profile menu) persists the active symbol to `localStorage`; `format.ts` helpers apply it.
- **Theme:** `ThemeToggle` (light/dark) persisted to `localStorage` with a pre-paint script (no FOUC); Tailwind tokens as CSS variables.
- **Responsive:** desktop sidebar layout + a **purpose-built mobile UI** (`useIsMobile`, `MobileDashboard`, `BottomTabBar`) — effectively delivering the mobile goal (T023) inside the React port.

---

## 6. Authentication and Authorization

### Login / Signup Flow
Auth is delegated to **Supabase (GoTrue)**: email+password, **Google OAuth**, password reset, and OTP magic-link. On success, Supabase returns a session with a signed JWT (`access_token`).

> **Recovery flow:** uses **OTP + a `_password_reset_mode` flag**, *not* `reset_password_for_email` (the implicit/fragment flow was avoided).

### Session Management
- **React:** `AuthContext` holds the Supabase `Session` and subscribes to `onAuthStateChange`; `RequireAuth` gates `/dashboard/*` (public: `/login`, `/privacy`, `/pricing`).
- **Transport:** axios interceptor attaches `Authorization: Bearer <access_token>`.
- **Legacy Streamlit:** its own token-based `sessions` table (5-min idle) — separate path.

### JWT Verification (server) — **now network-only**
`api/deps/auth.py` provides `current_user_id`:
1. Parse the `Bearer` token.
2. **Verify via Supabase `auth.get_user(token)`.** *(The previous local HS256 fast-path was removed because **Supabase rotated JWT signing to ECC P-256**; network verification handles any algorithm Supabase uses and is the only supported path going forward.)*
3. Resolve the Supabase UUID → internal `users.id`, **auto-provisioning** on first login (`INSERT … ON CONFLICT (email) DO UPDATE SET supabase_id`).
4. Bind `user_id` into structlog context and identify the user in Sentry.

### Authorization
- **Plan-based gating:** dependencies/checks enforce Free vs Pro (upload cap 402, export gate 403 via `require_pro`, plan-aware AI cap 429).
- **Data-level (two layers):** **Postgres Row-Level Security** on every table (`USING (user_id = current_setting('app.user_id')::uuid)`), now a **genuine backstop** because the production app connects as `spendtrail_app_rt` (`NOBYPASSRLS`, owns nothing); plus explicit `WHERE user_id = …` filters on Gold/matview reads (matviews can't carry RLS). DB roles: `spendtrail_app` (privileged owner/migrate) vs `spendtrail_app_rt` (runtime, least-privilege).

### Sequence Flow
```
User → React: sign in
React → Supabase: signInWithPassword / OAuth
Supabase → React: session { access_token (JWT, ECC P-256) }
React → FastAPI: GET /api/gold/...  (Authorization: Bearer JWT)
FastAPI(current_user_id): Supabase get_user(token) → verify
FastAPI: resolve internal users.id (provision if first login)
FastAPI: enforce plan limits (if gated route)
FastAPI: SET LOCAL app.user_id = <internal id>   ← RLS context
Postgres (as spendtrail_app_rt, NOBYPASSRLS): returns only this user's rows
FastAPI → React: JSON
```

---

## 7. Database Documentation

PostgreSQL 16 + **pgvector**. Every feature table enables **RLS**. Migrations `001`–`009` tracked in `schema_migrations`.

### `users`
- **Purpose:** canonical user; Supabase UUID maps in via `supabase_id`; **carries the freemium `plan`**.
- **Key columns:** `id UUID PK`, `email UNIQUE`, `mobile_encrypted` (Fernet), `first_name`, `last_name`, `currency VARCHAR(3) DEFAULT 'USD'`, `password_hash` (legacy), `supabase_id`, **`plan TEXT NOT NULL DEFAULT 'free' CHECK IN ('free','pro')`**, **`plan_updated_at`**, `created_at`.

### `login_attempts`
- Brute-force lockout (legacy auth): `identifier PK`, `attempt_count`, `last_attempt`, `locked_until`.

### `sessions`
- Legacy Streamlit token sessions: `token PK`, `user_id FK`, `user_snapshot JSONB`, `created_at`, `expires_at`, `last_active`. Index on `expires_at`.

### `uploads`
- Statement manifest: `id PK`, `user_id FK`, `bank`, `statement_month VARCHAR(7)`, `silver_filename`, `azure_bronze_blob`, `azure_silver_blob`, `transaction_count`, `uploaded_at`, `use_azure`. Unique `(user_id, bank, statement_month)`. RLS.

### `transactions` (Silver + Gold columns merged)
- Every parsed transaction (bank + manual): `id PK`, `user_id FK`, `statement_id FK→uploads CASCADE`, `date`, `description`, `amount NUMERIC(12,2)`, `transaction_type` (debit/credit), `source` (bank/manual), `year/month/month_name/week/year_month`, `category/sub_category/category_type` (income/expense/movement), `payment_mode`, `dedup_hash VARCHAR(32)`, `created_at`.
- Constraints: `amount > 0`; type + category_type enums; **`UNIQUE (user_id, dedup_hash)`**. Indexes: `(user_id, year_month)`, `(user_id, category)`, `(user_id, description)`, `(statement_id)`. RLS.

### `budgets`
- Per-user category limits: `category`, `monthly_limit NUMERIC(12,2)`, `updated_at`. Unique `(user_id, category)`. RLS.

### `savings_goals`
- `goal_type`, `name`, `category`, `amount` (CHECK > 0), `timeframe_months`, `timeframe_label`, `start_date`. RLS.

### `card_accounts` (002)
- Parsed credit-card summary: `bank`, `nickname`, `credit_limit`, `credit_limit_source`, `statement_balance`, `min_payment`, `payment_due_date`, `available_credit`, `statement_month`. Unique `(user_id, bank)`. RLS.

### `accounts` (003)
- Net-worth assets: `bank`, `account_type` (checking/savings/credit_card/investment/other), `last4` (CHECK `^[0-9]{4}$`), `nickname`, `current_balance NUMERIC(14,2)`, `balance_updated_at`. Unique `(user_id, bank, last4)`. RLS.

### `debts` (004)
- Loans/EMIs: `name`, `debt_type` (home/car/personal/credit_card/student/other), `lender`, `principal_amount`, `current_balance`, `interest_rate_pct NUMERIC(6,3)`, `emi_amount`, `emi_due_day` (CHECK 1–28), `start_date`, `tenure_months`, `notes`. Non-negative CHECKs. RLS.

### `subscriptions` (005)
- `name`, `merchant`, `amount`, `billing_cycle` (weekly/monthly/quarterly/yearly), `next_due_date`, `category`, `status` (active/paused/cancelled), `notes`. Enum CHECKs, `amount >= 0`. RLS.

### `ai_usage` (006) — **new**
- **Purpose:** one row per `/ai/chat` call for token accounting + monthly cost caps.
- **Columns:** `id PK`, `user_id FK CASCADE`, `model`, `input_tokens`, `output_tokens`, `cost_usd NUMERIC(12,6)`, `created_at`. CHECKs: non-negative tokens/cost. Index `(user_id, created_at)` (the hot "sum this month" path). RLS.

### `transaction_embeddings` (007) — **new (pgvector)**
- **Purpose:** the vector store for RAG semantic search.
- **Columns:** `transaction_id PK FK→transactions CASCADE`, `user_id FK CASCADE`, `content TEXT` (the one-line document), `embedding vector(1024)`, `model`, `created_at`.
- **Indexes:** `(user_id)`; **HNSW** `USING hnsw (embedding vector_cosine_ops)` for approximate nearest-neighbour cosine search (built on empty table, unlike ivfflat). RLS. Requires `CREATE EXTENSION vector` (allow-listed in Azure `azure.extensions`).

### Migration 008 — DB role separation (no new table)
- Creates `spendtrail_app_rt` (`NOLOGIN NOBYPASSRLS`, owns nothing; LOGIN enabled out-of-band in prod) and a `SECURITY DEFINER` function **`refresh_gold_views()`** (revoked from PUBLIC, EXECUTE granted to the runtime role) so the low-privilege app can refresh Gold while the refresh still sees all users' rows. Grants DML on base tables (RLS-scoped) + SELECT on matviews + default privileges for future objects. *(This makes base-table RLS a genuine second isolation layer — see §9.)*

### Gold materialized views
| View | Grain | Purpose |
|---|---|---|
| `mv_monthly_summary` | user × year_month × category × sub_category | expense spend by category/month |
| `mv_category_totals` | user × category | all-time spend per category |
| `mv_top_merchants` | user × description (+ `RANK()`) | merchants ranked by spend |
| `mv_monthly_totals` | user × year_month | debit/credit/income totals (FILTER) |
| `mv_income_summary` | user × year_month × category | income by source/month |

Each has a unique index (for the `CONCURRENTLY` refresh path). Gold reads also carry explicit `WHERE user_id = …` filters since matviews can't enforce RLS.

---

## 8. API Documentation

Base path: `/api` in prod (single image), root in dev (Vite proxy strips `/api`). **Most routes require `Authorization: Bearer <JWT>`.** Public (no auth): `/health`, `/plans`, `/manual/meta`, `/goals/meta`. Errors: `{"error": {"code", "message"}}`. Validation: Pydantic. Auth: `Depends(current_user_id)`.

### Meta
| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness — `{status:"ok"}` (no auth). |

### Ingest
| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest?overwrite=&use_azure=` | Upload a statement PDF; full pipeline. **402 `upgrade_required`** if Free upload cap hit. 400 non-PDF, 500 pipeline error. Returns `{bank, statement_month, transactions_count, gold_views, duplicate?}`. |
| GET | `/ingest/uploads` | List the user's statements. |
| DELETE | `/ingest/uploads/{statement_id}` | Delete a statement (CASCADE). 404 if missing. |

### Gold
| GET | `/gold/views` | List available views. |
| GET | `/gold/{view}?months=…` | Rows for a Gold view, month-filterable → `{view, rows, count}`. |

### Budget / Alerts / Forecast
| GET·PUT | `/budget` | Get / replace budget map. |
| GET | `/budget/actuals?months=…` | Budget vs actual rows. |
| GET | `/alerts?month=` | Over/near-budget alerts. |
| GET | `/forecast?month=` | Month-end projection + per-category + confidence. |

### Analytics
| GET | `/analytics/503020?months=` | Needs/Wants/Savings buckets. |
| GET | `/analytics/health_score?n_months=3` | Score (0–100), grade (A–F), components, insights. |
| GET | `/analytics/net_worth` | Assets/liabilities + net worth. |

### Goals
| GET | `/goals` | Spending limits + savings targets + summary. |
| GET | `/goals/meta` | Categories + timeframes (public). |
| POST | `/goals/spending` · `/goals/savings` | Create a cap / target. |
| DELETE | `/goals/{id}` | Remove a goal. |

### Accounts / Debts / Subscriptions (CRUD)
| GET·POST | `/accounts` · `/debts` · `/subscriptions` | List (+ totals) / create. |
| GET·PATCH·DELETE | `/{resource}/{id}` | Read / update / delete. Subscriptions list filterable by `?status=`. |

### Manual
| GET | `/manual/meta` | Categories + payment modes (public). |
| GET·POST·DELETE | `/manual`, `/manual/{id}` | List (+ totals) / add / remove. |

### Exports (Pro-gated)
| GET | `/exports/transactions.xlsx?months=` | 4-sheet Excel. **403 `upgrade_required`** for Free. |
| GET | `/exports/summary.pdf?months=&currency=` | One-page PDF. **403** for Free. |

### AI (Ask AI + RAG + usage)
| Method | Path | Purpose |
|---|---|---|
| POST | `/ai/chat` | Body `{message, history[]}`. Enforces the **plan-aware monthly token cap first** (429 `ai_quota_exceeded`); calls Claude grounded in Gold + RAG; records usage; returns `{reply, usage}`. 422 empty message, 503 `ai_unavailable` on provider failure. |
| GET | `/ai/usage` | Current-month requests/tokens/cost/cap/remaining/over_cap/plan. |
| POST | `/ai/reindex` | Backfill RAG embeddings for the user's existing transactions (idempotent). 503 `rag_disabled` if `VOYAGE_API_KEY` unset. |

**Example (POST /ai/chat) response:**
```json
{ "reply": "You spent $612 on Food in April, up 18% from March…",
  "usage": { "requests": 4, "input_tokens": 9100, "output_tokens": 540,
             "total_tokens": 9640, "cost_usd": 0.035, "token_cap": 500000,
             "cap_enabled": true, "remaining": 490360, "over_cap": false, "plan": "pro" } }
```

### Plan (freemium)
| GET | `/plan` | (auth) current plan + `limits` + this-month `usage` (uploads + AI tokens). Powers the plan badge + upgrade CTAs. |
| GET | `/plans` | (public) the published Free/Pro catalog for the pricing/landing page. |

### Account (self-service / GDPR)
| DELETE | `/account` | Body `{confirm_email}` must match the account email. Erases blobs → DB (CASCADE) → Supabase identity. 400 `email_mismatch`, 404, 500 `deletion_failed`. Returns `{deleted, blobs_deleted, supabase_deleted, errors, message}`. |

**Auth error examples:**
```
→ 401 {"error":{"code":"missing_auth","message":"Missing Authorization header"}}
→ 401 {"error":{"code":"invalid_token","message":"Token validation failed: ..."}}
→ 403 {"error":{"code":"user_unknown","message":"User not provisioned in SpendTrail"}}
→ 402 {"error":{"code":"upgrade_required","message":"Free plan is limited to 3 ... uploads ..."}}
→ 429 {"error":{"code":"ai_quota_exceeded","message":"Monthly AI token limit reached ..."}}
```

---

## 9. Security Architecture

| Concern | Implementation |
|---|---|
| **Authentication** | Supabase JWTs verified **server-side via `get_user()`** (Supabase rotated to ECC P-256; local HS256 path removed). |
| **Authorization — plan** | Free/Pro gating: upload cap (402), export gate (403 `require_pro`), plan-aware AI token cap (429). Source of truth: `core/plans.py`. |
| **Authorization — data (two layers)** | **(1) Postgres RLS** on every table — now a *real* backstop because prod connects as `spendtrail_app_rt` (`NOBYPASSRLS`, owns nothing); **(2) explicit `WHERE user_id = …`** filters on Gold/matview reads (matviews can't carry RLS). Gold refresh via `SECURITY DEFINER refresh_gold_views()`. |
| **Input validation** | Pydantic on every request/response; DB `CHECK`/`UNIQUE`/regex (`last4 ~ '^[0-9]{4}$'`, `plan IN (...)`). |
| **SQL injection** | All SQL uses SQLAlchemy parameterized `text()` bind params — incl. pgvector literals bound as text + `CAST(:x AS vector)`. Covered by `tests/test_security_pentest.py`. |
| **PII masking** | `pipeline/masker.py` redacts 16/15-digit cards, account/routing numbers, phones, SSNs, name columns at the Silver layer (keeps last-4); `source_file` stripped before Azure upload. |
| **Encryption at rest** | Azure disk AES-256; Fernet column encryption (`APP_ENCRYPTION_KEY`) for fields like `mobile_encrypted`. `docs/ENCRYPTION_AT_REST.md`. |
| **Encryption in transit** | TLS-to-DB enforced at startup (`sslmode=require`; localhost/`DB_REQUIRE_SSL=false` exempt); HTTPS redirect + HSTS in prod. |
| **Security headers** | HSTS (HTTPS only), `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`. |
| **AI safety/cost** | Per-user monthly token caps (plan-aware) enforced *before* spend; system prompt forbids fabrication; provider errors mapped to clear messages; RAG retrieval RLS-scoped + explicit `user_id`. |
| **GDPR** | Self-service erasure (`DELETE /account`, email-confirm) + privacy policy + data page. Deletes blobs → DB (CASCADE) → Supabase identity in priority order. |
| **Secret management** | Secrets in `.env` / App Service Application Settings; deploy creds in GitHub Secrets — never committed, never injected from CI into the image. |
| **Container hardening** | Non-root `appuser`; backend-only deps. |
| **Test-safety guard (post-incident)** | The integration harness **hard-refuses any non-local DB host** (`tests/conftest.py` `_is_local`), because a local test run once hit the **production** DB via `.env` while the firewall was open. Override only via `ALLOW_NONLOCAL_TEST_DB=1` for a disposable DB. |
| **Pen-test suite (T013)** | `tests/test_security_pentest.py` + `docs/SECURITY_AUDIT.md` (auth bypass, SQLi, isolation). |

> **Incident note (handled):** a local test run reached PROD via `.env` (open firewall), applying migrations 008+009 and leaving login-enabled test roles. Remediated; prod data confirmed intact; `conftest.py` now refuses non-local hosts and the DB-role audit/cutover (`docs/DB_ROLES.md`) hardened runtime privileges.

---

## 10. Performance Optimizations

| Technique | Where | Benefit |
|---|---|---|
| **Materialized views** | Gold (5 MVs) | analytics read pre-aggregated data, not raw scans. |
| **`REFRESH … CONCURRENTLY` / SECURITY DEFINER refresh** | `transaction_repo.refresh_views` / `refresh_gold_views()` | non-blocking reads (CONCURRENTLY path) or low-priv refresh (function path). |
| **Composite indexes** | `transactions(user_id, year_month/category/description)` | fast month/category/merchant filtering. |
| **HNSW ANN index** | `transaction_embeddings` | sub-linear cosine nearest-neighbour for RAG. |
| **`(user_id, created_at)` index** | `ai_usage` | fast monthly-usage aggregation on the hot cap-check path. |
| **Connection pooling** | `create_engine(pool_size=5, max_overflow=10, pool_pre_ping=True)` | reuse + stale detection. |
| **Lazy-loaded Plotly + vendor splitting** | `Plot.tsx`, Vite config | small initial bundle, cached chunks. |
| **React Query caching + targeted invalidation** | `hooks/*` | minimal refetches; `usePlan` 60s staleTime. |
| **SERIALIZABLE + retry + dedup hash** | ingest | correctness under concurrency; idempotent re-uploads. |
| **Best-effort async-style RAG indexing** | `index_new_for_user` | embedding never blocks/breaks an upload. |
| **Token caps** | `/ai/chat` | bounds external AI cost per user. |
| **Streamed exports** | `/exports/*` | large files stream, not buffered. |
| **Docker GHA layer cache** | `deploy.yml` | ~60s faster builds on unchanged deps. |

**Planned:** **Redis caching of Gold data** for multi-user read performance (T030 — the only remaining Sprint-3 task).

---

## 11. Error Handling Strategy

- **Frontend:** axios surfaces API errors; React Query exposes `error`/`isError` per query for per-page states; the Ask AI tab renders provider/quota errors inline; 401/403 flow through `RequireAuth`/the interceptor; 402/403/429 drive upgrade CTAs.
- **Backend:** typed `APIError(status, message, code)` + two handlers (`api/errors.py`): one renders `APIError` → `{"error":{code,message}}`; a catch-all logs unhandled exceptions and returns a generic 500. Routes translate domain failures (pipeline → 500 `pipeline_error`, bad file → 400, missing → 404, plan gates → 402/403/429, AI provider → 503 `ai_unavailable`).
- **AI resilience:** Anthropic exceptions mapped to clear messages (invalid key, access denied, low credit balance, rate limit); RAG retrieval is best-effort and degrades to aggregate-only context; `index_new_for_user` never raises.
- **Pipeline resilience:** `@retry_db` / `@retry_azure` (tenacity) retry transient DB/Azure failures with backoff; non-retryable errors fail fast; Azure failures during ingest are non-fatal (logged, continue locally).
- **Logging:** structlog with `request_id`/`user_id`/`bank`/`statement_month`; `RequestContextMiddleware` logs `request_completed` (status + duration) and echoes `X-Request-ID`.
- **Monitoring:** Sentry across API/pipeline/Streamlit with the user identified; retries log `event="retry"`.
- **Recovery:** ingest is atomic (SERIALIZABLE) + idempotent (dedup hash); GDPR deletion records partial failures rather than aborting.

---

## 12. Design Patterns Used

| Pattern | Where | Why |
|---|---|---|
| **Repository** | `database/repos/*` (incl. `ai_usage_repo`, `embedding_repo`, `user_repo`) | all SQL behind a typed API. |
| **Service / pure-function core** | `pipeline/*` (analytics, forecast, health_score, masker, **llm_analyst**, **embeddings**, **rag_indexer**, **account_deletion**) | I/O-light, testable, reused by both UIs. |
| **Dependency Injection** | `Depends(current_user_id)`, `Depends(require_pro)` | centralized auth, RLS context, and plan gating. |
| **Strategy / Factory** | per-bank parsers + `detector.get_parser()` | new banks = new parser, no caller change. |
| **Pipeline / chain of stages** | `orchestrator.run_pipeline` (Bronze→Silver→Gold→embed) | swappable single-responsibility stages. |
| **Singleton** | `database.connection._get_engine()`, lazy Anthropic/Voyage clients | one pooled engine / client. |
| **Decorator** | `@retry_db`, `@retry_azure` | cross-cutting retry. |
| **Middleware / interceptor** | request-id / security-headers / HTTPS; axios interceptor | cross-cutting request concerns both ends. |
| **Context manager (RAII)** | `get_conn` / `get_pipeline_conn` / `user_conn` | guaranteed commit/rollback + RLS context. |
| **Feature-flag / graceful degradation** | `embeddings.is_enabled()`, `Sentry` no-op, plan caps | optional integrations stay safe when unconfigured. |
| **Strangler-fig migration** | React SPA replacing Streamlit via a shared pure core | incremental UI migration, no logic fork. |
| **Single-source-of-truth config** | `core/plans.py` | one place defines tier limits/features. |
| **Provider (React)** | `AuthContext`, layout month-filter context | app-wide state. |

---

## 13. Development Journey

Deliberate sprints (see `TASKS.md`), each hardening one axis. **35/42 tasks done.**

- **Phase 0 — Origin (Streamlit MVP):** single-file Streamlit + Plotly over CSV/JSON flat files; Medallion pipeline + per-bank parsers. Proved PDF → analytics fast.
- **Phase 1 — Sprint 1 (Foundation & Auth) ✅:** flat files → **PostgreSQL** (T001) + designed schema (T002); custom auth → **Supabase** + Google OAuth + reset (T003/T004/T008); PII masking audit (T010).
- **Phase 2 — Sprint 2 (API, Observability, Mobile) ✅:** **FastAPI** wrapping the pipeline (T005/T006); **React migration** (T007); HTTPS/security headers (T009); encryption-at-rest + TLS-to-DB (T014); **structlog** (T027); **Sentry** (T028); **retry logic** (T029); pytest wired to real imports (T031).
- **Phase 3 — Sprint 3 (Features, Infra, LLM) — 12/13:** accounts/net-worth (T015/T022), alerts (T016), debts (T017), forecasting (T018), subscriptions (T019), exports (T020); **ADR 0001**; **CI** (T026); **Docker** (T024); **Azure deploy pipeline** (T025); **LLM "Ask AI"** (T032–T034) and **RAG/pgvector** (T035). *Only **T030 Redis** remains.*
- **Phase 4 — Sprint 4 (Polish, Compliance, Monetization) — 8/12:** net-worth snapshot (T022); **per-user AI token cost controls** (T036); **GDPR + privacy + pen-test** (T011–T013); **RAG** (T035); **freemium Free/Pro plans** (T037); **integration tests + Gold-layer leak fix + DB role separation** (T041). *Remaining: tax-deductible tagging (T021), Stripe (T038), marketing landing page (T039, partially started via the login/landing redesign), Playwright E2E (T042).*
- **Recent hardening:** auth switched to network-only (Supabase ECC P-256); a Chase→Amex misdetection fixed; a full **SPA routing overhaul** (URL routes + sidebar + profile menu) and a **purpose-built mobile UI**; a prod-incident remediation that produced the non-local-DB test guard + DB-role cutover.

**Why this order:** data integrity → security → API → UI → observability → features → infra → **AI** → **compliance/monetization**. Each layer is only worth building once the one beneath it is trustworthy.

---

## 14. Key Technical Decisions

### D1 — Database: Postgres over flat files / NoSQL
Flat files couldn't multi-tenant or do fast analytics. **PostgreSQL** chosen for RLS, materialized views, constraints, **and pgvector** (RAG). MongoDB rejected — financial data is relational. Trade-off: ops overhead + explicit MV refreshes.

### D2 — Hosting: Azure App Service over GCP Cloud Run (ADR 0001)
Every request hits Postgres; cross-cloud egress adds latency + IP-allowlist pain. **Azure App Service** for Postgres locality. Trade-off: ~2× Cloud Run cost at current scale.

### D3 — Single Docker image (ADR 0001)
One image; FastAPI serves React `dist/` via `SPAStaticFiles` (with index.html fallback for deep links), API under `/api`. Eliminates a CORS surface; one deploy = one rollback.

### D4 — Auth: Supabase, network-only verification
Outsource auth + JWT. **Decision update:** when Supabase rotated signing to ECC P-256, the local HS256 fast-path was *removed* — `get_user()` is now the only verification path (handles any future algorithm). Trade-off: a network hop + Supabase dependency per request.

### D5 — Two frontends via a pure core
Keep analytics pure so both UIs (and the AI context builder) call them identically; decommission Streamlit from prod (ADR D6) but keep it local. Zero logic duplication.

### D6 — Manual deploy initially (ADR 0001)
`workflow_dispatch` to Azure with SHA-pinned, rollback-friendly images. A finance product keeps a human in the loop until observability/tests justify auto-deploy.

### D7 — CI with ephemeral Postgres (ADR 0001)
pytest-only CI against a throwaway `postgres:16` with migrations applied. Reproducible, secret-free, catches broken migrations.

### D8 — SERIALIZABLE + dedup hash for ingest
Atomic + idempotent ingestion; `@retry_db` on `40001`; refresh MVs after commit.

### D9 — RAG with pgvector + Voyage embeddings (new)
**Problem:** the AI must answer *specific* transaction questions, not just aggregates. **Options:** aggregate-only context; a separate vector DB; pgvector in the same Postgres. **Chosen:** **pgvector** — vectors live beside the data under the *same RLS*, no extra service. **Voyage** because Anthropic has no embeddings API. **Trade-off accepted:** another external key — mitigated by graceful no-op when unset. HNSW chosen over ivfflat (buildable on an empty table).

### D10 — DB role separation to make RLS real (new — T041 follow-up)
**Problem:** the app ran as a role that *bypassed* RLS and owned the tables, so RLS was a no-op — isolation rested only on explicit `WHERE user_id` filters. **Chosen:** split into a privileged owner/migrate role and a least-privilege runtime role (`spendtrail_app_rt`, `NOBYPASSRLS`), with Gold refresh via a `SECURITY DEFINER` function. **Result:** base-table RLS is now a genuine second isolation layer. **Trade-off:** the refresh function uses plain (not CONCURRENTLY) REFRESH — a brief lock per matview in exchange for low-priv refresh.

### D11 — Freemium tiers in code, Stripe later (new — T037/T038)
**Chosen:** `core/plans.py` as the single source of truth; gating enforced now; `users.plan` column is the truth for "which tier." Stripe (T038) will flip the column via webhook. **Why:** ship and enforce the model before wiring payments; keep limits env-tunable without a code deploy.

### D12 — GDPR erasure order (new — T011)
Delete financial PII (blobs, DB) **before** the auth identity, recording partial failures. **Why:** never hold a user's sensitive data hostage to a flaky auth-deletion step.

---

## 15. Skills Demonstrated

- **Frontend:** React 18 + TS SPA; **URL-based routing** with a sidebar/profile-menu shell + route guards; **purpose-built responsive mobile UI**; TanStack React Query (caching + targeted invalidation); Tailwind theming via CSS variables (no FOUC); lazy-loading + vendor splitting; Plotly incl. Sankey; **streaming/blob authenticated downloads**; a **chat UI with token-usage telemetry**.
- **Backend:** FastAPI with Pydantic, dependency-injected auth + **plan gating**, **15 routers**; ASGI middleware; centralized typed errors; OpenAPI; SPA-fallback static serving; dev/prod routing switch.
- **Database:** schema design + constraints; **two-layer multi-tenancy (RLS backstop + explicit filters)**; **DB role separation + SECURITY DEFINER**; materialized views + concurrent refresh; **pgvector (HNSW, cosine)**; composite indexing; SQLAlchemy Core + Repository; SERIALIZABLE transactions; 9-step migration discipline.
- **AI / LLM / RAG:** Anthropic Claude integration with grounded context; **RAG over pgvector with Voyage embeddings**; **per-user token accounting + cost modelling + plan-aware caps**; graceful degradation when keys are absent.
- **Cloud:** Azure PostgreSQL (+pgvector, TLS, encryption), Azure Blob (Bronze/Silver), **Azure Container Registry + App Service deploy**, Supabase auth.
- **DevOps:** multi-stage Docker (non-root, slim), docker-compose smoke test, **GitHub Actions CI + manual deploy workflow** (GHA cache, SHA-pinned images), ADR-driven decisions, env/secret management.
- **System design:** Medallion architecture + RAG sidecar; pure core reused by two frontends + the AI; idempotent/atomic ingestion; pre-aggregation; freemium gating.
- **Security & compliance:** network JWT verification, two-layer RLS, PII masking, TLS + encryption-at-rest, security headers/HSTS, **GDPR erasure**, **pen-test suite**, secret hygiene, least-privilege DB roles, an incident-driven test-safety guard.
- **Observability/Resilience:** structlog with request context, Sentry, tenacity retry.
- **Testing:** **336 test functions** across **23 unit files + 6 real-DB integration files** (db round trips, two-user isolation, API round trips, RLS backstop, plans, RAG); plus `tsc --noEmit`.
- **Data engineering:** ETL pipeline, per-bank parser strategy, categorization, recurring/anomaly detection, forecasting, health scoring, embedding indexing.

---

## 16. Interview Preparation

### "Tell me about SpendTrail" (≈2 min)

SpendTrail is a personal-finance analytics platform with an AI assistant that I built. It turns bank-statement PDFs into an interactive dashboard — without ever touching your bank credentials. You upload a statement, it auto-detects the bank, parses and masks the transactions, categorizes them, and produces analytics: spend by category, income vs expenses, budgets with overspend alerts, a 50/30/20 view, savings goals, debt and subscription tracking, net worth, forecasting, and a financial-health score. On top of that there's an "Ask AI" feature where you can ask questions in plain English and Claude answers using your real data, grounded with retrieval-augmented generation.

Architecturally it's the Medallion pattern — Bronze raw PDFs, Silver parsed/masked transactions, Gold aggregated views — on Azure PostgreSQL with pgvector for semantic search. A FastAPI service exposes the pipeline and the AI; a React + TypeScript SPA is the main UI, with a sidebar layout on desktop and a purpose-built mobile UI; a legacy Streamlit dashboard is kept for local inspection. The analytics core is pure functions, so both frontends and the AI context builder call the same logic. Security is real and two-layered: Supabase JWT auth, Postgres Row-Level Security that's a genuine backstop because the app runs as a non-bypass role, plus explicit user filters, PII masking, and GDPR erasure. It's a freemium product — Free and Pro at $5/month — with the gating enforced in code. It's containerized as a single Docker image, CI runs pytest against an ephemeral Postgres, and there's a manual deploy pipeline to Azure App Service. It started as a personal Streamlit script and I hardened it sprint by sprint into a production-shaped multi-tenant SaaS.

### "Explain the architecture" (≈3 min)

Three tiers plus an AI sidecar. The **frontend** is a React 18 + TypeScript SPA on Vite + Tailwind. It uses real URL routes under a `DashboardLayout` shell — a sidebar, a profile menu, and a global month filter shared via context — and swaps to a dedicated mobile UI on small screens. Server state is TanStack React Query with targeted invalidation, so an upload refreshes exactly the right queries. Plotly is lazy-loaded.

The **backend** is a single FastAPI app with fifteen routers. Each route authenticates via a `current_user_id` dependency, validates with Pydantic, enforces plan limits where relevant, then calls a pure pipeline function or a repository. Auth verifies a Supabase JWT over the network — I had to drop local HS256 verification when Supabase rotated to ECC P-256 — resolves the internal user id, auto-provisions on first login, and sets the RLS context.

The **data layer** is PostgreSQL 16 with pgvector. Medallion flow: raw PDFs to Azure Blob (Bronze), parsed-and-masked rows in a `transactions` table (Silver), five materialized views (Gold). Isolation is two layers: Row-Level Security — which became a real backstop once I split the DB roles so the app runs as a non-bypass, non-owning role and refreshes Gold through a SECURITY DEFINER function — plus explicit `WHERE user_id` filters on the matview reads. Ingest is a SERIALIZABLE, idempotent transaction with a dedup hash, retried on serialization conflicts.

The **AI sidecar**: at chat time the backend builds a compact context from Gold and retrieves the most semantically-relevant individual transactions from a pgvector store (Voyage embeddings, HNSW cosine index), then calls Claude. Every call's tokens and cost are recorded, and there's a plan-aware monthly cap enforced before spending.

Infra: one multi-stage Docker image serves the SPA and the API; CI is GitHub Actions with ephemeral Postgres; a manual workflow-dispatch pipeline builds, pushes SHA-pinned images to ACR, and deploys to Azure App Service. Decisions are captured in ADR 0001.

### "Most challenging problem solved"

Two stand out. The first is the materialized-view refresh ordering in ingest: ingest runs SERIALIZABLE for concurrency safety, but the Gold views came back empty because I was refreshing them *inside* the same transaction, reading a pre-insert snapshot. The fix was to commit first, refresh on a separate AUTOCOMMIT connection, use `REFRESH CONCURRENTLY` (which needs a unique index per view), and wrap the whole transaction in a tenacity retry so `40001` serialization failures restart cleanly.

The second is realizing my Row-Level Security was a no-op in production. I'd added RLS policies to every table, but the app connected as a role that both owned the tables and had `BYPASSRLS`, so isolation actually rested entirely on the explicit `WHERE user_id` filters I'd added — RLS wasn't doing anything. I fixed it by separating roles: a privileged owner/migrate role, and a least-privilege runtime role (`NOBYPASSRLS`, owns nothing) that the app connects as. The catch was that Gold refresh has to see all users' rows to GROUP BY user, and a low-priv role can't, so I moved the refresh into a `SECURITY DEFINER` function the runtime role is allowed to execute. Now RLS is a genuine second layer. This came out of a real incident where a local test run hit the production DB through `.env` — which also taught me to make the integration harness hard-refuse any non-local database host.

### "Why this technology stack?"

Python because the domain — PDF parsing, pandas analytics — is Python-native, and the analytics core gets reused by the API, Streamlit, and the AI context builder. FastAPI for typed, validated, self-documenting endpoints with clean dependency injection that made plan-gating composable. PostgreSQL specifically for RLS, materialized views, and pgvector — three Postgres features the security, analytics, and RAG layers all lean on, which is exactly why I rejected MongoDB and a separate vector DB. React + TypeScript because Streamlit doesn't scale to a real product UI and types catch API drift. Supabase so I don't own password storage or OAuth. Claude for the analyst, Voyage for embeddings because Anthropic has no embeddings API. And a single Docker image because it removes a CORS surface and makes deploy and rollback atomic.

### "What scalability considerations were implemented?"

Read-side: Gold is pre-aggregated into materialized views; RAG uses an HNSW index for sub-linear nearest-neighbour search; the AI usage table is indexed on `(user_id, created_at)` for the monthly cap check; composite indexes on hot transaction columns; connection pooling with pre-ping. Write-side: ingest is idempotent via a dedup hash, and embedding indexing is best-effort so it never blocks an upload. Cost-side: per-user, plan-aware token caps bound AI spend. Frontend: lazy Plotly + vendor splitting. The next planned step is Redis caching of Gold reads (T030). Honestly at current scale it's about correctness under concurrency and a structure that *can* scale, not premature horizontal scaling.

### "How would you improve the system?"

In priority order: (1) finish monetization by wiring Stripe (T038) to flip `users.plan` via webhook, and the marketing landing page (T039). (2) Add Playwright E2E (T042) — the suite has unit + real-DB integration tests now, but no browser-level upload-to-dashboard test. (3) Add Redis caching for Gold reads (T030). (4) Relocate the two non-UI modules the API still imports from `dashboard/` to fully decouple from Streamlit. (5) Bulk-insert / COPY in `insert_silver_batch` for large statements. (6) Column-encrypt `description`. (7) Tax-deductible tagging + year-end report (T021). (8) Move secrets to Key Vault when the team grows, and revisit auto-deploy after the first prod incident teaches us what monitoring we're missing.

### 35+ Likely Interview Questions & Answers

**1. What is the Medallion architecture here?** Bronze = raw PDFs in Azure Blob (immutable); Silver = parsed, masked, categorized rows in `transactions`; Gold = five materialized views. Plus an AI sidecar that embeds transactions into pgvector for retrieval.

**2. Why merge Silver and Gold columns into one table?** The enrichment columns Gold needs are computed at Silver write time, so one insert path feeds all five materialized views — no separate Gold table to keep in sync.

**3. How does multi-tenant isolation work — and why is it "two layers"?** Layer 1: Postgres RLS (`USING user_id = current_setting('app.user_id')`). Layer 2: explicit `WHERE user_id` filters on matview reads (matviews can't carry RLS). RLS only became a *real* backstop after I split DB roles so the app runs as a `NOBYPASSRLS`, non-owning role.

**4. What was the RLS no-op bug?** The app ran as a role with `BYPASSRLS` that owned the tables, so RLS did nothing — isolation rested on explicit filters alone. Fixed via role separation + a `SECURITY DEFINER` refresh function.

**5. Why a SECURITY DEFINER function for Gold refresh?** A low-privilege runtime role can't see all users' rows, but the matview GROUPs BY user. The function runs as its owner (which can), and the runtime role is granted only EXECUTE on it. Plain REFRESH (not CONCURRENTLY) because CONCURRENTLY is illegal inside a function.

**6. How does authentication work now?** Supabase issues JWTs; the API verifies them via `get_user()` over the network. The local HS256 verification was removed because Supabase rotated signing to ECC P-256.

**7. What happens on first login?** The auth dependency inserts a `users` row (`ON CONFLICT (email) DO UPDATE SET supabase_id`) — auto-provisioning. (Was a real bug: Streamlit provisioned, the API didn't, so React-first users got 403.)

**8. How does the Ask AI feature work?** The backend builds a compact Markdown context from Gold (totals, top categories/merchants, recent pivot) plus RAG-retrieved relevant transactions, prepends a finance-analyst system prompt, and calls Claude `claude-sonnet-4-6`. The reply + token usage come back.

**9. How does RAG work here?** Each transaction becomes a one-line document, embedded with Voyage `voyage-3.5-lite` (1024-dim) and stored in `transaction_embeddings` (pgvector). At chat time the question is embedded and the nearest transactions are retrieved by cosine distance (`<=>`) via an HNSW index — all RLS-scoped.

**10. Why pgvector instead of a dedicated vector DB?** Vectors live beside the data under the same RLS and the same backups — no extra service, no cross-store consistency, no separate auth model.

**11. Why Voyage for embeddings?** Anthropic has no embeddings API and recommends Voyage; `voyage-3.5-lite` is cheap and its 1024-dim output matches the column.

**12. What if the AI/embedding keys aren't set?** Graceful no-op: `embeddings.is_enabled()` gates RAG; chat falls back to aggregate-only context; indexing never raises; the chat endpoint returns 503 `ai_unavailable` only if the LLM call itself fails.

**13. How is AI cost controlled?** `ai_usage` records tokens + computed USD cost per call (per-model price table). `monthly_usage` aggregates the calendar month; a plan-aware cap (Pro 500k, Free 20k by default) is enforced *before* each call (429 if over).

**14. How does the freemium model work?** `core/plans.py` is the single source of truth for limits/features. `users.plan` ('free'/'pro') is the truth for tier. Enforcement: upload cap (402), export gate (403), AI cap (429). `GET /plan` (private) and `GET /plans` (public catalog).

**15. How will Stripe fit in (T038)?** A webhook will flip `users.plan` and add customer/subscription columns; the gating already keys off the column, so payment wiring is additive.

**16. How does GDPR deletion work?** `DELETE /account` (email-confirmed) erases blobs → DB row (CASCADE to all child tables) → Supabase identity, in that order, recording partial failures. Financial PII dies before the auth record.

**17. How do you prevent duplicate transactions?** `dedup_hash` (MD5 of date|description|amount) + `UNIQUE (user_id, dedup_hash)` + `ON CONFLICT DO NOTHING`.

**18. Why SERIALIZABLE for ingest, and why refresh after commit?** To prevent concurrent uploads racing; `40001` conflicts are retried via `@retry_db`. Refresh runs after commit on AUTOCOMMIT so it sees the inserted rows (inside the txn it'd read a stale snapshot → empty views).

**19. How is PII masked?** `pipeline/masker.py` regexes (most-specific first: Amex 15-digit, 16-digit cards, SSN, phone, then a 6–18 digit catch-all) on descriptions + blanks name columns, keeping last-4. `source_file` is stripped before Azure upload.

**20. How is data encrypted?** In transit: TLS to Postgres enforced at startup + HTTPS/HSTS. At rest: Azure AES-256 + Fernet column encryption for fields like `mobile_encrypted`.

**21. How do you prevent SQL injection?** Parameterized `text()` everywhere, including pgvector literals (`CAST(:x AS vector)`). A pen-test suite checks it.

**22. Why FastAPI?** Async, Pydantic validation, dependency injection (which made `require_pro` and `current_user_id` composable), auto OpenAPI.

**23. Why React Query over Redux?** Server state dominates; React Query handles caching + targeted invalidation; `usePlan` caches plan/usage with a staleTime.

**24. How does authenticated file download work?** Excel/PDF and the GDPR export stream through axios as blobs so the JWT interceptor attaches the token; a plain `<a href>` would 401.

**25. How does the dev/prod routing switch work?** `RUN_MODE=prod` prefixes routers with `/api` and mounts `SPAStaticFiles` (index.html fallback on 404 for deep links). Dev keeps routers at root; Vite proxies `/api`.

**26. Why a single Docker image?** No CORS surface, atomic deploy/rollback, Streamlit ships nowhere.

**27. How does deploy work?** Manual `workflow_dispatch`: build the image (GHA cache), push `latest` + `<sha>` to ACR, deploy the SHA-pinned image to Azure App Service. SHA tags enable rollback.

**28. Why Azure over GCP?** Postgres locality — every request hits the DB; cross-cloud egress adds latency + IP-allowlist pain (ADR 0001).

**29. How is the analytics core testable?** Pure functions taking Gold DataFrames, returning dicts. The same functions feed the API, Streamlit, and the AI context.

**30. How are new banks added?** New parser in `pipeline/parsers/` + register in `detector.py` (Strategy + Factory). A recent fix corrected Chase being misdetected as Amex.

**31. What does the test suite cover?** 336 functions: masker, analytics, health_score, categorizer, repos, routes, plans, AI usage, RAG, pen-tests (23 unit files) + 6 real-DB integration files (db round trips, two-user isolation, API round trips, RLS backstop, plans-db, roles). Plus `tsc --noEmit`.

**32. What's the integration-test harness?** `tests/conftest.py` provides `admin_engine` (mirrors the prod app role), `lowpriv_ro_engine` + `runtime_engine` (NOBYPASSRLS roles to prove RLS), `make_user`/`clean_db`/`user_conn`. It auto-skips when no local Postgres is reachable and **hard-refuses non-local hosts** for safety.

**33. Tell me about the prod incident.** A local test run reached the production DB via `.env` while the firewall was open, applying migrations and leaving test roles. Remediated; prod intact; the harness now refuses non-local hosts, and it prompted the DB-role audit/cutover.

**34. What's the biggest tech debt?** The API still imports two modules from the legacy `dashboard/` package; `insert_silver_batch` inserts row-by-row; `description` isn't column-encrypted. All tracked.

**35. How does forecasting / health score work?** Forecast blends 0.6 × pace + 0.4 × baseline with day-of-month confidence. Health score blends savings rate (0.40), goal adherence (0.30), spend trend (0.30) into 0–100 + A–F.

**36. What scales next?** Redis for Gold reads (T030), bulk inserts, read replicas, and partitioning `transactions` if needed — the RLS + MV + pgvector structure already supports it.

---

## 17. Pending Features

| Task | Description | Status | Business impact | Complexity | Priority |
|---|---|---|---|---|---|
| **T038** | Stripe checkout + webhook to flip `users.plan` | Not started | Turns the freemium model into revenue | Medium | **High** |
| **T039** | Marketing landing page | Partially started (login/landing redesign + `/pricing` exist) | Acquisition | Medium | **High** |
| **T042** | Playwright E2E (upload → dashboard) | Not started | Browser-level regression safety | Medium | **High** |
| **T030** | Redis cache for Gold data | Not started | Multi-user read performance (last Sprint-3 item) | Medium | Medium |
| **T021** | Tax-deductible expense tagging + year-end report | Not started | User value (tax season) | Medium | Medium |
| **T040** | Product Hunt / AppSumo launch | Backlog | Growth | Low | Low |

**Already delivered since the last edition:** T011–T013 (GDPR/privacy/pen-test), T022 (net worth), T025 (Azure deploy pipeline), T032–T034 (Ask AI), T035 (RAG/pgvector), T036 (token cost controls), T037 (freemium plans), T041 (integration tests + Gold-leak fix + DB role separation), plus the mobile UI (the T023 goal) and the routing/sidebar overhaul.

**High priority:** T038, T039, T042. **Medium:** T030, T021. **Low:** T040.

---

## 18. Technical Debt

| Item | Risk | Suggested improvement |
|---|---|---|
| **API imports from `dashboard/`** (`supabase_client`, `goals_manager`) | Couples the API to the legacy Streamlit package; the Dockerfile special-cases copying them | Relocate both into `core/`/`api/` (already a Dockerfile TODO). |
| **Row-by-row inserts** in `insert_silver_batch` | Slow for large statements | Bulk `execute` / `COPY`. |
| **Row-by-row embedding upserts** in `embedding_repo` | Slow for large backfills | Batch the inserts / use `executemany`. |
| **`lru_cache` on user-id resolution** | Stale mapping if email/supabase_id changes | Add invalidation / short TTL. |
| **`description` not column-encrypted** | Residual sensitive hints | Fernet/pgcrypto column encryption (deferred T014). |
| **Two auth/session systems** (Supabase JWT + legacy `sessions`/`login_attempts`) | Maintenance overhead | Retire the legacy Streamlit session path. |
| **CORS `*` default** | Permissive if `API_CORS_ORIGINS` unset in prod | Fail loudly if unset in prod. |
| **MV full refresh after every ingest** | Cost grows with data; SECURITY DEFINER path uses non-concurrent REFRESH (brief locks) | Incremental/debounced/scheduled refresh at scale. |
| **No-op-by-default RAG keys in CI** | RAG paths only partly exercised without keys | Keep the dedicated `test_rag.py` + integration coverage; consider a fake embeddings provider. |
| **Stale GCP infra docs** | ADR chose Azure | Prune GCP-specific docs. |
| **AI price table hard-coded** | Drifts from Anthropic pricing | Centralize/version the price table; alert on drift. |

---

## 19. Future Roadmap

### Short-term (next 1–2 sprints)
- **Monetization:** **Stripe** checkout + webhook (T038) to flip `users.plan`; finish the **marketing landing page** (T039).
- **E2E tests:** **Playwright** upload→dashboard (T042).
- *Benefit:* a revenue-generating product with browser-level regression safety.

### Mid-term
- **Redis** caching for Gold reads (T030).
- **Tax-deductible tagging** + year-end report (T021).
- Harden AI: streaming responses, richer RAG (multi-vector / time-aware retrieval), per-user model selection.
- *Benefit:* performance, a tax-season hook, and a sharper AI.

### Long-term
- Auto-deploy after observability matures; secrets to **Key Vault** when team > 1.
- OCR for scanned PDFs; more banks; budgets/goals coaching from the AI.
- Growth (**T040**), multi-region/HA if traffic warrants.
- *Benefit:* a scalable, intelligent, broadly-compatible personal-finance product.

---

## 20. Complete Project Summary

**What it does.** SpendTrail converts bank-statement PDFs into a rich personal-finance dashboard **with an AI analyst** — categorized spend analytics, budgets + alerts, 50/30/20, savings/spending goals, debt/EMI + subscription tracking, net worth, forecasting, a health score, and natural-language Q&A grounded in the user's own data — without ever holding bank credentials, across multiple banks (US + India) and currencies, on desktop and mobile, under a Free/Pro freemium model.

**Architecture.** Medallion data flow (Bronze raw PDFs in Azure Blob → Silver parsed/masked transactions in Postgres → five Gold materialized views) plus an AI/RAG sidecar (Voyage embeddings in a pgvector store, Claude for answers), behind a FastAPI service consumed by a React + TypeScript SPA (sidebar desktop + purpose-built mobile), with a local-only Streamlit dashboard. The analytics core is pure, I/O-light functions reused by both frontends and the AI. Per-user isolation is two layers — Postgres RLS as a real backstop (enabled by DB role separation + a SECURITY DEFINER refresh) plus explicit user filters — and ingestion is atomic (SERIALIZABLE) and idempotent (dedup hash).

**Technologies.** Python 3.11, FastAPI, SQLAlchemy, PostgreSQL 16 + pgvector, Supabase auth, Anthropic Claude (`claude-sonnet-4-6`), Voyage AI embeddings (`voyage-3.5-lite`), pdfplumber, pandas/numpy, React 18 + TypeScript + Vite + Tailwind + React Query + Plotly, Docker (multi-stage), GitHub Actions + Azure Container Registry + App Service, structlog, Sentry, tenacity, openpyxl/reportlab.

**Business value.** A privacy-first wedge into a crowded market, an AI differentiator, a live freemium model with enforced gating and a clear Stripe path, GDPR compliance, and multi-region (US + India) reach.

**Technical value.** Two-layer multi-tenant security, a clean reusable pipeline, RAG over pgvector under the same RLS, pre-aggregated analytics, atomic/idempotent ingestion, per-user AI cost governance, 336 tests (incl. real-DB integration + pen-tests), containerized + CI'd + deployable to Azure — a personal script deliberately hardened into a production-shaped, AI-powered SaaS.

**Current status.** 35/42 tasks done. Sprint 1 ✅, Sprint 2 ✅, Sprint 3 12/13 (only Redis, T030, left), Sprint 4 8/12. Feature-complete React UI (desktop + mobile), FastAPI + Postgres + pgvector + two-layer RLS live, AI analyst + RAG + token caps shipped, freemium plans enforced, GDPR + pen-tests done, Dockerized + CI'd, Azure deploy pipeline ready. **Next:** Stripe (T038), landing page (T039), Playwright E2E (T042), then Redis (T030).

**Future direction.** Monetize (Stripe) → grow (landing page, launch) → harden (E2E, Redis, Key Vault, auto-deploy) → deepen the AI — toward a deployed, intelligent, revenue-generating personal-finance product.

---

*Generated from a full read of the SpendTrail codebase (api/ incl. ai/account/plan routes, web/ incl. routing overhaul + mobile + AskAI/Pricing/Privacy, database/ incl. migrations 001–009 + ai_usage/embedding repos, pipeline/ incl. llm_analyst/embeddings/rag_indexer/account_deletion, core/plans.py, Dockerfile, docker-compose.yml, .github/workflows/{test,deploy}.yml, ADR 0001, TASKS.md, and docs/{DB_ROLES,RAG_PGVECTOR,SECURITY_AUDIT,DEPLOY_AZURE}.md). For chart specifics see `docs/charts/charts_catalog.md`; for the AI vector store see `docs/RAG_PGVECTOR.md`; for the role model see `docs/DB_ROLES.md`; for security depth see `docs/SECURITY_AUDIT.md`, `docs/ENCRYPTION_AT_REST.md`, `docs/DEPLOY_HTTPS.md`; for deploy see `docs/DEPLOY_AZURE.md`; for decision rationale see `docs/adr/0001-deployment-and-ci.md`.*
