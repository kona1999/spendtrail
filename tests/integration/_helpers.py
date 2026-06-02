"""Helpers for building Silver-shaped DataFrames in integration tests."""

import pandas as pd


def build_silver(rows: list[dict]) -> pd.DataFrame:
    """
    Build a Silver DataFrame from compact dicts.

    Each row: {date, description, amount, kind: "expense"|"income", category?}.
    insert_silver_batch derives year/month/week/year_month from the date.
    """
    recs = []
    for r in rows:
        is_income = r.get("kind") == "income"
        recs.append({
            "date": r["date"],
            "description": r["description"],
            "amount": r["amount"],
            "transaction_type": "credit" if is_income else "debit",
            "category": r.get("category", "Misc"),
            "sub_category": r.get("sub_category"),
            "category_type": "income" if is_income else "expense",
            "source": "bank",
        })
    return pd.DataFrame(recs)
