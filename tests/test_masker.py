"""
PII Masking — comprehensive test suite (T010 audit).

Covers every category of PII that masker.py is expected to redact:
  - 16-digit card numbers (Visa / Mastercard / Discover)
  - 15-digit Amex card numbers (4-6-5 format)
  - Account / routing numbers (6–18 digits)
  - US phone numbers
  - Social Security Numbers (hyphen-separated)
  - Cardholder name columns in DataFrames
  - No false-positives on innocent numeric data
"""

import pytest
import pandas as pd

# Allow import from project root
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.masker import mask_text, mask_dataframe


# ── Helpers ─────────────────────────────────────────────────────────────────── #

def assert_no_pii(result: str, raw_digits: str) -> None:
    """Assert that none of the raw 8+ digit runs survive in the result."""
    import re
    for run in re.findall(r'\d{6,}', raw_digits):
        assert run not in result, (
            f"Raw digit sequence {run!r} still present in masked text: {result!r}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
#  CARD NUMBERS
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard16Digit:
    """16-digit cards: Visa, Mastercard, Discover."""

    @pytest.mark.parametrize("raw, last4", [
        ("4111 1111 1111 1234",   "1234"),  # spaced
        ("4111-1111-1111-1234",   "1234"),  # dashed
        ("4111111111111234",       "1234"),  # no separator
        ("5500 0000 0000 1234",   "1234"),  # Mastercard
        ("6011 0000 0000 1234",   "1234"),  # Discover
    ])
    def test_card16_masked_keeps_last4(self, raw, last4):
        result = mask_text(f"PAYMENT CARD {raw} ONLINE")
        assert last4 in result
        assert raw not in result

    def test_card16_masked_format(self):
        result = mask_text("CARD 4111 1111 1111 1234 PURCHASE")
        assert "**** **** **** 1234" in result

    def test_card16_no_separator_masked(self):
        result = mask_text("REF 4111111111111234 TXN")
        assert "4111111111111234" not in result
        assert "1234" in result


class TestCard15DigitAmex:
    """15-digit Amex cards in 4-6-5 grouping — the original audit finding."""

    @pytest.mark.parametrize("raw, last4", [
        ("3782 822463 10005",  "0005"),   # spaced — was NOT masked before fix
        ("3782-822463-10005",  "0005"),   # dashed — was NOT masked before fix
        ("378282246310005",    "0005"),   # continuous
        ("3714 496353 98431",  "8431"),   # another Amex BIN
    ])
    def test_amex15_masked_keeps_last4(self, raw, last4):
        result = mask_text(f"AMEX CARD {raw}")
        assert last4 in result
        assert raw not in result

    def test_amex15_spaced_format(self):
        """Key regression: spaced Amex number must be masked, not bypass via 6-digit gap."""
        raw = "3782 822463 10005"
        result = mask_text(raw)
        # Original code left this UNMASKED — verify the fix works
        assert raw not in result
        assert "822463" not in result  # 6-digit middle group must not survive
        assert "0005" in result

    def test_amex15_masked_format(self):
        result = mask_text("AMEX 3782 822463 10005 CHARGE")
        assert "**** ****** *0005" in result


# ═══════════════════════════════════════════════════════════════════════════════
#  ACCOUNT NUMBERS
# ═══════════════════════════════════════════════════════════════════════════════

class TestAccountNumbers:

    @pytest.mark.parametrize("raw", [
        "123456",        # 6-digit routing prefix (min threshold)
        "12345678",      # 8-digit
        "123456789012",  # 12-digit
        "123456789012345678",  # 18-digit (max)
    ])
    def test_account_numbers_masked(self, raw):
        result = mask_text(f"ACH DEBIT ACCT {raw} REF")
        assert raw not in result
        assert raw[-4:] in result  # last 4 digits retained somewhere in the masked string

    def test_account_6digit_is_now_masked(self):
        """Regression: 6-digit numbers were NOT masked before T010 fix (min was 8)."""
        raw = "654321"
        result = mask_text(f"ROUTING {raw} TRANSFER")
        assert raw not in result

    def test_account_5digit_not_masked(self):
        """5-digit numbers (ZIP codes etc.) must NOT be masked."""
        result = mask_text("STORE 12345 PURCHASE")
        assert "12345" in result

    def test_account_last4_kept(self):
        result = mask_text("ACCT 987654321098")
        assert "1098" in result
        assert "987654321098" not in result


# ═══════════════════════════════════════════════════════════════════════════════
#  PHONE NUMBERS
# ═══════════════════════════════════════════════════════════════════════════════

class TestPhoneNumbers:

    @pytest.mark.parametrize("raw", [
        "800-555-1234",
        "(800) 555-1234",
        "800.555.1234",
        "+1 800 555 1234",
    ])
    def test_phone_masked(self, raw):
        result = mask_text(f"CALL {raw} FOR SUPPORT")
        assert "1234" not in result or "***-***-****" in result
        # The specific 10-digit phone must be gone
        assert "5551234" not in result

    def test_phone_replacement_text(self):
        result = mask_text("CONTACT 800-555-1234 NOW")
        assert "***-***-****" in result

    def test_phone_not_over_masking_amounts(self):
        """$1,234.56 should NOT be treated as a phone number."""
        result = mask_text("PAYMENT $1,234.56 RECEIVED")
        assert "1,234.56" in result or "1234.56" in result


# ═══════════════════════════════════════════════════════════════════════════════
#  SSN
# ═══════════════════════════════════════════════════════════════════════════════

class TestSSN:

    @pytest.mark.parametrize("raw", [
        "123-45-6789",   # hyphen separator
        "123 45 6789",   # space separator
    ])
    def test_ssn_masked(self, raw):
        result = mask_text(f"SSN {raw} VERIFIED")
        assert raw not in result
        assert "***-**-****" in result

    def test_raw_9digit_ssn_caught_by_account_pattern(self):
        """SSN without separators (123456789) is caught by account_number rule."""
        raw = "123456789"
        result = mask_text(f"ID {raw} OK")
        assert raw not in result


# ═══════════════════════════════════════════════════════════════════════════════
#  DATAFRAME MASKING
# ═══════════════════════════════════════════════════════════════════════════════

class TestMaskDataFrame:

    def _make_df(self, descriptions: list[str]) -> pd.DataFrame:
        return pd.DataFrame({"description": descriptions})

    def test_description_column_masked(self):
        df = self._make_df(["PURCHASE CARD 4111 1111 1111 1234 ONLINE"])
        out = mask_dataframe(df)
        assert "4111 1111 1111 1234" not in out["description"].iloc[0]
        assert "1234" in out["description"].iloc[0]

    def test_amex_in_description_masked(self):
        df = self._make_df(["AMEX 3782 822463 10005 CHARGE"])
        out = mask_dataframe(df)
        assert "822463" not in out["description"].iloc[0]

    def test_phone_in_description_masked(self):
        df = self._make_df(["CALL 800-555-1234 BILLING"])
        out = mask_dataframe(df)
        assert "555-1234" not in out["description"].iloc[0]

    def test_original_df_not_mutated(self):
        df = self._make_df(["CARD 4111 1111 1111 1234"])
        _ = mask_dataframe(df)
        assert "4111 1111 1111 1234" in df["description"].iloc[0]  # original unchanged

    def test_name_columns_replaced(self):
        df = pd.DataFrame({
            "description": ["PURCHASE"],
            "name":        ["John Doe"],
            "cardholder":  ["Jane Smith"],
        })
        out = mask_dataframe(df)
        assert out["name"].iloc[0] == "Account Holder"
        assert out["cardholder"].iloc[0] == "Account Holder"

    def test_nonpii_description_unchanged(self):
        text = "AMAZON PRIME MONTHLY FEE"
        df = self._make_df([text])
        out = mask_dataframe(df)
        assert out["description"].iloc[0] == text

    def test_multiple_rows(self):
        df = self._make_df([
            "NORMAL MERCHANT CHARGE",
            "CARD 4111 1111 1111 1234 SWIPE",
            "AMEX 3782 822463 10005",
            "ACCT 987654321098 TRANSFER",
        ])
        out = mask_dataframe(df)
        assert out["description"].iloc[0] == "NORMAL MERCHANT CHARGE"
        assert "4111 1111 1111 1234" not in out["description"].iloc[1]
        assert "822463" not in out["description"].iloc[2]
        assert "987654321098" not in out["description"].iloc[3]


# ═══════════════════════════════════════════════════════════════════════════════
#  FALSE POSITIVE GUARDS (must NOT be masked)
# ═══════════════════════════════════════════════════════════════════════════════

class TestFalsePositives:
    """Verify that legitimate non-PII data survives masking."""

    @pytest.mark.parametrize("text", [
        "AMOUNT $45.99",
        "ZIP CODE 94105",          # 5-digit ZIP
        "YEAR 2024 STATEMENT",     # 4-digit year
        "ORDER #1234 SHIPPED",     # 4-digit order
        "3 ITEMS $12.50 EACH",
        "TAX $3.50",
        "TOTAL $1,234.56",
    ])
    def test_innocent_text_not_masked(self, text):
        result = mask_text(text)
        # Allow minor whitespace changes, but key merchant/amount tokens must survive
        # Check that no asterisks were introduced
        assert "*" not in result, (
            f"False-positive masking: {text!r} → {result!r}"
        )
