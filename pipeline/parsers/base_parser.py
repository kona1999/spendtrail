"""
Base parser — all bank parsers inherit from this.
Defines the standard output schema every parser must return.
"""

from abc import ABC, abstractmethod
import pandas as pd


# Standard schema every parser must produce
STANDARD_COLUMNS = [
    "date",           # Transaction date (YYYY-MM-DD)
    "description",    # Raw merchant/description text
    "amount",         # Float, positive = debit/spend, negative = credit/refund
    "transaction_type",  # 'debit' or 'credit'
    "currency",       # e.g. 'USD', 'INR'
    "bank",           # Bank key e.g. 'amex'
    "source_file",    # Original PDF filename
]

# Keys returned by parse_summary()
SUMMARY_KEYS = [
    "credit_limit",       # Total credit line (float | None)
    "statement_balance",  # Amount owed this statement (float | None)
    "min_payment",        # Minimum payment due (float | None)
    "payment_due_date",   # datetime.date | None
    "available_credit",   # credit_limit - balance (float | None)
]


class BaseParser(ABC):
    """Abstract base class for all bank statement parsers."""

    @abstractmethod
    def parse(self, pdf_path: str) -> pd.DataFrame:
        """
        Parse a PDF bank statement and return a DataFrame
        conforming to STANDARD_COLUMNS schema.
        """
        pass

    def parse_summary(self, pdf_path: str) -> dict:
        """
        Extract account-level summary data from the PDF (first 1-2 pages).

        Returns a dict with a subset of SUMMARY_KEYS; missing fields are None.
        Default implementation returns all-None — override in subclasses that
        support summary extraction.
        """
        return {k: None for k in SUMMARY_KEYS}

    def validate(self, df: pd.DataFrame) -> pd.DataFrame:
        """Ensure output conforms to standard schema."""
        for col in STANDARD_COLUMNS:
            if col not in df.columns:
                raise ValueError(
                    f"Parser output is missing required column: '{col}'. "
                    f"Required: {STANDARD_COLUMNS}"
                )
        # Enforce types
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
        df = df.dropna(subset=["date", "amount"])
        return df[STANDARD_COLUMNS]
