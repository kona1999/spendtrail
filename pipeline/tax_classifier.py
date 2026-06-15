"""
Rule-based tax deduction classifier (I010).

classify_transaction(description, category, amount) →
    {tax_deductible: bool, tax_category: str | None, confidence: float}

Confidence thresholds
---------------------
  >= 0.75  → high   — auto-tag at ingestion (tax_deductible = TRUE)
   0.40–0.75 → medium — surface as suggestion for user review
  < 0.40   → low    — no action

Rules are keyed on (lowercased description, lowercased category).
IRS Schedule reference:
  medical     → Schedule A medical & dental
  charity     → Schedule A charitable contributions
  education   → American Opportunity / Lifetime Learning credits
  business    → Schedule C business expenses
  home_office → Schedule C / Form 8829 home office
  investment  → Schedule A investment advisory fees (pre-TCJA note shown in UI)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd


# ── confidence thresholds ────────────────────────────────────────────────────
HIGH_CONFIDENCE = 0.75   # auto-tag
MIN_SUGGESTION  = 0.40   # surface to user

# ── rules ───────────────────────────────────────────────────────────────────
@dataclass
class _Rule:
    tax_category: str
    keywords: list[str]      # match against description (lowercased)
    category_match: str | None  # match against transaction category
    confidence: float


_RULES: list[_Rule] = [
    # ── Medical (Schedule A) ────────────────────────────────────────────────
    _Rule("medical", ["walgreens", "cvs pharmacy", "rite aid", "duane reade"],
          None, 0.90),
    _Rule("medical", ["hospital", "medical center", "urgent care", "emergency"],
          None, 0.88),
    _Rule("medical", ["clinic", "doctor", "physician", "dentist", "dental",
                       "optometrist", "ophthalmolog", "vision center"],
          None, 0.88),
    _Rule("medical", ["pharmacy", "rx ", " rx", "prescription"],
          None, 0.82),
    _Rule("medical", ["therapist", "therapy", "counseling", "psychiatr",
                       "psychologist"],
          None, 0.72),
    _Rule("medical", [], "medical", 0.85),

    # ── Charitable (Schedule A) ─────────────────────────────────────────────
    _Rule("charity", ["red cross", "salvation army", "united way", "goodwill",
                       "habitat for humanity", "doctors without borders",
                       "planned parenthood", "aclu", "sierra club"],
          None, 0.92),
    _Rule("charity", ["charity", "charitable", "donation", "donate"],
          None, 0.85),
    _Rule("charity", ["foundation", "nonprofit", "non-profit"],
          None, 0.65),
    _Rule("charity", ["church ", " church", "mosque", "temple", "synagogue",
                       "cathedral", "parish"],
          None, 0.62),

    # ── Education ───────────────────────────────────────────────────────────
    _Rule("education", ["tuition", "student loan", "student debt"],
          None, 0.92),
    _Rule("education", ["coursera", "udemy", "edx", "linkedin learning",
                         "pluralsight", "skillshare"],
          None, 0.88),
    _Rule("education", ["university", "college ", " college", " school"],
          None, 0.80),
    _Rule("education", ["textbook", "academic", "education"],
          None, 0.65),
    _Rule("education", [], "education", 0.82),

    # ── Business (Schedule C) ───────────────────────────────────────────────
    _Rule("business", ["office depot", "office max", "officemax", "staples"],
          None, 0.78),
    _Rule("business", ["fedex", "ups store", "usps", "postage"],
          None, 0.68),
    _Rule("business", [], "business", 0.85),

    # ── Home Office (Schedule C / Form 8829) ────────────────────────────────
    _Rule("home_office", ["home office"],
          None, 0.72),
    _Rule("home_office", ["standing desk", "monitor arm", "keyboard", "webcam",
                           "ring light", "ergonomic"],
          None, 0.48),

    # ── Investment fees (pre-TCJA note — suspended 2018-2025) ───────────────
    _Rule("investment", ["brokerage fee", "advisory fee", "management fee",
                          "investment advisory", "financial advisor fee"],
          None, 0.82),
    _Rule("investment", ["fidelity", "vanguard", "schwab", "td ameritrade",
                          "interactive brokers"],
          None, 0.50),
]


def classify_transaction(
    description: str,
    category: str | None,
    amount: float,
) -> dict:
    """
    Return the best matching rule for a single transaction.

    Returns dict with keys:
      tax_deductible: bool   (True only when confidence >= HIGH_CONFIDENCE)
      tax_category:   str | None
      confidence:     float  (0.0 = no match)
    """
    desc_lower = (description or "").lower()
    cat_lower  = (category or "").lower()

    best_cat: str | None = None
    best_conf: float = 0.0

    for rule in _RULES:
        conf = 0.0
        # keyword match
        for kw in rule.keywords:
            if kw in desc_lower:
                conf = rule.confidence
                break
        # category match (only sets conf if rule has a category and no keyword matched)
        if conf == 0.0 and rule.category_match and rule.category_match in cat_lower:
            conf = rule.confidence
        if conf > best_conf:
            best_conf = conf
            best_cat = rule.tax_category

    return {
        "tax_deductible": best_conf >= HIGH_CONFIDENCE,
        "tax_category":   best_cat if best_conf >= MIN_SUGGESTION else None,
        "confidence":     round(best_conf, 3),
    }


def classify_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply classifier to every row of a DataFrame. Sets/overwrites
    `tax_deductible` and `tax_category` columns only for rows where
    confidence >= HIGH_CONFIDENCE. Rows with lower confidence are left
    with the DB default (False / NULL).

    Returns the modified DataFrame (copy).
    """
    if df.empty:
        return df

    out = df.copy()
    if "tax_deductible" not in out.columns:
        out["tax_deductible"] = False
    if "tax_category" not in out.columns:
        out["tax_category"] = None

    for idx, row in out.iterrows():
        result = classify_transaction(
            description=str(row.get("description", "") or ""),
            category=str(row.get("category", "") or ""),
            amount=float(row.get("amount", 0) or 0),
        )
        if result["tax_deductible"]:
            out.at[idx, "tax_deductible"] = True
            out.at[idx, "tax_category"]   = result["tax_category"]

    return out


def suggest_for_transactions(rows: list[dict]) -> list[dict]:
    """
    Given a list of transaction dicts (from the DB), return those that the
    classifier rates as medium-to-high confidence (MIN_SUGGESTION ≤ conf < 1.0)
    and that are NOT already tagged (tax_deductible == False).

    Each output dict adds `suggested_category` and `confidence` fields.
    """
    suggestions = []
    for row in rows:
        if row.get("tax_deductible"):
            continue
        result = classify_transaction(
            description=row.get("description", ""),
            category=row.get("category"),
            amount=row.get("amount", 0),
        )
        if result["confidence"] >= MIN_SUGGESTION:
            suggestions.append({
                **row,
                "suggested_category": result["tax_category"],
                "confidence":         result["confidence"],
            })
    return sorted(suggestions, key=lambda x: x["confidence"], reverse=True)
