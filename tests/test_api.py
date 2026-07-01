"""
API endpoint tests.

Pipeline + DB calls are patched so the tests run without Postgres or Azure.
We exercise the routing, auth dependency injection, request validation,
and the response shapes the React frontend (T007) will consume.
"""

import io
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.main import app
from api.deps.auth import current_user_id


FAKE_USER_ID = "user-test-123"


@pytest.fixture
def client():
    """TestClient with auth dependency overridden to a fixed user id."""
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER_ID
    yield TestClient(app)
    app.dependency_overrides.clear()


# ──────────────────────────────────────────────────────────────────────────
#  /health
# ──────────────────────────────────────────────────────────────────────────
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ──────────────────────────────────────────────────────────────────────────
#  Auth — missing header rejects with 401
# ──────────────────────────────────────────────────────────────────────────
def test_auth_required_without_token():
    # No dependency override here so the real auth dependency runs
    plain = TestClient(app)
    r = plain.get("/budget")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "missing_auth"


# ──────────────────────────────────────────────────────────────────────────
#  /ingest
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.ingest.user_repo.get_plan", return_value="pro")
@patch("api.routes.ingest.get_conn")
@patch("api.routes.ingest.orchestrator.run_pipeline")
def test_ingest_pdf_success(mock_run, mock_conn, mock_plan, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_run.return_value = {
        "bank": "amex",
        "statement_month": "2026-04",
        "transactions_count": 42,
        "gold_files": ["mv_monthly_summary"],
    }
    files = {"file": ("statement.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")}
    r = client.post("/ingest", files=files)
    assert r.status_code == 200
    body = r.json()
    assert body["bank"] == "amex"
    assert body["transactions_count"] == 42
    assert body["statement_month"] == "2026-04"
    # User id from the dependency override must be forwarded
    assert mock_run.call_args.kwargs["user_id"] == FAKE_USER_ID


def test_ingest_rejects_non_pdf(client):
    files = {"file": ("bad.txt", io.BytesIO(b"not a pdf"), "text/plain")}
    r = client.post("/ingest", files=files)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_file_type"


@patch("api.routes.ingest.orchestrator.load_manifest")
def test_list_uploads(mock_load, client):
    mock_load.return_value = [{
        "id": "abc", "bank": "amex", "statement_month": "2026-04",
        "transaction_count": 10, "uploaded_at": "2026-04-30T00:00:00",
        "use_azure": True,
        "silver_filename": "", "azure_bronze_blob": "", "azure_silver_blob": "",
    }]
    r = client.get("/ingest/uploads")
    assert r.status_code == 200
    assert r.json()[0]["bank"] == "amex"
    mock_load.assert_called_once_with(FAKE_USER_ID)


@patch("api.routes.ingest.orchestrator.delete_statement")
def test_delete_statement_not_found(mock_delete, client):
    mock_delete.return_value = {"success": False, "message": "Statement not found."}
    r = client.delete("/ingest/uploads/missing-id")
    assert r.status_code == 404


# ──────────────────────────────────────────────────────────────────────────
#  /gold
# ──────────────────────────────────────────────────────────────────────────
def test_list_views(client):
    r = client.get("/gold/views")
    assert r.status_code == 200
    views = set(r.json()["views"])
    assert {"monthly_summary", "category_totals", "top_merchants",
            "monthly_totals", "income_summary", "all_transactions"} <= views


def test_unknown_view(client):
    r = client.get("/gold/nonsense")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "unknown_view"


@patch("api.routes.gold.get_read_conn")
def test_get_view_with_month_filter(mock_conn, client):
    from api.routes import gold as gold_route
    mock_conn.return_value.__enter__.return_value = object()
    fake_df = pd.DataFrame([
        {"year_month": "2026-04", "category": "Food", "sub_category": "", "total_spend": 100.0},
        {"year_month": "2026-05", "category": "Food", "sub_category": "", "total_spend": 200.0},
    ])
    original = gold_route._VIEWS["monthly_summary"]
    gold_route._VIEWS["monthly_summary"] = lambda _conn: fake_df
    try:
        r = client.get("/gold/monthly_summary", params={"months": "2026-05"})
    finally:
        gold_route._VIEWS["monthly_summary"] = original

    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    assert body["rows"][0]["year_month"] == "2026-05"


# ──────────────────────────────────────────────────────────────────────────
#  /budget
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.budget.budget_manager.load_budgets")
def test_get_budgets(mock_load, client):
    mock_load.return_value = {"Food": 500.0, "Travel": 200.0}
    r = client.get("/budget")
    assert r.status_code == 200
    assert r.json()["budgets"]["Food"] == 500.0


@patch("api.routes.budget.budget_manager.load_budgets")
@patch("api.routes.budget.budget_manager.save_budgets")
def test_update_budgets(mock_save, mock_load, client):
    mock_load.return_value = {"Food": 750.0}
    r = client.put("/budget", json={"budgets": {"Food": 750.0}})
    assert r.status_code == 200
    mock_save.assert_called_once_with(FAKE_USER_ID, {"Food": 750.0})
    assert r.json()["budgets"]["Food"] == 750.0


def test_update_budgets_rejects_unknown_category(client):
    r = client.put("/budget", json={"budgets": {"NotARealCategory": 100.0}})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unknown_category"


@patch("api.routes.budget.transaction_repo.get_monthly_summary")
@patch("api.routes.budget.get_conn")
@patch("api.routes.budget.budget_manager.compute_budget_vs_actual")
def test_budget_actuals(mock_compute, mock_conn, mock_summary, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_summary.return_value = pd.DataFrame()
    mock_compute.return_value = pd.DataFrame([{
        "category": "Food", "budget": 500.0, "actual": 320.0,
        "variance": 180.0, "pct_used": 64.0, "status": "On Track",
    }])
    r = client.get("/budget/actuals", params={"months": "2026-04"})
    assert r.status_code == 200
    assert r.json()[0]["status"] == "On Track"


def test_budget_actuals_requires_months(client):
    r = client.get("/budget/actuals")
    assert r.status_code == 422  # FastAPI validation
