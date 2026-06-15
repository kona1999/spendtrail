"""
Tests for I007 — pipeline/digest.py

Pure unit tests: no DB, no HTTP, no Anthropic calls. All external deps mocked.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

import pipeline.digest as digest


# ── generate_digest ───────────────────────────────────────────────────────────


class TestGenerateDigest:
    def _mock_response(self, text: str):
        msg = MagicMock()
        msg.content = [MagicMock(text=text)]
        msg.usage.input_tokens = 500
        msg.usage.output_tokens = 80
        return msg

    def test_returns_three_insights(self):
        raw = "Food spending was up 12% this month.\n\nYou hit your Transport budget.\n\nTop merchant: Amazon at $340."
        with (
            patch("pipeline.llm_analyst._build_context", return_value="Some data"),
            patch("pipeline.llm_analyst._get_client") as mock_client,
        ):
            mock_client.return_value.messages.create.return_value = self._mock_response(raw)
            result = digest.generate_digest("uid1")
        assert len(result["insights"]) == 3
        assert "generated_at" in result

    def test_caps_at_three_insights(self):
        raw = "Obs 1.\n\nObs 2.\n\nObs 3.\n\nObs 4.\n\nObs 5."
        with (
            patch("pipeline.llm_analyst._build_context", return_value="Some data"),
            patch("pipeline.llm_analyst._get_client") as mock_client,
        ):
            mock_client.return_value.messages.create.return_value = self._mock_response(raw)
            result = digest.generate_digest("uid1")
        assert len(result["insights"]) <= 3

    def test_no_data_returns_placeholder(self):
        with patch("pipeline.llm_analyst._build_context", return_value="No financial data available yet."):
            result = digest.generate_digest("uid1")
        assert len(result["insights"]) == 1
        assert "No spending data" in result["insights"][0]

    def test_single_paragraph_still_works(self):
        raw = "You spent more than usual on dining this week."
        with (
            patch("pipeline.llm_analyst._build_context", return_value="Some data"),
            patch("pipeline.llm_analyst._get_client") as mock_client,
        ):
            mock_client.return_value.messages.create.return_value = self._mock_response(raw)
            result = digest.generate_digest("uid1")
        assert len(result["insights"]) >= 1


# ── send_digest ───────────────────────────────────────────────────────────────


class TestSendDigest:
    def test_sends_when_api_key_set(self):
        with (
            patch.dict("os.environ", {"RESEND_API_KEY": "re_test123"}),
            patch("httpx.post") as mock_post,
        ):
            mock_post.return_value = MagicMock(status_code=200)
            sent = digest.send_digest("uid1", "user@example.com", ["Obs 1", "Obs 2"])
        assert sent is True
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args
        payload = call_kwargs.kwargs.get("json") or call_kwargs[1].get("json") or call_kwargs[0][1]
        assert payload["to"] == ["user@example.com"]
        assert "Weekly Digest" in payload["subject"] or "weekly" in payload["subject"].lower()

    def test_no_op_without_api_key(self):
        with patch.dict("os.environ", {}, clear=True):
            sent = digest.send_digest("uid1", "user@example.com", ["Obs 1"])
        assert sent is False

    def test_returns_false_on_http_error(self):
        with (
            patch.dict("os.environ", {"RESEND_API_KEY": "re_test123"}),
            patch("httpx.post") as mock_post,
        ):
            mock_post.return_value = MagicMock(status_code=422)
            sent = digest.send_digest("uid1", "user@example.com", ["Obs 1"])
        assert sent is False

    def test_returns_false_on_network_exception(self):
        with (
            patch.dict("os.environ", {"RESEND_API_KEY": "re_test123"}),
            patch("httpx.post", side_effect=ConnectionError("timeout")),
        ):
            sent = digest.send_digest("uid1", "user@example.com", ["Obs 1"])
        assert sent is False


# ── run_digest_for_user ───────────────────────────────────────────────────────


class TestRunDigestForUser:
    # run_digest_for_user lazy-imports get_conn and user_repo inside the function,
    # so we patch the real module paths, not pipeline.digest.* aliases.

    def _patch_db(self, email="user@example.com", enabled=True):
        """Context manager stack for DB deps."""
        mock_conn_ctx = MagicMock()
        mock_conn_ctx.__enter__ = MagicMock(return_value=MagicMock())
        mock_conn_ctx.__exit__ = MagicMock(return_value=False)

        mock_repo = MagicMock()
        mock_repo.get_email.return_value = email
        mock_repo.get_digest_enabled.return_value = enabled

        return mock_conn_ctx, mock_repo

    def test_skips_opted_out_users(self):
        mock_conn, mock_repo = self._patch_db(enabled=False)
        with (
            patch("database.connection.get_conn", return_value=mock_conn),
            patch("database.repos.user_repo.get_email", return_value="user@example.com"),
            patch("database.repos.user_repo.get_digest_enabled", return_value=False),
        ):
            result = digest.run_digest_for_user("uid1")
        assert result["skipped"] is True
        assert result["reason"] == "opted_out"

    def test_sends_for_opted_in_users(self):
        with (
            patch("database.connection.get_conn") as mock_get_conn,
            patch("database.repos.user_repo.get_email", return_value="user@example.com"),
            patch("database.repos.user_repo.get_digest_enabled", return_value=True),
            patch("pipeline.digest.generate_digest", return_value={"insights": ["A", "B", "C"], "generated_at": "now"}),
            patch("pipeline.digest.send_digest", return_value=True),
        ):
            mock_get_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mock_get_conn.return_value.__exit__ = MagicMock(return_value=False)
            result = digest.run_digest_for_user("uid1")
        assert result["skipped"] is False
        assert result["sent"] is True
        assert result["insights"] == 3

    def test_swallows_generate_errors(self):
        with (
            patch("database.connection.get_conn") as mock_get_conn,
            patch("database.repos.user_repo.get_email", return_value="user@example.com"),
            patch("database.repos.user_repo.get_digest_enabled", return_value=True),
            patch("pipeline.digest.generate_digest", side_effect=RuntimeError("API key missing")),
        ):
            mock_get_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mock_get_conn.return_value.__exit__ = MagicMock(return_value=False)
            result = digest.run_digest_for_user("uid1")
        assert "error" in result
        assert result["sent"] is False

    def test_skips_send_when_no_email(self):
        with (
            patch("database.connection.get_conn") as mock_get_conn,
            patch("database.repos.user_repo.get_email", return_value=None),
            patch("database.repos.user_repo.get_digest_enabled", return_value=True),
            patch("pipeline.digest.generate_digest", return_value={"insights": ["A"], "generated_at": "now"}),
            patch("pipeline.digest.send_digest") as mock_send,
        ):
            mock_get_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mock_get_conn.return_value.__exit__ = MagicMock(return_value=False)
            result = digest.run_digest_for_user("uid1")
        mock_send.assert_not_called()
        assert result["sent"] is False


# ── _digest_html ──────────────────────────────────────────────────────────────


class TestDigestHtml:
    def test_html_contains_all_insights(self):
        insights = ["Food spending rose 12%.", "Transport on track.", "Top merchant: Amazon."]
        html = digest._digest_html(insights)
        for ins in insights:
            assert ins in html

    def test_html_contains_unsubscribe_link(self):
        html = digest._digest_html(["Obs 1"])
        assert "Unsubscribe" in html or "privacy-data" in html

    def test_html_contains_open_link(self):
        html = digest._digest_html(["Obs 1"])
        assert "spendtrail.app" in html

    def test_empty_insights_renders_no_cards(self):
        html = digest._digest_html([])
        assert "<div" in html  # wrapper still renders
