"""
Splitwise connector (TC06, ADR 0002 D6).

Auth: a personal **API key** the user creates in Splitwise's developer console
and pastes (no OAuth redirect/callback). Stored encrypted via the existing
connection-credential machinery.

Emits both record kinds:
  - **Transactions** — your *owed share* of each expense becomes a spend
    transaction (Splitwise's `cost` is the group total; `owed_share` is the
    slice you're responsible for). Settlement "payments" are skipped — they
    move money between people, they aren't spend.
  - **Balances** — your net balance with each friend becomes a net-worth line:
    a positive Splitwise balance means the friend owes you (asset); negative
    means you owe them (liability).

Incremental: the cursor is an ISO timestamp passed back as `updated_after`.

Known v1 limitation: an expense deleted on Splitwise after a prior sync is
skipped (not re-inserted) but an already-stored transaction for it is not
removed — the upsert path has no delete. Tracked as a follow-up.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.logging import get_logger
from pipeline.connectors.base_connector import (
    AuthenticationError,
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    CanonicalTransaction,
    SyncError,
    SyncResult,
    register,
)

logger = get_logger(__name__)

_API_BASE = "https://secure.splitwise.com/api/v3.0"


def _to_float(val: Any) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def _parse_date(raw: str | None):
    """Splitwise dates are ISO 8601 (often with a trailing Z). Return a date."""
    if not raw:
        return datetime.now(timezone.utc).date()
    txt = str(raw).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(txt).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def _my_owed_share(expense: dict, my_id: int | str) -> float:
    """The current user's owed_share within an expense, or 0 if not involved."""
    for entry in expense.get("users", []) or []:
        uid = entry.get("user_id")
        if uid is None:
            uid = (entry.get("user") or {}).get("id")
        if str(uid) == str(my_id):
            return _to_float(entry.get("owed_share"))
    return 0.0


# Map Splitwise's own expense categories (parent + leaf names) onto SpendTrail's
# canonical categories so Splitwise spend flows into Budget and 50/30/20 (whose
# BUCKET_MAP only knows: Food, Groceries, Utilities, Health, Finance / Shopping,
# Travel, Entertainment, Laundry, Misc). Unknown / truly-uncategorized → "Shared".
_SPLITWISE_CATEGORY_MAP: dict[str, str] = {
    # Food and drink
    "food and drink": "Food", "dining out": "Food", "groceries": "Groceries",
    "liquor": "Entertainment",
    # Entertainment
    "entertainment": "Entertainment", "games": "Entertainment", "movies": "Entertainment",
    "music": "Entertainment", "sports": "Entertainment",
    # Transportation
    "transportation": "Travel", "bicycle": "Travel", "bus/train": "Travel", "car": "Travel",
    "gas/fuel": "Travel", "hotel": "Travel", "parking": "Travel", "plane": "Travel", "taxi": "Travel",
    # Utilities (+ housing-as-needs)
    "utilities": "Utilities", "cleaning": "Utilities", "electricity": "Utilities", "gas": "Utilities",
    "heat": "Utilities", "trash": "Utilities", "tv/phone/internet": "Utilities", "water": "Utilities",
    "rent": "Utilities", "mortgage": "Utilities",
    # Home
    "electronics": "Shopping", "furniture": "Shopping", "household supplies": "Shopping",
    "maintenance": "Misc", "services": "Misc", "pets": "Misc", "home": "Misc",
    # Life
    "medical expenses": "Health", "insurance": "Finance", "clothing": "Shopping",
    "education": "Misc", "childcare": "Misc", "gifts": "Shopping", "taxes": "Finance", "life": "Misc",
    # Catch-alls
    "general": "Shared", "uncategorized": "Shared", "other": "Shared",
}


def _map_category(expense: dict) -> str:
    """SpendTrail category for a Splitwise expense, from its category name."""
    name = ((expense.get("category") or {}).get("name") or "").strip().lower()
    return _SPLITWISE_CATEGORY_MAP.get(name, "Shared")


def expense_to_transaction(expense: dict, my_id: int | str) -> CanonicalTransaction | None:
    """
    Map one Splitwise expense to the user's spend transaction, or None to skip
    (settlement payment, deleted, or the user owes nothing on it).
    """
    if expense.get("payment"):            # money transfer between people, not spend
        return None
    if expense.get("deleted_at"):         # deleted upstream — don't re-create
        return None
    owed = _my_owed_share(expense, my_id)
    if owed <= 0:
        return None
    sw_cat = (expense.get("category") or {}).get("name")
    return CanonicalTransaction(
        external_id=f"splitwise:expense:{expense['id']}",
        date=_parse_date(expense.get("date") or expense.get("created_at")),
        description=(expense.get("description") or "Splitwise expense").strip(),
        amount=round(owed, 2),
        transaction_type="debit",
        currency=expense.get("currency_code") or "USD",
        category=_map_category(expense),
        category_type="expense",
        metadata={"cost": expense.get("cost"), "group_id": expense.get("group_id"),
                  "splitwise_category": sw_cat},
    )


def friend_to_balances(friend: dict) -> list[BalanceSnapshot]:
    """Map a friend's per-currency net balance to net-worth lines."""
    name = " ".join(p for p in [friend.get("first_name"), friend.get("last_name")] if p) or "Friend"
    out: list[BalanceSnapshot] = []
    for bal in friend.get("balance", []) or []:
        amt = _to_float(bal.get("amount"))
        if amt == 0:
            continue
        currency = bal.get("currency_code") or "USD"
        out.append(
            BalanceSnapshot(
                external_id=f"splitwise:friend:{friend.get('id')}:{currency}",
                label=f"{name} (Splitwise)",
                amount=abs(amt),
                # Positive Splitwise balance = the friend owes you → your asset.
                kind=BalanceKind.ASSET if amt > 0 else BalanceKind.LIABILITY,
                currency=currency,
                metadata={"friend_id": friend.get("id")},
            )
        )
    return out


class SplitwiseClient:
    """Thin read-only wrapper over the Splitwise REST API (bearer = personal key)."""

    def __init__(self, api_key: str):
        self._key = api_key

    def _get(self, path: str, params: dict | None = None) -> dict:
        import httpx  # lazy — offline tests never import it

        try:
            resp = httpx.get(
                f"{_API_BASE}/{path}",
                params=params or {},
                headers={"Authorization": f"Bearer {self._key}", "accept": "application/json"},
                timeout=20.0,
            )
        except Exception as exc:  # network error
            raise SyncError(f"Splitwise request failed: {exc}") from exc
        if resp.status_code in (401, 403):
            raise AuthenticationError("Splitwise rejected the API key (401/403).")
        if resp.status_code >= 400:
            raise SyncError(f"Splitwise returned HTTP {resp.status_code}")
        return resp.json()

    def current_user_id(self) -> int:
        return int(self._get("get_current_user")["user"]["id"])

    def expenses(self, updated_after: str | None) -> list[dict]:
        params = {"limit": 0}            # 0 = no limit (all)
        if updated_after:
            params["updated_after"] = updated_after
        return self._get("get_expenses", params).get("expenses", []) or []

    def friends(self) -> list[dict]:
        return self._get("get_friends").get("friends", []) or []


def make_client(api_key: str) -> SplitwiseClient:
    """Factory seam so tests can inject a fake client."""
    return SplitwiseClient(api_key)


@register
class SplitwiseConnector(BaseConnector):
    provider = "splitwise"
    requires_credentials = True
    requires_read_only_key = False       # personal key; we only call read endpoints

    def __init__(self) -> None:
        self._api_key: str | None = None

    def authenticate(self, credentials: dict[str, Any]) -> None:
        key = (credentials or {}).get("api_key")
        if not key or not str(key).strip():
            raise AuthenticationError("A Splitwise API key is required.")
        self._api_key = str(key).strip()

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._api_key:
            raise AuthenticationError("authenticate() must be called before sync()")
        client = make_client(self._api_key)

        my_id = client.current_user_id()

        transactions = []
        for exp in client.expenses(updated_after=cursor):
            txn = expense_to_transaction(exp, my_id)
            if txn is not None:
                transactions.append(txn)

        balances = []
        for fr in client.friends():
            balances.extend(friend_to_balances(fr))

        new_cursor = datetime.now(timezone.utc).isoformat()
        logger.info(
            "splitwise_synced",
            transactions=len(transactions), balances=len(balances),
        )
        return SyncResult(transactions=transactions, balances=balances, cursor=new_cursor)

    def verify(self) -> None:
        if not self._api_key:
            raise AuthenticationError("authenticate() must be called before verify()")
        make_client(self._api_key).current_user_id()
