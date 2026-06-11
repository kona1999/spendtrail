# SpendTrail — Claude Code Project Instructions

> This file is auto-loaded by Claude Code every session.
> No need to paste project context — everything is here.

---

## 📋 Active Task Board

> Full project board lives in `TASKS.md` at the project root.

### 🤖 Claude Code — Automatic Update Instructions

**At the start of every session:**
1. Read `TASKS.md`
2. Find the first unchecked `- [ ]` task in the current sprint
3. Update the **Current Status** block below

**When a task is completed:**
1. In `TASKS.md` → change `- [ ]` to `- [x]` for that task
2. Update the Sprint Progress Summary table in `TASKS.md` (increment Done, decrement Remaining)
3. Update the **Current Status** block below with the next pending task
4. If all tasks in a sprint are done → advance **Current sprint** to the next one

**Never skip these updates** — this is the single source of truth Claude Code reads on startup.

---

### 📍 Current Status
*(Claude Code updates this block automatically after each completed task)*

**Current sprint:** ✅ Sprint 6 — Privacy First COMPLETE (16/16, P001–P016). Tier 1 (P001–P004) shipped the Plaid bank-connector privacy foundation; Tier 4 (P013–P016) closed the hardening gaps. Only the Backlog (T040) remains across the whole board.
**Last completed:** ✅ Sprint 5 COMPLETE — TC01–TC08 (connectors framework, Splitwise, crypto wallet/exchange, React Connections UI). Deployed 2026-06-06 image `88af01d`.
**Last completed:** ✅ **P005 Azure Key Vault** — `core/key_vault.py` added (`get_secret()` with `DefaultAzureCredential` + `lru_cache` + env fallback); `pipeline/crypto.py` fetches `SPENDTRAIL-ENCRYPTION-KEY` from KV; `database/repos/user_repo.py` fetches `APP-ENCRYPTION-KEY` from KV; `azure-keyvault-secrets>=4.7` + `azure-identity>=1.15` added to requirements; Azure Key Vault `spendtrail-kv` provisioned (East US); Managed Identity enabled on App Service + granted `Key Vault Secrets User`; plaintext `SPENDTRAIL_ENCRYPTION_KEY` and `APP_ENCRYPTION_KEY` removed from App Settings; 7 new tests, 584 passing.
**Last completed:** ✅ **P006 Log PII scrubbing** — `PIIScrubber` structlog processor in `core/logging.py`; redacts `amount`/`balance`/`description`/`merchant`/`account_number` fields, truncates `sql`/`query` to 80 chars, strips card-number patterns from strings; 11 new tests, 595 passing.
**Last completed:** ✅ **P007 Privacy policy** — `web/src/content/PrivacyPolicy.tsx`: added Zerion / crypto exchange / Sentry to third-party list, data residency (Azure East US), 24-month transaction retention, contact email → `kvm1806@icloud.com`, effective date June 10 2026; verified at `/privacy`, `tsc` clean.
**Last completed:** ✅ **P012 Data retention auto-purge** — `pipeline/retention.py` (`purge_old_data(user_id)` + `purge_all()` sweep, env `DATA_RETENTION_MONTHS` default 24, embeddings cascade); `POST /admin/retention/purge` (`api/routes/admin.py`) guarded by shared `verify_sync_token` (extracted to `api/deps/sync_token.py`); monthly `.github/workflows/retention.yml`. 17 tests. Closes the gap with P007's stated 24-month policy. Not deployed.
**Last completed:** ✅ **P009 Historical data pull cap** — migration `017_sync_lookback.sql` (`connections.sync_lookback_days` default 90, 0=All); `PlaidConnector` caps first-sync backfill client-side via `BaseConnector.sync_lookback_days` (set by `sync_service`); `GET`+`PATCH /connections/{id}`; `HistoryDepth` selector in `ConnectionsTab`. 16 tests. Migration applies on next deploy.
**Last completed:** ✅ **P010 GDPR data portability** — `pipeline/data_export.py` (`gather_user_data` → 10 RLS-scoped sections, `build_zip`); `GET /account/export` returns `spendtrail-export-{date}.zip`, rate-limited 1/24h via `users.last_export_at` (migration `018_export_ratelimit.sql`, 429 `export_rate_limited`); connections export is metadata-only (no creds). `downloadMyData()` + `ExportData` in PrivacyDataTab. 8 tests. Migration applies on next deploy.
**Last completed:** ✅ **P011 Audit log** — migration `019_audit_events.sql` (append-only via `REVOKE UPDATE,DELETE` from runtime role, RLS, FK CASCADE); `audit_repo` (`log_event`/`list_events`/`count_events`); `api/audit.py` best-effort `record()` (swallows errors, never breaks a request). Instrumented AI_QUERY (token count only)/DATA_EXPORT/STATEMENT_UPLOADED+DELETED/CONNECTION_LINKED+UNLINKED/LOGIN (`POST /account/audit/login`, IP only, AuthContext 1×/tab). `GET /account/audit-log` + `AuditLogPanel`. ACCOUNT_DELETED omitted (cascade erases it). 10 tests, 646 passing. Migration applies on next deploy.
**Last completed:** ✅ **P013 Fernet key rotation** — `crypto.rotate_credentials_key(conn, old, new)` re-encrypts all `connections.credentials_enc` old→new at the byte level in one all-or-nothing txn (idempotent: already-new rows skipped, wrong-old-key aborts); `crypto.current_key()` seeds the old key. `POST /admin/rotate-encryption-key` takes the new key in the `X-New-Encryption-Key` HEADER, guarded by new `ADMIN_TOKEN` (`api/deps/admin_token.py`, separate from sync token, 404 when unset). Runbook in `docs/ENCRYPTION_AT_REST.md`. 11 tests. No migration.
**Last completed:** ✅ **P014 Credential field masking** — `CredentialField` in `ConnectionsTab.tsx`: secret inputs render `type="password"` with an eye show/hide toggle; wallet address stays public text; saved connections show a masked `🔑 ••••••••` chip (never the value). Frontend-only; tsc + build clean.
**Last completed:** ✅ **P015 RAG vector retention** — `embedding_repo.cleanup_orphaned_embeddings(conn, user_id)` safety net (explicit user_id scope) called by `retention.purge_old_data`/`purge_all` after a purge; integration test proves the migration-007 FK cascade (delete txn → embedding gone). 3 unit + 2 integration tests. No migration.
**Last completed:** ✅ **P016 Suspicious login email** — migration `020_login_security.sql` (`users.last_known_ip` + `last_login_at`); `pipeline/login_alerts.py` (`should_alert`: new IP + prev login >24h ago; `notify_new_login`: best-effort Resend email, no-op when `RESEND_API_KEY` unset; `process_login`: read→decide→advance baseline→send) wired into the existing `POST /account/audit/login` session ping. 16 tests, full suite 676 passing. Migration applies on next deploy.
**Up next:** Sprint 6 complete — no pending sprint tasks. Backlog `T040` (Submit to Product Hunt / AppSumo, Low) is the only open item. None of P013–P016 are deployed yet (migration 020 + `ADMIN_TOKEN`/`RESEND_API_KEY` App Settings apply on next deploy).

---

## What This Project Is

**SpendTrail** is a personal finance tracking dashboard built with:
- **Streamlit** (UI + routing)
- **Plotly** (all charts — 16 total across 9 tabs)
- **Python 3.11**
- **Azure Blob Storage** (cloud sync for Bronze/Silver/Gold layers)
- **pdfplumber** (bank statement PDF parsing)

It follows **Medallion Architecture**:
```
PDF Upload → Bronze (raw) → Silver (parsed, per-statement) → Gold (aggregated)
```

All sensitive data (account numbers, card details) is **masked at Silver layer** — only last 4 digits retained.

---

## Project Structure

```
finance-pipeline/
├── dashboard/
│   ├── app.py              ← Main entry point — all 12 charts live here
│   ├── home_ui.py          ← Landing page, login/signup, theme (_tv()), currency
│   ├── home_dashboard.py   ← Post-login home screen with panels
│   ├── auth.py             ← User auth logic
│   ├── sessions.py         ← Session token management (5-min idle logout)
│   └── goals_manager.py    ← Savings goals feature
│
├── pipeline/
│   ├── orchestrator.py     ← End-to-end pipeline runner (PDF → Bronze → Silver → Gold)
│   ├── transformer.py      ← Bronze→Silver + Silver→Gold aggregation
│   ├── detector.py         ← Auto-detects bank from PDF (Amex, HDFC, ICICI, Chase, SBI)
│   ├── analytics.py        ← Pure compute: classify_503020(), detect_recurring_expenses()
│   ├── budget_manager.py   ← Load/save budgets, compute_budget_vs_actual()
│   ├── categorizer.py      ← Transaction categorization logic
│   ├── masker.py           ← PII masking (account/card numbers)
│   ├── crypto.py           ← Encrypted read/write for CSVs and JSON
│   ├── manual_transactions.py ← Manual income/expense entry
│   ├── health_score.py     ← Financial health score computation
│   └── parsers/            ← One parser per bank format
│
├── storage/
│   └── azure_client.py     ← Azure Blob Storage wrapper
│
├── config/
│   ├── categories.yaml     ← Category definitions
│   ├── budgets.yaml        ← Default budget values
│   ├── bank_formats.yaml   ← Bank PDF layout configs
│   └── masking.yaml        ← PII masking rules
│
├── data/
│   ├── bronze/             ← Raw uploaded PDFs (per user)
│   ├── silver/             ← Parsed CSVs (per statement, per user)
│   ├── gold/               ← Aggregated analytics CSVs (per user)
│   ├── goals/              ← User savings goals
│   └── manual/             ← Manual income/expense entries
│
├── docs/
│   └── charts/
│       └── charts_catalog.md  ← Full chart reference (type, data source, line location)
│
├── requirements.txt
├── .env                    ← Azure credentials (never commit)
└── .env.example
```

---

## Running the App

```bash
cd /Users/manu/finance-pipeline
source .venv/bin/activate        # or: source venv/bin/activate
streamlit run dashboard/app.py
```

App runs at: `http://localhost:8501`

---

## Key Conventions

### Data Flow
- **Bronze** → raw PDF stored as-is (Azure + local)
- **Silver** → one CSV per statement, per user (`data/silver/{user_id}/`)
- **Gold** → aggregated from ALL Silver files (`data/gold/{user_id}/`)
  - `monthly_summary.csv` — spend by category × month
  - `all_transactions.csv` — every transaction
  - `monthly_totals.csv` — debit/credit totals per month
  - `category_totals.csv` — all-time spend per category
  - `top_merchants.csv` — merchants ranked by total spend

### Per-User Isolation
All data paths include `user_id`:
```python
gdir = _BASE_GOLD / uid   # e.g. data/gold/user_abc123/
```

### Theme System
`home_ui._tv()` returns a dict `_t` with all CSS color tokens.
Always use `_t['bg']`, `_t['t']`, `_t['ac15']` etc. — never hardcode colors in the dashboard.

### Currency
`st.session_state["currency_symbol"]` holds the active symbol (`$`, `₹`, `€`, etc.)
Use `_fmt(amount)` helper for all monetary display — it applies the symbol + comma formatting.

### Encryption
All CSVs in `data/gold/` and `data/silver/` are encrypted.
Always use `pipeline.crypto.read_df()` and `write_df()` — never `pd.read_csv()` directly on these.

### Session / Auth
- Sessions stored in `data/sessions.json`
- Token passed via URL param `?t=<token>`
- Auto-expires after 5 minutes of browser inactivity
- `sessions.py` handles: `create_session`, `validate_session`, `refresh_session`, `delete_session`

---

## Charts — Quick Reference

Full details in `docs/charts/charts_catalog.md`. Summary:

| # | Chart | Tab | Type | Data Source |
|---|---|---|---|---|
| 1 | Spend by Category | Overview | Donut Pie | `monthly_summary` |
| 2 | Monthly Spend by Category | Overview | Stacked Bar | `monthly_summary` |
| 3 | Category Breakdown | Overview | Horizontal Bar | `monthly_summary` |
| 4 | Top 10 Merchants | Overview | Horizontal Bar | `gold["top_merchants"]` |
| 5 | Monthly Spend Trend | Overview | Line + Markers | `gold["monthly_totals"]` |
| 6 | Monthly Income vs Expenses | Income vs Exp | Grouped Bar | `_income_df_all` + `monthly_totals` |
| 7 | Net Savings Over Time | Income vs Exp | Colored Bar | `combined_monthly["net"]` |
| 8 | Income by Source | Income vs Exp | Donut Pie | `_income_df_all` |
| 9 | Expense Breakdown | Income vs Exp | Horizontal Bar | `monthly_summary` |
| 10 | Budget vs Actual | Budget | Grouped Bar | `compute_budget_vs_actual()` |
| 11 | 50/30/20 Distribution | 50/30/20 | Donut Pie | `classify_503020()` |
| 12 | Cash Flow | Cash Flow | Sankey | `_income_df_all` + `monthly_summary` |

Tab 6 (🔁 Subscriptions) and Tab 7 (🔍 Transactions) have no Plotly charts — they are list/table views. See `docs/charts/charts_catalog.md` for full details on both.

All charts are in `dashboard/app.py` and depend on:
- `gold` — loaded by `load_gold()` at the top of the analytics section
- `selected_months` — multiselect filter applied globally
- `_t` — theme token dict
- `_sym` — currency symbol string

---

## Supported Banks

Auto-detected by `pipeline/detector.py` from PDF content:
- **American Express (Amex)**
- **Bank of America — Checking / Savings** (`bofa`) — section-aware direction detection
- **Bank of America — Credit Card** (`bofa_cc`) — keyword-based; detected before `bofa` via CC-specific keywords
- **Chase**
- **Discover**
- **Citi**
- **Zolve**
- **HDFC Bank**
- **ICICI Bank**
- **SBI (State Bank of India)**

---

## Environment Variables (`.env`)

```
AZURE_STORAGE_CONNECTION_STRING=...
AZURE_CONTAINER_NAME=...
```

---

## Common Tasks for Claude Code

- **Add a new chart** → `dashboard/app.py`, add a new `fig_*` inside the appropriate `with tab_*:` block. Use `_t` for colors, `_sym` for currency, `_fmt()` for amounts.
- **Add a new bank parser** → `pipeline/parsers/`, register in `pipeline/detector.py`
- **Change category mappings** → `config/categories.yaml` + `pipeline/analytics.py` `BUCKET_MAP`
- **Change budget defaults** → `config/budgets.yaml`
- **Add a new Gold table** → `pipeline/transformer.py` → `aggregate_all_silver()`
- **Add a new pipeline feature** → `pipeline/` module, import in `orchestrator.py`
- **Modify masking rules** → `config/masking.yaml` + `pipeline/masker.py`
