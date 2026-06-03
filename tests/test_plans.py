"""
Tests for the freemium plan tiers (T037).

Unit tests for core.plans + plan-aware AI cap, and API tests (mocked DB) for
/plan, /plans, the exports Pro-gate, and the ingest upload cap.
"""

import io
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from core import plans
from database.repos import ai_usage_repo

FAKE_USER = "user-plan"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


# ──────────────────────────────────────────────────────────────────────────
#  core.plans
# ──────────────────────────────────────────────────────────────────────────
def test_is_pro():
    assert plans.is_pro("pro") is True
    assert plans.is_pro("free") is False
    assert plans.is_pro(None) is False


def test_normalize_unknown_defaults_free():
    assert plans.normalize("enterprise") == "free"
    assert plans.normalize(None) == "free"
    assert plans.normalize("pro") == "pro"


def test_uploads_per_month(monkeypatch):
    monkeypatch.delenv("PLAN_FREE_UPLOADS", raising=False)
    assert plans.uploads_per_month("free") == 3
    assert plans.uploads_per_month("pro") == plans.UNLIMITED


def test_uploads_env_override(monkeypatch):
    monkeypatch.setenv("PLAN_FREE_UPLOADS", "10")
    assert plans.uploads_per_month("free") == 10


def test_ai_token_cap_free_vs_pro(monkeypatch):
    monkeypatch.delenv("AI_FREE_TOKEN_CAP", raising=False)
    monkeypatch.delenv("AI_MONTHLY_TOKEN_CAP", raising=False)
    assert plans.ai_token_cap("free") == 20_000
    assert plans.ai_token_cap("pro") == 500_000
    assert plans.ai_token_cap("pro") > plans.ai_token_cap("free")


def test_exports_enabled():
    assert plans.exports_enabled("pro") is True
    assert plans.exports_enabled("free") is False


def test_public_catalog_shape():
    cat = plans.public_catalog()
    ids = {p["id"] for p in cat}
    assert ids == {"free", "pro"}
    pro = next(p for p in cat if p["id"] == "pro")
    assert pro["price_monthly"] == 5
    assert pro["price_yearly"] == 48
    free = next(p for p in cat if p["id"] == "free")
    assert free["price_monthly"] == 0


def test_plan_limits_free():
    lim = plans.plan_limits("free")
    assert lim["exports"] is False
    assert lim["unlimited_uploads"] is False
    assert lim["uploads_per_month"] == plans.uploads_per_month("free")


# ──────────────────────────────────────────────────────────────────────────
#  plan-aware AI cap
# ──────────────────────────────────────────────────────────────────────────
def test_monthly_token_cap_plan_aware(monkeypatch):
    monkeypatch.delenv("AI_FREE_TOKEN_CAP", raising=False)
    monkeypatch.delenv("AI_MONTHLY_TOKEN_CAP", raising=False)
    assert ai_usage_repo.monthly_token_cap("free") == 20_000
    assert ai_usage_repo.monthly_token_cap("pro") == 500_000
    # No plan -> global/back-compat default.
    assert ai_usage_repo.monthly_token_cap() == 500_000


# ──────────────────────────────────────────────────────────────────────────
#  GET /plans (public) and GET /plan (auth)
# ──────────────────────────────────────────────────────────────────────────
def test_plans_public_no_auth():
    r = TestClient(app).get("/plans")
    assert r.status_code == 200
    assert {p["id"] for p in r.json()["plans"]} == {"free", "pro"}


@patch("api.routes.plan.ai_usage_repo.monthly_usage")
@patch("api.routes.plan.upload_repo.count_uploads_this_month", return_value=2)
@patch("api.routes.plan.user_repo.get_plan", return_value="free")
@patch("api.routes.plan.get_conn")
def test_get_plan(mock_conn, mock_plan, mock_uploads, mock_ai, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_ai.return_value = {"total_tokens": 1234}
    r = client.get("/plan")
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] == "free"
    assert body["usage"]["uploads_this_month"] == 2
    assert body["usage"]["ai_tokens_this_month"] == 1234
    assert body["limits"]["exports"] is False


def test_plan_requires_auth():
    assert TestClient(app).get("/plan").status_code == 401


# ──────────────────────────────────────────────────────────────────────────
#  Exports Pro-gate
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.exports.user_repo.get_plan", return_value="free")
@patch("api.routes.exports.get_conn")
def test_exports_blocked_for_free(mock_conn, mock_plan, client):
    mock_conn.return_value.__enter__.return_value = object()
    r = client.get("/exports/transactions.xlsx")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "upgrade_required"


@patch("api.routes.exports.exporter_lib.excel_filename", return_value="x.xlsx")
@patch("api.routes.exports.exporter_lib.build_excel_workbook", return_value=b"xlsxbytes")
@patch("api.routes.exports.user_repo.get_plan", return_value="pro")
@patch("api.routes.exports.get_conn")
def test_exports_allowed_for_pro(mock_conn, mock_plan, mock_build, mock_name, client):
    mock_conn.return_value.__enter__.return_value = object()
    r = client.get("/exports/transactions.xlsx")
    assert r.status_code == 200
    assert r.content == b"xlsxbytes"


# ──────────────────────────────────────────────────────────────────────────
#  Ingest upload cap
# ──────────────────────────────────────────────────────────────────────────
def _pdf():
    return {"file": ("s.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")}


@patch("api.routes.ingest.upload_repo.count_uploads_this_month", return_value=3)
@patch("api.routes.ingest.user_repo.get_plan", return_value="free")
@patch("api.routes.ingest.get_conn")
@patch("api.routes.ingest.orchestrator.run_pipeline")
def test_ingest_blocked_at_free_limit(mock_run, mock_conn, mock_plan, mock_count, client):
    mock_conn.return_value.__enter__.return_value = object()
    r = client.post("/ingest", files=_pdf())
    assert r.status_code == 402
    assert r.json()["error"]["code"] == "upgrade_required"
    mock_run.assert_not_called()


@patch("api.routes.ingest.upload_repo.count_uploads_this_month", return_value=999)
@patch("api.routes.ingest.user_repo.get_plan", return_value="pro")
@patch("api.routes.ingest.get_conn")
@patch("api.routes.ingest.orchestrator.run_pipeline")
def test_ingest_unlimited_for_pro(mock_run, mock_conn, mock_plan, mock_count, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_run.return_value = {"bank": "amex", "statement_month": "2026-05",
                             "transactions_count": 1, "gold_files": []}
    r = client.post("/ingest", files=_pdf())
    assert r.status_code == 200
    mock_run.assert_called_once()
