"""
Capital One Credit Card Statement Parser.

Capital One statements use a standard credit-card layout:
  - Transactions table: Date | Description | Amount
  - Summary box on page 1: Statement Balance, Minimum Payment, Due Date,
    Credit Limit, Available Credit

Transaction parsing is delegated to ConfigurableParser (same logic as
Discover / Chase). Summary extraction uses Capital One's specific field labels.
"""

import re
import logging
import pdfplumber
import pandas as pd
from pathlib import Path

from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS, SUMMARY_KEYS
from pipeline.parsers.configurable_parser import ConfigurableParser

logger = logging.getLogger(__name__)

# Capital One transaction-parser config (passed to ConfigurableParser)
_CAPO_CFG = {
    "currency": "USD",
    "credit_keywords": [
        "PAYMENT THANK YOU",
        "PAYMENT - THANK YOU",
        "AUTOPAY PAYMENT",
        "AUTO PAY",
        "REFUND",
        "CREDIT ADJUSTMENT",
        "REVERSAL",
        "CREDIT",
    ],
    "paren_is_credit": True,
    "trailing_cr_dr": False,
    "skip_keywords": [
        "PREVIOUS BALANCE",
        "NEW BALANCE",
        "STATEMENT BALANCE",
        "MINIMUM PAYMENT",
        "PAYMENT DUE",
        "AVAILABLE CREDIT",
        "CREDIT LIMIT",
        "TOTAL FEES",
        "TOTAL INTEREST",
        "ACCOUNT SUMMARY",
        "REWARDS SUMMARY",
        "INTEREST CHARGE",
        "ANNUAL PERCENTAGE RATE",
        "DAILY PERIODIC RATE",
    ],
}

# Capital One uses slightly different label wording on some statement versions.
# [\s:=$]+ handles both "New Balance: $x" and "New Balance = $x" and
# "NewBalance $x" (no separator besides a space) — all observed in the wild.
_RE_STMT_BAL = re.compile(
    r'(?:new\s*balance|statement\s*balance|total\s*new\s*balance|'
    r'balance\s*due|total\s*balance)[\s:=$]+([\d,]+\.?\d*)',
    re.I,
)
_RE_MIN_PMT = re.compile(
    r'(?:minimum\s*payment\s*due|minimum\s*due|min\s*payment\s*due|'
    r'minimum\s*amount\s*due)[\s:=$]+([\d,]+\.?\d*)',
    re.I,
)
_RE_DUE_DATE = re.compile(
    r'payment\s*due\s*(?:date|by)?[\s:=]*'
    r'(\w+\s+\d{1,2},?\s+\d{4}|\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})',
    re.I,
)
_RE_CR_LIMIT = re.compile(
    r'(?:credit\s*limit|total\s*credit\s*line|credit\s*line(?!\s*available))'
    r'[\s:=$]+([\d,]+\.?\d*)',
    re.I,
)
_RE_AVAIL_CR = re.compile(
    r'(?:available\s*credit|credit\s*(?:line\s*)?available)[\s:=$]+([\d,]+\.?\d*)',
    re.I,
)


class CapitalOneParser(BaseParser):
    """Parser for Capital One credit card PDF statements."""

    BANK_KEY = "capital_one"

    def __init__(self):
        self._tx_parser = ConfigurableParser(bank_key="capital_one", config=_CAPO_CFG)

    def parse(self, pdf_path: str) -> pd.DataFrame:
        """Delegate transaction extraction to ConfigurableParser."""
        logger.info(f"CapitalOneParser: parsing {pdf_path}")
        return self._tx_parser.parse(pdf_path)

    def validate(self, df: pd.DataFrame) -> pd.DataFrame:
        return self._tx_parser.validate(df)

    # ------------------------------------------------------------------ #
    #  Account summary extraction                                          #
    # ------------------------------------------------------------------ #

    def parse_summary(self, pdf_path: str) -> dict:
        """Extract credit card account summary from Capital One statement."""
        result = {k: None for k in SUMMARY_KEYS}
        try:
            with pdfplumber.open(pdf_path) as pdf:
                text = "\n".join(
                    page.extract_text() or ""
                    for page in pdf.pages[:2]
                )

            def _amt(pattern) -> float | None:
                m = pattern.search(text)
                return float(m.group(1).replace(",", "")) if m else None

            result["statement_balance"] = _amt(_RE_STMT_BAL)
            result["min_payment"]       = _amt(_RE_MIN_PMT)
            result["credit_limit"]      = _amt(_RE_CR_LIMIT)
            result["available_credit"]  = _amt(_RE_AVAIL_CR)

            m = _RE_DUE_DATE.search(text)
            if m:
                result["payment_due_date"] = pd.to_datetime(
                    m.group(1), dayfirst=False, errors="coerce"
                ).date()

        except Exception as e:
            logger.debug(f"CapitalOneParser.parse_summary: {e}")

        return result
