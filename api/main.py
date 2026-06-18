"""
SpendTrail FastAPI application.

Wraps pipeline + DB layer behind HTTP endpoints so the React frontend (T007)
and external clients can replace direct Streamlit calls.

Run locally (dev — React served by Vite on :5173, proxy strips /api):
    uvicorn api.main:app --reload --port 8000

Run in prod container (single-image — FastAPI serves React dist/ at /):
    uvicorn api.main:app --proxy-headers --forwarded-allow-ips='*' --port 8000

Routing contract (single-image prod build):
  - All API routes live under /api  (e.g. /api/gold/*, /api/ingest, ...)
  - React SPA is mounted at / via StaticFiles(html=True) — catch-all last
  - In dev, the Vite proxy rewrites /api → :8000/ so routers stay at root
    from the perspective of the running uvicorn process; but in prod the
    /api prefix IS forwarded and must be present on the routers.
  - Use RUN_MODE=prod to switch; default is dev (prefix-less routers + no
    StaticFiles) so local uvicorn --reload keeps working unchanged.

See docs/adr/0001-deployment-and-ci.md — D2 (single image) for the rationale.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from api.middleware import (
    HTTPSRedirectIfEnabledMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from api.routes import (
    account, accounts, admin, ai, alerts, analytics, billing, budget,
    card_accounts, categorization, connections, debts, exports, forecast, goals,
    gold, india_aa, ingest, manual, notifications, plan, plaid, salt_edge,
    splits, subscriptions, tax,
)
from api.errors import register_exception_handlers
from core.logging import configure_logging, get_logger
from core.sentry import init_sentry
from core.tracing import init_tracing


configure_logging()
init_sentry(component="api")
logger = get_logger("spendtrail.api")

# In the single-image prod container, React client calls /api/*.
# In dev, Vite proxy strips /api before forwarding to uvicorn, so routers
# sit at root. Toggle with RUN_MODE=prod.
_PROD = os.getenv("RUN_MODE", "dev").strip().lower() == "prod"
_API_PREFIX = "/api" if _PROD else ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("api_starting", run_mode="prod" if _PROD else "dev", api_prefix=_API_PREFIX or "/")
    yield
    logger.info("api_shutting_down")


app = FastAPI(
    title="SpendTrail API",
    description="Personal finance pipeline + analytics over HTTP",
    version="0.1.0",
    lifespan=lifespan,
    # In prod the /api prefix is on routers; keep docs accessible there too
    docs_url=f"{_API_PREFIX}/docs" if _PROD else "/docs",
    openapi_url=f"{_API_PREFIX}/openapi.json" if _PROD else "/openapi.json",
)

# CORS — open in dev. Lock down in prod via API_CORS_ORIGINS env var.
_origins = [o.strip() for o in os.getenv("API_CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(HTTPSRedirectIfEnabledMiddleware)
# Outermost (added last) so abusive traffic is rejected before any work. No-op
# when RATE_LIMIT_PER_MIN=0 or Redis is unavailable (fails open).
app.add_middleware(RateLimitMiddleware)

register_exception_handlers(app)

# ── API routers (all under /api in prod, root in dev) ─────────────────
_routers = [
    ingest.router,
    gold.router,
    budget.router,
    accounts.router,
    alerts.router,
    debts.router,
    forecast.router,
    subscriptions.router,
    exports.router,
    analytics.router,
    goals.router,
    manual.router,
    ai.router,
    account.router,
    plan.router,
    billing.router,
    tax.router,
    connections.router,
    card_accounts.router,
    plaid.router,
    admin.router,
    notifications.router,
    splits.router,
    categorization.router,
    salt_edge.router,
    india_aa.router,
]

for _router in _routers:
    app.include_router(_router, prefix=_API_PREFIX)

# OpenTelemetry tracing — no-op unless OTEL_EXPORTER_OTLP_ENDPOINT / OTEL_CONSOLE set.
init_tracing(app, service_name="spendtrail-api")


@app.get(f"{_API_PREFIX}/health", tags=["meta"])
def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "spendtrail-api"})


if os.getenv("ENABLE_DEBUG_SENTRY", "false").lower() == "true":
    @app.get(f"{_API_PREFIX}/debug/sentry", tags=["meta"])
    def trigger_error() -> None:
        raise RuntimeError("Sentry debug trigger — this should appear in Sentry.")


# ── Static files (React SPA) — MUST be mounted last ───────────────────
# Only in prod mode. In dev, React is served by Vite on :5173.
class SPAStaticFiles(StaticFiles):
    """
    StaticFiles that falls back to index.html for unknown paths so that
    client-side routes (e.g. /privacy, /login) work on a hard load / refresh /
    new-tab open. Plain StaticFiles(html=True) 404s on any path that isn't a
    real file, which breaks deep links into the SPA.
    """

    async def get_response(self, path: str, scope):
        from starlette.exceptions import HTTPException as StarletteHTTPException
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404:
                # Serve the SPA shell; React Router resolves the route client-side.
                return await super().get_response("index.html", scope)
            raise


if _PROD:
    _dist = Path(__file__).parent.parent / "web" / "dist"
    if _dist.exists():
        # mount at "/" catches everything not matched by an /api route above
        app.mount("/", SPAStaticFiles(directory=str(_dist), html=True), name="spa")
        logger.info("spa_mounted", path=str(_dist))
    else:
        logger.warning(
            "spa_dist_missing",
            path=str(_dist),
            hint="Run 'npm run build' in web/ before building the Docker image.",
        )
