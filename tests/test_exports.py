"""
Tests for pipeline/exporter.py and the /exports endpoints (T020).

We stub the data loader so the tests are deterministic and do not depend
on real DB content. The Excel test loads the bytes with openpyxl to
verify the sheets are real. The PDF test verifies the magic bytes only —
parsing reportlab output is heavyweight and not worth it for a smoke check.
"""

import io
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app
from api.routes.exports import require_pro
from pipeline import exporter


FAKE_USER = "user-exports"


def _fake_data():
    return {
        "transactions": pd.DataFrame([
            {"date": "2026-05-01", "description": "Coffee", "amount": 5.50,
             "transaction_type": "debit", "year_month": "2026-05", "category": "Food"},
            {"date": "2026-05-02", "description": "Salary", "amount": 5000.00,
             "transaction_type": "credit", "year_month": "2026-05", "category": "Income"},
        ]),
        "monthly_summary": pd.DataFrame([
            {"year_month": "2026-05", "category": "Food",
             "sub_category": "", "total_spend": 5.50},
        ]),
        "category_totals": pd.DataFrame([
            {"category": "Food", "total_spend": 5.50},
        ]),
        "monthly_totals": pd.DataFrame([
            {"year_month": "2026-05", "debit": 5.50, "credit": 5000.00, "income": 5000.00},
        ]),
        "budget_vs_actual": pd.DataFrame([
            {"category": "Food", "budget": 500.0, "actual": 5.50,
             "variance": 494.5, "pct_used": 1.1, "status": "On Track"},
        ]),
    }


# ──────────────────────────────────────────────────────────────────────────
#  Filename helpers
# ──────────────────────────────────────────────────────────────────────────
def test_excel_filename_includes_period_and_date():
    name = exporter.excel_filename(FAKE_USER, months=["2026-05"])
    assert name.startswith("spendtrail_2026-05_")
    assert name.endswith(".xlsx")


def test_excel_filename_all_time():
    name = exporter.excel_filename(FAKE_USER, months=None)
    assert "All_time" in name and name.endswith(".xlsx")


def test_pdf_filename_includes_period_range():
    name = exporter.pdf_filename(FAKE_USER, months=["2026-04", "2026-05"])
    assert name.startswith("spendtrail_report_2026-04_to_2026-05_")
    assert name.endswith(".pdf")


# ──────────────────────────────────────────────────────────────────────────
#  Excel builder
# ──────────────────────────────────────────────────────────────────────────
@patch("pipeline.exporter._load_export_data")
def test_excel_workbook_has_expected_sheets(mock_load):
    mock_load.return_value = _fake_data()
    payload = exporter.build_excel_workbook(FAKE_USER, months=["2026-05"])
    assert isinstance(payload, bytes)
    assert len(payload) > 100  # not empty

    wb = load_workbook(io.BytesIO(payload), read_only=True)
    assert set(wb.sheetnames) == {
        "Transactions", "Monthly Summary", "Category Totals", "Budget vs Actual",
    }
    # The Transactions sheet should have the header + 2 rows from our fake data
    ws = wb["Transactions"]
    assert ws.max_row == 3   # 1 header + 2 data rows


@patch("pipeline.exporter._load_export_data")
def test_excel_works_with_empty_data(mock_load):
    """Empty inputs must still produce a valid workbook with all 4 sheets."""
    mock_load.return_value = {
        "transactions":      pd.DataFrame(columns=["date", "amount"]),
        "monthly_summary":   pd.DataFrame(columns=["year_month", "category", "total_spend"]),
        "category_totals":   pd.DataFrame(columns=["category", "total_spend"]),
        "monthly_totals":    pd.DataFrame(columns=["year_month", "debit", "credit", "income"]),
        "budget_vs_actual":  pd.DataFrame(columns=["category", "budget", "actual",
                                                   "variance", "pct_used", "status"]),
    }
    payload = exporter.build_excel_workbook(FAKE_USER, months=None)
    wb = load_workbook(io.BytesIO(payload), read_only=True)
    assert "Transactions" in wb.sheetnames


# ──────────────────────────────────────────────────────────────────────────
#  PDF builder
# ──────────────────────────────────────────────────────────────────────────
@patch("pipeline.exporter._load_export_data")
def test_pdf_starts_with_magic_bytes(mock_load):
    mock_load.return_value = _fake_data()
    payload = exporter.build_pdf_report(FAKE_USER, months=["2026-05"])
    assert isinstance(payload, bytes)
    assert payload.startswith(b"%PDF-")          # valid PDF header
    assert b"%%EOF" in payload[-1024:]            # ends with EOF marker
    assert len(payload) > 1000                    # at least a kilobyte


@patch("pipeline.exporter._load_export_data")
def test_pdf_handles_empty_data(mock_load):
    mock_load.return_value = {
        "transactions":      pd.DataFrame(),
        "monthly_summary":   pd.DataFrame(),
        "category_totals":   pd.DataFrame(),
        "monthly_totals":    pd.DataFrame(),
        "budget_vs_actual":  pd.DataFrame(),
    }
    payload = exporter.build_pdf_report(FAKE_USER, months=None)
    assert payload.startswith(b"%PDF-")


# ──────────────────────────────────────────────────────────────────────────
#  /exports endpoints
# ──────────────────────────────────────────────────────────────────────────
@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    # Bypass the Pro-gate here — gating is covered in test_plans.py.
    app.dependency_overrides[require_pro] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.exports.exporter_lib.build_excel_workbook")
def test_excel_endpoint_returns_xlsx(mock_build, client):
    mock_build.return_value = b"\x50\x4b\x03\x04 fake xlsx bytes"   # zip magic
    r = client.get("/exports/transactions.xlsx?months=2026-05")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in r.headers["content-disposition"]
    assert r.content == b"\x50\x4b\x03\x04 fake xlsx bytes"
    mock_build.assert_called_once_with(FAKE_USER, months=["2026-05"])


@patch("api.routes.exports.exporter_lib.build_pdf_report")
def test_pdf_endpoint_returns_pdf(mock_build, client):
    mock_build.return_value = b"%PDF-1.4 fake pdf"
    r = client.get("/exports/summary.pdf?currency=%E2%82%B9")  # ₹ url-encoded
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers["content-disposition"]
    # Currency arg should reach the builder
    assert mock_build.call_args.kwargs["currency_symbol"] == "₹"


@patch("api.routes.exports.exporter_lib.build_excel_workbook")
def test_excel_endpoint_all_time(mock_build, client):
    mock_build.return_value = b"xlsx"
    r = client.get("/exports/transactions.xlsx")
    assert r.status_code == 200
    assert mock_build.call_args.kwargs["months"] is None


def test_exports_require_auth():
    plain = TestClient(app)
    assert plain.get("/exports/transactions.xlsx").status_code == 401
    assert plain.get("/exports/summary.pdf").status_code == 401
