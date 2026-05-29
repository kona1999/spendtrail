"""
Tests for core/sentry.py.

We exercise the init contract (no DSN = no-op, DSN = initialized) and verify
that an unhandled FastAPI exception flows into a captured Sentry event.

sentry-sdk has a built-in test transport pattern: pass `transport=...` to
sentry_sdk.init and capture the envelopes it would have sent.
"""

import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

import core.sentry as core_sentry
from core.sentry import init_sentry, identify_user


@pytest.fixture(autouse=True)
def reset_sentry(monkeypatch):
    """Each test starts with a clean SDK state and a clean env."""
    import sentry_sdk
    core_sentry._INITIALIZED = False
    # The SDK is process-global — clear the current scope so user tags don't leak
    sentry_sdk.get_isolation_scope().clear()
    # Disable any DSN that might be in the developer's actual env
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delenv("SENTRY_ENVIRONMENT", raising=False)
    monkeypatch.delenv("SENTRY_SEND_PII", raising=False)
    yield
    core_sentry._INITIALIZED = False
    sentry_sdk.get_isolation_scope().clear()


def test_init_noop_without_dsn():
    assert init_sentry(component="api") is False
    assert core_sentry._INITIALIZED is False


def test_identify_user_noop_without_init():
    # Should not raise even though Sentry was never initialized
    identify_user("user-1", email="a@b.com")


def test_init_enabled_with_dsn(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example.com/1")
    monkeypatch.setenv("SENTRY_ENVIRONMENT", "test")
    assert init_sentry(component="api") is True
    assert core_sentry._INITIALIZED is True

    # Second call should remain a no-op (still True) and re-tag component
    assert init_sentry(component="pipeline") is True


def test_fastapi_unhandled_exception_captured(monkeypatch):
    """An unhandled route exception must produce a Sentry event."""
    captured: list = []

    def _before_send(event, _hint):
        captured.append(event)
        return None  # drop — we just want to observe

    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example.com/1")
    init_sentry(component="api-test")

    import sentry_sdk
    sentry_sdk.get_client().options["before_send"] = _before_send

    app = FastAPI()

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/boom")
    assert r.status_code == 500

    sentry_sdk.flush(timeout=2.0)
    assert captured, "Expected Sentry to capture the unhandled exception"
    assert any(
        any(e.get("type") == "RuntimeError" for e in event.get("exception", {}).get("values", []))
        for event in captured
    ), "Captured events should contain the RuntimeError"


def test_identify_user_sets_scope_id_only_by_default(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example.com/1")
    init_sentry(component="api-test")

    import sentry_sdk
    identify_user("user-42", email="x@y.com")
    user = sentry_sdk.get_isolation_scope()._user
    assert user == {"id": "user-42"}, "Email must NOT leak unless SENTRY_SEND_PII=true"


def test_identify_user_includes_email_when_pii_enabled(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example.com/1")
    monkeypatch.setenv("SENTRY_SEND_PII", "true")
    init_sentry(component="api-test")

    import sentry_sdk
    identify_user("user-99", email="x@y.com")
    user = sentry_sdk.get_isolation_scope()._user
    assert user["id"] == "user-99"
    assert user["email"] == "x@y.com"
