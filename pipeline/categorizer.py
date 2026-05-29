"""
Rule-based Transaction Categorizer.

The YAML config is a nested structure:
    categories:
      <Top-level>:
        type: income | expense | movement
        sub_categories:
          <Sub-cat>:
            keywords: [...]

`categorize()` returns a (category, sub_category, type) tuple.
`categorize_dataframe()` adds 'category', 'sub_category', and 'category_type'
columns to a transactions DataFrame.

Matching order: top-level categories scanned in YAML order; within each,
sub-categories in YAML order; first keyword substring match wins.

Manual overrides in `data/category_overrides.csv` take precedence and can
set either `category` or `category,sub_category` (comma-separated).
"""

import logging
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

CONFIG_PATH   = Path(__file__).parent.parent / "config" / "categories.yaml"
OVERRIDE_PATH = Path(__file__).parent.parent / "data" / "category_overrides.csv"


@lru_cache(maxsize=1)
def _load_categories() -> dict:
    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)


def _load_overrides() -> dict[str, tuple[str, str | None]]:
    """Return {keyword_upper: (category, sub_category|None)} from overrides CSV."""
    if not OVERRIDE_PATH.exists():
        return {}
    df = pd.read_csv(OVERRIDE_PATH)
    out: dict[str, tuple[str, str | None]] = {}
    for _, row in df.iterrows():
        kw = str(row["description_keyword"]).upper()
        cat = str(row["category"]).strip()
        sub = None
        # Allow "Food,Groceries" or separate sub_category column
        if "sub_category" in df.columns and pd.notna(row.get("sub_category")):
            sub = str(row["sub_category"]).strip()
        elif "," in cat:
            cat, sub = (s.strip() for s in cat.split(",", 1))
        out[kw] = (cat, sub)
    return out


def categorize(description: str) -> tuple[str, str, str]:
    """Classify a single description.

    Returns (category, sub_category, type) where type is one of
    'income' | 'expense' | 'movement'. Defaults from the YAML's
    `default_category` / `default_sub_category` keys.
    """
    config = _load_categories()
    categories = config.get("categories", {})
    default_cat = config.get("default_category", "Misc")
    default_sub = config.get("default_sub_category", "Other")

    desc_upper = description.upper() if description else ""

    # Manual overrides take precedence
    for keyword, (ovr_cat, ovr_sub) in _load_overrides().items():
        if keyword in desc_upper:
            cat_meta = categories.get(ovr_cat, {})
            cat_type = cat_meta.get("type", "expense")
            return ovr_cat, ovr_sub or default_sub, cat_type

    # Rule-based matching
    for cat_name, cat_meta in categories.items():
        cat_type = cat_meta.get("type", "expense")
        for sub_name, sub_meta in (cat_meta.get("sub_categories") or {}).items():
            for keyword in (sub_meta.get("keywords") or []):
                if keyword and keyword.upper() in desc_upper:
                    return cat_name, sub_name, cat_type

    # Default — type 'expense' so unknown debits show as misc spend
    return default_cat, default_sub, "expense"


def categorize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Add 'category', 'sub_category', 'category_type' columns.

    Full direction matrix:
      debit  + expense  → expense as-is  ✓
      debit  + income   → Misc/expense   (if sub in _NEVER_DEBIT_INCOME; guard
                          against stale overrides or mis-tagged transactions)
      debit  + movement → movement as-is ✓
      credit + income   → income  as-is  ✓  (e.g. payroll, freelance payout)
      credit + expense  → Income/Refund  ✓  (e.g. Uber credit = refund/return)
      credit + movement → movement as-is ✓  (e.g. Zelle received = movement)
      credit + Misc     → Income/Refund  ✓  (unmatched credits are likely refunds)

    Salary is excluded from _NEVER_DEBIT_INCOME so that legacy silver files
    whose PAYROLL rows are still tagged debit (pre-fix parser) don't get
    silently reclassified to Misc before _correct_direction() can run.
    """
    # Sub-categories that are unambiguously wrong as debits
    _NEVER_DEBIT_INCOME = {
        "Freelance", "Bonus", "Reimbursement",
        "Investment Income", "Cashback", "Scholarship", "Gift Received",
    }

    df = df.copy()

    # Fast-path: empty DataFrame — return with expected output columns added.
    if df.empty:
        for col in ("category", "sub_category", "category_type"):
            if col not in df.columns:
                df[col] = pd.Series(dtype=object)
        return df

    def _label(row):
        desc    = str(row.get("description", ""))
        cat, sub, ctype = categorize(desc)
        txn_type = str(row.get("transaction_type", "debit")).lower()

        # Unmatched credit → most likely a refund/return
        if cat == "Misc" and txn_type == "credit":
            return ("Income", "Refund", "income")

        # DIRECTION GUARD — only for sub-categories that can never be a debit.
        # Example: DES:SALE payment tagged as "Freelance Income" via a wrong
        # override must be an expense, not income.
        if ctype == "income" and txn_type == "debit" and sub in _NEVER_DEBIT_INCOME:
            logger.warning(
                f"Direction mismatch: '{desc[:60]}' → {cat}/{sub} (income) "
                f"but transaction_type=debit. Reclassifying to Misc/expense."
            )
            return ("Misc", "Other", "expense")

        # CREDIT + EXPENSE → Refund.  A bank credit whose description matches
        # an expense keyword (e.g. UBER, AMAZON, NETFLIX) is a returned or
        # reversed purchase, not a new spend.
        if ctype == "expense" and txn_type == "credit":
            return ("Income", "Refund", "income")

        return (cat, sub, ctype)

    labelled = df.apply(_label, axis=1, result_type="expand")
    labelled.columns = ["category", "sub_category", "category_type"]
    df = pd.concat([df, labelled], axis=1)

    logger.info(
        f"Categorized {len(df)} transactions. Top-level distribution:\n"
        f"{df['category'].value_counts().to_string()}"
    )
    return df
