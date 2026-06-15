# Streamlit Deprecation Plan

**Status:** Frozen — no new features. Target removal: Sprint 8 (first paying user or next deploy, whichever comes first).

All new feature development goes into `web/` (React + FastAPI) only.
`dashboard/` is kept alive solely to avoid breaking existing sessions until the React app is verified in production.

---

## Parity Matrix

| Streamlit tab | React equivalent | Status |
|---|---|---|
| 📊 Overview (spend by category, monthly trend, top merchants) | `OverviewTab.tsx` | ✅ Complete |
| 💰 Income vs Expenses (grouped bar, net savings, income pie) | `IncomeExpenseTab.tsx` | ✅ Complete |
| 🎯 Budget vs Actual | `BudgetTab.tsx` | ✅ Complete |
| 📐 50/30/20 | `FiftyThirtyTwentyTab.tsx` | ✅ Complete |
| 💧 Cash Flow (Sankey) | `CashFlowTab.tsx` | ✅ Complete (+ Splitwise toggle added Sprint 7) |
| 🔁 Subscriptions | `SubscriptionsTab.tsx` | ✅ Complete |
| 🔍 Transactions | `TransactionsTab.tsx` | ✅ Complete |
| 🏥 Health Score | `HealthTab.tsx` | ✅ Complete (5-component score added Sprint 7) |
| 🎯 Goals | `GoalsTab.tsx` | ✅ Complete |
| 📋 Action Items (credit card due dates) | `ActionItemsTab.tsx` | ✅ Complete |
| 🏠 Home / Panels (alerts, forecast, net worth, accounts, debts, exports) | `HomeTab.tsx` | ✅ Complete |
| 📤 Upload (PDF → pipeline) | `UploadTab.tsx` | ✅ Complete |
| ✍️ Manual Entry | `ManualTab.tsx` | ✅ Complete |
| 🤖 Ask AI | `AskAITab.tsx` | ✅ Complete |
| 🔌 Connections (Plaid, crypto, Splitwise) | `ConnectionsTab.tsx` | ✅ Complete |
| 🔒 Privacy & Data (GDPR export, audit log, account deletion) | `PrivacyDataTab.tsx` | ✅ Complete |
| 💸 Tax | `TaxTab.tsx` | ⚠️ Partial — tab exists in React but tax classifier (I010) not yet built; Streamlit also has no logic here |

**Summary:** 16/17 tabs are feature-complete in React. The Tax tab is equally incomplete in both UIs — it will be built exclusively in React (I010).

---

## Freeze Rules (effective Sprint 7)

1. **No new features in `dashboard/`** — all feature work goes into `web/src/` + `api/`.
2. **Bug fixes only** — if a Streamlit-only user reports a critical regression, patch it, but do not add new capability.
3. **No new charts in `dashboard/app.py`** — the `docs/charts/charts_catalog.md` Common Tasks section has been updated to reflect React as the target.

---

## Removal Checklist

Before deleting `dashboard/`:

- [ ] React app confirmed live in production (App Service serving `web/dist`)
- [ ] Zero active Streamlit sessions (check App Service logs for `:8501` traffic)
- [ ] `requirements.txt` — remove `streamlit`, `streamlit-plotly-events`
- [ ] `requirements-prod.txt` — already excludes Streamlit (Sprint 3 T024)
- [ ] `Dockerfile` — already excludes `dashboard/` from the prod image (Sprint 3 T024)
- [ ] `.github/workflows/deploy.yml` — no Streamlit startup step needed
- [ ] `CLAUDE.md` — remove "Running the App" Streamlit instructions
- [ ] Delete `dashboard/` directory
- [ ] Delete `docs/STREAMLIT_DEPRECATION.md` (this file — its job will be done)

---

## Why React won

- FastAPI + React is the prod image (T024/T025); Streamlit never runs in the container.
- React has mobile-responsive layout; Streamlit does not.
- React auth uses Supabase JWT (real sessions); Streamlit uses a custom 5-min token system.
- React can run API-authenticated multi-user; Streamlit was effectively single-user.
