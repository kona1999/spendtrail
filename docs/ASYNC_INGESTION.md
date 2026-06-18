# Async Ingestion (Phase 1) — RQ worker

Moves PDF/CSV parsing off the HTTP request path. `POST /ingest` validates the
file and plan cap, stages the raw upload, records a job, enqueues it on Redis
(RQ), and returns **202** immediately. A separate **worker** process runs the
Bronze→Silver→Gold pipeline and updates the job; the frontend polls until it
finishes.

It is **opt-in and degrades gracefully**: with `INGEST_ASYNC` unset (or Redis
unreachable), `/ingest` runs the pipeline inline and returns **200** exactly as
before. No worker, no Redis, no behaviour change.

## Architecture

```
POST /ingest ──validate + plan cap──▶ stage raw bytes ──▶ ingest_jobs row ──▶ enqueue ──▶ 202 {job_id}
   (api)         (sync, fail fast)     azure: inbox/{uid}/{id}.pdf   (status=queued)   (RQ "ingest")
                                       local: data/inbox/{id}.pdf

worker (python -m pipeline.worker)
   pop job ─▶ status=running ─▶ download staged file ─▶ run_pipeline() ─▶ cache bust + audit
          ─▶ status=done (+ bank/month/count/duplicate)   |  on failure: status=error, re-raise → RQ FailedJobRegistry (DLQ)
          ─▶ delete temp + staged source

frontend  POST→202 → poll GET /ingest/jobs/{id} every 1.5s until done/error
```

## Components

| Piece | File |
|---|---|
| Queue wiring (graceful enable/disable, enqueue) | `pipeline/queue.py` |
| Job body (the slow work) | `pipeline/ingest_worker.py` |
| Worker entrypoint | `pipeline/worker.py` |
| Job ledger repo | `database/repos/ingest_job_repo.py` |
| `ingest_jobs` table | `database/migrations/029_ingest_jobs.sql` |
| Request path + job endpoints | `api/routes/ingest.py` |
| Blob staging helpers | `storage/azure_client.py` (`upload_bytes`, `download_to_file`) |
| Frontend polling | `web/src/lib/api.ts` (`ingestPdf`) |

## Environment variables

| Var | Where | Meaning |
|---|---|---|
| `INGEST_ASYNC` | api + worker | `true` to enqueue; anything else → inline. |
| `REDIS_URL` | api + worker | Redis/RQ broker (also used by the Gold cache). |
| `AZURE_STORAGE_CONNECTION_STRING` | api + worker | If set, uploads are staged to a blob `inbox/` (required when api and worker are separate containers — they don't share disk). If unset, staged to local `data/inbox/` (needs shared disk). |
| `INGEST_JOB_TIMEOUT` | worker | Max seconds per job (default 900). |
| `INGEST_JOB_RETRIES` | api | RQ retry attempts on failure (default 2). |
| `INGEST_RESULT_TTL` | api | Seconds RQ keeps finished job results (default 86400). |

## Endpoints

- `POST /ingest` → **202** `{job_id, status:"queued"}` (async) or **200** `IngestResponse` (inline).
- `GET /ingest/jobs/{job_id}` → `{id, status, bank?, statement_month?, transactions_count?, duplicate?, error?}`.
- `GET /ingest/jobs` → recent jobs for the user (most recent first).

## Run locally (docker-compose)

`docker-compose.yml` now starts **db + redis + api + worker**, with `INGEST_ASYNC=true`
and a shared `app_data` volume so local staging works across the api/worker containers.

```bash
docker compose up --build
# upload a PDF in the UI → Network shows POST /ingest → 202, then GET /ingest/jobs/{id}
# polling queued → running → done; the worker container logs the pipeline run.
```

Run just the worker against a local Redis (no Docker):

```bash
export REDIS_URL=redis://localhost:6379/0 INGEST_ASYNC=true
python -m pipeline.worker
```

## Deploy on Azure

Run the **same Docker image** as a second compute unit (App Service or Container App)
with the start command `python -m pipeline.worker`. Both api and worker need:

- `REDIS_URL` → Azure Cache for Redis connection string.
- `AZURE_POSTGRES_URL`, `AZURE_STORAGE_CONNECTION_STRING`, encryption keys (same as the API).
- `INGEST_ASYNC=true` (on the **API** to enqueue; harmless on the worker).

Because the api and worker are separate containers with no shared disk, **staging uses
blob** automatically (`AZURE_STORAGE_CONNECTION_STRING` is set in prod). Scale the worker
independently of the API.

## Dead-letter queue (DLQ)

Failed jobs (after retries) land in RQ's `FailedJobRegistry`. The `ingest_jobs` row is
also marked `status='error'` with the message, so the user sees a clear failure.

Inspect / requeue:

```bash
pip install rq
export RQ_REDIS_URL=$REDIS_URL
rq info                                  # queues + worker status
rq requeue --queue ingest --all          # requeue everything in the failed registry
```

Or from Python:

```python
from redis import Redis
from rq import Queue
from rq.registry import FailedJobRegistry

q = Queue("ingest", connection=Redis.from_url(REDIS_URL))
reg = FailedJobRegistry(queue=q)
for jid in reg.get_job_ids():
    reg.requeue(jid)
```

## Notes

- The raw upload is staged twice in the Bronze sense: once to `inbox/` for the worker,
  then the pipeline re-uploads it to its real Bronze path (by detected bank/month) during
  `run_pipeline`. The `inbox/` copy is deleted when the job finishes.
- The free-plan upload cap is enforced **synchronously** in the request, before staging,
  so a capped user fails fast without creating a job.
