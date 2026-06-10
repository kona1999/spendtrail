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

**Current sprint:** Sprint 6 — Privacy First (16 tasks, P001–P016). Tier 1 (P001–P004) is Critical and blocks any real bank connector going live.
**Last completed:** ✅ Sprint 5 COMPLETE — TC01–TC08 (connectors framework, Splitwise, crypto wallet/exchange, React Connections UI). Deployed 2026-06-06 image `88af01d`.
**Last completed:** ✅ **P008 Plaid data scope enforcement** — `PlaidClient.item_get()` added; `PlaidConnector.authenticate()` calls `_check_products()` which fetches item's product list and raises `AuthenticationError` if `auth`/`identity`/`investments`/`liabilities` are present (logs warning + continues if `item_get` fails); `consent.py` note updated to name exact product and disallowed products explicitly; `PrivacyPolicy.tsx` Plaid section updated; CI guard test (`test_link_token_create_only_requests_transactions`) inspects source to assert no disallowed product; 6 new P008 tests (36 total in test_plaid.py), 577 passing.
**Previously completed:** ✅ **P004 Plaid webhook endpoint** — `POST /plaid/webhook` with EC-key JWT verification (`Plaid-Verification` header → `webhook_verification_key_get` → `ECAlgorithm.from_jwk` → body SHA-256 check); handles `TRANSACTIONS/DEFAULT_UPDATE` (background sync thread), `ITEM/ERROR` (status=error + last_error=LOGIN_REQUIRED), `ITEM/PENDING_EXPIRATION` (status=pending_expiration); `connection_repo` updated (`pending_expiration` in VALID_STATUSES, `find_by_plaid_item_id`, `set_plaid_item_id`, `plaid_item_id` column on create); migration 016 (`plaid_item_id` column + index + constraint update); 8 new tests (30 total in test_plaid.py), 571 passing.
**Up next:** P005 — Azure Key Vault (move Fernet key out of env vars).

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
