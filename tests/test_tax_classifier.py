"""
Tests for pipeline/tax_classifier.py (I010).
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
from pipeline.tax_classifier import (
    HIGH_CONFIDENCE,
    MIN_SUGGESTION,
    classify_dataframe,
    classify_transaction,
    suggest_for_transactions,
)

FAKE_USER = "user-tax-classifier"


# ── classify_transaction ─────────────────────────────────────────────────────

def test_walgreens_is_medical_high_confidence():
    r = classify_transaction("WALGREENS #1234", "Shopping", 45.00)
    assert r["tax_category"] == "medical"
    assert r["confidence"] >= HIGH_CONFIDENCE
    assert r["tax_deductible"] is True


def test_cvs_pharmacy_is_medical():
    r = classify_transaction("CVS PHARMACY #9876", None, 22.50)
    assert r["tax_category"] == "medical"
    assert r["tax_deductible"] is True


def test_hospital_is_medical_high():
    r = classify_transaction("CITY GENERAL HOSPITAL", None, 350.00)
    assert r["tax_category"] == "medical"
    assert r["tax_deductible"] is True


def test_red_cross_is_charity_high():
    r = classify_transaction("AMERICAN RED CROSS DONATION", None, 50.00)
    assert r["tax_category"] == "charity"
    assert r["tax_deductible"] is True


def test_goodwill_is_charity():
    r = classify_transaction("GOODWILL STORE", None, 30.00)
    assert r["tax_category"] == "charity"
    assert r["tax_deductible"] is True


def test_foundation_is_charity_medium():
    r = classify_transaction("ACME FOUNDATION GIFT", None, 100.00)
    assert r["tax_category"] == "charity"
    assert r["confidence"] >= MIN_SUGGESTION
    assert r["tax_deductible"] is False  # medium confidence only


def test_tuition_is_education_high():
    r = classify_transaction("SPRING TUITION PAYMENT", "Education", 5000.00)
    assert r["tax_category"] == "education"
    assert r["tax_deductible"] is True


def test_coursera_is_education_high():
    r = classify_transaction("COURSERA SUBSCRIPTION", None, 49.00)
    assert r["tax_category"] == "education"
    assert r["tax_deductible"] is True


def test_business_category_auto_tag():
    r = classify_transaction("ACME CORP INVOICE", "Business", 200.00)
    assert r["tax_category"] == "business"
    assert r["tax_deductible"] is True


def test_fedex_is_business_medium():
    r = classify_transaction("FEDEX SHIPMENT", None, 15.00)
    assert r["tax_category"] == "business"
    assert r["confidence"] >= MIN_SUGGESTION


def test_home_office_keyword_medium():
    r = classify_transaction("STANDING DESK FROM AMAZON", None, 400.00)
    assert r["tax_category"] == "home_office"
    assert r["confidence"] < HIGH_CONFIDENCE  # medium — not auto-tagged


def test_grocery_store_no_match():
    r = classify_transaction("WHOLE FOODS MARKET", "Food", 120.00)
    assert r["tax_deductible"] is False
    assert r["confidence"] == 0.0
    assert r["tax_category"] is None


def test_restaurant_no_match():
    r = classify_transaction("MCDONALDS #123", "Food & Dining", 8.50)
    assert r["tax_deductible"] is False
    assert r["confidence"] == 0.0


def test_empty_description_no_match():
    r = classify_transaction("", None, 0.0)
    assert r["tax_deductible"] is False
    assert r["confidence"] == 0.0


# ── classify_dataframe ───────────────────────────────────────────────────────

def test_classify_dataframe_sets_columns():
    df = pd.DataFrame([
        {"description": "WALGREENS #1234", "category": "Shopping", "amount": 45.0},
        {"description": "MCDONALDS",        "category": "Food",     "amount": 8.5},
    ])
    out = classify_dataframe(df)
    assert "tax_deductible" in out.columns
    assert "tax_category" in out.columns
    assert out.loc[0, "tax_deductible"] == True  # noqa: E712 (numpy.bool_)
    assert out.loc[0, "tax_category"] == "medical"
    assert out.loc[1, "tax_deductible"] == False  # noqa: E712
    assert out.loc[1, "tax_category"] is None


def test_classify_dataframe_empty_is_noop():
    df = pd.DataFrame(columns=["description", "category", "amount"])
    out = classify_dataframe(df)
    assert out.empty


def test_classify_dataframe_does_not_modify_original():
    df = pd.DataFrame([{"description": "WALGREENS", "category": None, "amount": 10.0}])
    _ = classify_dataframe(df)
    assert "tax_deductible" not in df.columns


# ── suggest_for_transactions ─────────────────────────────────────────────────

def test_suggest_skips_already_tagged():
    rows = [
        {"id": "1", "description": "WALGREENS", "category": None,
         "amount": 50.0, "tax_deductible": True, "tax_category": "medical"},
    ]
    assert suggest_for_transactions(rows) == []


def test_suggest_returns_medium_confidence():
    rows = [
        {"id": "2", "description": "FOUNDATION GIFT", "category": None,
         "amount": 100.0, "tax_deductible": False, "tax_category": None},
    ]
    suggestions = suggest_for_transactions(rows)
    assert len(suggestions) == 1
    assert suggestions[0]["suggested_category"] == "charity"
    assert suggestions[0]["confidence"] >= MIN_SUGGESTION


def test_suggest_excludes_low_confidence():
    rows = [
        {"id": "3", "description": "RANDOM GROCERY", "category": "Food",
         "amount": 80.0, "tax_deductible": False, "tax_category": None},
    ]
    assert suggest_for_transactions(rows) == []


def test_suggest_sorted_by_confidence_desc():
    rows = [
        {"id": "a", "description": "FOUNDATION GIFT",        "category": None,   "amount": 100.0, "tax_deductible": False, "tax_category": None},
        {"id": "b", "description": "RED CROSS DONATION",     "category": None,   "amount": 50.0,  "tax_deductible": False, "tax_category": None},
    ]
    suggestions = suggest_for_transactions(rows)
    assert len(suggestions) == 2
    assert suggestions[0]["confidence"] >= suggestions[1]["confidence"]


# ── GET /tax/suggestions endpoint ────────────────────────────────────────────

@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@patch("api.routes.tax.get_conn")
@patch("api.routes.tax.tax_repo.list_untagged_transactions")
@patch("api.routes.tax.suggest_for_transactions")
def test_suggestions_endpoint(mock_suggest, mock_list, mock_conn, client):
    mock_conn.return_value.__enter__ = lambda s: MagicMock()
    mock_conn.return_value.__exit__ = MagicMock(return_value=False)
    mock_list.return_value = []
    mock_suggest.return_value = [
        {"id": "x", "date": "2026-01-05", "description": "WALGREENS",
         "amount": 45.0, "category": None, "suggested_category": "medical",
         "confidence": 0.90, "tax_deductible": False, "tax_category": None},
    ]
    r = client.get("/tax/suggestions")
    assert r.status_code == 200
    body = r.json()
    assert "suggestions" in body
    assert body["suggestions"][0]["suggested_category"] == "medical"


def test_suggestions_endpoint_requires_auth():
    plain = TestClient(app)
    r = plain.get("/tax/suggestions")
    assert r.status_code == 401
