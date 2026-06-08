"""
Bank Format Detector — reads the first two pages of a PDF and identifies
which bank/card issued the statement, then returns the correct parser
instance (either a dedicated parser class or a ConfigurableParser instance
constructed from the bank's `config:` block in bank_formats.yaml).
"""

import logging
from pathlib import Path

import pdfplumber
import yaml

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).parent.parent / "config" / "bank_formats.yaml"


def load_bank_config() -> dict:
    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)


def detect_bank(pdf_path: str) -> str:
    """Detect bank from file. Handles CSV (Apple Card) and PDF formats.
    Returns the bank key or 'unknown' if no keyword matched."""
    # CSV path — check for Apple Card headers before touching PDF machinery
    if str(pdf_path).lower().endswith(".csv"):
        from pipeline.parsers.apple_card_parser import is_apple_card_csv
        if is_apple_card_csv(pdf_path):
            logger.info("Detected bank: Apple Card (key=apple_card) [CSV]")
            return "apple_card"
        logger.warning(f"Unrecognised CSV format: {pdf_path}. Using generic parser.")
        return "unknown"

    config = load_bank_config()
    text   = _extract_text_sample(pdf_path).lower()

    for bank_key, bank_info in config["banks"].items():
        for keyword in bank_info["keywords"]:
            if keyword.lower() in text:
                logger.info(
                    f"Detected bank: {bank_info['display_name']} (key={bank_key})"
                )
                return bank_key

    logger.warning(f"Could not detect bank for: {pdf_path}. Using generic parser.")
    return "unknown"


def get_parser(bank_key: str):
    """Return the correct parser *instance* for the detected bank.

    Dispatch:
      - bank entry with `parser: ConfigurableParser` → instantiate with its config
      - bank entry with a named class → look it up in DEDICATED_PARSERS
      - unknown bank → GenericParser
    """
    from pipeline.parsers.amex_parser         import AmexParser
    from pipeline.parsers.hdfc_parser         import HdfcParser
    from pipeline.parsers.capital_one_parser  import CapitalOneParser
    from pipeline.parsers.apple_card_parser   import AppleCardParser
    from pipeline.parsers.configurable_parser import ConfigurableParser
    from pipeline.parsers.generic_parser      import GenericParser

    DEDICATED_PARSERS = {
        "AmexParser":       AmexParser,
        "HdfcParser":       HdfcParser,
        "CapitalOneParser": CapitalOneParser,
        "AppleCardParser":  AppleCardParser,
    }

    # Apple Card is CSV-based — handle before YAML config lookup
    if bank_key == "apple_card":
        logger.info("Using parser: AppleCardParser")
        return AppleCardParser()

    cfg = load_bank_config()
    bank_info = cfg["banks"].get(bank_key)

    if bank_info is None:
        logger.info(f"Using parser: GenericParser (no entry for bank_key={bank_key})")
        return GenericParser()

    parser_name = bank_info.get("parser", "GenericParser")

    if parser_name == "ConfigurableParser":
        logger.info(f"Using parser: ConfigurableParser[{bank_key}]")
        return ConfigurableParser(bank_key=bank_key, config=bank_info.get("config", {}))

    cls = DEDICATED_PARSERS.get(parser_name)
    if cls is None:
        logger.warning(
            f"Parser class '{parser_name}' for bank '{bank_key}' not registered. "
            f"Falling back to GenericParser."
        )
        return GenericParser()

    logger.info(f"Using parser: {cls.__name__}")
    return cls()


def display_name(bank_key: str) -> str:
    """Friendly bank name for UI messages. Falls back to the key."""
    cfg = load_bank_config()
    info = cfg["banks"].get(bank_key)
    return info["display_name"] if info else bank_key


# Account-type detection heuristics. Each entry: keyword (case-insensitive) → type.
# Order matters when one keyword is a substring of another — longer phrases first.
_ACCOUNT_TYPE_HINTS = [
    # Credit cards
    ("credit card statement",    "credit_card"),
    ("credit card account",      "credit_card"),
    ("customized cash rewards",  "credit_card"),    # BofA CC line
    ("travel rewards",           "credit_card"),
    ("premium rewards",          "credit_card"),
    ("unlimited cash rewards",   "credit_card"),    # BofA CC line
    ("bankamericard",            "credit_card"),    # BofA CC brand
    ("cash rewards card",        "credit_card"),
    ("amex membership rewards",  "credit_card"),
    ("statement closing date",   "credit_card"),
    ("credit limit",             "credit_card"),
    ("minimum payment due",      "credit_card"),
    ("sapphire preferred",       "credit_card"),
    ("freedom unlimited",        "credit_card"),
    ("discover it",              "credit_card"),
    ("capital one",              "credit_card"),
    ("capitalone.com",           "credit_card"),
    ("venture",                  "credit_card"),    # Capital One Venture card
    ("quicksilver",              "credit_card"),    # Capital One Quicksilver card
    ("savor",                    "credit_card"),    # Capital One Savor card
    # Savings
    ("savings account",          "savings"),
    ("advantage savings",        "savings"),        # BofA savings
    ("high-yield savings",       "savings"),
    # Checking (catch-all if not CC/savings)
    ("checking account",         "checking"),
    ("adv plus banking",         "checking"),        # BofA checking
    ("advantage banking",        "checking"),
    ("total checking",           "checking"),        # Chase
    ("performance checking",     "checking"),
    ("interest checking",        "checking"),
]


def detect_account_type(pdf_path: str) -> str:
    """Auto-detect account type from PDF text. Returns one of:
    'checking' | 'savings' | 'credit_card' | 'unknown'."""
    text = _extract_text_sample(pdf_path, pages=2).lower()
    for keyword, acct_type in _ACCOUNT_TYPE_HINTS:
        if keyword in text:
            logger.info(f"Detected account type: {acct_type} (matched '{keyword}')")
            return acct_type
    logger.info("Account type not detected — leaving as 'unknown'.")
    return "unknown"


def _extract_text_sample(pdf_path: str, pages: int = 2) -> str:
    """Extract text from first N pages for bank detection."""
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            if i >= pages:
                break
            page_text = page.extract_text() or ""
            text += page_text
    return text
