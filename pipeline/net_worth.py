"""
Net-worth snapshot (T022).

Aggregates assets and liabilities from the three places SpendTrail tracks
balances:

  1. accounts table          — user-entered cash/savings/investment balances.
  2. card_accounts table     — credit-card statement balances parsed from PDFs.
  3. debts table             — explicit loans / EMIs with current_balance.

`compute_net_worth()` returns one structured dict; the UI renders it. No
Streamlit imports — safe to call from any context (CLI, API, tests).

Why two credit-card sources may both contribute
-----------------------------------------------
Most users let `card_accounts` (parsed from PDFs) be their canonical CC
balance. But a few power users may also manually add a `credit_card`
row in the `accounts` table for cards they don't upload statements for.
Both are summed; if you double-add the same card it'll double-count —
that's user-driven duplication, not a bug here.
"""

from typing import Any

from database.connection import get_conn
from database.repos import account_repo, balance_repo, card_repo, debt_repo


# account_type → human label + bucket. Anything not listed is treated as
# an asset under "Other" so we never silently drop a balance.
_ACCOUNT_TYPE_LABEL = {
    "checking":    ("Checking",    "asset"),
    "savings":     ("Savings",     "asset"),
    "investment":  ("Investment",  "asset"),
    "other":       ("Other",       "asset"),
    "credit_card": ("Credit Card", "liability"),
}


def _entry(name: str, type_label: str, amount: float, source: str) -> dict[str, Any]:
    return {
        "name":   name,
        "type":   type_label,
        "amount": round(float(amount), 2),
        "source": source,
    }


def compute_net_worth(user_id: str) -> dict[str, Any]:
    """
    Build a net-worth snapshot for the given user.

    Returns
    -------
    {
        "net_worth":          float,
        "assets_total":       float,
        "liabilities_total":  float,
        "assets":             [{"name", "type", "amount", "source"}, ...],
        "liabilities":        [{"name", "type", "amount", "source"}, ...],
        "has_data":           bool,
    }
    """
    assets: list[dict[str, Any]] = []
    liabilities: list[dict[str, Any]] = []

    with get_conn(user_id) as conn:
        accts = account_repo.list_accounts(conn, user_id)
        cards = card_repo.get_card_accounts(conn, user_id)
        debts = debt_repo.list_debts(conn, user_id)
        conn_balances = balance_repo.list_balances(conn, user_id)

    # ── 1. Manually entered accounts ─────────────────────────────────── #
    for a in accts:
        label, bucket = _ACCOUNT_TYPE_LABEL.get(
            a["account_type"], (a["account_type"].title(), "asset")
        )
        name = a.get("nickname") or f"{a['bank'].title()}"
        if a.get("last4"):
            name = f"{name} ····{a['last4']}"
        bal = float(a["current_balance"])
        if bucket == "asset":
            if bal != 0:
                assets.append(_entry(name, label, bal, "account"))
        else:
            # credit_card accounts manually added — balance owed = positive liability
            if bal != 0:
                liabilities.append(_entry(name, label, abs(bal), "account"))

    # ── 2. Credit cards parsed from statement PDFs ──────────────────── #
    for c in cards:
        bal = c.get("statement_balance")
        if bal is None or bal == 0:
            continue
        nick = c.get("nickname") or c.get("bank", "Card").title()
        liabilities.append(_entry(nick, "Credit Card", bal, "card_statement"))

    # ── 3. Explicit debts / loans / EMIs ─────────────────────────────── #
    for d in debts:
        bal = float(d.get("current_balance", 0) or 0)
        if bal <= 0:
            continue
        dtype = (d.get("debt_type") or "personal").replace("_", " ").title()
        liabilities.append(_entry(d["name"], dtype, bal, "debt"))

    # ── 4. Balance-shaped connectors (crypto wallets/exchanges) ───────── #
    for b in conn_balances:
        amt = float(b.get("amount", 0) or 0)
        if amt == 0:
            continue
        src = b.get("provider") or "connection"
        if b.get("kind") == "liability":
            liabilities.append(_entry(b["label"], "Connector", amt, src))
        else:
            assets.append(_entry(b["label"], "Crypto/Connector", amt, src))

    # Sort each bucket by amount desc so the largest contributors lead.
    assets.sort(key=lambda x: -x["amount"])
    liabilities.sort(key=lambda x: -x["amount"])

    assets_total = round(sum(a["amount"] for a in assets), 2)
    liab_total   = round(sum(l["amount"] for l in liabilities), 2)
    net          = round(assets_total - liab_total, 2)

    return {
        "net_worth":          net,
        "assets_total":       assets_total,
        "liabilities_total":  liab_total,
        "assets":             assets,
        "liabilities":        liabilities,
        "has_data":           bool(assets or liabilities),
    }
