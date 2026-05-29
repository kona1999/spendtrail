"""
Generic Parser — fallback when bank cannot be detected.
Attempts a best-effort extraction using pdfplumber tables.
"""

import re
import logging
import pdfplumber
import pandas as pd
from pathlib import Path
from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS

logger = logging.getLogger(__name__)


class GenericParser(BaseParser):
    BANK_KEY = "unknown"

    def parse(self, pdf_path: str) -> pd.DataFrame:
        logger.warning(
            f"GenericParser: Bank not detected for {pdf_path}. "
            "Results may be incomplete — consider adding a dedicated parser."
        )
        source_file = Path(pdf_path).name
        all_transactions = []

        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        if not row:
                            continue
                        cells = [str(c).strip() for c in row if c]
                        date_str = next(
                            (c for c in cells if re.match(r"\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}", c)),
                            None,
                        )
                        amount_str = next(
                            (c for c in cells if re.match(r"[\-\+]?[\$₹€£]?\d[\d,]*\.\d{2}", c)),
                            None,
                        )
                        if date_str and amount_str:
                            desc = next(
                                (c for c in cells if c != date_str and c != amount_str), ""
                            )
                            clean = float(re.sub(r"[\$₹€£,\s]", "", amount_str))
                            all_transactions.append({
                                "date": pd.to_datetime(date_str, errors="coerce"),
                                "description": desc,
                                "amount": abs(clean),
                                "transaction_type": "credit" if clean < 0 else "debit",
                                "currency": "USD",
                                "bank": self.BANK_KEY,
                                "source_file": source_file,
                            })

        if not all_transactions:
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        df = pd.DataFrame(all_transactions)
        return self.validate(df)
