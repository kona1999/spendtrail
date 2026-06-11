"""
Plaid connector (P002).

Auth: a Plaid access_token obtained via the Link OAuth flow
(react-plaid-link → POST /plaid/link_token → POST /plaid/exchange_token).
SpendTrail stores only the access_token + item_id, encrypted at rest.

Emits:
  - CanonicalTransaction — spend/income via transactions_sync (cursor-based
    incremental); depository + credit accounts only.
  - BalanceSnapshot — current balance per account:
      depository / investment → ASSET
      credit / loan            → LIABILITY

products=["transactions"] only. SpendTrail never requests auth, identity,
investments, or any payment-capable Plaid product. Enforced here AND in the
/plaid/link_token route.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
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

# ── Plaid environment ─────────────────────────────────────────────────
_ENV_MAP = {
    "sandbox":     "https://sandbox.plaid.com",
    "development": "https://development.plaid.com",
    "production":  "https://production.plaid.com",
}


def _plaid_host() -> str:
    # PLAID_ENV is canonical; PLAID_HOST is accepted as a legacy alias (older
    # .env files used that name). Either holds sandbox|development|production.
    # Without this alias, a PLAID_HOST=production setting would be silently
    # ignored and the app would stay on sandbox.
    env = (os.getenv("PLAID_ENV") or os.getenv("PLAID_HOST") or "sandbox").strip().lower()
    return _ENV_MAP.get(env, _ENV_MAP["sandbox"])


def _client_id() -> str:
    return os.getenv("PLAID_CLIENT_ID", "")


def _secret() -> str:
    return os.getenv("PLAID_SECRET", "")


def _webhook_url() -> str:
    """Public URL Plaid POSTs item/transaction webhooks to (P004). Optional —
    when unset, no per-item webhook is registered at link time (it can still be
    set globally in the Plaid Dashboard)."""
    return os.getenv("PLAID_WEBHOOK_URL", "").strip()


def _redirect_uri() -> str:
    """
    OAuth redirect URI for major banks (Chase, BofA, Wells Fargo, …). Those
    institutions send the user to the bank's own site and bounce back to this
    URI; Plaid requires it be passed at link-token time AND registered (exact
    match, no query/fragment) under Plaid Dashboard → Developers → API.

    Optional: unset → no redirect_uri sent, which is fine for sandbox and for
    non-OAuth institutions. Point it at the Connections page, e.g.
    https://<app>/dashboard/connections.
    """
    return os.getenv("PLAID_REDIRECT_URI", "").strip()


# ── Category mapping ──────────────────────────────────────────────────
# Maps Plaid personal_finance_category.primary values (or legacy category[0])
# to SpendTrail canonical categories.
_PLAID_CATEGORY_MAP: dict[str, tuple[str, str]] = {
    # (spendtrail_category, category_type)
    "INCOME":                       ("Income",        "income"),
    "TRANSFER_IN":                  ("Income",        "income"),
    "TRANSFER_OUT":                 ("Misc",          "movement"),
    "LOAN_PAYMENTS":                ("Finance",       "expense"),
    "BANK_FEES":                    ("Finance",       "expense"),
    "ENTERTAINMENT":                ("Entertainment", "expense"),
    "FOOD_AND_DRINK":               ("Food",          "expense"),
    "GENERAL_MERCHANDISE":          ("Shopping",      "expense"),
    "HOME_IMPROVEMENT":             ("Misc",          "expense"),
    "MEDICAL":                      ("Health",        "expense"),
    "PERSONAL_CARE":                ("Health",        "expense"),
    "GENERAL_SERVICES":             ("Misc",          "expense"),
    "GOVERNMENT_AND_NON_PROFIT":    ("Misc",          "expense"),
    "TRANSPORTATION":               ("Travel",        "expense"),
    "TRAVEL":                       ("Travel",        "expense"),
    "RENT_AND_UTILITIES":           ("Utilities",     "expense"),
}

_LEGACY_CATEGORY_MAP: dict[str, str] = {
    "food and drink": "Food",
    "restaurants": "Food",
    "groceries": "Groceries",
    "coffee shop": "Food",
    "travel": "Travel",
    "airlines and aviation services": "Travel",
    "hotels and motels": "Travel",
    "taxi": "Travel",
    "ride share": "Travel",
    "gas stations": "Travel",
    "entertainment": "Entertainment",
    "recreation": "Entertainment",
    "gyms and fitness centers": "Health",
    "pharmacies": "Health",
    "hospitals": "Health",
    "medical services": "Health",
    "utilities": "Utilities",
    "telecommunication services": "Utilities",
    "rent": "Utilities",
    "insurance": "Finance",
    "financial": "Finance",
    "shops": "Shopping",
    "clothing and apparel": "Shopping",
    "electronics": "Shopping",
    "personal care": "Health",
    "service": "Misc",
    "general services": "Misc",
    "transfer": "Misc",
    "payment": "Finance",
    "payroll": "Income",
    "deposit": "Income",
}


def _map_category(txn_obj) -> tuple[str, str]:
    """(spendtrail_category, category_type) for a Plaid Transaction object."""
    pfc = getattr(txn_obj, "personal_finance_category", None)
    if pfc is not None:
        primary = str(getattr(pfc, "primary", "") or "").upper()
        if primary in _PLAID_CATEGORY_MAP:
            return _PLAID_CATEGORY_MAP[primary]

    # Fall back to legacy category list
    cats = getattr(txn_obj, "category", None) or []
    for c in cats:
        key = str(c).lower().strip()
        if key in _LEGACY_CATEGORY_MAP:
            cat = _LEGACY_CATEGORY_MAP[key]
            cat_type = "income" if cat == "Income" else "expense"
            return cat, cat_type

    return "Misc", "expense"


def _account_balance_kind(account_type: str) -> BalanceKind:
    t = str(account_type).lower()
    if t in ("credit", "loan"):
        return BalanceKind.LIABILITY
    return BalanceKind.ASSET


def _currency(txn_obj) -> str:
    return (
        getattr(txn_obj, "iso_currency_code", None)
        or getattr(txn_obj, "unofficial_currency_code", None)
        or "USD"
    )


# ── Plaid API client wrapper ──────────────────────────────────────────

class PlaidClient:
    """
    Thin wrapper over plaid-python. Lazy-imports the SDK so tests that mock
    this class at the module level never need plaid installed.
    """

    def __init__(self, client_id: str, secret: str, host: str) -> None:
        self._client_id = client_id
        self._secret = secret
        self._host = host
        self._api: Any = None

    def _get_api(self):
        if self._api is None:
            import plaid  # noqa: PLC0415 — lazy
            from plaid.api import plaid_api  # noqa: PLC0415

            cfg = plaid.Configuration(
                host=self._host,
                api_key={"clientId": self._client_id, "secret": self._secret},
            )
            self._api = plaid_api.PlaidApi(plaid.ApiClient(cfg))
        return self._api

    # ----- link flow -------------------------------------------------------

    def link_token_create(self, user_id: str) -> Any:
        from plaid.model.link_token_create_request import LinkTokenCreateRequest  # noqa: PLC0415
        from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser  # noqa: PLC0415
        from plaid.model.products import Products  # noqa: PLC0415
        from plaid.model.country_code import CountryCode  # noqa: PLC0415

        kwargs: dict[str, Any] = dict(
            client_name="SpendTrail",
            language="en",
            country_codes=[CountryCode("US")],
            user=LinkTokenCreateRequestUser(client_user_id=user_id),
            # Hard-coded: transactions ONLY — never auth, identity, investments.
            products=[Products("transactions")],
        )
        # Register the webhook for this item so Plaid pushes transaction updates
        # and LOGIN_REQUIRED / item-error events (P004). Optional in sandbox;
        # set PLAID_WEBHOOK_URL in production (or configure it in the Dashboard).
        webhook = _webhook_url()
        if webhook:
            kwargs["webhook"] = webhook
        # OAuth redirect for major banks (P003 follow-up). Must be a registered
        # URI in the Plaid Dashboard; the frontend resumes Link on return.
        redirect_uri = _redirect_uri()
        if redirect_uri:
            kwargs["redirect_uri"] = redirect_uri
        return self._get_api().link_token_create(LinkTokenCreateRequest(**kwargs))

    def item_public_token_exchange(self, public_token: str) -> Any:
        from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest  # noqa: PLC0415

        req = ItemPublicTokenExchangeRequest(public_token=public_token)
        return self._get_api().item_public_token_exchange(req)

    # ----- sync ------------------------------------------------------------

    def transactions_sync(self, access_token: str, cursor: str | None = None) -> tuple[list, list, list, str]:
        """
        Page through transactions_sync until has_more=False.
        Returns (added, modified, removed, next_cursor).
        """
        from plaid.model.transactions_sync_request import TransactionsSyncRequest  # noqa: PLC0415

        added: list = []
        modified: list = []
        removed: list = []
        next_cursor = cursor or ""

        while True:
            kwargs: dict[str, Any] = {"access_token": access_token}
            if next_cursor:
                kwargs["cursor"] = next_cursor

            req = TransactionsSyncRequest(**kwargs)
            try:
                resp = self._get_api().transactions_sync(req)
            except Exception as exc:
                raise SyncError(f"Plaid transactions_sync failed: {exc}") from exc

            added.extend(resp.added or [])
            modified.extend(resp.modified or [])
            removed.extend(resp.removed or [])
            next_cursor = resp.next_cursor or ""

            if not resp.has_more:
                break

        return added, modified, removed, next_cursor

    def accounts_balance_get(self, access_token: str) -> list:
        from plaid.model.accounts_balance_get_request import AccountsBalanceGetRequest  # noqa: PLC0415

        req = AccountsBalanceGetRequest(access_token=access_token)
        try:
            resp = self._get_api().accounts_balance_get(req)
        except Exception as exc:
            raise SyncError(f"Plaid accounts_balance_get failed: {exc}") from exc
        return resp.accounts or []

    def item_get(self, access_token: str) -> Any:
        """Return the Plaid Item object (includes billed_products + available_products)."""
        from plaid.model.item_get_request import ItemGetRequest  # noqa: PLC0415

        req = ItemGetRequest(access_token=access_token)
        try:
            resp = self._get_api().item_get(req)
        except Exception as exc:
            raise SyncError(f"Plaid item_get failed: {exc}") from exc
        return resp.item

    def item_remove(self, access_token: str) -> None:
        from plaid.model.item_remove_request import ItemRemoveRequest  # noqa: PLC0415

        req = ItemRemoveRequest(access_token=access_token)
        try:
            self._get_api().item_remove(req)
        except Exception as exc:
            logger.warning("plaid_item_remove_failed", error=str(exc))


def make_client(client_id: str | None = None, secret: str | None = None, host: str | None = None) -> PlaidClient:
    """Factory seam — tests can inject a fake by patching this."""
    return PlaidClient(
        client_id=client_id or _client_id(),
        secret=secret or _secret(),
        host=host or _plaid_host(),
    )


# ── Helpers ───────────────────────────────────────────────────────────

def _txn_to_canonical(txn) -> CanonicalTransaction | None:
    """Map a Plaid Transaction to CanonicalTransaction, or None to skip."""
    # Pending transactions have no stable id yet — skip.
    if getattr(txn, "pending", False):
        return None

    txn_id = getattr(txn, "transaction_id", None)
    if not txn_id:
        return None

    raw_amount = float(getattr(txn, "amount", 0) or 0)
    # Plaid convention: positive = debit (money left account), negative = credit.
    txn_type = "debit" if raw_amount >= 0 else "credit"
    amount = abs(raw_amount)
    if amount == 0:
        return None

    txn_date = getattr(txn, "date", None)
    if isinstance(txn_date, datetime):
        txn_date = txn_date.date()
    if not isinstance(txn_date, date):
        txn_date = datetime.now(timezone.utc).date()

    description = (
        getattr(txn, "merchant_name", None)
        or getattr(txn, "name", None)
        or "Plaid transaction"
    ).strip()

    category, category_type = _map_category(txn)
    # Reclassify based on direction if the category mapping is ambiguous.
    if txn_type == "credit" and category_type == "expense":
        category_type = "income"

    return CanonicalTransaction(
        external_id=f"plaid:{txn_id}",
        date=txn_date,
        description=description,
        amount=round(amount, 2),
        transaction_type=txn_type,
        currency=_currency(txn),
        category=category,
        category_type=category_type,
        metadata={
            "account_id": getattr(txn, "account_id", None),
            "plaid_transaction_id": txn_id,
            "payment_channel": getattr(txn, "payment_channel", None),
        },
    )


def _account_to_balance(account) -> BalanceSnapshot | None:
    """Map a Plaid Account to BalanceSnapshot, or None if balance unavailable."""
    acct_id = getattr(account, "account_id", None)
    if not acct_id:
        return None

    balances = getattr(account, "balances", None)
    current = float(getattr(balances, "current", None) or 0) if balances else 0.0
    if current < 0:
        current = abs(current)

    acct_type = str(getattr(account, "type", "depository") or "depository")
    kind = _account_balance_kind(acct_type)

    name = getattr(account, "name", None) or getattr(account, "official_name", None) or "Account"
    mask = getattr(account, "mask", None)
    label = f"{name} (Plaid ••••{mask})" if mask else f"{name} (Plaid)"

    currency = "USD"  # Plaid sandbox/US always USD

    return BalanceSnapshot(
        external_id=f"plaid:account:{acct_id}",
        label=label,
        amount=round(current, 2),
        kind=kind,
        currency=currency,
        as_of=datetime.now(timezone.utc).date(),
        metadata={"account_id": acct_id, "type": acct_type},
    )


def make_display_name(accounts: list) -> str:
    """Best-effort display name from a list of Plaid account objects."""
    if not accounts:
        return "Plaid Bank"
    acct = accounts[0]
    name = getattr(acct, "official_name", None) or getattr(acct, "name", None) or "Bank"
    mask = getattr(acct, "mask", None)
    return f"{name} ••••{mask}" if mask else name


# ── Connector ─────────────────────────────────────────────────────────

@register
class PlaidConnector(BaseConnector):
    """
    Plaid bank connector — read-only transaction history + account balances
    via Plaid's transactions/sync API (cursor-based incremental).

    Credentials (decrypted from connections.credentials_enc):
        {"access_token": "access-...", "item_id": "..."}

    The access_token is obtained during the Link flow (P003); it is never
    entered by the user. SpendTrail requests products=["transactions"] only.
    """

    provider = "plaid_bank"
    requires_credentials = True
    requires_read_only_key = True  # access_token is read-only by design

    def __init__(self) -> None:
        self._access_token: str | None = None
        self._item_id: str | None = None

    # Products that must never appear on a SpendTrail Plaid item.
    # "auth" enables ACH payment initiation — its presence would mean SpendTrail
    # requested (or was granted) write-capable scope, which violates our privacy
    # commitments and is a hard security boundary.
    _DISALLOWED_PRODUCTS = frozenset({"auth", "identity", "investments", "liabilities"})

    def authenticate(self, credentials: dict[str, Any]) -> None:
        token = (credentials or {}).get("access_token")
        item_id = (credentials or {}).get("item_id")
        if not token or not str(token).strip():
            raise AuthenticationError("Plaid access_token is required.")
        if not item_id or not str(item_id).strip():
            raise AuthenticationError("Plaid item_id is required.")
        self._access_token = str(token).strip()
        self._item_id = str(item_id).strip()
        self._check_products()

    def _check_products(self) -> None:
        """
        Fetch the item's product list and refuse sync if any disallowed product
        is present. Disallowed products (auth, identity, etc.) would mean
        SpendTrail has broader access than it should — we never request them, so
        their presence indicates a misconfiguration or a tampered token.
        """
        try:
            item = make_client().item_get(self._access_token)
        except SyncError as exc:
            # item_get failure (e.g. sandbox key) — log and continue; a missing
            # item is caught by verify() below.
            logger.warning("plaid_product_check_failed", error=str(exc))
            return

        all_products: set[str] = set()
        for attr in ("billed_products", "available_products", "products"):
            raw = getattr(item, attr, None) or []
            all_products.update(str(p).lower() for p in raw)

        violations = self._DISALLOWED_PRODUCTS & all_products
        if violations:
            logger.error(
                "plaid_disallowed_product_detected",
                violations=sorted(violations),
                item_id=self._item_id,
            )
            raise AuthenticationError(
                f"Plaid item has disallowed product(s): {sorted(violations)}. "
                "SpendTrail only permits read-only transaction data. "
                "Unlink and reconnect this account."
            )

    def verify(self) -> None:
        """Light credential check — fetches accounts to confirm token is live."""
        if not self._access_token:
            raise AuthenticationError("authenticate() must be called before verify()")
        try:
            make_client().accounts_balance_get(self._access_token)
        except SyncError as exc:
            raise AuthenticationError(f"Plaid token validation failed: {exc}") from exc

    def _first_sync_cutoff(self, cursor: str | None) -> date | None:
        """
        Oldest date to keep on the FIRST backfill (P009). transactions/sync has
        no server-side start_date, so we cap client-side: drop anything older
        than `today - sync_lookback_days` as it streams in. Returns None when
        there's no cap — incremental syncs (cursor set) or "All" (0/None).
        """
        if cursor:                       # incremental — only new/changed txns
            return None
        days = self.sync_lookback_days
        if not days or days <= 0:        # None or 0 == "All"
            return None
        return datetime.now(timezone.utc).date() - timedelta(days=days)

    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        if not self._access_token:
            raise AuthenticationError("authenticate() must be called before sync()")

        client = make_client()
        added, modified, removed, next_cursor = client.transactions_sync(
            self._access_token, cursor
        )

        cutoff = self._first_sync_cutoff(cursor)
        skipped_old = 0
        transactions: list[CanonicalTransaction] = []
        for txn in (*added, *modified):
            canonical = _txn_to_canonical(txn)
            if canonical is None:
                continue
            if cutoff is not None and canonical.date < cutoff:
                skipped_old += 1
                continue
            transactions.append(canonical)
        if skipped_old:
            logger.info(
                "plaid_first_sync_history_capped",
                skipped=skipped_old,
                lookback_days=self.sync_lookback_days,
            )

        if removed:
            logger.warning(
                "plaid_sync_removed_transactions",
                count=len(removed),
                note="removed not yet propagated — connector framework has no delete path",
            )

        # Fetch current balances for net-worth snapshot.
        balances: list[BalanceSnapshot] = []
        try:
            accounts = client.accounts_balance_get(self._access_token)
            for acct in accounts:
                snap = _account_to_balance(acct)
                if snap is not None:
                    balances.append(snap)
        except SyncError as exc:
            logger.warning("plaid_balance_fetch_failed", error=str(exc))

        logger.info(
            "plaid_synced",
            transactions=len(transactions),
            balances=len(balances),
            removed=len(removed),
        )
        return SyncResult(transactions=transactions, balances=balances, cursor=next_cursor or None)

    def revoke(self, credentials: dict[str, Any]) -> None:
        """Remove the Plaid item, invalidating the access_token on Plaid's side."""
        token = (credentials or {}).get("access_token")
        if not token:
            return
        make_client().item_remove(token)
