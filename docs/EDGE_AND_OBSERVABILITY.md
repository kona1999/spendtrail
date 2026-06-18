# Edge hardening & observability (Phase 2)

Two production-hardening capabilities, both **opt-in and graceful** (nothing changes
until you configure them):

1. **OpenTelemetry tracing** — distributed traces for FastAPI requests, SQLAlchemy
   queries, and Redis calls, across the API and the ingest worker.
2. **Edge protection** — an Azure **Front Door + WAF** in front of the App Service
   (infra you provision), backed by an in-app **global rate limiter** (already in code).

---

## 1. OpenTelemetry tracing

### Code

| Piece | File |
|---|---|
| Setup (no-op without an exporter) | `core/tracing.py` (`init_tracing`) |
| API wire-up | `api/main.py` → `init_tracing(app, "spendtrail-api")` |
| Worker wire-up | `pipeline/worker.py` → `init_tracing(service_name="spendtrail-worker")` |
| Engine handle for DB spans | `database/connection.py` (`get_engine`) |

Traces carry a `request_id` span attribute copied from the `X-Request-ID` header, so a
trace joins the structured logs (which already bind `request_id`) on that key.

### Environment

| Var | Meaning |
|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP endpoint, e.g. `http://otel-collector:4318`. **Setting this enables export.** |
| `OTEL_CONSOLE` | `true` → print spans to stdout (local dev). |
| `OTEL_SERVICE_NAME` | Override the `service.name` resource attribute. |

With neither `OTEL_EXPORTER_OTLP_ENDPOINT` nor `OTEL_CONSOLE` set, `init_tracing()` is a
**no-op** — no spans, no overhead, no startup risk.

### Local check

```bash
OTEL_CONSOLE=true uvicorn api.main:app --port 8000
curl localhost:8000/health && curl localhost:8000/gold/views   # spans print to the console
```

### Production (Azure)

1. Run an **OpenTelemetry Collector** (container/sidecar) that forwards to your backend —
   **Azure Monitor / Application Insights** (via the Azure Monitor exporter in the collector),
   **Grafana Tempo**, or **Honeycomb**.
2. Set `OTEL_EXPORTER_OTLP_ENDPOINT` on **both** the API App Service and the worker container.
3. Optionally set `OTEL_SERVICE_NAME` per service (defaults: `spendtrail-api`, `spendtrail-worker`).

---

## 2. Edge protection

### Azure Front Door + WAF (you provision)

1. Create a **Front Door (Standard/Premium)** profile; add the App Service as the origin.
2. Attach a **WAF policy** in *Prevention* mode with the **Microsoft managed rule set**
   (OWASP) — covers SQLi/XSS/common attacks at the edge.
3. Add a **rate-limit custom rule** (e.g. N requests / minute / client IP) — the primary
   throttle, evaluated before traffic reaches the app.
4. **Lock the origin**: restrict the App Service to accept traffic only from Front Door
   (the `X-Azure-FDID` header / Front Door service tag) so the WAF can't be bypassed.

### In-app rate limiter (already in code) — the backstop

| Piece | File |
|---|---|
| Limiter (Redis fixed-window, fails open) | `api/ratelimit.py` (`allow`) |
| Middleware (per-IP, 429 + `Retry-After`) | `api/middleware.py` (`RateLimitMiddleware`) |
| Registration (outermost) | `api/main.py` |

| Var | Meaning |
|---|---|
| `RATE_LIMIT_PER_MIN` | Requests per minute per client IP. **`0` disables.** Default `120`. |

Behaviour:
- Client IP from the first `X-Forwarded-For` hop (Azure terminates TLS upstream) else the socket peer.
- Exempts `/health`, `/api/health`, and `OPTIONS` (CORS preflight).
- On breach: **429** `{"error":{"code":"rate_limited","message":...}}` + `Retry-After`.
- **Fails open**: if Redis isn't configured/reachable it allows all traffic — so it's a
  backstop to the edge WAF, not a hard dependency. (Prod has no Redis until Phase 1's
  Azure Cache for Redis is provisioned; until then this limiter is a no-op.)

### Local check

```bash
# needs Redis (docker compose up redis) + REDIS_URL set
RATE_LIMIT_PER_MIN=5 REDIS_URL=redis://localhost:6380/0 uvicorn api.main:app --port 8000
for i in $(seq 1 8); do curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/gold/views; done
# → 200 x5 then 429 …
```

---

## Rollout note

Deploying Phase 2 is **safe with zero behaviour change**: tracing stays off until an OTLP
endpoint is set, and the limiter is a no-op until Redis is configured. Turn each on
independently when ready.
