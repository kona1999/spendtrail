# SpendTrail

[![CI](https://github.com/kona1999/spendtrail/actions/workflows/test.yml/badge.svg)](https://github.com/kona1999/spendtrail/actions/workflows/test.yml)
[![Demo](https://github.com/kona1999/spendtrail/actions/workflows/demo-pages.yml/badge.svg)](https://github.com/kona1999/spendtrail/actions/workflows/demo-pages.yml)

**🔗 Live demo — [kona1999.github.io/spendtrail](https://kona1999.github.io/spendtrail/)**

Click **Explore the demo** to open the full React dashboard with a year of made-up sample
transactions. No sign-up is needed. The demo is a static build: the API is answered
in the browser from a synthetic dataset that was run through the real pipeline code
(categorizer, recurring-charge detection, health score, forecast). See
[`scripts/demo/`](scripts/demo/generate_fixtures.py) and [`web/src/demo/`](web/src/demo/).
Edits work but reset when you refresh. PDF upload, bank linking, and Ask AI need the
full backend, which is documented below and runs locally with Docker Compose.

A personal finance platform that turns raw bank statement PDFs (and live bank/crypto
connections) into a full analytics dashboard — budgets, 50/30/20 breakdowns, recurring
subscription detection, debt payoff plans, cash-flow forecasting, and a financial health
score — built on a Medallion (Bronze → Silver → Gold) data architecture with per-user
row-level security.

Started as a Streamlit prototype; has since grown into a production FastAPI + React
service running on Azure, with async ingestion, distributed tracing, a read replica for
scaled reads, and encrypted-at-rest financial data end to end.

## Why this exists

Most budgeting apps either lock you into a handful of supported banks or hand your data
to a third party with no visibility into how it's handled. SpendTrail is the project I
use to actually track my own spending across US and Indian bank accounts, while treating
every design decision — PII masking, encryption, audit logging, RLS — as if it were
handling someone else's money, not just mine.

## Features

**Ingestion & parsing**
- PDF statement parsing for American Express, Bank of America (checking/savings + credit
  card), Chase, Discover, Citi, Zolve, HDFC, ICICI, and SBI, with automatic bank
  detection
- Live connectors: Plaid (US/CA), Salt Edge (UK/EU), India Account Aggregator (India),
  Splitwise, and crypto wallets/exchanges — behind a common connector framework
- Async ingestion via an RQ/Redis job queue, with a synchronous fallback when Redis
  isn't configured
- Multi-currency support with daily FX-rate normalization to a base currency

**Analytics**
- 50/30/20 budget classification, custom budgets vs. actuals, financial health score
- Recurring subscription / expense detection
- Debt payoff planner and cash-flow forecasting
- ML-based transaction categorization (TF-IDF + logistic regression) that learns from
  user corrections
- AI weekly spending digest emails and a natural-language "ask your data" query endpoint

**Security & privacy**
- PII masked at the Silver layer (account/card numbers reduced to last 4 digits)
- Column-level encryption (Fernet) for sensitive fields, key managed via Azure Key Vault
  with online key rotation
- Postgres row-level security scoping every query by user, enforced at the DB layer
- Append-only audit log, GDPR data export, configurable data-retention auto-purge,
  suspicious-login email alerts, structured-log PII scrubbing

**Scaling & reliability**
- OpenTelemetry tracing across FastAPI, SQLAlchemy, and outbound HTTP calls
- Global API rate limiting
- Read replica support for the Gold analytics read path, with automatic fallback to
  the primary

## Architecture

```mermaid
flowchart LR
    subgraph Ingest
        PDF[Bank PDF] --> Bronze[(Bronze\nraw blob)]
        Conn[Plaid / Salt Edge /\nIndia AA / Splitwise / Crypto] --> Bronze
    end
    Bronze --> Silver[(Silver\nparsed + PII-masked\nper statement)]
    Silver --> Gold[(Gold\naggregated views)]
    Gold --> API[FastAPI service\nRLS-scoped per user]
    API --> React[React + TypeScript SPA]
    API --> Streamlit[Streamlit dashboard\nlegacy UI]
    Redis[(Redis / RQ)] -.async jobs.-> Bronze
    Replica[(Postgres\nread replica)] -.reads.-> API
    Primary[(Postgres\nprimary)] --> Replica
    API --> Primary
```

- **Bronze** — raw PDFs / connector payloads, stored as-is (Azure Blob + local cache).
- **Silver** — one parsed table per statement/sync, PII masked at write time.
- **Gold** — materialized views aggregated from all Silver data, the only layer the
  analytics endpoints read from.
- **Per-user isolation** — every row is scoped by `user_id` via Postgres RLS; Supabase
  auth UUIDs map to internal user rows on first login.

## Tech stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI, SQLAlchemy, PostgreSQL (Azure), Supabase Auth (JWT) |
| Frontend | React 18, TypeScript, Tailwind CSS, TanStack Query, Plotly.js |
| Legacy UI | Streamlit (frozen — new UI work goes into React) |
| Async / queue | Redis + RQ |
| Observability | OpenTelemetry, structlog, Sentry |
| Storage & secrets | Azure Blob Storage, Azure Key Vault |
| ML / AI | scikit-learn (categorization), Anthropic + Voyage AI (digest & RAG query) |
| Testing | pytest (backend), Playwright (E2E), `tsc --noEmit` (type checking) |
| CI/CD | GitHub Actions |

## Repository layout

```
finance-pipeline/
├── api/            FastAPI service — routes, middleware, rate limiting, tracing
├── web/             React + TypeScript SPA (the forward-looking client)
├── dashboard/       Streamlit dashboard (legacy UI, frozen)
├── pipeline/        Pure pipeline modules: parsers, masker, analytics, connectors,
│                     health score, forecaster, budget manager, FX rates
├── database/        SQLAlchemy repos + connection management (incl. read replica)
├── storage/         Azure Blob Storage client
├── config/          Category map, bank format configs, masking rules, default budgets
├── docs/            Architecture notes, runbooks, ADRs
└── tests/           pytest suite
```

## Quick start

### Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-test.txt -c constraints.txt
cp .env.example .env   # fill in Supabase + Azure Postgres credentials
uvicorn api.main:app --port 8000 --reload
```

### React frontend

```bash
cd web
npm install
cp .env.example .env   # set VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY
npm run dev             # http://localhost:5173, proxies /api to :8000
npm run dev:demo        # or: backend-free demo mode on :5174, sample data only
```

### Legacy Streamlit dashboard

```bash
streamlit run dashboard/app.py   # http://localhost:8501
```

### Docker Compose (API + worker + Postgres + Redis)

```bash
docker compose up
```

## Environment variables

| Variable | Purpose |
|---|---|
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Auth |
| `AZURE_POSTGRES_URL` | Primary database connection string |
| `AZURE_POSTGRES_REPLICA_URL` *(optional)* | Read replica for the Gold read path |
| `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_CONTAINER_NAME` | Blob storage for raw PDFs |
| `REDIS_URL` *(optional)* | Async ingestion queue; falls back to sync when unset |
| `APP_ENCRYPTION_KEY` | Fernet key for column-level encryption (via Azure Key Vault) |

Full list, plus `web/.env` variables for the React client, in
[`.env.example`](.env.example) and [`web/.env.example`](web/.env.example).

## Testing

```bash
pytest                        # backend unit + integration tests
cd web && npx tsc --noEmit    # React type-check
cd web && npx playwright test # end-to-end tests
```

CI runs the backend suite and type-checks on every push — see the badge above.

### Dependency pins

`requirements*.txt` list what the code needs; `constraints.txt` pins every
package (including transitive ones) to the versions CI and the Docker image
actually install, so a new upstream major release can't break the build on its
own. To add or upgrade a dependency, edit `requirements*.txt`, then regenerate
the pins from a clean venv and run the tests:

```bash
python3.11 -m venv /tmp/lock && /tmp/lock/bin/pip install -r requirements.txt -r requirements-test.txt
/tmp/lock/bin/pip freeze > /tmp/pins.txt   # paste below the header in constraints.txt
```

On a Mac, keep the Linux-only `greenlet` and `watchdog` pins (a macOS freeze
omits them; the header of `constraints.txt` explains).

To bump a single package, edit just its line in `constraints.txt` and reinstall
with `-c constraints.txt`; pip stops with an error if the new pin conflicts.

## Project status

Feature-complete through Sprint 8. It ran in production on Azure App Service +
Azure Database for PostgreSQL until December 2026. It is now kept as a portfolio project,
with the static demo above in place of the hosted app. The deploy and scheduled-job workflows
are still in `.github/workflows/` (scheduled jobs are paused). The full sprint board and task history live in
[TASKS.md](TASKS.md); AI-assistant project context is in [CLAUDE.md](CLAUDE.md).

## License

Personal / portfolio project. Source is public for review, but no license is granted
for reuse or redistribution.
