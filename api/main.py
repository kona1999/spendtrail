"""
SpendTrail FastAPI application.

Wraps pipeline + DB layer behind HTTP endpoints so the React frontend (T007)
and external clients can replace direct Streamlit calls.

Run locally:
    uvicorn api.main:app --reload --port 8000

Run behind a TLS-terminating proxy (Azure App Service, Cloud Run, nginx):
    uvicorn api.main:app --proxy-headers --forwarded-allow-ips='*' --port 8000

--proxy-headers is what makes request.url.scheme reflect the original https
scheme (the platform forwards plain http with X-Forwarded-Proto: https).
The SecurityHeadersMiddleware below relies on that to decide whether to emit
HSTS. See docs/DEPLOY_HTTPS.md for full platform-specific instructions.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.middleware import (
    HTTPSRedirectIfEnabledMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from api.routes import (
    accounts, alerts, analytics, budget, debts, exports, forecast,
    goals, gold, ingest, manual, subscriptions,
)
from api.errors import register_exception_handlers
from core.logging import configure_logging, get_logger
from core.sentry import init_sentry


configure_logging()
init_sentry(component="api")
logger = get_logger("spendtrail.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("api_starting")
    yield
    logger.info("api_shutting_down")


app = FastAPI(
    title="SpendTrail API",
    description="Personal finance pipeline + analytics over HTTP",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS — open in dev. Lock the allow_origins list down in prod via env var.
import os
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

register_exception_handlers(app)

app.include_router(ingest.router)
app.include_router(gold.router)
app.include_router(budget.router)
app.include_router(accounts.router)
app.include_router(alerts.router)
app.include_router(debts.router)
app.include_router(forecast.router)
app.include_router(subscriptions.router)
app.include_router(exports.router)
app.include_router(analytics.router)
app.include_router(goals.router)
app.include_router(manual.router)


@app.get("/health", tags=["meta"])
def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "spendtrail-api"})


# Optional: enable a fault-injection endpoint to verify Sentry end-to-end.
# Guarded by env var so it cannot be hit in production by accident.
if os.getenv("ENABLE_DEBUG_SENTRY", "false").lower() == "true":
    @app.get("/debug/sentry", tags=["meta"])
    def trigger_error() -> None:
        raise RuntimeError("Sentry debug trigger — this should appear in Sentry.")
