"""
Tests for GDPR data-portability export (P010).

Covers:
  - build_zip writes one JSON file per section + README,
  - gather_user_data wires every repo and never includes credentials,
  - GET /account/export: 200 with a ZIP, sets last_export_at,
  - rate-limit: a second export within 24h → 429,
  - an export allowed again after the cooldown.

DB and repos are mocked — no Postgres.
"""

import io
import json
import sys
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import DEFAULT, MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline import data_export


FAKE_USER = "user-export"


# ------------------------------------------------------------------ #
#  build_zip                                                          #
# ------------------------------------------------------------------ #
def test_build_zip_has_one_json_per_section_plus_readme():
    sections = {
        "user_profile": {"email": "a@b.com", "plan": "pro"},
        "transactions": [{"amount": 12.5}],
        "accounts": [],
    }
    raw = data_export.build_zip(sections)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = set(zf.namelist())
        assert names == {
            "README.txt", "user_profile.json", "transactions.json", "accounts.json",
        }
        profile = json.loads(zf.read("user_profile.json"))
        assert profile["email"] == "a@b.com"
        assert json.loads(zf.read("accounts.json")) == []


def test_build_zip_readme_mentions_no_credentials():
    raw = data_export.build_zip({"connections": [{"id": "c1"}]})
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        readme = zf.read("README.txt").decode()
    assert "NO credentials" in readme


def test_df_records_iso_dates_and_nulls():
    df = pd.DataFrame([{"date": pd.Timestamp("2026-06-01"), "amount": 10.0, "cat": None}])
    out = data_export._df_records(df)
    assert out[0]["date"].startswith("2026-06-01")
    assert out[0]["cat"] is None


def test_df_records_empty_is_list():
    assert data_export._df_records(pd.DataFrame()) == []
    assert data_export._df_records(None) == []


# ------------------------------------------------------------------ #
#  gather_user_data                                                  #
# ------------------------------------------------------------------ #
def test_gather_wires_all_sections_no_credentials():
    conn = MagicMock()
    with patch.multiple(
        "pipeline.data_export",
        user_repo=DEFAULT,
        transaction_repo=DEFAULT,
        account_repo=DEFAULT,
        debt_repo=DEFAULT,
        goal_repo=DEFAULT,
        subscription_repo=DEFAULT,
        connection_repo=DEFAULT,
        tax_repo=DEFAULT,
        ai_usage_repo=DEFAULT,
    ) as mocks:
        mocks["user_repo"].get_plan.return_value = "pro"
        mocks["user_repo"].get_profile.return_value = {"email": "a@b.com", "plan": "pro"}
        mocks["transaction_repo"].get_all_transactions.return_value = pd.DataFrame()
        mocks["transaction_repo"].get_manual_transactions.return_value = pd.DataFrame()
        mocks["account_repo"].list_accounts.return_value = []
        mocks["debt_repo"].list_debts.return_value = []
        mocks["goal_repo"].list_goals.return_value = []
        mocks["subscription_repo"].list_subscriptions.return_value = []
        # connection_repo.list_connections returns metadata only (no creds key)
        mocks["connection_repo"].list_connections.return_value = [
            {"id": "c1", "provider": "plaid_bank", "has_credentials": True},
        ]
        mocks["tax_repo"].list_tax_transactions.return_value = []
        mocks["ai_usage_repo"].monthly_usage.return_value = {"total_tokens": 42}

        sections = data_export.gather_user_data(conn, FAKE_USER)

    assert set(sections) == {
        "user_profile", "transactions", "manual_entries", "accounts", "debts",
        "goals", "subscriptions", "connections", "tax_tags", "ai_usage",
    }
    # Connections carry metadata only (has_credentials bool is fine) — never the
    # encrypted blob or any secret material.
    blob = json.dumps(sections["connections"])
    for secret_marker in ("credentials_enc", "access_token", "api_key", "secret"):
        assert secret_marker not in blob
    assert sections["ai_usage"] == {"total_tokens": 42}


# ------------------------------------------------------------------ #
#  GET /account/export                                               #
# ------------------------------------------------------------------ #
def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_export_returns_zip_and_stamps(client):
    conn = MagicMock()
    with patch("api.routes.account.get_conn", _ctx(conn)), \
         patch("api.routes.account.user_repo") as ur, \
         patch("api.routes.account.data_export") as de:
        ur.get_last_export_at.return_value = None
        de.gather_user_data.return_value = {"accounts": []}
        de.build_zip.return_value = b"PK\x03\x04zipbytes"
        r = client.get("/account/export")

    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "spendtrail-export-" in r.headers["content-disposition"]
    assert r.content == b"PK\x03\x04zipbytes"
    ur.touch_last_export_at.assert_called_once()


def test_export_rate_limited_within_24h(client):
    conn = MagicMock()
    recent = datetime.now(timezone.utc) - timedelta(hours=2)
    with patch("api.routes.account.get_conn", _ctx(conn)), \
         patch("api.routes.account.user_repo") as ur, \
         patch("api.routes.account.data_export") as de:
        ur.get_last_export_at.return_value = recent
        r = client.get("/account/export")

    assert r.status_code == 429
    assert r.json()["error"]["code"] == "export_rate_limited"
    de.gather_user_data.assert_not_called()
    ur.touch_last_export_at.assert_not_called()


def test_export_allowed_after_cooldown(client):
    conn = MagicMock()
    old = datetime.now(timezone.utc) - timedelta(hours=25)
    with patch("api.routes.account.get_conn", _ctx(conn)), \
         patch("api.routes.account.user_repo") as ur, \
         patch("api.routes.account.data_export") as de:
        ur.get_last_export_at.return_value = old
        de.gather_user_data.return_value = {"accounts": []}
        de.build_zip.return_value = b"zip"
        r = client.get("/account/export")

    assert r.status_code == 200
    ur.touch_last_export_at.assert_called_once()
