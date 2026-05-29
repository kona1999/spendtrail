# ADR 0001 — Deployment & CI Strategy

- **Status:** Accepted
- **Date:** 2026-05-29 (proposed & accepted)
- **Tasks affected:** T024 (Docker), T025 (Deploy), T026 (CI/CD)
- **Decision needed before:** any of T024-T026 can land safely

> **All six decisions accepted as recommended.** D1, D5, and the D3
> sub-question were confirmed with the project owner on 2026-05-29; D2, D4,
> and D6 were accepted as recommended (low-controversy, already pre-committed
> in `TASKS.md`). T024-T026 are now unblocked — see *Order of operations*.

## Context

SpendTrail currently runs locally:

- FastAPI service (`api/`) via `uvicorn api.main:app`
- Streamlit UI (`dashboard/`) via `streamlit run`
- React SPA (`web/`) via `npm run dev`
- Azure Postgres flexible server already provisioned and in use
- Azure Blob Storage already provisioned for Bronze PDFs
- Supabase project already provisioned for auth

Two infra docs exist (`docs/DEPLOY_HTTPS.md`, `docs/ENCRYPTION_AT_REST.md`)
that explicitly support **both** Azure App Service and GCP Cloud Run, with
no choice committed to. The cost of staying platform-agnostic shows up in
both: every operational concern gets documented twice.

This ADR commits to a single platform and CI shape so T024-T026 stop being
blocked on architectural choices.

## Decisions to make

The rest of this document is structured as decision points. Each one needs
a `[Decided]` block before T024-T026 can move from planning to code.

---

### D1. Hosting platform

**Options:**

1. **Azure App Service for Containers** — native fit with the existing
   Azure Postgres + Blob Storage. Single-vendor billing. Easy VNet
   integration with the database (lower latency, simpler firewall: no
   public IP allowlisting per IP, which has bitten this repo before — see
   the smoke test on 2026-05-28).
2. **GCP Cloud Run** — cheaper for low traffic (scales to zero), faster
   cold starts than App Service, simpler deploy story (single `gcloud run
   deploy`). But egress to Azure Postgres goes over public internet, which
   reintroduces the IP-allowlist issue and adds 30-80ms per query.
3. **Self-managed VM** (Azure VM or Hetzner) — cheapest at scale, most
   control, most ops burden. Off-table unless we want a dedicated SRE
   workflow.

**Recommendation:** **Azure App Service for Containers.** The Postgres
locality argument is decisive — every API request touches the DB; latency
matters more than cold-start savings for a dashboard. Also collapses one
operational surface (no cross-cloud networking to debug).

**Trade-off accepted:** App Service is ~2× the cost of Cloud Run at the
SpendTrail traffic level (currently 1 user). Worth it for the latency
+ networking simplicity.

`[Decided: Azure App Service for Containers]` — owner-confirmed 2026-05-29.
The Postgres-locality argument was decisive.

---

### D2. Container strategy

**Options:**

1. **Single image, two processes** — Dockerfile builds the React app into
   the FastAPI service's static directory, FastAPI serves both API and
   static assets. One container, one deploy. Simpler.
2. **Two images, two services** — separate Dockerfile for `api/` and
   `web/`. React deployed to a CDN (Azure Static Web Apps, CloudFlare
   Pages) or a separate App Service. API behind its own service.
3. **Three images** — API + React + Streamlit (if Streamlit is kept).
   Most flexible, most overhead.

**Recommendation:** **Option 1 (single image).**

- Eliminates a CORS surface (same origin)
- One deploy = one rollback
- Streamlit is local-only going forward; no container needed for it
- The React `dist/` is static; FastAPI can mount it at `/` with
  `StaticFiles(html=True)` and let API routes under `/api` continue to
  work. The Vite dev proxy at `/api → :8000` already mirrors this.

**Trade-off accepted:** can't scale frontend independently of API. Not a
real concern at this scale.

`[Decided: Single image — FastAPI serves React dist/ via StaticFiles(html=True)]`
— accepted as recommended.

**T024 implementation note:** the React client calls `/api/*` (axios
`baseURL` defaults to `/api`), but FastAPI routers are currently mounted at
root (`/gold`, `/ingest`, …) and the Vite dev proxy strips the `/api` hop. For
the single-image prod build, mount the API under an `/api` prefix (sub-app or
shared `APIRouter(prefix="/api")`) so the same client paths resolve without a
proxy, and mount `StaticFiles` last as the catch-all so it doesn't shadow API
routes.

---

### D3. CI scope (T026)

**Decided by user 2026-05-29:** pytest only. tsc, vite build, and lint
deferred.

**Workflow shape:**

```
.github/workflows/test.yml
  on: push, pull_request
  jobs:
    pytest:
      - python 3.11
      - install requirements.txt + requirements-test.txt
      - run pytest with -x and coverage
```

**Open sub-question — test DB access:**

`tests/` currently includes integration tests that touch the database (the
T031 wire-up notes "96 tests passing" against the live DB). For CI we
have three options:

a) **Skip DB tests in CI** — mark them with `@pytest.mark.requires_db`,
   skip in CI, run locally before merge.
b) **Ephemeral Postgres in CI** — spin up a postgres service container,
   apply migrations, run all tests. Slowest, most thorough.
c) **Point CI at a dedicated test schema in Azure Postgres** — fast, but
   needs Azure Postgres creds in GitHub Secrets and IP allowlist for
   GitHub Actions runners (their IPs rotate — pain).

**Recommendation:** **(b) Ephemeral Postgres.** Reproducible, no secrets
needed for CI, runs offline. Cost: 60-90s per CI run.

`[Decided: pytest-only CI; DB tests run against an ephemeral Postgres service
container]` — CI scope owner-decided 2026-05-29; DB sub-question owner-confirmed
2026-05-29. Workflow applies migrations against the service container before the
test job.

---

### D4. Secrets management

Production secrets that need a home:

- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`
- `AZURE_POSTGRES_URL`
- `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_CONTAINER_NAME`
- `APP_ENCRYPTION_KEY`
- `SENTRY_DSN` (when enabled)

**Options:**

1. **App Service Application Settings** — Azure's built-in env var store,
   encrypted at rest, viewable in portal. Free.
2. **Azure Key Vault** + App Service reference — secrets live in Key
   Vault, App Service references them by URI. Better audit trail, costs
   ~$0.03/10k operations.
3. **GitHub Secrets only** — set them on every deploy from CI. Means
   they're injected at deploy time, not stored on the platform. Brittle.

**Recommendation:** **Start with (1) App Service Application Settings.**
Migrate to Key Vault when team size > 1. CI sets non-secret config via
the workflow; secrets are configured once in the portal.

`[Decided: App Service Application Settings now; revisit Key Vault when team
size > 1]` — accepted as recommended. Secrets are never committed and never
injected from CI; they live only in the App Service config.

---

### D5. Deploy trigger

**Options:**

1. **Auto-deploy on merge to `main`** — fastest feedback, smallest
   batches. Standard for solo / small-team SaaS.
2. **Manual deploy via workflow_dispatch** — explicit "deploy" button in
   GitHub UI. Safer for early traffic.
3. **Tag-based deploy** — push a `v1.2.3` tag to deploy. Most ceremony.

**Recommendation:** **Manual `workflow_dispatch` initially, switch to (1)
once the first prod incident teaches us what monitoring we're missing.**

Reasoning: this is a finance product handling real PDFs of real bank
statements. A regression that drops or mis-categorizes a transaction is a
trust-shattering event with no automated way to detect it. Manual deploy
keeps a human in the loop until we have enough observability + tests to
auto-deploy with confidence.

`[Decided: Manual workflow_dispatch initially; revisit auto-on-merge after the
first prod incident informs what monitoring is missing]` — owner-confirmed
2026-05-29.

---

### D6. Streamlit's future

**Question:** Once T007's remaining surface (PDF upload, home panels,
manual entry) ports to React, do we keep Streamlit running in production?

**Options:**

1. **Decommission Streamlit at deploy time** — only the React + API
   container goes to prod. Streamlit stays as a local-only dev tool.
2. **Keep both in prod** — React is the primary UI, Streamlit available
   at a sub-route for admin / inspection. More cost, more attack surface.
3. **Hybrid: kill the Streamlit dashboard.py, keep specific tools** —
   e.g. keep the Manual Entry until React ports it, then sunset.

**Recommendation:** **(1) Decommission at first prod deploy.** Don't ship
two UIs to users. Use (3) implicitly as the transition path: each React
feature that lands lets us cut its Streamlit equivalent locally.

`[Decided: Decommission Streamlit at first prod deploy — React + API container
only; Streamlit stays as a local-only dev tool]` — accepted as recommended.

**Now actionable:** T007 completed 2026-05-29, so the React UI is feature-complete
vs Streamlit (all 9 tabs + PDF upload + home panels + manual entry + currency/theme).
The transition path (3) is exhausted — the single prod image simply omits
`dashboard/`. Streamlit code stays in-repo for local inspection but ships nowhere.

---

## Order of operations

Assuming all six decisions land as recommended:

1. **T026 (CI — pytest only).** Smallest, unblocks confidence in
   subsequent changes. ~1 hour.
2. **T024 (Dockerfile + docker-compose).** Single-image approach above.
   Builds React into FastAPI static dir. ~2 hours including local
   smoke test.
3. **T025 (Deploy to Azure App Service).** First-time setup: create the
   App Service, configure VNet to Postgres, set application settings,
   wire workflow_dispatch deploy. ~3 hours including DNS + HTTPS verify.
4. **Sunset Streamlit's deploy.** Just don't include it in the image.

## What gets unblocked once this ADR is decided

- T024 has a concrete Dockerfile target (D1, D2)
- T025 has a concrete deploy target (D1, D5)
- T026 has a concrete workflow file (D3)
- All three know where secrets live (D4)
- The Streamlit codebase has a clear deprecation path (D6)

## What this ADR explicitly does NOT cover

- Frontend hosting on a CDN (rejected via D2)
- Multi-region / HA (premature)
- Blue/green or canary deploys (premature)
- DB migration automation in CI (separate ADR when we get there)
- Monitoring / alerting beyond Sentry (T028 already covers Sentry)
