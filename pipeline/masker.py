"""
Sensitive Data Masker — masks PII before writing to Silver/Gold layers.

Detects and redacts the following PII from transaction descriptions:
  - 16-digit card numbers  (Visa, Mastercard, Discover — 4-4-4-4 format)
  - 15-digit card numbers  (American Express — 4-6-5 format)
  - Account / routing numbers (standalone 6–18 digit sequences)
  - US phone numbers        ((800) 555-1234, 800-555-1234, +1 800 555 1234)
  - Social Security Numbers  (123-45-6789 or 123 45 6789 format)
  - Cardholder name columns  (DataFrame columns named 'name', 'cardholder', etc.)

Masking order matters: more-specific patterns run first so that, e.g., an Amex
card number is shown as '**** ****** *1234' rather than being partially matched
by the account-number rule.
"""

import re
import logging
import yaml
import pandas as pd
from pathlib import Path

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).parent.parent / "config" / "masking.yaml"

# ── Compiled PII patterns ───────────────────────────────────────────────────── #

# 15-digit Amex: 4-6-5 with optional spaces or dashes between groups
# Examples: "3782 822463 10005"  "3782-822463-10005"  "378282246310005"
_RE_CARD_15_AMEX = re.compile(r'\b\d{4}[\s\-]?\d{6}[\s\-]?\d{5}\b')

# 16-digit cards (Visa, MC, Discover): 4-4-4-4 with optional spaces or dashes
# Examples: "4111 1111 1111 1234"  "4111-1111-1111-1234"  "4111111111111234"
_RE_CARD_16 = re.compile(r'\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b')

# Account / routing numbers: standalone digit sequences of 6–18 digits.
# Word boundaries prevent matching substrings inside longer tokens.
# Applied last so already-masked cards (**** tokens) are not re-processed.
_RE_ACCOUNT = re.compile(r'\b\d{6,18}\b')

# US phone numbers (10-digit with optional +1 country code).
# Matches separators: space, dot, dash.  Parens around area code are optional.
# Examples: "(800) 555-1234"  "800.555.1234"  "+1 800 555 1234"  "8005551234"
_RE_PHONE = re.compile(
    r'(?:\+?1[\s\.\-]?)?\(?\d{3}\)?[\s\.\-]?\d{3}[\s\.\-]\d{4}\b'
)

# SSN with separators only: "123-45-6789" or "123 45 6789"
# Raw 9-digit SSNs (no separator) are caught by _RE_ACCOUNT above.
_RE_SSN = re.compile(r'\b\d{3}[\s\-]\d{2}[\s\-]\d{4}\b')

# Column names that hold cardholder / account-holder names
_NAME_COLUMNS = frozenset({
    "name", "cardholder", "cardholder_name", "account_holder", "holder_name",
})


# ── Replacement helpers ─────────────────────────────────────────────────────── #

def _redact_card_15(m: re.Match) -> str:
    """Keep last 4 digits of a 15-digit Amex card number."""
    digits = re.sub(r'\D', '', m.group(0))
    return '**** ****** *' + digits[-4:]


def _redact_card_16(m: re.Match) -> str:
    """Keep last 4 digits of a 16-digit card number."""
    digits = re.sub(r'\D', '', m.group(0))
    return '**** **** **** ' + digits[-4:]


def _redact_account(m: re.Match) -> str:
    """Keep last 4 digits of an account/routing number."""
    num = m.group(0)
    return '****' + num[-4:]


# ── Public API ──────────────────────────────────────────────────────────────── #

def load_masking_config() -> dict:
    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)["masking"]


def mask_text(text: str, cfg: dict | None = None) -> str:
    """
    Apply all enabled PII patterns to a single text string.

    Masking order (most-specific → most-general):
      1. Amex 15-digit card
      2. Standard 16-digit card
      3. SSN (separator form)
      4. Phone number
      5. Account / routing number (catch-all for remaining long digit runs)
    """
    if not isinstance(text, str):
        return text
    if cfg is None:
        cfg = load_masking_config()

    if cfg.get("card_15digit_amex", {}).get("enabled", True):
        text = _RE_CARD_15_AMEX.sub(_redact_card_15, text)

    if cfg.get("card_16digit", {}).get("enabled", True):
        text = _RE_CARD_16.sub(_redact_card_16, text)

    if cfg.get("ssn", {}).get("enabled", True):
        ssn_repl = cfg.get("ssn", {}).get("replacement", "***-**-****")
        text = _RE_SSN.sub(ssn_repl, text)

    if cfg.get("phone_number", {}).get("enabled", True):
        phone_repl = cfg.get("phone_number", {}).get("replacement", "***-***-****")
        text = _RE_PHONE.sub(phone_repl, text)

    if cfg.get("account_number", {}).get("enabled", True):
        text = _RE_ACCOUNT.sub(_redact_account, text)

    return text


def mask_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply all enabled PII masking rules to a transaction DataFrame.

    Columns affected:
      - ``description`` — primary PII vector; all text patterns applied here.
      - Any column whose name matches a cardholder/name identifier
        (e.g. 'name', 'cardholder', 'cardholder_name').

    Returns a copy of the DataFrame with PII redacted.
    """
    cfg = load_masking_config()
    df = df.copy()

    # Mask free-text description (primary PII surface)
    if "description" in df.columns:
        df["description"] = df["description"].apply(
            lambda x: mask_text(str(x), cfg)
        )

    # Mask structured name columns (if any parser produces them)
    if cfg.get("cardholder_name", {}).get("enabled", True):
        replacement = cfg.get("cardholder_name", {}).get("replacement", "Account Holder")
        for col in df.columns:
            if col.lower() in _NAME_COLUMNS:
                df[col] = replacement

    logger.info("PII masking applied to DataFrame.")
    return df
