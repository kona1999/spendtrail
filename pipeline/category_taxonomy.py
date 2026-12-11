"""
Single source of truth for spending categories.

`config/categories.yaml` defines the canonical taxonomy the categorizer emits
(e.g. "Housing & Bills", "Transport", "Subscriptions"). Some older sources — Plaid,
Splitwise and Apple Card mappings, manual entry — still emit a legacy short list
("Utilities", "Groceries", "Finance", ...). Budgets, goals, the forecast and the
50/30/20 split must see both as one taxonomy, so they fold legacy names through
`canonical()` at read time. Stored transactions are left as they are.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

_CATEGORIES_YAML = Path(__file__).resolve().parents[1] / "config" / "categories.yaml"

# Legacy category name → canonical categories.yaml name.
LEGACY_ALIASES: dict[str, str] = {
    "Utilities": "Housing & Bills",
    "Groceries": "Food",
    "Finance":   "Fees & Taxes",
    "Laundry":   "Misc",
    "Shared":    "Misc",   # Splitwise: uncategorised shared expense
}


@lru_cache(maxsize=1)
def expense_categories() -> list[str]:
    """Canonical expense categories, in categories.yaml order."""
    cfg = yaml.safe_load(_CATEGORIES_YAML.read_text()) or {}
    cats = [
        name for name, spec in (cfg.get("categories") or {}).items()
        if (spec or {}).get("type") == "expense"
    ]
    default = cfg.get("default_category", "Misc")
    if default not in cats:
        cats.append(default)
    return cats


def canonical(category: str | None) -> str | None:
    """Map a legacy category name to its canonical name (others pass through)."""
    if category is None:
        return None
    return LEGACY_ALIASES.get(category, category)


def canonicalize(df: pd.DataFrame, column: str = "category") -> pd.DataFrame:
    """Return a copy of `df` with legacy names in `column` folded to canonical ones."""
    if df.empty or column not in df.columns:
        return df
    out = df.copy()
    out[column] = out[column].map(lambda c: LEGACY_ALIASES.get(c, c))
    return out
