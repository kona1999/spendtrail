# SpendTrail — One-Page Interview Cheat Sheet

*Last-minute review. Full guide: `INTERVIEW_PREP_DATA_ENGINEERING.md`*

---

## 🔢 NUMBERS (memorize)

| | |
|---|---|
| Backend | **FastAPI** (Python 3.11), ~40k LOC, 25+ routers |
| Frontend | **React 18 + TS + Tailwind**, 17 tabs (Streamlit legacy, frozen) |
| Database | **PostgreSQL** (Supabase Auth + Azure Flexible Server) |
| Migrations | **28** SQL migrations (`001`–`028`) |
| Banks parsed | **10** (Amex, BofA ×3, Chase, Discover, Citi, Zolve, HDFC, ICICI, SBI) + Apple Card CSV |
| Connectors | **5** (Plaid, Salt Edge, India AA, Splitwise, crypto wallet/exchange) |
| Tests | **829** test functions / 62 files |
| Embeddings | Voyage `voyage-3.5-lite`, **1024-dim**, pgvector **HNSW** |
| Deploy | **Docker single-image** → Azure App Service, GitHub Actions CI/CD |

---

## 🏗️ ARCHITECTURE (say this line)
```
User → React → FastAPI (JWT auth) → Validation/Logic
→ PostgreSQL (Silver) → Gold materialized views → Redis cache → Dashboard / AI
```

## 🥉🥈🥇 MEDALLION LAYER MAP

| DE Layer | In SpendTrail |
|---|---|
| **Source** | Bank PDFs/CSV + connector APIs + manual entry |
| **Ingestion** | `POST /ingest` + `sync_service.py`; `detector.py` picks parser |
| **Bronze (raw)** | Raw PDF in **Azure Blob** |
| **Validation** | `bronze_to_silver()`: drop null/≤0, mask PII, dedup; `CanonicalTransaction.validate()` |
| **Silver (clean)** | Postgres `transactions` table (typed, de-duplicated) |
| **Transform** | `categorizer.py`, `tax_classifier.py`, `ml_categorizer.py`, FX `fx_rates.py` |
| **Gold (aggregate)** | **Materialized views**: `mv_monthly_summary`, `mv_category_totals`, `mv_top_merchants`, `mv_monthly_totals`, `mv_income_summary` |
| **Serving** | `GET /gold/{view}` → **Redis cache-aside** → React Plotly + Ask-AI RAG |

---

## 🎯 KILLER FACTS (drop these to sound senior)

- **Dedup / idempotency:** MD5 `dedup_hash` + `UNIQUE(user_id, dedup_hash)` + `ON CONFLICT DO NOTHING`; connectors **upsert** on `(user_id, source, external_id)`.
- **Reliability:** pipeline runs **SERIALIZABLE**; tenacity exp-backoff retries; **network kept OUTSIDE the DB txn**; Bronze = replayable recovery source.
- **Security:** **Row-Level Security on every table** + least-privilege role `spendtrail_app_rt` (`NOBYPASSRLS`, owns nothing) → isolation enforced in the DB, not app code.
- **Encryption:** **Fernet** at rest + **Azure Key Vault**; TLS enforced (`sslmode=require`); PII masked at Silver + scrubbed from logs.
- **ETL + ELT hybrid:** Python transform→load (ETL) into Silver; **SQL aggregation in-DB** for Gold (ELT).
- **Money:** `NUMERIC(12,2)` (never floats), CHECK `amount > 0`, direction in `transaction_type`.

---

## 🐛 GO-TO STAR (cross-page PDF bug)
BofA statements split sections across pages → parser tagged every later row `debit`. Fixed with `_correct_direction()`: regex credit/debit patterns applied at Silver→Gold build, **retroactively corrected existing data, no re-upload**, only overrides on unambiguous match. → all income/expense charts fixed.

---

## ⚠️ HONEST "NOT BUILT — future improvement"
Kafka/queue ingestion · Airflow/Prefect · dbt · cloud warehouse · data lake · Great Expectations DQ gates · table partitioning · MFA · OpenTelemetry tracing.

---

## 🎤 30-SECOND PITCH
> "SpendTrail is a personal-finance **data platform** I built end to end. It ingests messy
> bank-statement PDFs and live bank/crypto feeds, runs them through a **Bronze–Silver–Gold
> pipeline on PostgreSQL** — cleaning, masking, de-duplicating, aggregating — and serves
> analytics plus an **AI assistant** through a FastAPI backend and React frontend. It's fully
> multi-tenant with **row-level security** and **encryption at rest**, has **800+ tests** and a
> **CI/CD pipeline**. I treated it as a data-engineering problem first: reliable ingestion, data
> quality, and a warehouse-style serving layer."

---

## ❓ FAST ANSWERS
- **Why Postgres?** Money needs ACID + constraints; also got matviews, RLS, pgvector in one engine.
- **ETL or ELT?** Hybrid — ETL source→Silver, ELT Silver→Gold (matviews).
- **No duplicates?** Dedup hash + unique constraint; connectors upsert by external_id.
- **User isolation?** RLS + non-bypassing DB role.
- **Scale to 1M?** Stateless API replicas + read replicas + partition by `year_month` + incremental Gold refresh + offload OLAP to warehouse.
- **DB insert fails?** Txn rolls back; transient → retry w/ backoff; permanent → safe 500 + Sentry.
- **Recover lost data?** Re-run pipeline from Bronze (idempotent loads).
