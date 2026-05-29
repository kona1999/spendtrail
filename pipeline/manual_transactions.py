"""
SpendTrail — Manual Transaction Store.

Handles cash/manual income and expense entries backed by PostgreSQL.
"""

import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from database.connection import get_conn
from database.repos import transaction_repo

INCOME_CATEGORIES = [
    "Salary",
    "Freelance",
    "Business",
    "Rental Income",
    "Investment Returns",
    "Gift",
    "Other Income",
]

EXPENSE_CATEGORIES = [
    "Food",
    "Groceries",
    "Travel",
    "Shopping",
    "Entertainment",
    "Health",
    "Utilities",
    "Finance",
    "Laundry",
    "Misc",
]

PAYMENT_MODES = ["Cash", "UPI", "Bank Transfer", "Net Banking", "Other"]

SCHEMA = ["id", "date", "description", "amount", "category",
          "transaction_type", "payment_mode", "created_at"]


def load_manual(user_id: str) -> pd.DataFrame:
    with get_conn(user_id) as conn:
        df = transaction_repo.get_manual_transactions(conn, user_id)
    if df.empty:
        return pd.DataFrame(columns=SCHEMA)
    for col in SCHEMA:
        if col not in df.columns:
            df[col] = ""
    return df[SCHEMA]


def add_transaction(
    user_id: str,
    date: datetime,
    description: str,
    amount: float,
    category: str,
    transaction_type: str,   # "income" | "expense"
    payment_mode: str = "Cash",
) -> dict:
    """Append one manual transaction and return the new row as a dict."""
    row = {
        "id":               str(uuid.uuid4()),
        "date":             pd.Timestamp(date),
        "description":      description.strip(),
        "amount":           float(amount),
        "category":         category,
        "transaction_type": transaction_type,
        "payment_mode":     payment_mode,
        "created_at":       datetime.now().isoformat(),
    }
    with get_conn(user_id) as conn:
        transaction_repo.insert_manual(conn, user_id, row)
        transaction_repo.refresh_views(conn)
    return row


def delete_transaction(user_id: str, txn_id: str) -> bool:
    with get_conn(user_id) as conn:
        deleted = transaction_repo.delete_transaction(conn, user_id, txn_id)
        if deleted:
            transaction_repo.refresh_views(conn)
    return deleted


def get_manual_expenses(user_id: str) -> pd.DataFrame:
    """Return only expense rows, shaped like Silver transactions."""
    df = load_manual(user_id)
    if df.empty:
        return pd.DataFrame()
    exp = df[df["transaction_type"] == "expense"].copy()
    if exp.empty:
        return pd.DataFrame()
    exp = exp.rename(columns={"payment_mode": "source"})
    exp["transaction_type"] = "debit"
    exp["source"] = "manual"
    exp["year"]       = pd.to_datetime(exp["date"]).dt.year
    exp["month"]      = pd.to_datetime(exp["date"]).dt.month
    exp["month_name"] = pd.to_datetime(exp["date"]).dt.strftime("%B")
    exp["week"]       = pd.to_datetime(exp["date"]).dt.isocalendar().week.astype(int)
    exp["year_month"] = pd.to_datetime(exp["date"]).dt.to_period("M").astype(str)
    return exp


def get_manual_income(user_id: str) -> pd.DataFrame:
    """Return only income rows with derived date columns."""
    df = load_manual(user_id)
    if df.empty:
        return pd.DataFrame()
    inc = df[df["transaction_type"] == "income"].copy()
    if inc.empty:
        return pd.DataFrame()
    inc["year_month"] = pd.to_datetime(inc["date"]).dt.to_period("M").astype(str)
    inc["year"]       = pd.to_datetime(inc["date"]).dt.year
    inc["month"]      = pd.to_datetime(inc["date"]).dt.month
    return inc
