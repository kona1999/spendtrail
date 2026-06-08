"""
Apple Card CSV Parser.

Apple Card does not provide downloadable PDF statements. Instead, export
transactions as a CSV from the Wallet app:
  Wallet → Apple Card → Transactions in <Year> → share icon (↑) → Export Transactions

The exported CSV has these columns:
  Transaction Date, Clearing Date, Description, Merchant, Category, Type, Amount (USD)

  - Type "Debit"  → a charge (positive spend)
  - Type "Credit" → a refund or payment (excluded — payments aren't spend)
  - Amount is always a positive number; direction comes from Type.

Apple's categories are mapped to SpendTrail's canonical categories where possible.
"""

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS

logger = logging.getLogger(__name__)

# Map Apple Card's built-in categories → SpendTrail canonical categories
_APPLE_CATEGORY_MAP: dict[str, str] = {
    "food and drinks":       "Food",
    "restaurants":           "Food",
    "groceries":             "Groceries",
    "shopping":              "Shopping",
    "entertainment":         "Entertainment",
    "health":                "Health",
    "fitness":               "Health",
    "transportation":        "Travel",
    "travel":                "Travel",
    "utilities":             "Utilities",
    "bills & utilities":     "Utilities",
    "home":                  "Misc",
    "services":              "Misc",
    "education":             "Misc",
    "other":                 "Misc",
}

# Apple Card CSV required header columns (lowercase for matching)
APPLE_CARD_HEADERS = {"transaction date", "clearing date", "description", "merchant", "category", "type", "amount (usd)"}


def is_apple_card_csv(file_path: str) -> bool:
    """Return True if the file looks like an Apple Card CSV export."""
    try:
        df = pd.read_csv(file_path, nrows=1)
        cols = {c.strip().lower() for c in df.columns}
        return APPLE_CARD_HEADERS.issubset(cols)
    except Exception:
        return False


class AppleCardParser(BaseParser):
    """Parser for Apple Card CSV transaction exports."""

    BANK_KEY = "apple_card"

    def parse(self, pdf_path: str) -> pd.DataFrame:
        """
        Parse an Apple Card CSV export. The `pdf_path` argument is the file
        path — it will be a .csv file despite the parameter name (shared interface).
        """
        logger.info(f"AppleCardParser: parsing {pdf_path}")
        source_file = Path(pdf_path).name

        try:
            raw = pd.read_csv(pdf_path)
        except Exception as e:
            logger.error(f"AppleCardParser: failed to read CSV — {e}")
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        # Normalise column names
        raw.columns = [c.strip() for c in raw.columns]

        rows = []
        for _, row in raw.iterrows():
            txn_type = str(row.get("Type", "")).strip().lower()

            # Skip payments/credits — they're not spending
            if txn_type != "debit":
                continue

            # Parse date
            date_raw = str(row.get("Transaction Date", "")).strip()
            try:
                txn_date = datetime.strptime(date_raw, "%m/%d/%Y").date()
            except ValueError:
                logger.debug(f"Skipping unparseable date: {date_raw!r}")
                continue

            # Amount — always positive in Apple's CSV, debit = spend
            try:
                amount = abs(float(str(row.get("Amount (USD)", 0)).replace(",", "")))
            except (ValueError, TypeError):
                continue
            if amount <= 0:
                continue

            description = str(row.get("Merchant") or row.get("Description") or "").strip()
            apple_cat   = str(row.get("Category", "")).strip().lower()
            category    = _APPLE_CATEGORY_MAP.get(apple_cat, "Misc")

            rows.append({
                "date":             txn_date,
                "description":      description or "Apple Card transaction",
                "amount":           round(amount, 2),
                "transaction_type": "debit",
                "category":         category,
                "source_file":      source_file,
            })

        df = pd.DataFrame(rows)
        if df.empty:
            logger.warning("AppleCardParser: no debit transactions found in CSV")
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        logger.info(f"AppleCardParser: parsed {len(df)} transactions")
        return self.validate(df)

    def parse_summary(self, pdf_path: str) -> dict:
        """Apple Card CSV has no credit limit / balance info."""
        return {k: None for k in ["credit_limit", "statement_balance",
                                   "min_payment", "payment_due_date", "available_credit"]}
