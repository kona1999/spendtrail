"""
HDFC Bank Statement Parser (stub — extend when HDFC PDFs are available).
HDFC statements typically export columns: Date | Narration | Chq/Ref | Value Date | Withdrawal | Deposit | Closing Balance
"""

import logging
import re
import pdfplumber
import pandas as pd
from pathlib import Path
from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS

logger = logging.getLogger(__name__)


class HdfcParser(BaseParser):
    BANK_KEY = "hdfc"

    def parse(self, pdf_path: str) -> pd.DataFrame:
        logger.info(f"HdfcParser: parsing {pdf_path}")
        source_file = Path(pdf_path).name
        all_transactions = []

        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        parsed = self._parse_row(row, source_file)
                        if parsed:
                            all_transactions.append(parsed)

        if not all_transactions:
            logger.warning("HdfcParser: No transactions found.")
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        df = pd.DataFrame(all_transactions)
        return self.validate(df)

    def _parse_row(self, row: list, source_file: str) -> dict:
        if not row or len(row) < 5:
            return None
        try:
            date_str = str(row[0]).strip()
            if not re.match(r"\d{2}/\d{2}/\d{4}", date_str):
                return None
            description = str(row[1]).strip()
            withdrawal = str(row[4]).strip().replace(",", "") if row[4] else "0"
            deposit = str(row[5]).strip().replace(",", "") if len(row) > 5 and row[5] else "0"

            withdrawal = float(withdrawal) if withdrawal else 0.0
            deposit = float(deposit) if deposit else 0.0

            if withdrawal > 0:
                amount = withdrawal
                tx_type = "debit"
            else:
                amount = deposit
                tx_type = "credit"

            return {
                "date": pd.to_datetime(date_str, dayfirst=True, errors="coerce"),
                "description": description,
                "amount": amount,
                "transaction_type": tx_type,
                "currency": "INR",
                "bank": self.BANK_KEY,
                "source_file": source_file,
            }
        except Exception as e:
            logger.debug(f"HdfcParser row skip: {e}")
            return None
