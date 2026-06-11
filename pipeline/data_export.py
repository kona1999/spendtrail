"""
GDPR data-portability export (P010, Article 20).

Builds a single ZIP holding everything SpendTrail stores about a user, as
machine-readable JSON — one file per data domain. This complements T011 (right
to erasure): erasure deletes, portability hands it back.

Privacy invariants
-------------------
- `connections.json` carries connection METADATA only. It comes from
  `connection_repo.list_connections`, whose `_row_to_dict` never returns the
  encrypted credential blob — so Plaid tokens / exchange keys never leave here.
- `ai_usage.json` is token counts + cost only — never prompt or reply text.
- Account/card numbers were already masked to last-4 at parse time (Silver), so
  the transaction export inherits that masking.

All reads are RLS-scoped: the caller passes a `get_conn(user_id)` connection
that has `app.user_id` set, and the repos filter on it.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

import pandas as pd

from database.repos import (
    account_repo,
    ai_usage_repo,
    connection_repo,
    debt_repo,
    goal_repo,
    subscription_repo,
    tax_repo,
    transaction_repo,
    user_repo,
)


_README = (
    "SpendTrail — personal data export\n"
    "=================================\n\n"
    "This archive contains everything SpendTrail stores about your account, in\n"
    "machine-readable JSON (GDPR Article 20, right to data portability).\n\n"
    "Files:\n"
    "  user_profile.json   Your email, plan, and signup date.\n"
    "  transactions.json   Every transaction (bank, manual, and connector).\n"
    "  manual_entries.json Manually-entered income/expenses.\n"
    "  accounts.json       Tracked account balances.\n"
    "  debts.json          Debts / EMIs.\n"
    "  goals.json          Savings & spending goals.\n"
    "  subscriptions.json  Tracked subscriptions.\n"
    "  connections.json    Linked external connectors (metadata only — NO credentials).\n"
    "  tax_tags.json       Transactions you tagged tax-deductible.\n"
    "  ai_usage.json       AI token counts & cost (this month) — never prompt text.\n\n"
    "Account and card numbers were masked to their last 4 digits at import and\n"
    "are stored that way. Connector credentials are never included.\n"
)


def _df_records(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    """DataFrame → list of JSON-safe dicts (ISO dates, NaN→null)."""
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso"))


# The export sections, in archive order. Keys become "<key>.json".
def gather_user_data(conn, user_id: str) -> dict[str, Any]:
    """Collect every export section as JSON-serializable objects (RLS-scoped)."""
    plan = user_repo.get_plan(conn, user_id)
    return {
        "user_profile":    user_repo.get_profile(conn, user_id) or {},
        "transactions":    _df_records(transaction_repo.get_all_transactions(conn)),
        "manual_entries":  _df_records(transaction_repo.get_manual_transactions(conn, user_id)),
        "accounts":        account_repo.list_accounts(conn, user_id),
        "debts":           debt_repo.list_debts(conn, user_id),
        "goals":           goal_repo.list_goals(conn),
        "subscriptions":   subscription_repo.list_subscriptions(conn, user_id),
        "connections":     connection_repo.list_connections(conn, user_id),
        "tax_tags":        tax_repo.list_tax_transactions(conn, user_id),
        "ai_usage":        ai_usage_repo.monthly_usage(conn, user_id, plan),
    }


def build_zip(sections: dict[str, Any]) -> bytes:
    """Serialize each section to <name>.json inside an in-memory ZIP. Returns bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt", _README)
        for name, data in sections.items():
            zf.writestr(f"{name}.json", json.dumps(data, indent=2, default=str))
    return buf.getvalue()


def build_export(conn, user_id: str) -> bytes:
    """Convenience: gather + zip in one call."""
    return build_zip(gather_user_data(conn, user_id))
