"""
Configurable Parser — one parser, many banks.

Driven by per-bank `config` blocks in `config/bank_formats.yaml`:

    chase:
      display_name: "Chase"
      keywords: [...]
      parser: ConfigurableParser
      config:
        currency: USD
        date_formats: ["%m/%d/%Y", "%m/%d/%y", "%m/%d"]
        date_regex: '\\d{1,2}/\\d{1,2}(?:/\\d{2,4})?'
        amount_regex: '-?\\$?\\d{1,3}(?:,\\d{3})*\\.\\d{2}-?'
        credit_keywords: ["PAYMENT", "REFUND", "CREDIT", "REVERSAL"]
        skip_keywords:   ["BEGINNING BALANCE", "ENDING BALANCE", "TOTAL FEES"]
        paren_is_credit: true     # ($50.00) → credit
        trailing_cr_dr:  true     # "50.00 CR" → credit, "50.00 DR" → debit

Handles two layout families:
  1. Credit-card style — each transaction on one line: <date> <desc> <amount>
  2. Table style       — pdfplumber tables with date/desc/amount columns
"""

import os
import re
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
import pdfplumber

from pipeline.parsers.base_parser import BaseParser, STANDARD_COLUMNS, SUMMARY_KEYS

logger = logging.getLogger(__name__)


# Sensible defaults — used when a bank config omits a field.
_DEFAULT_CFG = {
    "currency":        "USD",
    "date_formats":    ["%m/%d/%Y", "%m/%d/%y", "%m/%d",
                        "%d/%m/%Y", "%d/%m/%y",
                        "%d-%b-%Y", "%d %b %Y", "%b %d, %Y", "%b %d"],
    # NB: alphabetic alternatives are restricted to real month abbreviations
    # (Jan/Feb/...) — using a permissive `[A-Za-z]{3,9}` matches any merchant
    # word followed by digits and produces phantom dates inside descriptions.
    "date_regex":      r"\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{2,4})?"
                       r"|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
                       r"(?:[a-z]{0,7})?(?:\s+\d{2,4})?"
                       r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
                       r"(?:[a-z]{0,7})?\s+\d{1,2}(?:,\s*\d{2,4})?",
    # Matches: $45.99, 1234.56, 1,234.56, -50.00, (12.34), 50.00 CR
    # Critically: handles amounts >= $1000 with OR without comma separators.
    "amount_regex":    r"[\-\(]?[\$₹€£]?\s?"
                       r"(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"
                       r"\)?(?:\s?(?:CR|DR|Cr|Dr))?",
    "credit_keywords": [],
    "skip_keywords":   ["BEGINNING BALANCE", "ENDING BALANCE", "PREVIOUS BALANCE",
                        "NEW BALANCE", "STATEMENT BALANCE", "PAYMENT DUE",
                        "TOTAL FEES", "TOTAL INTEREST", "MINIMUM PAYMENT",
                        "AVAILABLE CREDIT", "CREDIT LIMIT", "TOTAL CREDITS",
                        "TOTAL DEBITS", "PAGE", "ACCOUNT SUMMARY"],
    "paren_is_credit": True,
    "trailing_cr_dr":  True,
    "min_desc_len":    2,
    # Section-aware parsing for checking/savings statements where direction
    # is encoded by which heading the transaction appears under (not by sign
    # or keyword). When `section_headers` is supplied, the parser enters
    # section mode: every line is tagged with the most recently seen heading,
    # which forces the transaction_type regardless of credit_keywords/sign.
    "section_headers": None,    # e.g. {"credit": [...], "debit": [...]}
}

# Directory for debug dumps when extraction returns zero rows.
_DEBUG_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "debug"


class ConfigurableParser(BaseParser):
    """One parser, configured per bank via bank_formats.yaml."""

    def __init__(self, bank_key: str, config: dict | None = None):
        self.BANK_KEY = bank_key
        cfg = dict(_DEFAULT_CFG)
        if config:
            cfg.update({k: v for k, v in config.items() if v is not None})
        self.cfg = cfg

        # Pre-compile regexes once
        self._re_date   = re.compile(cfg["date_regex"])
        self._re_amount = re.compile(cfg["amount_regex"])

    # ------------------------------------------------------------------ #
    #  Public entry                                                       #
    # ------------------------------------------------------------------ #
    def parse(self, pdf_path: str) -> pd.DataFrame:
        source_file = Path(pdf_path).name
        logger.info(f"ConfigurableParser[{self.BANK_KEY}]: parsing {pdf_path}")
        all_rows: list[dict] = []

        # Section state persisted across pages: BofA checking (and similar)
        # repeat only the *first* occurrence of a section heading. Pages that
        # continue a section carry no heading, so if we reset to None on each
        # page, continuation transactions lose their direction.
        self._current_section: str | None = None

        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages, 1):
                rows = self._from_tables(page, source_file)
                if not rows:
                    rows = self._from_lines(page, source_file)
                logger.debug(f"  page {page_num}: {len(rows)} rows (section={self._current_section})")
                all_rows.extend(rows)

        if not all_rows:
            dbg = self._dump_debug_text(pdf_path)
            logger.warning(
                f"ConfigurableParser[{self.BANK_KEY}]: no transactions found. "
                f"Wrote first 3 pages of extracted text to {dbg} — inspect to "
                f"see what the parser was reading."
            )
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        df = pd.DataFrame(all_rows)
        df = self.validate(df)
        # De-duplicate exact same (date, description, amount) rows that can
        # come from both table + line extraction on the same page.
        df = df.drop_duplicates(subset=["date", "description", "amount"]).reset_index(drop=True)
        # Fix year-1900 dates: happens when the PDF uses MM/DD format (no year).
        # Pandas strptime("%m/%d") defaults to 1900; we patch using the year
        # extracted from the statement's own header text.
        df = self._fix_year_from_context(df, pdf_path)
        logger.info(f"ConfigurableParser[{self.BANK_KEY}]: {len(df)} transactions parsed.")
        return df

    # ------------------------------------------------------------------ #
    #  Account summary extraction (credit card summary page)              #
    # ------------------------------------------------------------------ #

    # Shared patterns covering most US credit card statement layouts.
    # Uses \s* (zero-or-more spaces) so they also match PDFs where words are
    # run together without spaces — common in "screen reader optimised" PDFs
    # (e.g. Discover: "NewBalance $104.07", "MinimumPaymentDue $35.00",
    #  "PaymentDueDate 01/09/2026", "CreditLine $1,500").
    # [\s:=$]+ handles all observed separator styles:
    #   "New Balance: $104"   (colon + space + dollar)
    #   "New Balance = $0.00" (Capital One — equals sign)
    #   "NewBalance $104"     (Discover — no separator except space)
    _RE_STMT_BAL  = re.compile(
        r'(?:new\s*balance|statement\s*balance|total\s*amount\s*due|'
        r'balance\s*due|account\s*balance)[\s:=$]+([\d,]+\.?\d*)',
        re.I,
    )
    _RE_MIN_PMT   = re.compile(
        r'(?:minimum\s*payment\s*due|minimum\s*due|min\s*payment\s*due|'
        r'minimum\s*amount\s*due)[\s:=$]+([\d,]+\.?\d*)',
        re.I,
    )
    _RE_DUE_DATE  = re.compile(
        r'payment\s*due\s*(?:date|by)?[\s:=]*(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})',
        re.I,
    )
    _RE_CR_LIMIT  = re.compile(
        # Avoid matching "CreditLineAvailable" — require that after "line" we
        # see a separator (space / colon / $ / =) rather than more letters.
        r'(?:credit\s*limit|total\s*credit\s*line|credit\s*line(?!\s*available))'
        r'[\s:=$]+([\d,]+\.?\d*)',
        re.I,
    )
    _RE_AVAIL_CR  = re.compile(
        # Handles "Available Credit $x", Discover's "CreditLineAvailable $x",
        # and Capital One's "Available Credit (as of ...) $x"
        r'(?:available\s*credit|credit\s*(?:line\s*)?available)[\s:=$]+([\d,]+\.?\d*)',
        re.I,
    )

    def parse_summary(self, pdf_path: str) -> dict:
        """
        Extract account summary from the first two pages of any credit-card PDF.
        Works for Discover, Capital One, Chase, Citi, BofA CC, and similar layouts.
        Returns a dict with SUMMARY_KEYS; missing values are None.
        """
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

            result["statement_balance"] = _amt(self._RE_STMT_BAL)
            result["min_payment"]       = _amt(self._RE_MIN_PMT)
            result["credit_limit"]      = _amt(self._RE_CR_LIMIT)
            result["available_credit"]  = _amt(self._RE_AVAIL_CR)

            m = self._RE_DUE_DATE.search(text)
            if m:
                result["payment_due_date"] = pd.to_datetime(
                    m.group(1), dayfirst=False, errors="coerce"
                ).date()

        except Exception as e:
            logger.debug(f"ConfigurableParser[{self.BANK_KEY}].parse_summary: {e}")

        return result

    # ------------------------------------------------------------------ #
    #  Extractors                                                         #
    # ------------------------------------------------------------------ #
    def _from_tables(self, page, source_file: str) -> list[dict]:
        rows: list[dict] = []
        for table in page.extract_tables() or []:
            for raw in table:
                if not raw:
                    continue
                cells = [str(c).strip() for c in raw if c and str(c).strip()]
                if len(cells) < 2:
                    continue
                if self._should_skip(" ".join(cells)):
                    continue
                date_s   = next((c for c in cells if self._re_date.fullmatch(c)), None)
                amount_s = next((c for c in cells if self._re_amount.fullmatch(c)), None)
                if not date_s or not amount_s:
                    continue
                desc = " ".join(
                    c for c in cells if c != date_s and c != amount_s
                ).strip()
                if len(desc) < self.cfg["min_desc_len"]:
                    continue
                tx = self._build(date_s, desc, amount_s, source_file)
                if tx:
                    rows.append(tx)
        return rows

    def _from_lines(self, page, source_file: str) -> list[dict]:
        """Robust line parser: finds dates + amounts anywhere on a line and
        pairs the first date with the first amount that follows it. Tolerates:
          - trailing content after the amount (reference numbers, currency codes)
          - multiple dates per line (e.g. Chase posting date + transaction date)
          - amounts >= $1000 with or without commas
          - two-amount lines (transaction + running balance) — picks the
            transaction amount (the first one after the date)

        Section-aware: when the bank config supplies `section_headers`,
        tracks which section the current line is in and forces direction
        accordingly (a "Deposits and other credits" section forces credit
        for every following transaction until the next section header).

        Section state is stored on self._current_section so it persists
        across page boundaries — BofA checking only prints the section
        heading on the *first* page of a multi-page section.
        """
        sections = self.cfg.get("section_headers") or {}
        credit_headers = [h.upper() for h in sections.get("credit", [])]
        debit_headers  = [h.upper() for h in sections.get("debit",  [])]
        # Use instance state so section carries over from the previous page.
        # self._current_section is set to None before the first page in parse().
        current_section: str | None = getattr(self, "_current_section", None)

        rows: list[dict] = []
        text = page.extract_text() or ""
        for raw in text.split("\n"):
            line = raw.strip()
            if not line:
                continue

            # ── Section header detection (overrides direction below) ──── #
            upper = line.upper()
            if credit_headers and any(h in upper for h in credit_headers):
                current_section = "credit"
                continue
            if debit_headers and any(h in upper for h in debit_headers):
                current_section = "debit"
                continue

            if self._should_skip(line):
                continue

            date_matches = list(self._re_date.finditer(line))
            amt_matches  = list(self._re_amount.finditer(line))
            if not date_matches or not amt_matches:
                continue

            date_m = date_matches[0]
            amt_m = next((a for a in amt_matches if a.start() > date_m.end()), None)
            if amt_m is None:
                continue

            desc = line[date_m.end():amt_m.start()].strip()
            for d in date_matches[1:]:
                if d.start() < amt_m.start():
                    desc = desc.replace(d.group(0), "", 1)
            desc = re.sub(r"\s+", " ", desc).strip()
            if len(desc) < self.cfg["min_desc_len"]:
                continue

            tx = self._build(date_m.group(0), desc, amt_m.group(0), source_file,
                             forced_direction=current_section)
            if tx:
                rows.append(tx)

        # Persist section state so the next page continues in the same section.
        self._current_section = current_section
        return rows

    # ------------------------------------------------------------------ #
    #  Year inference for MM/DD-only dates                               #
    # ------------------------------------------------------------------ #
    def _fix_year_from_context(self, df: pd.DataFrame, pdf_path: str) -> pd.DataFrame:
        """
        Replace year-1900 dates — a side-effect of parsing MM/DD strings that
        carry no year (pandas strptime defaults to year 1900 in that case).

        Strategy: scan the first 2 PDF pages for any 4-digit year like 20XX.
        Use the most-frequent year.  Then replace every date whose year is ≤ 1900
        with the inferred year.

        No-op when:
          - the DataFrame is empty
          - no date column is present
          - no 1900-year dates exist
          - a year could not be extracted from the PDF
        """
        if df.empty or "date" not in df.columns:
            return df

        dates = pd.to_datetime(df["date"], errors="coerce")
        if not (dates.dt.year <= 1900).any():
            return df  # All dates already have a real year

        # Extract the most-common 20XX year from the statement header
        inferred_year: int | None = None
        try:
            with pdfplumber.open(pdf_path) as pdf:
                text = "\n".join(
                    page.extract_text() or "" for page in pdf.pages[:2]
                )
            from collections import Counter
            hits = re.findall(r"\b(20\d{2})\b", text)
            if hits:
                inferred_year = int(Counter(hits).most_common(1)[0][0])
        except Exception:
            pass

        if inferred_year is None:
            logger.warning(
                f"ConfigurableParser[{self.BANK_KEY}]: could not infer statement year "
                f"— transaction dates will show as 1900."
            )
            return df

        def _patch(d):
            if pd.isna(d):
                return d
            try:
                return d.replace(year=inferred_year) if d.year <= 1900 else d
            except Exception:
                return d

        df = df.copy()
        df["date"] = dates.apply(_patch)
        logger.info(
            f"ConfigurableParser[{self.BANK_KEY}]: patched MM/DD dates → year {inferred_year}"
        )
        return df

    def _dump_debug_text(self, pdf_path: str) -> Path:
        """
        Optionally write parser-debug metadata to disk when extraction fails.

        ⚠️  SECURITY: Raw bank statement text contains full card numbers, account
        numbers, names, and other PII.  This method writes only safe metadata
        (page count, character count per page) unless the environment variable
        SPENDTRAIL_DEBUG_DUMPS=1 is set explicitly.

        NEVER set SPENDTRAIL_DEBUG_DUMPS=1 in production — it bypasses PII
        masking by writing pre-mask extracted text to the local filesystem.
        """
        _DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out   = _DEBUG_DIR / f"{self.BANK_KEY}_{stamp}.txt"

        allow_raw_dump = os.environ.get("SPENDTRAIL_DEBUG_DUMPS", "").strip() == "1"

        if allow_raw_dump:
            logger.warning(
                "SPENDTRAIL_DEBUG_DUMPS=1 is set — writing raw PDF text to disk. "
                "This file may contain unmasked PII.  DO NOT enable in production."
            )
            lines: list[str] = [
                f"# {self.BANK_KEY.upper()} debug dump · {stamp}",
                f"# WARNING: raw pre-mask text — may contain PII",
                f"# source: {Path(pdf_path).name}",  # filename only, not full path
                "",
            ]
            with pdfplumber.open(pdf_path) as pdf:
                for i, page in enumerate(pdf.pages[:3], 1):
                    lines.append(f"--- PAGE {i} ---")
                    lines.append(page.extract_text() or "(no text extracted)")
                    lines.append("")
        else:
            # Safe metadata-only dump — no raw text
            lines = [
                f"# {self.BANK_KEY.upper()} parse failure · {stamp}",
                f"# bank_key: {self.BANK_KEY}",
                "",
                "# Raw PDF text is NOT included (set SPENDTRAIL_DEBUG_DUMPS=1",
                "# in a local dev environment only to enable full text dumps).",
                "",
            ]
            try:
                with pdfplumber.open(pdf_path) as pdf:
                    lines.append(f"# pages: {len(pdf.pages)}")
                    for i, page in enumerate(pdf.pages[:3], 1):
                        text = page.extract_text() or ""
                        lines.append(f"# page {i}: {len(text)} chars extracted")
            except Exception as e:
                lines.append(f"# could not open PDF for metadata: {e}")

        out.write_text("\n".join(lines))
        return out

    # ------------------------------------------------------------------ #
    #  Row builder                                                        #
    # ------------------------------------------------------------------ #
    def _should_skip(self, line: str) -> bool:
        upper = line.upper()
        return any(kw.upper() in upper for kw in self.cfg["skip_keywords"])

    def _build(self, date_s: str, desc: str, amount_s: str, source_file: str,
               forced_direction: str | None = None) -> dict | None:
        # ── Amount + sign convention ──────────────────────────────────── #
        raw = amount_s.strip()
        is_credit_signal = False

        if self.cfg["paren_is_credit"] and raw.startswith("(") and raw.endswith(")"):
            is_credit_signal = True
            raw = raw[1:-1]
        # Always strip trailing CR/DR (the amount regex captured them) so
        # float() doesn't choke. The CR/DR signal only affects credit
        # detection when the bank opts in via trailing_cr_dr.
        up = raw.upper()
        if up.endswith("CR"):
            if self.cfg["trailing_cr_dr"]:
                is_credit_signal = True
            raw = raw[:-2].strip()
        elif up.endswith("DR"):
            raw = raw[:-2].strip()

        # Strip currency symbols and commas
        cleaned = re.sub(r"[\$₹€£,\s]", "", raw)
        try:
            amount = float(cleaned)
        except ValueError:
            return None

        if amount < 0:
            is_credit_signal = True
            amount = abs(amount)

        # ── Description-based credit detection ─────────────────────────── #
        upper_desc = desc.upper()
        if any(kw.upper() in upper_desc for kw in self.cfg["credit_keywords"]):
            is_credit_signal = True

        # ── Section override (BEATS everything above) ─────────────────── #
        # When the line came from inside a known section heading (e.g.
        # "Deposits and other credits" for BofA checking), direction is
        # authoritative — the section is more reliable than guessing from
        # keywords like "PAYMENT" which appear in both "ZELLE PAYMENT TO"
        # and "ZELLE PAYMENT FROM".
        if forced_direction == "credit":
            is_credit_signal = True
        elif forced_direction == "debit":
            is_credit_signal = False

        # ── Date parsing — try each configured format ─────────────────── #
        parsed_date = pd.NaT
        for fmt in self.cfg["date_formats"]:
            try:
                parsed_date = pd.to_datetime(date_s, format=fmt, errors="raise")
                break
            except (ValueError, TypeError):
                continue
        if pd.isna(parsed_date):
            # Last-ditch: let pandas guess
            parsed_date = pd.to_datetime(date_s, errors="coerce")
            if pd.isna(parsed_date):
                return None

        # ── Currency detection from symbol overrides config default ───── #
        currency = self.cfg["currency"]
        if "₹" in amount_s: currency = "INR"
        elif "€" in amount_s: currency = "EUR"
        elif "£" in amount_s: currency = "GBP"
        elif "$" in amount_s: currency = "USD"

        return {
            "date":             parsed_date,
            "description":      desc,
            "amount":           amount,
            "transaction_type": "credit" if is_credit_signal else "debit",
            "currency":         currency,
            "bank":             self.BANK_KEY,
            "source_file":      source_file,
        }
