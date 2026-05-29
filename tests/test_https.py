"""
Tests for SecurityHeadersMiddleware and HTTPSRedirectIfEnabledMiddleware.

These don't terminate real TLS — they exercise the logic that decides
whether HSTS should be emitted and whether http→https redirect should fire,
based on request.url.scheme as set by upstream proxy handling.
"""

import importlib
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))


def _build_app() -> FastAPI:
    """Build a minimal app with the two HTTPS middlewares freshly imported."""
    # Reimport so the middleware classes re-read env vars (test isolation)
    import api.middleware as mw
    importlib.reload(mw)

    app = FastAPI()
    app.add_middleware(mw.SecurityHeadersMiddleware)
    app.add_middleware(mw.HTTPSRedirectIfEnabledMiddleware)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/protected")
    def protected():
        return {"ok": True}

    return app


# ──────────────────────────────────────────────────────────────────────────
#  SecurityHeadersMiddleware
# ──────────────────────────────────────────────────────────────────────────
def test_security_headers_always_present(monkeypatch):
    monkeypatch.delenv("ENFORCE_HTTPS", raising=False)
    client = TestClient(_build_app())
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "Referrer-Policy" in r.headers
    assert "Permissions-Policy" in r.headers


def test_hsts_absent_on_plain_http(monkeypatch):
    """TestClient defaults to http:// — HSTS must NOT be emitted on plain HTTP."""
    monkeypatch.delenv("ENFORCE_HTTPS", raising=False)
    client = TestClient(_build_app())
    r = client.get("/health")
    assert "Strict-Transport-Security" not in r.headers


def test_hsts_present_when_https(monkeypatch):
    """Simulate a TLS-terminating proxy by overriding the scope's scheme."""
    monkeypatch.delenv("ENFORCE_HTTPS", raising=False)
    client = TestClient(_build_app(), base_url="https://testserver")
    r = client.get("/health")
    assert r.status_code == 200
    hsts = r.headers["Strict-Transport-Security"]
    assert "max-age=31536000" in hsts
    assert "includeSubDomains" in hsts
    assert "preload" not in hsts  # default off


def test_hsts_honors_env_overrides(monkeypatch):
    monkeypatch.setenv("HSTS_MAX_AGE_SECONDS", "600")
    monkeypatch.setenv("HSTS_INCLUDE_SUBDOMAINS", "false")
    monkeypatch.setenv("HSTS_PRELOAD", "true")
    monkeypatch.delenv("ENFORCE_HTTPS", raising=False)

    client = TestClient(_build_app(), base_url="https://testserver")
    r = client.get("/health")
    hsts = r.headers["Strict-Transport-Security"]
    assert hsts.startswith("max-age=600")
    assert "includeSubDomains" not in hsts
    assert "preload" in hsts


# ──────────────────────────────────────────────────────────────────────────
#  HTTPSRedirectIfEnabledMiddleware
# ──────────────────────────────────────────────────────────────────────────
def test_redirect_off_by_default(monkeypatch):
    monkeypatch.delenv("ENFORCE_HTTPS", raising=False)
    client = TestClient(_build_app(), follow_redirects=False)
    r = client.get("/protected")
    assert r.status_code == 200  # no redirect


def test_redirect_when_enforce_https_on(monkeypatch):
    monkeypatch.setenv("ENFORCE_HTTPS", "true")
    client = TestClient(_build_app(), follow_redirects=False)
    r = client.get("/protected")
    assert r.status_code == 301
    assert r.headers["location"].startswith("https://")


def test_health_endpoint_exempt_from_redirect(monkeypatch):
    """Health checks must still work over plain HTTP so platform probes succeed."""
    monkeypatch.setenv("ENFORCE_HTTPS", "true")
    client = TestClient(_build_app(), follow_redirects=False)
    r = client.get("/health")
    assert r.status_code == 200


def test_no_redirect_when_already_https(monkeypatch):
    monkeypatch.setenv("ENFORCE_HTTPS", "true")
    client = TestClient(_build_app(), base_url="https://testserver", follow_redirects=False)
    r = client.get("/protected")
    assert r.status_code == 200
