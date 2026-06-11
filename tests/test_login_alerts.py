"""
Tests for suspicious-login email alerts (P016).

Covers:
  - should_alert truth table (first login / same IP / new IP recent / new IP old),
  - notify_new_login is a graceful no-op when no email provider is configured,
    and posts via the provider API when RESEND_API_KEY is set,
  - process_login advances the baseline and only alerts on a genuine new device,
  - POST /account/audit/login still 204s and drives the check.

DB + network are mocked — no Postgres, no real email send.
"""

import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import ANY, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline import login_alerts


NOW = datetime(2026, 6, 11, 12, 0, tzinfo=timezone.utc)
LONG_AGO = NOW - timedelta(days=3)
RECENT = NOW - timedelta(hours=1)


# ------------------------------------------------------------------ #
#  should_alert                                                      #
# ------------------------------------------------------------------ #
def test_no_alert_on_first_login():
    # No baseline IP yet → only seed, never alert.
    assert login_alerts.should_alert(None, None, "1.2.3.4", now=NOW) is False


def test_no_alert_same_ip():
    assert login_alerts.should_alert("1.2.3.4", LONG_AGO, "1.2.3.4", now=NOW) is False


def test_no_alert_new_ip_but_recent_login():
    # Different IP, but the last login was < 24h ago → likely the same session.
    assert login_alerts.should_alert("1.2.3.4", RECENT, "9.9.9.9", now=NOW) is False


def test_alert_on_new_ip_after_window():
    assert login_alerts.should_alert("1.2.3.4", LONG_AGO, "9.9.9.9", now=NOW) is True


def test_no_alert_when_new_ip_missing():
    assert login_alerts.should_alert("1.2.3.4", LONG_AGO, None, now=NOW) is False


def test_alert_handles_naive_prev_login():
    naive = LONG_AGO.replace(tzinfo=None)
    assert login_alerts.should_alert("1.2.3.4", naive, "9.9.9.9", now=NOW) is True


# ------------------------------------------------------------------ #
#  notify_new_login                                                  #
# ------------------------------------------------------------------ #
def test_notify_noop_without_provider(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    assert login_alerts.notify_new_login("a@b.com", "1.2.3.4", NOW) is False


def test_notify_posts_when_configured(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("LOGIN_ALERT_FROM", "SpendTrail <noreply@spendtrail.app>")
    resp = MagicMock()
    resp.status_code = 200
    with patch("pipeline.login_alerts.httpx.post", return_value=resp) as post:
        assert login_alerts.notify_new_login("a@b.com", "9.9.9.9", NOW) is True
    payload = post.call_args.kwargs["json"]
    assert payload["to"] == ["a@b.com"]
    assert "9.9.9.9" in payload["text"]
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer re_test"


def test_notify_returns_false_on_provider_error(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    resp = MagicMock()
    resp.status_code = 422
    with patch("pipeline.login_alerts.httpx.post", return_value=resp):
        assert login_alerts.notify_new_login("a@b.com", "9.9.9.9", NOW) is False


def test_notify_swallows_network_error(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    with patch("pipeline.login_alerts.httpx.post", side_effect=RuntimeError("boom")):
        assert login_alerts.notify_new_login("a@b.com", "9.9.9.9", NOW) is False


# ------------------------------------------------------------------ #
#  process_login                                                     #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def test_process_login_no_ip_leaves_baseline_untouched():
    with patch("pipeline.login_alerts.user_repo") as ur:
        out = login_alerts.process_login("u-1", None)
    assert out == {"alerted": False, "reason": "no_ip"}
    ur.update_login_meta.assert_not_called()


def test_process_login_alerts_and_updates_baseline():
    with patch("pipeline.login_alerts.get_conn", _ctx(MagicMock())), \
         patch("pipeline.login_alerts.user_repo") as ur, \
         patch("pipeline.login_alerts.notify_new_login", return_value=True) as notify:
        ur.get_login_meta.return_value = {
            "email": "a@b.com", "last_known_ip": "1.2.3.4", "last_login_at": LONG_AGO,
        }
        out = login_alerts.process_login("u-1", "9.9.9.9", now=NOW)

    assert out["alerted"] is True
    assert out["email_sent"] is True
    ur.update_login_meta.assert_called_once_with(ANY, "u-1", "9.9.9.9")
    notify.assert_called_once()
    assert notify.call_args.args[0] == "a@b.com"


def test_process_login_seeds_baseline_without_alert_on_first_login():
    with patch("pipeline.login_alerts.get_conn", _ctx(MagicMock())), \
         patch("pipeline.login_alerts.user_repo") as ur, \
         patch("pipeline.login_alerts.notify_new_login") as notify:
        ur.get_login_meta.return_value = {
            "email": "a@b.com", "last_known_ip": None, "last_login_at": None,
        }
        out = login_alerts.process_login("u-1", "1.2.3.4", now=NOW)

    assert out["alerted"] is False
    ur.update_login_meta.assert_called_once()  # baseline still advances
    notify.assert_not_called()


def test_process_login_unknown_user():
    with patch("pipeline.login_alerts.get_conn", _ctx(MagicMock())), \
         patch("pipeline.login_alerts.user_repo") as ur:
        ur.get_login_meta.return_value = None
        out = login_alerts.process_login("u-1", "1.2.3.4", now=NOW)
    assert out == {"alerted": False, "reason": "user_not_found"}
    ur.update_login_meta.assert_not_called()


# ------------------------------------------------------------------ #
#  Route                                                             #
# ------------------------------------------------------------------ #
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: "u-route"
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_login_route_runs_security_check(client):
    with patch("api.routes.account.audit"), \
         patch("api.routes.account.login_alerts") as la:
        r = client.post("/account/audit/login")
    assert r.status_code == 204
    la.process_login.assert_called_once()
    assert la.process_login.call_args.args[0] == "u-route"


def test_login_route_survives_security_check_failure(client):
    with patch("api.routes.account.audit"), \
         patch("api.routes.account.login_alerts") as la:
        la.process_login.side_effect = RuntimeError("db down")
        r = client.post("/account/audit/login")
    assert r.status_code == 204  # the ping never fails on a security-check error
