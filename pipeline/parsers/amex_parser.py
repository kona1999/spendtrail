"""
American Express Credit Card Statement Parser.

Amex PDF statements typically have a transaction table with columns:
  Date | Description | Amount

This parser handles both US and India Amex statement formats.
"""

import re
import logging
from datetime import date
import pdfplumber
import pandas as pd
from pathlib import Path
from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS, SUMMARY_KEYS

logger = logging.getLogger(__name__)


class AmexParser(BaseParser):
    """Parser for American Express credit card PDF statements."""

    BANK_KEY = "amex"
    CURRENCY_PATTERN = re.compile(r"[\$₹€£]")

    def parse(self, pdf_path: str) -> pd.DataFrame:
        logger.info(f"AmexParser: parsing {pdf_path}")
        source_file = Path(pdf_path).name
        all_transactions = []

        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages):
                rows = self._extract_from_page(page, source_file)
                all_transactions.extend(rows)
                logger.debug(
                    f"  Page {page_num + 1}: extracted {len(rows)} transactions"
                )

        if not all_transactions:
            logger.warning("AmexParser: No transactions found — check PDF layout.")
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        df = pd.DataFrame(all_transactions)
        df = self.validate(df)
        logger.info(f"AmexParser: total {len(df)} transactions parsed.")
        return df

    # ------------------------------------------------------------------ #
    #  ACCOUNT SUMMARY EXTRACTION                                          #
    # ------------------------------------------------------------------ #

    # Patterns for the account summary box that Amex prints on page 1.
    _RE_NEW_BAL   = re.compile(r'new\s+balance[\s:]+\$?([\d,]+\.?\d*)', re.I)
    _RE_MIN_PMT   = re.compile(r'minimum\s+payment\s+due[\s:]+\$?([\d,]+\.?\d*)', re.I)
    _RE_DUE_DATE  = re.compile(r'payment\s+due\s+date[\s:]+(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})', re.I)
    _RE_CR_LIMIT  = re.compile(r'credit\s+limit[\s:]+\$?([\d,]+\.?\d*)', re.I)
    _RE_AVAIL_CR  = re.compile(r'available\s+credit[\s:]+\$?([\d,]+\.?\d*)', re.I)

    def parse_summary(self, pdf_path: str) -> dict:
        """Extract account summary (balance, min payment, due date, credit limit)."""
        result = {k: None for k in SUMMARY_KEYS}
        try:
            with pdfplumber.open(pdf_path) as pdf:
                # Summary is almost always on pages 1-2
                text = "\n".join(
                    page.extract_text() or ""
                    for page in pdf.pages[:2]
                )

            def _amt(pattern) -> float | None:
                m = pattern.search(text)
                return float(m.group(1).replace(",", "")) if m else None

            result["statement_balance"] = _amt(self._RE_NEW_BAL)
            result["min_payment"]       = _amt(self._RE_MIN_PMT)
            result["credit_limit"]      = _amt(self._RE_CR_LIMIT)
            result["available_credit"]  = _amt(self._RE_AVAIL_CR)

            m = self._RE_DUE_DATE.search(text)
            if m:
                result["payment_due_date"] = pd.to_datetime(
                    m.group(1), dayfirst=False, errors="coerce"
                ).date()

        except Exception as e:
            logger.debug(f"AmexParser.parse_summary: could not extract summary — {e}")

        return result

    # ------------------------------------------------------------------ #
    #  PRIVATE HELPERS                                                     #
    # ------------------------------------------------------------------ #

    def _extract_from_page(self, page, source_file: str) -> list:
        """Try table extraction first, then fall back to text-line parsing."""
        rows = self._extract_via_table(page, source_file)
        if not rows:
            rows = self._extract_via_text(page, source_file)
        return rows

    def _extract_via_table(self, page, source_file: str) -> list:
        """
        pdfplumber table extraction — works when Amex renders a proper table grid.
        """
        transactions = []
        tables = page.extract_tables()
        for table in tables:
            for row in table:
                if not row:
                    continue
                parsed = self._parse_row(row, source_file)
                if parsed:
                    transactions.append(parsed)
        return transactions

    def _extract_via_text(self, page, source_file: str) -> list:
        """
        Line-by-line text parsing — fallback when no table grid detected.
        Amex text lines typically look like:
          12/15/24   UBER *TRIP              $34.50
          12/18/24   NETFLIX.COM             $15.99
        """
        transactions = []
        text = page.extract_text() or ""
        lines = text.split("\n")

        # Pattern: date at start, amount (with optional $ or ₹) at end
        line_pattern = re.compile(
            r"^(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})"   # Date
            r"\s+(.+?)"                                   # Description
            r"\s+([\-\+]?[\$₹€£]?\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?)\s*$"  # Amount
        )

        for line in lines:
            m = line_pattern.match(line.strip())
            if m:
                date_str, description, amount_str = m.groups()
                parsed = self._build_transaction(
                    date_str, description.strip(), amount_str.strip(), source_file
                )
                if parsed:
                    transactions.append(parsed)

        return transactions

    def _parse_row(self, row: list, source_file: str) -> dict:
        """Parse a table row — handle rows of varying column counts."""
        # Filter out None/empty cells
        cells = [str(c).strip() for c in row if c and str(c).strip()]
        if len(cells) < 2:
            return None

        # Try to identify date, description, amount from cells
        date_str = None
        description = None
        amount_str = None

        for cell in cells:
            if re.match(r"^\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}$", cell):
                date_str = cell
            elif re.match(r"^[\-\+]?[\$₹€£]?\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?$", cell):
                amount_str = cell
            elif date_str and not amount_str:
                description = cell

        if not date_str or not amount_str:
            return None

        return self._build_transaction(date_str, description or "", amount_str, source_file)

    def _build_transaction(
        self, date_str: str, description: str, amount_str: str, source_file: str
    ) -> dict:
        """Build a normalized transaction dict from parsed components."""
        try:
            # Clean amount — remove currency symbols and commas
            clean_amount = re.sub(r"[\$₹€£,\s]", "", amount_str)
            amount = float(clean_amount)

            # Amex statements: positive = charge (debit), negative = credit/refund
            transaction_type = "credit" if amount < 0 else "debit"

            # Detect currency from symbol
            currency = "USD"
            if "₹" in amount_str:
                currency = "INR"
            elif "€" in amount_str:
                currency = "EUR"
            elif "£" in amount_str:
                currency = "GBP"

            return {
                "date": pd.to_datetime(date_str, dayfirst=False, errors="coerce"),
                "description": description,
                "amount": abs(amount),
                "transaction_type": transaction_type,
                "currency": currency,
                "bank": self.BANK_KEY,
                "source_file": source_file,
            }
        except (ValueError, TypeError) as e:
            # Do NOT log description or amount_str here — they are pre-mask and may
            # contain raw card numbers, account numbers, or other PII.
            logger.debug(f"  Skipping row — parse error: {e} | date={date_str!r}")
            return None
