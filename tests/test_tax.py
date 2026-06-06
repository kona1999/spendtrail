"""
Tests for tax-deductible tagging routes (T021).

All DB calls mocked — no Postgres required.
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app

FAKE_USER = "user-tax-test"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


# ── /tax/categories ───────────────────────────────────────────────────────────

def test_categories_returns_list(client):
    r = client.get("/tax/categories")
    assert r.status_code == 200
    cats = r.json()["categories"]
    assert len(cats) >= 7
    ids = [c["id"] for c in cats]
    assert "medical" in ids
    assert "charity" in ids


# ── PATCH /tax/transactions/{id} ─────────────────────────────────────────────

@patch("api.routes.tax.tax_repo.set_tax_tag", return_value=True)
@patch("api.routes.tax.get_conn")
def test_tag_transaction_ok(mock_conn, mock_tag, client):
    mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.patch(
        "/tax/transactions/tx-123",
        json={"tax_deductible": True, "tax_category": "medical"},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    mock_tag.assert_called_once()


@patch("api.routes.tax.tax_repo.set_tax_tag", return_value=False)
@patch("api.routes.tax.get_conn")
def test_tag_transaction_not_found(mock_conn, mock_tag, client):
    mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.patch(
        "/tax/transactions/nonexistent",
        json={"tax_deductible": True, "tax_category": "charity"},
    )
    assert r.status_code == 404


def test_tag_transaction_invalid_category(client):
    r = client.patch(
        "/tax/transactions/tx-123",
        json={"tax_deductible": True, "tax_category": "not_a_real_category"},
    )
    assert r.status_code == 422


@patch("api.routes.tax.tax_repo.set_tax_tag", return_value=True)
@patch("api.routes.tax.get_conn")
def test_untag_clears_category(mock_conn, mock_tag, client):
    """Setting tax_deductible=False should clear category regardless of input."""
    mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.patch(
        "/tax/transactions/tx-123",
        json={"tax_deductible": False, "tax_category": "medical"},
    )
    assert r.status_code == 200
    # tax_category must be None when untagging
    call_args = mock_tag.call_args
    assert call_args.args[3] is False   # tax_deductible
    assert call_args.args[4] is None    # tax_category cleared


# ── GET /tax/report ───────────────────────────────────────────────────────────

@patch("api.routes.tax.tax_repo.get_tax_report", return_value={
    "year": 2026, "grand_total": 1500.0,
    "breakdown": [{"tax_category": "medical", "label": "Medical & Health", "count": 3, "total": 1500.0}],
})
@patch("api.routes.tax.get_conn")
def test_report_returns_summary(mock_conn, mock_report, client):
    mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.get("/tax/report", params={"year": 2026})
    assert r.status_code == 200
    data = r.json()
    assert data["year"] == 2026
    assert data["grand_total"] == 1500.0
    assert len(data["breakdown"]) == 1


# ── GET /tax/transactions ─────────────────────────────────────────────────────

@patch("api.routes.tax.tax_repo.list_tax_transactions", return_value=[
    {"id": "t1", "date": "2026-03-01", "description": "Doctor visit",
     "amount": 200.0, "category": "Health", "tax_category": "medical"},
])
@patch("api.routes.tax.get_conn")
def test_list_transactions(mock_conn, mock_list, client):
    mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)

    r = client.get("/tax/transactions", params={"year": 2026})
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 1
    assert data["transactions"][0]["tax_category"] == "medical"


# ── GET /tax/report/export — Pro gate ────────────────────────────────────────

def test_export_requires_pro(client, monkeypatch):
    """Free-plan users get 403."""
    from core import plans
    with patch("api.routes.exports.user_repo.get_plan", return_value=plans.PLAN_FREE):
        with patch("api.routes.exports.get_conn") as mc:
            mc.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mc.return_value.__exit__ = MagicMock(return_value=False)
            r = client.get("/tax/report/export", params={"year": 2026})
    assert r.status_code == 403


@patch("api.routes.tax.tax_repo.list_tax_transactions", return_value=[])
@patch("api.routes.tax.tax_repo.get_tax_report", return_value={
    "year": 2026, "grand_total": 0.0, "breakdown": [],
})
@patch("api.routes.tax.get_conn")
def test_export_pro_returns_xlsx(mock_conn, _report, _list, client, monkeypatch):
    from core import plans
    with patch("api.routes.exports.user_repo.get_plan", return_value=plans.PLAN_PRO):
        with patch("api.routes.exports.get_conn") as mc:
            mc.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mc.return_value.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value.__enter__ = MagicMock(return_value=MagicMock())
            mock_conn.return_value.__exit__ = MagicMock(return_value=False)
            r = client.get("/tax/report/export", params={"year": 2026})
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    assert "tax_report_2026.xlsx" in r.headers["content-disposition"]
