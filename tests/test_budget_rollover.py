"""
Tests for budget rollover mechanics (I011).

Covers:
  - apply_rollover math (positive carry, negative carry, multi-month accumulation)
  - compute_budget_vs_actual with rollover applied
  - API endpoints: GET /budget/rollover, PATCH /budget/rollover/{cat},
                   POST /budget/rollover/apply
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from pipeline import budget_manager

FAKE_USER = "user-rollover"


# ── helpers ──────────────────────────────────────────────────────────────────

def _ms(rows):
    return pd.DataFrame(rows, columns=["year_month", "category", "total_spend"])


def _mock_rollover(enabled: bool, amount: float = 0.0):
    return {"rollover_enabled": enabled, "rollover_amount": amount}


# ── compute_budget_vs_actual with rollover ────────────────────────────────────

@patch("pipeline.budget_manager.get_conn")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.load_budgets")
def test_effective_budget_adds_positive_rollover(mock_load, mock_rollover, mock_conn):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_load.return_value = {"Food": 500.0, "Travel": 0.0, "Shopping": 0.0,
                               "Entertainment": 0.0, "Health": 0.0, "Utilities": 0.0,
                               "Finance": 0.0, "Misc": 0.0}
    mock_rollover.return_value = {
        "Food": _mock_rollover(True, 80.0),   # +$80 unspent from last month
        **{c: _mock_rollover(False) for c in ["Travel", "Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    ms = _ms([("2026-06", "Food", 400.0)])
    df = budget_manager.compute_budget_vs_actual(ms, ["2026-06"], FAKE_USER)
    food = df[df["category"] == "Food"].iloc[0]
    assert food["budget"] == pytest.approx(580.0)  # 500 + 80
    assert food["actual"] == pytest.approx(400.0)
    assert food["variance"] == pytest.approx(180.0)
    assert food["rollover_enabled"] == True  # noqa: E712 (numpy.bool_)
    assert food["rollover_amount"] == pytest.approx(80.0)


@patch("pipeline.budget_manager.get_conn")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.load_budgets")
def test_effective_budget_reduces_on_negative_rollover(mock_load, mock_rollover, mock_conn):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_load.return_value = {"Food": 500.0, **{c: 0.0 for c in ["Travel", "Shopping",
                               "Entertainment", "Health", "Utilities", "Finance", "Misc"]}}
    mock_rollover.return_value = {
        "Food": _mock_rollover(True, -50.0),  # −$50 overspent from last month
        **{c: _mock_rollover(False) for c in ["Travel", "Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    ms = _ms([("2026-06", "Food", 400.0)])
    df = budget_manager.compute_budget_vs_actual(ms, ["2026-06"], FAKE_USER)
    food = df[df["category"] == "Food"].iloc[0]
    assert food["budget"] == pytest.approx(450.0)  # 500 + (-50)


@patch("pipeline.budget_manager.get_conn")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.load_budgets")
def test_no_rollover_effect_when_disabled(mock_load, mock_rollover, mock_conn):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_load.return_value = {"Food": 500.0, **{c: 0.0 for c in ["Travel", "Shopping",
                               "Entertainment", "Health", "Utilities", "Finance", "Misc"]}}
    mock_rollover.return_value = {
        "Food": _mock_rollover(False, 80.0),  # amount present but disabled
        **{c: _mock_rollover(False) for c in ["Travel", "Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    ms = _ms([("2026-06", "Food", 400.0)])
    df = budget_manager.compute_budget_vs_actual(ms, ["2026-06"], FAKE_USER)
    food = df[df["category"] == "Food"].iloc[0]
    assert food["budget"] == pytest.approx(500.0)  # rollover ignored


# ── apply_rollover math ───────────────────────────────────────────────────────

@patch("pipeline.budget_manager.budget_repo.set_rollover_amount")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.transaction_repo.get_monthly_summary")
@patch("pipeline.budget_manager.budget_repo.get_budgets")
@patch("pipeline.budget_manager.get_conn")
def test_apply_rollover_computes_carry(mock_conn, mock_get_budgets, mock_summary,
                                       mock_get_rollover, mock_set):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_get_budgets.return_value = {"Food": 500.0, **{c: 0.0 for c in ["Travel", "Shopping",
                                      "Entertainment", "Health", "Utilities", "Finance", "Misc"]}}
    mock_get_rollover.return_value = {
        "Food": _mock_rollover(True, 0.0),
        **{c: _mock_rollover(False) for c in ["Travel", "Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    # Prior month (May 2026) had $420 food spend
    mock_summary.return_value = _ms([("2026-05", "Food", 420.0)])

    result = budget_manager.apply_rollover(FAKE_USER, "2026-06")
    # carry = 500 - 420 = +80
    assert result["Food"] == pytest.approx(80.0)


@patch("pipeline.budget_manager.budget_repo.set_rollover_amount")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.transaction_repo.get_monthly_summary")
@patch("pipeline.budget_manager.budget_repo.get_budgets")
@patch("pipeline.budget_manager.get_conn")
def test_apply_rollover_negative_carry(mock_conn, mock_get_budgets, mock_summary,
                                       mock_get_rollover, mock_set):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_get_budgets.return_value = {"Food": 300.0, **{c: 0.0 for c in ["Travel", "Shopping",
                                      "Entertainment", "Health", "Utilities", "Finance", "Misc"]}}
    mock_get_rollover.return_value = {
        "Food": _mock_rollover(True, 0.0),
        **{c: _mock_rollover(False) for c in ["Travel", "Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    # Overspent: $380 on $300 budget → carry = -$80
    mock_summary.return_value = _ms([("2026-05", "Food", 380.0)])

    result = budget_manager.apply_rollover(FAKE_USER, "2026-06")
    assert result["Food"] == pytest.approx(-80.0)


@patch("pipeline.budget_manager.budget_repo.set_rollover_amount")
@patch("pipeline.budget_manager.budget_repo.get_rollover_data")
@patch("pipeline.budget_manager.transaction_repo.get_monthly_summary")
@patch("pipeline.budget_manager.budget_repo.get_budgets")
@patch("pipeline.budget_manager.get_conn")
def test_apply_rollover_skips_disabled_categories(mock_conn, mock_get_budgets, mock_summary,
                                                   mock_get_rollover, mock_set):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_get_budgets.return_value = {"Food": 500.0, "Travel": 200.0,
                                     **{c: 0.0 for c in ["Shopping", "Entertainment",
                                                           "Health", "Utilities", "Finance", "Misc"]}}
    mock_get_rollover.return_value = {
        "Food":   _mock_rollover(True, 0.0),
        "Travel": _mock_rollover(False, 0.0),  # disabled
        **{c: _mock_rollover(False) for c in ["Shopping", "Entertainment",
                                               "Health", "Utilities", "Finance", "Misc"]},
    }
    mock_summary.return_value = _ms([
        ("2026-05", "Food", 400.0),
        ("2026-05", "Travel", 150.0),
    ])

    result = budget_manager.apply_rollover(FAKE_USER, "2026-06")
    assert "Food" in result
    assert "Travel" not in result


# ── API endpoints ─────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.budget.get_conn")
@patch("api.routes.budget.budget_repo.get_rollover_data")
def test_get_rollover_endpoint(mock_rd, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_rd.return_value = {
        "Food": {"rollover_enabled": True, "rollover_amount": 50.0},
        **{c: {"rollover_enabled": False, "rollover_amount": 0.0}
           for c in ["Travel", "Shopping", "Entertainment", "Health", "Utilities", "Finance", "Misc"]},
    }
    r = client.get("/budget/rollover")
    assert r.status_code == 200
    assert r.json()["rollover"]["Food"]["rollover_enabled"] is True


@patch("api.routes.budget.get_conn")
@patch("api.routes.budget.budget_repo.set_rollover_enabled")
def test_patch_rollover_endpoint(mock_set, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_set.return_value = None
    r = client.patch("/budget/rollover/Food", json={"enabled": True})
    assert r.status_code == 200
    assert r.json()["enabled"] is True
    mock_set.assert_called_once()


def test_patch_rollover_unknown_category(client):
    r = client.patch("/budget/rollover/InvalidCat", json={"enabled": True})
    assert r.status_code == 400


@patch("api.routes.budget.budget_manager.apply_rollover")
def test_post_apply_rollover_endpoint(mock_apply, client):
    mock_apply.return_value = {"Food": 80.0}
    r = client.post("/budget/rollover/apply")
    assert r.status_code == 200
    assert r.json()["categories_updated"] == 1


def test_rollover_endpoints_require_auth():
    plain = TestClient(app)
    assert plain.get("/budget/rollover").status_code == 401
    assert plain.patch("/budget/rollover/Food", json={"enabled": True}).status_code == 401
