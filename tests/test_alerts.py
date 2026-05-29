"""
Tests for the budget alerts feature (T016).

Library tests use a stubbed compute_budget_vs_actual to keep the assertions
focused on the alert-building logic (severity classification, sort order,
message format) without needing the DB.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline import alerts as alert_lib


FAKE_USER = "user-xyz"


def _bvs_df(rows):
    """Helper to build a DataFrame shaped like compute_budget_vs_actual output."""
    return pd.DataFrame(rows, columns=[
        "category", "budget", "actual", "variance", "pct_used", "status",
    ])


# ──────────────────────────────────────────────────────────────────────────
#  Library — get_budget_alerts
# ──────────────────────────────────────────────────────────────────────────
@patch("pipeline.alerts.compute_budget_vs_actual")
def test_no_alerts_when_all_on_track(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Food",     500, 200, 300, 40.0, "On Track"],
        ["Travel",   300,   0, 300,  0.0, "No Budget"],
    ])
    assert alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                       monthly_summary=pd.DataFrame()) == []


@patch("pipeline.alerts.compute_budget_vs_actual")
def test_near_limit_produces_near_alert(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Food", 500, 420, 80, 84.0, "Near Limit"],
    ])
    alerts = alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                         monthly_summary=pd.DataFrame())
    assert len(alerts) == 1
    a = alerts[0]
    assert a["severity"] == "near"
    assert a["category"] == "Food"
    assert a["overspend"] == 0.0
    assert "84" in a["message"]


@patch("pipeline.alerts.compute_budget_vs_actual")
def test_over_produces_over_alert_with_overspend(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Food", 500, 650, -150, 130.0, "Over Budget"],
    ])
    alerts = alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                         monthly_summary=pd.DataFrame())
    a = alerts[0]
    assert a["severity"] == "over"
    assert a["overspend"] == 150.0
    assert "over by" in a["message"]


@patch("pipeline.alerts.compute_budget_vs_actual")
def test_no_budget_rows_skipped(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Travel", 0, 1000, -1000, 0.0, "No Budget"],
    ])
    assert alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                       monthly_summary=pd.DataFrame()) == []


@patch("pipeline.alerts.compute_budget_vs_actual")
def test_sort_order_over_first_then_pct_desc(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Food",        500, 420,  80,  84.0, "Near Limit"],
        ["Shopping",    300, 380, -80, 126.6, "Over Budget"],
        ["Health",      200, 260, -60, 130.0, "Over Budget"],
        ["Travel",      400, 360,  40,  90.0, "Near Limit"],
    ])
    alerts = alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                         monthly_summary=pd.DataFrame())
    categories = [a["category"] for a in alerts]
    # Over Budget first (Health > Shopping by pct), then Near (Travel > Food by pct)
    assert categories == ["Health", "Shopping", "Travel", "Food"]


@patch("pipeline.alerts.compute_budget_vs_actual")
def test_summarize_counts(mock_bvs):
    mock_bvs.return_value = _bvs_df([
        ["Food",     500, 420,  80,  84.0, "Near Limit"],
        ["Shopping", 300, 380, -80, 126.6, "Over Budget"],
        ["Health",   200, 260, -60, 130.0, "Over Budget"],
    ])
    alerts = alert_lib.get_budget_alerts(FAKE_USER, year_month="2026-05",
                                         monthly_summary=pd.DataFrame())
    summary = alert_lib.summarize_alerts(alerts)
    assert summary == {"over": 2, "near": 1, "total": 3}


# ──────────────────────────────────────────────────────────────────────────
#  API — /alerts
# ──────────────────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.alerts.alert_lib.get_budget_alerts")
def test_alerts_endpoint_empty(mock_get, client):
    mock_get.return_value = []
    r = client.get("/alerts")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"] == {"over": 0, "near": 0, "total": 0}
    assert body["alerts"] == []
    assert body["year_month"]   # always set


@patch("api.routes.alerts.alert_lib.get_budget_alerts")
def test_alerts_endpoint_with_alerts(mock_get, client):
    mock_get.return_value = [
        {"category": "Food", "severity": "over", "budget": 500, "actual": 650,
         "pct_used": 130.0, "overspend": 150.0, "message": "Food …",
         "year_month": "2026-05"},
        {"category": "Travel", "severity": "near", "budget": 400, "actual": 360,
         "pct_used": 90.0, "overspend": 0.0, "message": "Travel …",
         "year_month": "2026-05"},
    ]
    r = client.get("/alerts?month=2026-05")
    assert r.status_code == 200
    body = r.json()
    assert body["year_month"] == "2026-05"
    assert body["summary"] == {"over": 1, "near": 1, "total": 2}
    mock_get.assert_called_once_with(FAKE_USER, year_month="2026-05")


def test_alerts_rejects_bad_month(client):
    r = client.get("/alerts?month=not-a-month")
    assert r.status_code == 422


def test_alerts_requires_auth():
    plain = TestClient(app)
    r = plain.get("/alerts")
    assert r.status_code == 401
