"""
OpenTelemetry tracing setup (Phase 2).

Graceful, opt-in distributed tracing. `init_tracing()` is a NO-OP unless an OTLP
endpoint (`OTEL_EXPORTER_OTLP_ENDPOINT`) or `OTEL_CONSOLE=true` is configured — so
the default deploy is unchanged and tests don't export anything. Every
OpenTelemetry import happens inside the function and is wrapped in try/except
(mirrors api/cache.py): a missing dependency or a bad endpoint never breaks startup.

Spans are emitted for FastAPI requests, SQLAlchemy queries, and Redis calls. The
FastAPI server hook copies the existing `X-Request-ID` onto each server span as a
`request_id` attribute, so traces join the structured logs (which already bind
`request_id` in api/middleware.py) on that key.

Env:
  OTEL_EXPORTER_OTLP_ENDPOINT  e.g. http://otel-collector:4318  (enables OTLP export)
  OTEL_CONSOLE=true            print spans to stdout (local dev)
  OTEL_SERVICE_NAME            overrides the service.name resource attribute
"""

import logging
import os

logger = logging.getLogger("spendtrail.tracing")

_initialized = False


def _console_on() -> bool:
    return os.getenv("OTEL_CONSOLE", "").strip().lower() in {"1", "true", "yes", "on"}


def _enabled() -> bool:
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")) or _console_on()


def _request_id_hook(span, scope) -> None:
    """Copy X-Request-ID onto the server span so traces ↔ logs share a join key."""
    try:
        for k, v in scope.get("headers", []):
            if k == b"x-request-id":
                span.set_attribute("request_id", v.decode("latin-1"))
                break
    except Exception:  # hook must never break a request
        pass


def init_tracing(app=None, *, service_name: str = "spendtrail") -> bool:
    """
    Configure OpenTelemetry tracing. Returns True if tracing was set up, False if
    it's a no-op (no exporter configured) or init failed. Idempotent.
    """
    global _initialized
    if _initialized:
        return True
    if not _enabled():
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

        name = os.getenv("OTEL_SERVICE_NAME", service_name)
        provider = TracerProvider(resource=Resource.create({"service.name": name}))

        if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        if _console_on():
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

        trace.set_tracer_provider(provider)

        # SQLAlchemy (DB spans) — best-effort; the engine is lazy so this won't connect.
        try:
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

            from database.connection import get_engine

            SQLAlchemyInstrumentor().instrument(engine=get_engine())
        except Exception as exc:
            logger.warning("sqlalchemy tracing not enabled: %s", exc)

        # Redis (cache + queue spans).
        try:
            from opentelemetry.instrumentation.redis import RedisInstrumentor

            RedisInstrumentor().instrument()
        except Exception as exc:
            logger.warning("redis tracing not enabled: %s", exc)

        # FastAPI (request spans) — only when an app is provided (not in the worker).
        if app is not None:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app, server_request_hook=_request_id_hook)

        _initialized = True
        logger.info("tracing initialized", extra={"service": name})
        return True
    except Exception as exc:
        logger.warning("tracing init failed — continuing without it: %s", exc)
        return False
