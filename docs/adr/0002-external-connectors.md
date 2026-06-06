# ADR 0002 — External Connectors (Splitwise, Crypto, and the connector framework)

- **Status:** Accepted
- **Date:** 2026-06-05 (proposed & accepted)
- **Tasks affected:** new — see *Proposed task breakdown* at the end
- **Decision needed before:** any connector code lands

> **All seven decisions (D1–D7) accepted as recommended, owner-confirmed
> 2026-06-05.** D6's strategic Plaid note remains an open owner call that does
> not block the framework. Tasks TC01–TC08 added to `TASKS.md` as Sprint 5.

> SpendTrail today ingests only **push-based, file-shaped** sources: a bank
> statement PDF is uploaded once, stored raw in Bronze, parsed to Silver,
> inserted, and Gold matviews refresh. The user wants to add **Splitwise**
> and **crypto** sources. Those are a fundamentally different shape, and how
> we model them now determines whether the *next* ten connectors take a day
> or a week each. This ADR commits to a connector framework and an ordering.

## Context

### What ingestion looks like today

```
PDF upload → Bronze (Azure raw) → parse → Silver → categorize → DB INSERT → REFRESH matviews
```

- One-shot, synchronous, triggered by `POST /ingest` (`api/routes/ingest.py`).
- Immutable historical document. Dedup key: `bank + statement_month`.
- One parser per bank under `pipeline/parsers/`, auto-detected by
  `pipeline/detector.py`.
- There is already a **non-PDF, non-Bronze write path**:
  `pipeline/manual_transactions.py` skips Bronze entirely and writes straight
  to the transaction store, then calls `transaction_repo.refresh_views`. This
  is the closest existing analog to an API connector and the seam connectors
  should plug into.

### Why Splitwise and crypto don't fit the PDF path

| Property            | Bank PDF (today)            | Splitwise / Crypto (new)             |
|---------------------|-----------------------------|--------------------------------------|
| Trigger             | User uploads a file         | Scheduled poll + manual "Sync now"   |
| Cardinality         | One-shot                    | Recurring, continuous                |
| Mutability          | Immutable                   | Records edit/delete between syncs     |
| Auth                | None                        | OAuth token or API key (stored)      |
| Dedup key           | `bank + statement_month`    | External record ID (**upsert**)      |
| Raw layer (Bronze)  | Yes (the PDF)               | N/A — no document to keep            |

The mismatch is structural, not cosmetic. Forcing these through Bronze and a
`statement_month` dedup key would be wrong. They belong on the
`manual_transactions`-style direct-write path, behind a connector abstraction.

## Decisions to make

Each decision point needs a `[Decided]` block before connector code lands.

---

### D1. Framework vs. point features

**Options:**

1. **Generic connector framework** — a `pipeline/connectors/` package with a
   base ABC; Splitwise/crypto are the first implementations. Mirrors the
   existing `pipeline/parsers/` pattern.
2. **Point features** — build "a Splitwise feature" and "a crypto feature"
   independently, each with its own routes/tables/sync.

**Recommendation:** **Framework.** The credential storage, encryption,
background sync, idempotent upsert, and plan-gating are ~80% of the work and
are *identical* across every connector. Building them once means the 3rd
connector (and the 10th) is small. Point features would duplicate the hard
part N times and drift.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D2. Where connector output enters the pipeline

**Options:**

1. **Reuse the Silver→Gold path.** Each connector's `sync()` returns rows in
   the **canonical transaction schema** (the same shape Silver produces), and
   they flow through the existing `silver_to_gold` + `refresh_views`
   machinery that `manual_transactions.py` already uses.
2. **Parallel store.** Give connectors their own tables and teach every
   downstream consumer (charts, LLM analyst, RAG, net worth, exports) to read
   from two places.

**Recommendation:** **Reuse the Silver→Gold path.** Option 1 means every
downstream surface — all 12 charts, `llm_analyst`, RAG retrieval, net worth
(T022), exports (T020) — picks up connector data with **zero downstream
changes**. That reuse is the entire payoff of the framework. Option 2 multiplies
the surface area of every future feature.

**Consequence:** connector rows must conform to the canonical transaction
schema, with two source-specific exceptions handled explicitly (see D5/D6):
Splitwise *balances* and crypto *holdings* are net-worth ledger lines, not
spend, and must not be double-counted as transactions.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D3. Credential storage & security model

This is the real cost of this ADR. The moment we store third-party OAuth
tokens and exchange API keys, the threat model changes.

**Decisions:**

- **New `connections` table** (migration 012), one row per user per linked
  account: `provider`, `status`, `last_synced_at`, `sync_cursor`
  (incremental watermark), and an **encrypted** credential blob.
- **Encrypt credentials at rest** with the existing `APP_ENCRYPTION_KEY` /
  `pipeline/crypto.py` — never plaintext tokens or keys.
- **RLS-isolated** like every other per-user table.
- **Read-only enforcement** for exchange keys: document loudly, and where the
  provider supports key-scope introspection, reject write-capable keys.
- **Revocation on account deletion:** extend `pipeline/account_deletion.py`
  to revoke/erase connection credentials (and, where the API supports it,
  revoke the token upstream).
- **Consent screen** before linking, explaining what is pulled and stored.

**Recommendation:** all of the above, as the non-negotiable baseline. Budget
this as larger than any single connector.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D4. Idempotency / sync model

**Decisions:**

- Add `source` + `external_id` columns to the transaction store; connector
  writes are **upserts**: `ON CONFLICT (user_id, source, external_id) DO UPDATE`.
- Soft-delete by `external_id` when a record disappears upstream (Splitwise
  edits/deletes must reflect on re-sync).
- Incremental sync via a per-connection `sync_cursor` watermark; full
  re-sync available as a fallback.

**Recommendation:** as above. Upsert-by-external-id is what makes a
continuously-polled source safe to re-run.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D5. Background sync mechanism

This is the one genuinely new piece of infrastructure — PDF ingest is
synchronous; connectors must poll.

**Options:**

1. **Cron-triggered internal endpoint** — a scheduled job (Azure / GitHub
   Actions cron) hits an authenticated `POST /connections/sync` that loops
   eligible connections. Plus a per-connection manual "Sync now" button.
2. **In-process scheduler** (APScheduler) inside the API container.
3. **Dedicated worker** (Celery + broker).

**Recommendation:** **Option 1.** Cheapest for a solo operator already on
Azure App Service; no new broker/worker to run; "Sync now" covers the
impatient path. Revisit Celery only if sync volume or per-sync latency
outgrows a simple loop.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D6. The connectors themselves & their ordering

**Crypto is two different connectors**, with different risk and value:

- **Crypto wallet (on-chain)** — user pastes a *public address*; resolve
  holdings → USD via an aggregator (Zerion / Covalent / Alchemy) + CoinGecko
  pricing. **No secret stored.** Net-worth asset only (extends T022).
- **Crypto exchange** — Coinbase/Binance/Kraken via **`ccxt`** (one lib,
  ~100 exchanges, **read-only keys**). Trades/deposits → transactions;
  balances → net worth. Highest risk (custodies API keys).

**Splitwise** — OAuth2, clean REST API. Your share of a group expense → an
**expense** transaction; net balance (who owes whom) → a net-worth
**receivable/payable**, *not* spend.

**Recommended ordering (by risk/effort, lowest first):**

1. **Crypto wallet** — no secrets, net-worth-only, debugs the framework
   plumbing safely.
2. **Splitwise** — OAuth, clean API.
3. **Crypto exchange** — riskiest; do it once the framework is proven.

**Explicitly out of scope (for now):** crypto **cost-basis / tax-lot
accounting**. Ship crypto as balances/net-worth first; full buy-sell cost
basis is a separate, much larger effort and must not block the connector
landing.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

### D7. Plan gating

**Recommendation:** connectors are a **Pro** feature. Reuse `core/plans.py`
and the `require_pro` pattern already used for exports (T037). Possibly allow
a single free connection as a taste, mirroring the free AI-token allowance —
defer that tuning.

`[Decided: accepted]` — owner-confirmed 2026-06-05.

---

## Strategic note: consider Plaid before the niche sources

Recorded so the decision is explicit, not forgotten:

If the goal is **user value**, **live bank sync (Plaid / Teller, US; a read
aggregator elsewhere)** is likely worth more than either Splitwise or crypto —
it auto-replaces the manual PDF upload, which is the single feature most
personal-finance users actually want. It uses the **exact same framework** this
ADR defines. Recommended consideration: build the framework → prove it with
the crypto wallet → **then weigh Plaid before** Splitwise/exchange.

**Trade-off:** Plaid has real per-item cost and onboarding friction (and is
US-centric). If SpendTrail is a personal/portfolio project where Splitwise +
crypto are the explicitly desired sources, skip Plaid and follow the D6 order.

`[Owner call — not blocking the framework]`

---

## Proposed task breakdown (once decisions accepted)

| ID (proposed) | Task | Notes |
|---|---|---|
| TC01 | Connector framework — `pipeline/connectors/base_connector.py` ABC | `authenticate()`, `sync(user_id, since)` |
| TC02 | Migration 012 — `connections` table + `source`/`external_id` on transactions | encrypted creds, RLS, upsert key |
| TC03 | Background sync — `POST /connections/sync` + scheduled job + "Sync now" | D5 option 1 |
| TC04 | Connector security — encrypt creds, account-deletion revocation, consent UI | D3 |
| TC05 | **Crypto wallet connector** (public address → net worth) | first connector |
| TC06 | **Splitwise connector** (OAuth2, expense + receivable/payable) | second |
| TC07 | **Crypto exchange connector** (`ccxt`, read-only keys) | third, riskiest |
| TC08 | Plan-gate connectors to Pro | reuse `require_pro` |

## Summary

- **Build a framework, not point features** (D1). Make connectors "just another
  source" that reuses the existing Silver→Gold path (D2), so every chart, the
  LLM, RAG, net worth, and exports get them for free.
- **The hard 80% is shared infrastructure**: encrypted credential storage (D3),
  idempotent upsert (D4), and background sync (D5). The individual connectors
  are small once that exists.
- **Order by risk:** crypto wallet → Splitwise → crypto exchange (D6). Defer
  crypto cost-basis accounting.
- **Open strategic question:** consider Plaid live-bank-sync before the niche
  sources — same framework, likely higher user value.
