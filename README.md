# SpendTrail

Personal finance dashboard built around the Medallion architecture
(Bronze → Silver → Gold) on Azure Postgres. Ingest bank statement PDFs,
mask PII at the Silver layer, surface analytics through both a Streamlit
dashboard and a React SPA, all on top of a single FastAPI service.

## What's in the box

- **`api/`** — FastAPI service: `/ingest`, `/gold`, `/budget`, `/accounts`,
  `/alerts`, `/debts`, `/forecast`, `/subscriptions`, `/exports`,
  `/analytics`, `/goals`. Supabase JWT auth, per-user RLS, structured
  logging, Sentry.
- **`web/`** — React 18 + TypeScript + Tailwind SPA. Consumes the FastAPI
  layer; ports all 9 Streamlit dashboard tabs. The forward-looking client.
- **`dashboard/`** — Original Streamlit dashboard. Still the primary UI for
  PDF upload, manual entry, and home panels until those land in the React
  port.
- **`pipeline/`** — Pure pipeline modules (parsers, masker, analytics,
  health score, forecaster, budget manager, recurring detector, exporter).
- **`database/`** — SQLAlchemy repos + connection management with RLS.
- **`config/`** — Category map, bank format configs, masking rules, default
  budgets.

## Supported banks

Auto-detected from PDF content by `pipeline/detector.py`:
American Express, Bank of America (checking/savings + credit card),
Chase, Discover, Citi, Zolve, HDFC, ICICI, SBI.

## Quick start

### 1. Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in Supabase + Azure Postgres credentials
```

Run the FastAPI service:

```bash
uvicorn api.main:app --port 8000 --reload
```

Run the Streamlit dashboard:

```bash
streamlit run dashboard/app.py
```

### 2. React frontend

```bash
cd web
npm install
cp .env.example .env   # set VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY
npm run dev
```

The Vite dev server proxies `/api` to `http://localhost:8000`, so both the
FastAPI service and the React app need to be running for the React UI to
fetch data. Visit http://localhost:5173.

## Environment

Required in `.env` at the repo root:

| Variable | Purpose |
|---|---|
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Auth |
| `SUPABASE_JWT_SECRET` *(optional)* | Local JWT verification (skips network hop) |
| `AZURE_POSTGRES_URL` | Database connection string |
| `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_CONTAINER_NAME` | Blob storage for raw PDFs |
| `APP_ENCRYPTION_KEY` | Fernet key for column-level encryption |

Required in `web/.env` for the React client:

```
VITE_SUPABASE_URL=https://<project>.supabase.co
VITE_SUPABASE_ANON_KEY=...
VITE_API_URL=/api
```

## Architecture notes

- **Medallion data flow.** Raw PDFs land in Bronze (blob + local cache).
  Parsers extract per-statement Silver tables with PII masked (last 4
  digits retained). Silver rows aggregate into Gold materialized views
  (`mv_monthly_summary`, `mv_monthly_totals`, `mv_income_summary`, etc.)
  read by all analytics endpoints.
- **Per-user isolation.** Postgres RLS scopes every row by `user_id`,
  enforced at the DB layer. Supabase UUIDs map to internal `users.id` via
  `supabase_id`; first API login auto-provisions the row.
- **PII masking.** Account numbers and card numbers are masked at the
  Silver write step. Configuration in `config/masking.yaml`.
- **Pipeline modules are pure.** Analytics functions (`classify_503020`,
  `compute_health_score`, `detect_recurring_expenses`, etc.) take Gold
  DataFrames and return dicts — no I/O. They're called identically by
  Streamlit and FastAPI.

## Project status

The sprint board lives in [TASKS.md](TASKS.md). The full project context
intended for AI assistants is in [CLAUDE.md](CLAUDE.md).

## Tests

```bash
pytest                 # 96+ unit tests across masker, analytics,
                       # health_score, categorizer, repos, routes
cd web && npx tsc --noEmit   # type-check the React app
```

## License

Private project. No license granted.
