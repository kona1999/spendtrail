"""
Tests for core/logging.py and api/middleware.py.

Verify:
  - JSON formatter actually produces JSON with required fields
  - contextvars bound at the boundary appear on log lines emitted later
  - request_id middleware echoes X-Request-ID and binds it for the request
  - stdlib logging.getLogger() calls inherit the same formatting
"""

import io
import json
import logging
import sys
from pathlib import Path

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient
from structlog.contextvars import bind_contextvars, clear_contextvars

sys.path.insert(0, str(Path(__file__).parent.parent))

import core.logging as core_logging
from api.middleware import RequestContextMiddleware
from core.logging import configure_logging, get_logger


@pytest.fixture(autouse=True)
def reset_logging():
    """Force re-configuration so each test sees a fresh handler chain."""
    core_logging._CONFIGURED = False
    clear_contextvars()
    yield
    clear_contextvars()


def _capture_json(monkeypatch) -> io.StringIO:
    """Swap the root logger's stream so we can read what was logged."""
    configure_logging(level="INFO", fmt="json")
    buf = io.StringIO()
    root = logging.getLogger()
    for h in root.handlers:
        if isinstance(h, logging.StreamHandler):
            monkeypatch.setattr(h, "stream", buf)
    return buf


def test_json_renderer_emits_required_fields(monkeypatch):
    buf = _capture_json(monkeypatch)
    log = get_logger("test")
    log.info("an_event", widget="frobnitz", count=3)

    line = buf.getvalue().strip().splitlines()[-1]
    record = json.loads(line)
    assert record["event"] == "an_event"
    assert record["widget"] == "frobnitz"
    assert record["count"] == 3
    assert record["level"] == "info"
    assert record["logger"] == "test"
    assert "timestamp" in record


def test_contextvars_propagate_to_log_lines(monkeypatch):
    buf = _capture_json(monkeypatch)
    bind_contextvars(user_id="u-42", bank="amex")

    get_logger("test").info("downstream_event")

    record = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert record["user_id"] == "u-42"
    assert record["bank"] == "amex"


def test_stdlib_logger_inherits_formatting(monkeypatch):
    buf = _capture_json(monkeypatch)
    bind_contextvars(request_id="r-123")

    logging.getLogger("legacy.module").warning("a stdlib message %d", 7)

    record = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert record["event"] == "a stdlib message 7"
    assert record["level"] == "warning"
    assert record["logger"] == "legacy.module"
    assert record["request_id"] == "r-123"


def test_request_middleware_generates_and_echoes_request_id():
    configure_logging(fmt="json")
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/echo")
    def echo():
        # The middleware binds request_id to contextvars — read it back
        import structlog
        ctx = structlog.contextvars.get_contextvars()
        return {"request_id": ctx.get("request_id")}

    client = TestClient(app)

    # 1. Server generates one when client omits the header
    r = client.get("/echo")
    assert r.status_code == 200
    generated = r.headers["X-Request-ID"]
    assert generated == r.json()["request_id"]
    assert len(generated) >= 8

    # 2. Server honours a client-supplied header
    r = client.get("/echo", headers={"X-Request-ID": "client-supplied-id"})
    assert r.headers["X-Request-ID"] == "client-supplied-id"
    assert r.json()["request_id"] == "client-supplied-id"
