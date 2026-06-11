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
from core.logging import PIIScrubber, configure_logging, get_logger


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


# ---------------------------------------------------------------------------
# PIIScrubber unit tests
# ---------------------------------------------------------------------------

@pytest.fixture()
def scrubber():
    return PIIScrubber()


def test_pii_field_amount_redacted(scrubber):
    result = scrubber(None, "info", {"event": "tx", "amount": 1234.56})
    assert result["amount"] == "[REDACTED]"
    assert result["event"] == "tx"


def test_pii_field_balance_redacted(scrubber):
    result = scrubber(None, "info", {"event": "sync", "balance": 500.0})
    assert result["balance"] == "[REDACTED]"


def test_pii_field_description_redacted(scrubber):
    result = scrubber(None, "info", {"event": "e", "description": "Chase ATM Withdrawal"})
    assert result["description"] == "[REDACTED]"


def test_pii_field_merchant_redacted(scrubber):
    result = scrubber(None, "info", {"event": "e", "merchant": "Starbucks"})
    assert result["merchant"] == "[REDACTED]"


def test_pii_field_account_number_redacted(scrubber):
    result = scrubber(None, "info", {"event": "e", "account_number": "1234567890"})
    assert result["account_number"] == "[REDACTED]"


def test_sql_field_truncated(scrubber):
    long_sql = "SELECT * FROM transactions WHERE user_id = $1 AND amount > 100 AND description LIKE '%food%'"
    result = scrubber(None, "info", {"event": "db", "sql": long_sql})
    assert len(result["sql"]) == 80
    assert result["sql"] == long_sql[:80]


def test_query_field_truncated(scrubber):
    long_q = "x" * 200
    result = scrubber(None, "info", {"event": "db", "query": long_q})
    assert len(result["query"]) == 80


def test_card_number_in_event_string_redacted(scrubber):
    result = scrubber(None, "info", {"event": "card 4111 1111 1111 1111 used"})
    assert "[REDACTED]" in result["event"]
    assert "4111" not in result["event"]


def test_card_number_with_dashes_redacted(scrubber):
    result = scrubber(None, "info", {"event": "e", "note": "card 4111-1111-1111-1111 charged"})
    assert "[REDACTED]" in result["note"]


def test_non_pii_fields_pass_through(scrubber):
    result = scrubber(None, "info", {"event": "ok", "user_id": "u-1", "bank": "amex", "count": 3})
    assert result["user_id"] == "u-1"
    assert result["bank"] == "amex"
    assert result["count"] == 3


def test_pii_scrubbing_end_to_end_json(monkeypatch):
    """Full pipeline: a log record with amount/description is redacted in the JSON output."""
    buf = _capture_json(monkeypatch)
    log = get_logger("test.pii")
    log.info("transaction_saved", amount=99.99, description="Uber Eats", user_id="u-1")

    record = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert record["amount"] == "[REDACTED]"
    assert record["description"] == "[REDACTED]"
    assert record["user_id"] == "u-1"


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
