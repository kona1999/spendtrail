"""
Tests for core.tracing (Phase 2 — OpenTelemetry).

Focus on the graceful contract (no-op without an exporter) and the custom
request_id span hook. The console-enable path is exercised with cleanup so it
doesn't leak global OTel instrumentation into other tests.
"""

import core.tracing as tracing


class _Span:
    def __init__(self):
        self.attrs = {}

    def set_attribute(self, k, v):
        self.attrs[k] = v


def test_init_tracing_noop_without_env(monkeypatch):
    monkeypatch.setattr(tracing, "_initialized", False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_CONSOLE", raising=False)
    assert tracing.init_tracing() is False  # no-op, must not raise


def test_request_id_hook_sets_attribute():
    span = _Span()
    tracing._request_id_hook(span, {"headers": [(b"x-request-id", b"abc-123")]})
    assert span.attrs["request_id"] == "abc-123"


def test_request_id_hook_safe_without_header():
    span = _Span()
    tracing._request_id_hook(span, {"headers": []})
    tracing._request_id_hook(span, {})  # no 'headers' key at all
    assert span.attrs == {}


def test_init_tracing_console_enables_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(tracing, "_initialized", False)
    monkeypatch.setenv("OTEL_CONSOLE", "true")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    try:
        assert tracing.init_tracing() is True
        assert tracing.init_tracing() is True  # idempotent
    finally:
        # Undo global instrumentation so other tests aren't affected.
        for mod, cls in (
            ("opentelemetry.instrumentation.redis", "RedisInstrumentor"),
            ("opentelemetry.instrumentation.sqlalchemy", "SQLAlchemyInstrumentor"),
        ):
            try:
                m = __import__(mod, fromlist=[cls])
                getattr(m, cls)().uninstrument()
            except Exception:
                pass
