"""
Tests for core/retry.py decorators.

We verify:
  - Transient failures are retried then succeed
  - Non-retryable exceptions short-circuit (no retries)
  - Attempts are capped (5 max) — the final exception propagates
  - Both Azure-shaped and DB-shaped errors are classified correctly
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.retry import (
    _is_retryable_azure,
    _is_retryable_db,
    retry_azure,
    retry_db,
)


# Make tests fast by zeroing the wait between retries
@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda _s: None)


# ──────────────────────────────────────────────────────────────────────────
#  Azure classifier
# ──────────────────────────────────────────────────────────────────────────
def test_azure_classifier_network_errors_retryable():
    assert _is_retryable_azure(ConnectionError("dropped"))
    assert _is_retryable_azure(TimeoutError("slow"))
    assert _is_retryable_azure(OSError("broken pipe"))


def test_azure_classifier_http_5xx_retryable():
    from azure.core.exceptions import HttpResponseError

    exc = HttpResponseError(message="server down")
    exc.status_code = 503
    assert _is_retryable_azure(exc)

    exc.status_code = 429
    assert _is_retryable_azure(exc)


def test_azure_classifier_http_4xx_not_retryable():
    from azure.core.exceptions import HttpResponseError

    exc = HttpResponseError(message="auth")
    exc.status_code = 403
    assert not _is_retryable_azure(exc)

    exc.status_code = 404
    assert not _is_retryable_azure(exc)


def test_azure_classifier_value_error_not_retryable():
    assert not _is_retryable_azure(ValueError("bad input"))


# ──────────────────────────────────────────────────────────────────────────
#  Azure retry_azure decorator behavior
# ──────────────────────────────────────────────────────────────────────────
def test_retry_azure_succeeds_after_transient_failures():
    calls = {"n": 0}

    @retry_azure
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("transient")
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3


def test_retry_azure_propagates_non_retryable_immediately():
    calls = {"n": 0}

    @retry_azure
    def hard_fail():
        calls["n"] += 1
        raise ValueError("don't retry me")

    with pytest.raises(ValueError):
        hard_fail()
    assert calls["n"] == 1, "non-retryable exception must not trigger retries"


def test_retry_azure_caps_at_5_attempts():
    calls = {"n": 0}

    @retry_azure
    def always_fails():
        calls["n"] += 1
        raise ConnectionError("never recovers")

    with pytest.raises(ConnectionError):
        always_fails()
    assert calls["n"] == 5


# ──────────────────────────────────────────────────────────────────────────
#  DB classifier
# ──────────────────────────────────────────────────────────────────────────
def test_db_classifier_operational_error_retryable():
    from sqlalchemy.exc import OperationalError

    exc = OperationalError("stmt", None, Exception("conn lost"))
    assert _is_retryable_db(exc)


def test_db_classifier_pgcode_serialization_failure_retryable():
    from sqlalchemy.exc import DBAPIError

    class _FakeOrig(Exception):
        pgcode = "40001"

    exc = DBAPIError.instance(
        statement="UPDATE ...",
        params={},
        orig=_FakeOrig("serialization conflict"),
        dbapi_base_err=Exception,
    )
    assert _is_retryable_db(exc)


def test_db_classifier_pgcode_deadlock_retryable():
    from sqlalchemy.exc import DBAPIError

    class _FakeOrig(Exception):
        pgcode = "40P01"

    exc = DBAPIError.instance(
        statement="UPDATE ...",
        params={},
        orig=_FakeOrig("deadlock"),
        dbapi_base_err=Exception,
    )
    assert _is_retryable_db(exc)


def test_db_classifier_constraint_violation_not_retryable():
    from sqlalchemy.exc import DBAPIError

    class _FakeOrig(Exception):
        pgcode = "23505"  # unique_violation — caller bug, don't retry

    exc = DBAPIError.instance(
        statement="INSERT ...",
        params={},
        orig=_FakeOrig("duplicate key"),
        dbapi_base_err=Exception,
    )
    assert not _is_retryable_db(exc)


def test_db_classifier_value_error_not_retryable():
    assert not _is_retryable_db(ValueError("type mismatch"))


# ──────────────────────────────────────────────────────────────────────────
#  DB retry_db decorator behavior
# ──────────────────────────────────────────────────────────────────────────
def test_retry_db_restarts_transaction_on_serialization_failure():
    from sqlalchemy.exc import DBAPIError

    class _FakeOrig(Exception):
        pgcode = "40001"

    attempts = {"n": 0}

    @retry_db
    def txn():
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise DBAPIError.instance(
                statement="UPDATE ...",
                params={},
                orig=_FakeOrig("serialization conflict"),
                dbapi_base_err=Exception,
            )
        return "committed"

    assert txn() == "committed"
    assert attempts["n"] == 2


def test_retry_db_logs_each_retry(caplog):
    """The before_sleep callback should emit a structured 'retry' log line."""
    import logging
    caplog.set_level(logging.WARNING, logger="core.retry")

    calls = {"n": 0}

    @retry_db
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("transient")
        return "ok"

    assert flaky() == "ok"
    retry_events = [r for r in caplog.records if "retry" in r.getMessage()]
    assert len(retry_events) == 2, "Expected one log line per retry (2 retries before success)"
