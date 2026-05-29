"""
Tests for T014 — TLS enforcement and APP_ENCRYPTION_KEY fallback.

We exercise the pure functions only; no real DB connection is opened.
"""

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from database.connection import _assert_ssl_enforced


# ──────────────────────────────────────────────────────────────────────────
#  TLS enforcement
# ──────────────────────────────────────────────────────────────────────────
def test_remote_url_without_sslmode_rejected(monkeypatch):
    monkeypatch.delenv("DB_REQUIRE_SSL", raising=False)
    with pytest.raises(RuntimeError, match="does not enforce TLS"):
        _assert_ssl_enforced(
            "postgresql://user:pw@spendtrail.postgres.database.azure.com:5432/db"
        )


def test_remote_url_with_sslmode_require_accepted(monkeypatch):
    monkeypatch.delenv("DB_REQUIRE_SSL", raising=False)
    _assert_ssl_enforced(
        "postgresql://user:pw@spendtrail.postgres.database.azure.com:5432/db?sslmode=require"
    )


def test_remote_url_with_verify_full_accepted(monkeypatch):
    monkeypatch.delenv("DB_REQUIRE_SSL", raising=False)
    _assert_ssl_enforced(
        "postgresql://user:pw@host.example.com:5432/db?sslmode=verify-full"
    )


def test_remote_url_with_disable_rejected(monkeypatch):
    monkeypatch.delenv("DB_REQUIRE_SSL", raising=False)
    with pytest.raises(RuntimeError):
        _assert_ssl_enforced(
            "postgresql://user:pw@host.example.com:5432/db?sslmode=disable"
        )


def test_localhost_bypassed(monkeypatch):
    monkeypatch.delenv("DB_REQUIRE_SSL", raising=False)
    # All forms of localhost should bypass the check
    _assert_ssl_enforced("postgresql://postgres:pw@localhost:5432/db")
    _assert_ssl_enforced("postgresql://postgres:pw@127.0.0.1:5432/db")


def test_override_disables_check(monkeypatch):
    """Setting DB_REQUIRE_SSL=false lets you connect to remote hosts without TLS."""
    monkeypatch.setenv("DB_REQUIRE_SSL", "false")
    # Would normally raise — must NOT raise when explicitly disabled
    _assert_ssl_enforced("postgresql://user:pw@remote.example.com:5432/db")


# ──────────────────────────────────────────────────────────────────────────
#  APP_ENCRYPTION_KEY rename + PGCRYPTO_KEY fallback
# ──────────────────────────────────────────────────────────────────────────
def _reload_user_repo():
    """Force user_repo to re-read env vars."""
    import database.repos.user_repo as ur
    importlib.reload(ur)
    return ur


def test_app_encryption_key_preferred(monkeypatch):
    monkeypatch.setenv("APP_ENCRYPTION_KEY", "new-key-1234567890")
    monkeypatch.setenv("PGCRYPTO_KEY", "old-key-should-be-ignored")
    ur = _reload_user_repo()
    assert ur._APP_KEY == "new-key-1234567890"


def test_pgcrypto_key_fallback(monkeypatch, caplog):
    monkeypatch.delenv("APP_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("PGCRYPTO_KEY", "legacy-key-abc")
    import logging
    caplog.set_level(logging.WARNING, logger="database.repos.user_repo")
    ur = _reload_user_repo()
    assert ur._APP_KEY == "legacy-key-abc"
    assert any("deprecated" in r.getMessage().lower() for r in caplog.records)


def test_no_key_returns_empty(monkeypatch):
    monkeypatch.delenv("APP_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("PGCRYPTO_KEY", raising=False)
    ur = _reload_user_repo()
    assert ur._APP_KEY == ""
    assert ur._encrypt_mobile("5551234") is None
    assert ur._decrypt_mobile("anything") == ""


def test_encrypt_decrypt_roundtrip(monkeypatch):
    monkeypatch.setenv("APP_ENCRYPTION_KEY", "test-key-roundtrip-32-chars-min!")
    monkeypatch.delenv("PGCRYPTO_KEY", raising=False)
    ur = _reload_user_repo()
    ct = ur._encrypt_mobile("+15551234567")
    assert ct is not None
    assert ct != "+15551234567"
    assert ur._decrypt_mobile(ct) == "+15551234567"
