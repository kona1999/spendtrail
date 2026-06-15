"""
Tests for I006 — notification_dispatcher.py

Pure unit tests: no DB, no HTTP. The repo and send_email calls are mocked.
"""

from __future__ import annotations

import importlib
import sys
from datetime import date, timedelta
from types import ModuleType
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest


# ── helpers ──────────────────────────────────────────────────────────────────


def _make_conn(already_sent: bool = False):
    """Return a mock DB connection; notification_repo.already_sent_today returns already_sent."""
    conn = MagicMock()
    return conn


def _dispatcher():
    """Import the dispatcher fresh (avoids cross-test cache pollution)."""
    import pipeline.notification_dispatcher as d
    return d


# ── budget_breach ─────────────────────────────────────────────────────────────


class TestBudgetAlerts:
    def test_dispatches_when_alert_exists(self):
        d = _dispatcher()
        alert = {
            "category": "Food", "severity": "over",
            "budget": 400.0, "actual": 450.0, "pct_used": 112.5, "overspend": 50.0,
            "message": "Food is over", "year_month": "2026-06",
        }
        conn = MagicMock()
        with (
            patch("pipeline.notification_dispatcher._send_email", return_value=True),
            patch("pipeline.alerts.get_budget_alerts", return_value=[alert]),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = False
            sent = d.check_budget_alerts(conn, "uid1", "x@x.com", pd.DataFrame())
        assert sent == 1

    def test_deduplicates_same_day(self):
        d = _dispatcher()
        alert = {
            "category": "Food", "severity": "over",
            "budget": 400.0, "actual": 450.0, "pct_used": 112.5, "overspend": 50.0,
            "message": "Food is over", "year_month": "2026-06",
        }
        conn = MagicMock()
        with (
            patch("pipeline.notification_dispatcher._send_email", return_value=True),
            patch("pipeline.alerts.get_budget_alerts", return_value=[alert]),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = True  # already sent
            sent = d.check_budget_alerts(conn, "uid1", "x@x.com", pd.DataFrame())
        assert sent == 0

    def test_no_email_when_api_key_missing(self):
        d = _dispatcher()
        alert = {
            "category": "Food", "severity": "near",
            "budget": 400.0, "actual": 350.0, "pct_used": 87.5, "overspend": 0.0,
            "message": "Food near", "year_month": "2026-06",
        }
        conn = MagicMock()
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("pipeline.alerts.get_budget_alerts", return_value=[alert]),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = False
            sent = d.check_budget_alerts(conn, "uid1", None, pd.DataFrame())
        assert sent == 0


# ── large_transaction ─────────────────────────────────────────────────────────


class TestLargeTransactions:
    def _txn_df(self, amount: float, merchant: str = "Amazon", days_ago: int = 0) -> pd.DataFrame:
        return pd.DataFrame([{
            "id": "txn1",
            "date": (date.today() - timedelta(days=days_ago)).isoformat(),
            "merchant": merchant,
            "amount": amount,
            "transaction_type": "debit",
        }])

    def test_dispatches_above_threshold(self):
        d = _dispatcher()
        conn = MagicMock()
        with (
            patch("pipeline.notification_dispatcher._send_email", return_value=True),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = False
            sent = d.check_large_transactions(conn, "uid1", "x@x.com", self._txn_df(600.0))
        assert sent == 1

    def test_skips_below_threshold(self):
        d = _dispatcher()
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_large_transactions(conn, "uid1", "x@x.com", self._txn_df(100.0))
        assert sent == 0

    def test_skips_credit_transactions(self):
        d = _dispatcher()
        df = pd.DataFrame([{
            "id": "txn2", "date": date.today().isoformat(),
            "merchant": "Payroll", "amount": 5000.0, "transaction_type": "credit",
        }])
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_large_transactions(conn, "uid1", "x@x.com", df)
        assert sent == 0

    def test_skips_old_transactions(self):
        d = _dispatcher()
        conn = MagicMock()
        # txn 5 days ago, but since = yesterday (default) — won't match
        df = self._txn_df(800.0, days_ago=5)
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_large_transactions(conn, "uid1", "x@x.com", df)
        assert sent == 0

    def test_empty_df_returns_zero(self):
        d = _dispatcher()
        conn = MagicMock()
        sent = d.check_large_transactions(conn, "uid1", "x@x.com", pd.DataFrame())
        assert sent == 0


# ── low_balance ───────────────────────────────────────────────────────────────


class TestLowBalance:
    def _acct(self, balance: float, atype: str = "checking") -> dict:
        return {"id": "acct1", "account_type": atype, "bank": "Chase", "last4": "1234",
                "nickname": None, "current_balance": balance}

    def test_dispatches_below_threshold(self):
        d = _dispatcher()
        conn = MagicMock()
        with (
            patch("pipeline.notification_dispatcher._send_email", return_value=True),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = False
            sent = d.check_low_balances(conn, "uid1", "x@x.com", [self._acct(50.0)])
        assert sent == 1

    def test_skips_above_threshold(self):
        d = _dispatcher()
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_low_balances(conn, "uid1", "x@x.com", [self._acct(5000.0)])
        assert sent == 0

    def test_skips_credit_card_accounts(self):
        d = _dispatcher()
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_low_balances(conn, "uid1", "x@x.com", [self._acct(0.0, "credit_card")])
        assert sent == 0

    def test_empty_accounts_returns_zero(self):
        d = _dispatcher()
        conn = MagicMock()
        sent = d.check_low_balances(conn, "uid1", "x@x.com", [])
        assert sent == 0


# ── bill_due ──────────────────────────────────────────────────────────────────


class TestBillDue:
    def _sub(self, due_offset_days: int) -> dict:
        return {
            "id": "sub1", "name": "Netflix", "merchant": "netflix.com",
            "amount": 15.99,
            "next_due_date": (date.today() + timedelta(days=due_offset_days)).isoformat(),
        }

    def test_dispatches_when_due_in_3_days(self):
        d = _dispatcher()
        conn = MagicMock()
        with (
            patch("pipeline.notification_dispatcher._send_email", return_value=True),
            patch("pipeline.notification_dispatcher.notification_repo") as mock_repo,
        ):
            mock_repo.already_sent_today.return_value = False
            sent = d.check_bill_due(conn, "uid1", "x@x.com", [self._sub(3)])
        assert sent == 1

    def test_skips_due_in_2_days(self):
        d = _dispatcher()
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_bill_due(conn, "uid1", "x@x.com", [self._sub(2)])
        assert sent == 0

    def test_skips_no_due_date(self):
        d = _dispatcher()
        conn = MagicMock()
        sub = {"id": "sub2", "name": "Gym", "amount": 40.0, "next_due_date": None}
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = False
            sent = d.check_bill_due(conn, "uid1", "x@x.com", [sub])
        assert sent == 0

    def test_deduplicates_same_sub_same_day(self):
        d = _dispatcher()
        conn = MagicMock()
        with patch("pipeline.notification_dispatcher.notification_repo") as mock_repo:
            mock_repo.already_sent_today.return_value = True
            sent = d.check_bill_due(conn, "uid1", "x@x.com", [self._sub(3)])
        assert sent == 0


# ── check_and_dispatch ────────────────────────────────────────────────────────


class TestCheckAndDispatch:
    def test_returns_counts_dict(self):
        d = _dispatcher()
        conn = MagicMock()
        with (
            patch.object(d, "check_budget_alerts", return_value=1),
            patch.object(d, "check_large_transactions", return_value=0),
            patch.object(d, "check_low_balances", return_value=1),
            patch.object(d, "check_bill_due", return_value=0),
        ):
            result = d.check_and_dispatch(
                conn, "uid1", "x@x.com",
                pd.DataFrame(), pd.DataFrame(), [], [],
            )
        assert result["budget_breach"] == 1
        assert result["low_balance"] == 1
        assert result["large_transaction"] == 0

    def test_swallows_individual_check_errors(self):
        d = _dispatcher()
        conn = MagicMock()
        with (
            patch.object(d, "check_budget_alerts", side_effect=RuntimeError("boom")),
            patch.object(d, "check_large_transactions", return_value=0),
            patch.object(d, "check_low_balances", return_value=0),
            patch.object(d, "check_bill_due", return_value=0),
        ):
            result = d.check_and_dispatch(
                conn, "uid1", "x@x.com",
                pd.DataFrame(), pd.DataFrame(), [], [],
            )
        assert result["budget_breach"] == 0  # error swallowed, not raised


# ── HTML templates smoke test ─────────────────────────────────────────────────


class TestHtmlTemplates:
    def test_budget_breach_html_contains_category(self):
        d = _dispatcher()
        html = d._budget_breach_html("Food", 450.0, 400.0, 112.5, "over")
        assert "Food" in html
        assert "112" in html

    def test_large_txn_html_contains_merchant(self):
        d = _dispatcher()
        html = d._large_txn_html("Amazon", 600.0, "2026-06-12")
        assert "Amazon" in html
        assert "600" in html

    def test_low_balance_html_contains_name(self):
        d = _dispatcher()
        html = d._low_balance_html("Chase ···1234", 50.0)
        assert "Chase" in html
        assert "50" in html

    def test_bill_due_html_contains_name(self):
        d = _dispatcher()
        html = d._bill_due_html("Netflix", 15.99, "2026-06-15")
        assert "Netflix" in html
        assert "2026-06-15" in html
