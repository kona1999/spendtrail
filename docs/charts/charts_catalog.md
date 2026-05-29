# SpendTrail — Charts Catalog

All charts live in `dashboard/app.py` and are rendered via **Plotly + Streamlit**.
They are not standalone — they depend on runtime state (`gold`, `_t`, `_sym`, `selected_months`).

---

## Tab 1 — 📊 Overview

### 1. Spend by Category (Donut Pie)
- **Variable:** `fig_donut`
- **Location:** `app.py` → `with tab_overview:` → `col_left`
- **Data source:** `monthly_summary` grouped by `category`, summed `total_spend`
- **Library:** `plotly.express.pie` with `hole=0.45`
- **Colors:** `CATEGORY_COLORS` dict (top of file)
- **Purpose:** Shows percentage share of each spending category across selected months

### 2. Monthly Spend by Category (Stacked Bar)
- **Variable:** `fig_bar`
- **Location:** `app.py` → `with tab_overview:` → `col_right`
- **Data source:** `monthly_summary` — x: `year_month`, y: `total_spend`, color: `category`
- **Library:** `plotly.express.bar` with `barmode="stack"`
- **Purpose:** Visualizes how category spending is distributed month over month

### 3. Category Breakdown (Horizontal Bar)
- **Variable:** `fig_hbar`
- **Location:** `app.py` → `with tab_overview:` → `col_a`
- **Data source:** `monthly_summary` grouped by `category`, sorted ascending by spend
- **Library:** `plotly.express.bar` with `orientation="h"`
- **Purpose:** Ranked view of total spend per category — smallest to largest

### 4. Top 10 Merchants (Horizontal Bar — Blue Gradient)
- **Variable:** `fig_merchants`
- **Location:** `app.py` → `with tab_overview:` → `col_b`
- **Data source:** `gold["top_merchants"]` — top 10 rows, description truncated to 30 chars
- **Library:** `plotly.express.bar` with `color_continuous_scale="Blues"`
- **Purpose:** Highlights the merchants where the most money is being spent

### 5. Monthly Spend Trend (Line + Markers)
- **Variable:** `fig_line`
- **Location:** `app.py` → `with tab_overview:` — full width below the 2-column block
- **Data source:** `gold["monthly_totals"]` — `debit` column; overlays `income` or `credit` if present
- **Library:** `plotly.graph_objects.Scatter` — `mode="lines+markers+text"`
- **Purpose:** Shows spend trajectory over time; income overlay reveals saving vs overspending patterns

---

## Tab 2 — 💰 Income vs Expenditure

### 6. Monthly Income vs Expenses (Grouped Bar)
- **Variable:** `fig_ive`
- **Location:** `app.py` → `with tab_income:`
- **Data source:** `_income_df_all` grouped by `year_month` merged with `gold["monthly_totals"]` debits
- **Library:** `plotly.graph_objects.Bar` with `barmode="group"`
- **Colors:** Income = `#2ecc71` (green), Expenses = `#7c6aff` (purple)
- **Purpose:** Side-by-side monthly comparison — makes surplus/deficit immediately visible

### 7. Net Savings Over Time (Colored Bar)
- **Variable:** `fig_net`
- **Location:** `app.py` → `with tab_income:` — below the grouped bar
- **Data source:** `combined_monthly["net"]` = income − expenses per month
- **Library:** `plotly.graph_objects.Bar` — bars colored green (positive) / red (negative)
- **Purpose:** Instantly shows which months had savings vs overspending

### 8. Income by Source (Donut Pie)
- **Variable:** `fig_inc_pie`
- **Location:** `app.py` → `with tab_income:` → `chart_l2`
- **Data source:** `_income_df_all` grouped by `category`, summed `amount`
- **Library:** `plotly.express.pie` with `hole=0.45`
- **Purpose:** Breaks down how income is distributed across sources (salary, freelance, etc.)

### 9. Expense Breakdown (Horizontal Bar)
- **Variable:** `fig_exp_bar`
- **Location:** `app.py` → `with tab_income:` → `chart_r2`
- **Data source:** `monthly_summary` grouped by `category`, sorted descending by spend
- **Library:** `plotly.express.bar` with `orientation="h"`
- **Purpose:** Paired with income source pie — shows where the money goes

---

## Tab 3 — 🎯 Budget vs Actual

### 10. Budget vs Actual by Category (Grouped Bar)
- **Variable:** `fig_bva`
- **Location:** `app.py` → `with tab_budget:`
- **Data source:** `bva_df` from `pipeline.budget_manager.compute_budget_vs_actual()`
- **Library:** `plotly.graph_objects.Bar` with `barmode="group"`
- **Colors:** Budget = `#4A90D9` (blue), Actual = status color (green/orange/red)
- **Status colors:** On Track = `#2ecc71`, Near Limit = `#f39c12`, Over Budget = `#e74c3c`
- **Purpose:** Compares planned vs real spend per category; actual bar color signals health

---

## Tab 4 — 📐 50/30/20 Rule

### 11. 50/30/20 Distribution (Donut Pie)
- **Variable:** `fig_5020`
- **Location:** `app.py` → `with tab_503020:` → `ch_col`
- **Data source:** `pipeline.analytics.classify_503020()` — uses `BUCKET_MAP` to assign categories
- **Library:** `plotly.graph_objects.Pie` with `hole=0.48`
- **Colors:** Needs = `#f39c12`, Wants = `#00d4ff`, Savings = `#2ecc71`
- **Buckets:** Needs (50%) → Food, Groceries, Utilities, Health, Finance; Wants (30%) → Shopping, Travel, Entertainment, Misc; Savings (20%) → Income minus all spending
- **Purpose:** Evaluates spending discipline against the 50/30/20 personal finance rule

---

## Tab 5 — 💧 Cash Flow

### 12. Income → Spend Flow (Sankey Diagram)
- **Variable:** `fig_sankey`
- **Location:** `app.py` → `with tab_cashflow:`
- **Data source:** `_income_df_all` (total income node) + `monthly_summary` category spends + net savings
- **Library:** `plotly.graph_objects.Sankey`
- **Node colors:** Income = `#7c6aff` (purple), categories from `CATEGORY_COLORS`, Net Savings = `#2ecc71`
- **Link colors:** Spend links = `rgba(124,106,255,0.20)`, Savings link = `rgba(46,204,113,0.30)`
- **Requires:** Income data via Manual Entry — shows blank state if no income logged
- **Purpose:** Visualizes the full money flow from income source through each spending category to net savings

---

## Tab 6 — 🔁 Subscriptions

- **Location:** `app.py` → `with tab_subs:`
- **Data source:** `pipeline.analytics.detect_recurring_expenses(all_transactions, min_months, amount_tolerance)`
- **Controls:**
  - `Min. months to qualify` slider (2–6, default 3) — merchant must appear in at least N distinct months
  - `Amount tolerance` slider (0.05–0.50, default 0.25) — max coefficient of variation in monthly charge amount
- **Headline metrics (4 columns):** Recurring count · Monthly cost · Annual cost · Tagged as Subscription
- **What-If expander:** selectbox to simulate cancelling one charge — shows monthly and annual savings if removed
- **Empty states:**
  - No transactions yet → `"Upload a few months of statements to see recurring charges."`
  - Data exists but no matches → prompts user to lower the threshold sliders

### 13. Recurring Charges by Monthly Cost (Horizontal Bar)
- **Variable:** `fig_recur`
- **Location:** `app.py` → `with tab_subs:` — between headline metrics and charge cards
- **Data source:** `_recur` DataFrame from `detect_recurring_expenses()` — sorted ascending for plotting (plotly renders bottom-to-top, so highest charge appears at top)
- **Library:** `plotly.graph_objects.Bar` with `orientation="h"`
- **Colors:** `#7c6aff` (purple) for `Subscriptions` category, `#00d4ff` (cyan) for all others — matches card left-border accents
- **Text labels:** `{sym}{avg_amount:.2f}` outside each bar
- **Height:** dynamic — `max(200, 44 × n_merchants)` px
- **Recurring charge cards** (below chart): one card per merchant with description, category badge, months seen, month list, avg/mo, annual cost

---

## Tab 7 — 🔍 Transactions

No chart — filterable data table only (`st.dataframe`).
Filters: date range, keyword search, category, transaction type (debit/credit).

---

## Tab 8 — 🏥 Health Score

### 13. Financial Health Gauge (Gauge + Number Indicator)
- **Variable:** `fig_health`
- **Location:** `app.py` → `with tab_health:` → `_col_gauge`
- **Library:** `plotly.graph_objects.Indicator` with `mode="gauge+number"`
- **Data source:** `pipeline.health_score.compute_health_score()` — see below for inputs
- **Gauge bands:** red 0–45 / orange 45–60 / yellow 60–75 / green 75–100
- **Bar color:** dynamic — green ≥ 75, orange ≥ 60, dark-orange ≥ 45, red < 45
- **Inputs to `compute_health_score`:**
  - `monthly_summary`, `monthly_totals` — from `gold`
  - `goals` — from `goals_manager.load_goals(user_id)`
  - `all_transactions` — from `gold`
  - `income_df` — `_income_df_all` (manual + bank-detected)
  - `n_months=3` — look-back window
- **Output fields used:**
  - `score` (0–100 int) — gauge value and number display
  - `grade` (A/B/C/D/F) — shown as gauge title
  - `components` — `{savings_rate, goal_adherence, spend_trend}` each with `raw`, `weighted`, `weight`
  - `insights` — up to 3 plain-English sentences shown as cards below the gauge
- **Score weights:** Savings Rate 40% · Goal Adherence 30% · Spend Trend 30%
- **Component progress bars** (right column, not a chart): one bar per component, colored green/orange/red by raw score
- **Insight cards:** purple left-border cards, one per insight string; shown only when `_hs_ins` is non-empty

---

## Tab 9 — 🎯 Goals

Two sub-tabs inside the tab: **💸 Spending Limits** and **💰 Savings Targets**. Each has a create form (expander) and a delete button per goal.

**Headline metrics (4 columns):** Spending Goals count · On Track · At Risk (near + over) · Savings Targets count.

Progress is always computed over **each goal's own date range** — not filtered by the global period selector.

### 14. Goal Limit vs Actual (Overlay Horizontal Bar)
- **Variable:** `fig_goals`
- **Location:** `app.py` → `with tab_goals:` → `with _gtab_spend:`
- **Data source:** `goals_manager.compute_goal_progress(goal, all_transactions)` for each spending-limit goal
- **Library:** `plotly.graph_objects.Bar` with `barmode="overlay"`, `orientation="h"`
- **Bars:**
  - Background (purple, 25% opacity) = goal limit amount
  - Foreground = actual spend, colored by status: green (On Track) / orange (Near Limit) / red (Over Budget)
- **Progress cards** (below chart, 2-column grid): one card per goal — progress bar, status badge, amounts, date range, delete button

### 15. Savings Progress Donut (Donut Pie)
- **Variable:** `fig_saves`
- **Location:** `app.py` → `with tab_goals:` → `with _gtab_save:` → `_scol_chart`
- **Data source:** `goals_manager.compute_savings_progress(goal, _income_df_all, monthly_totals)` summed across all savings targets
- **Library:** `plotly.express.pie` with `hole=0.55`
- **Slices:** Saved (green `#2ecc71`) vs Remaining (theme background `_t["t07"]`)
- **Right column:** per-target progress cards — progress bar, status badge (Goal Met / Near Goal / In Progress), amounts, date range, delete button
- **Empty states:**
  - No income data → prompts Manual Entry
  - Income present but no targets → prompts creation

---

## Shared State All Charts Depend On

| Variable | Source | Role |
|---|---|---|
| `gold` | `load_gold()` → `data/gold/{user_id}/*.csv` | All aggregated data |
| `monthly_summary` | `gold["monthly_summary"]` | Primary chart data |
| `selected_months` | `st.multiselect` filter | Applied to all charts |
| `_t` | `home_ui._tv()` | Theme colors (dark/light) |
| `_sym` | `st.session_state["currency_symbol"]` | Currency formatting |
| `CATEGORY_COLORS` | Hardcoded dict in `app.py` | Consistent color mapping |
