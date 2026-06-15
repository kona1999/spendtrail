"""
Base connector — all external connectors inherit from this.

Defines the framework contract (ADR 0002):
  - the canonical records a connector emits (`CanonicalTransaction`,
    `BalanceSnapshot`) and the result envelope (`SyncResult`),
  - the `BaseConnector` ABC every connector implements
    (`authenticate()` + `sync(user_id, since)`),
  - a lightweight provider registry mirroring `pipeline.detector.get_parser`.

Why two record kinds (D2 / D6): most connectors emit spend/income
*transactions*, but some sources are balance-shaped — a Splitwise net balance
or a crypto holding is a **net-worth ledger line**, not spend, and must not be
double-counted as a transaction. A connector may emit either or both.

The transaction contract mirrors `database.repos.transaction_repo` /
`pipeline.parsers.base_parser.STANDARD_COLUMNS`:
positive `amount`, `transaction_type` in {'debit','credit'}. The new field is
`external_id` — the provider's stable record id — which (with the connector's
`source`) is the idempotent **upsert** key continuously-polled sources need
(wired into the schema in TC02).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any


# ------------------------------------------------------------------ #
#  ERRORS                                                             #
# ------------------------------------------------------------------ #
class ConnectorError(Exception):
    """Base class for all connector failures."""


class AuthenticationError(ConnectorError):
    """Raised when credentials are missing, invalid, expired, or rejected."""


class SyncError(ConnectorError):
    """Raised when a sync fails after successful authentication (API/network/parse)."""


# ------------------------------------------------------------------ #
#  CANONICAL OUTPUT CONTRACT                                          #
# ------------------------------------------------------------------ #
VALID_TXN_TYPES = ("debit", "credit")
VALID_CATEGORY_TYPES = ("income", "expense", "movement")

# Providers SpendTrail intends to support (ADR 0002 D6). Used to validate a
# connection at link time; the concrete implementation may register later
# (TC05–TC07), so this is intentionally broader than `available_providers()`.
KNOWN_PROVIDERS = ("plaid_bank", "crypto_wallet", "splitwise", "crypto_exchange", "salt_edge", "india_aa")


@dataclass
class CanonicalTransaction:
    """
    One spend/income record emitted by a connector.

    Maps onto the `transactions` table (see `transaction_repo.insert_silver_batch`).
    `amount` is always positive; direction is carried by `transaction_type`.
    `external_id` is the provider's stable id for this record and, together with
    the connector's `source`, forms the upsert key (TC02) so re-syncs of a
    mutable source update rather than duplicate.
    """

    external_id: str
    date: date
    description: str
    amount: float
    transaction_type: str = "debit"           # 'debit' (spend) | 'credit' (income/refund)
    currency: str = "USD"
    category: str | None = None
    category_type: str | None = None          # 'income' | 'expense' | 'movement'
    payment_mode: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "CanonicalTransaction":
        """Enforce the contract; raise ValueError on violation. Returns self."""
        if not str(self.external_id).strip():
            raise ValueError("CanonicalTransaction.external_id must be non-empty")
        if not isinstance(self.date, (date, datetime)):
            raise ValueError(f"CanonicalTransaction.date must be a date, got {type(self.date)!r}")
        if not str(self.description).strip():
            raise ValueError("CanonicalTransaction.description must be non-empty")
        try:
            amt = float(self.amount)
        except (TypeError, ValueError):
            raise ValueError(f"CanonicalTransaction.amount must be numeric, got {self.amount!r}")
        if amt <= 0:
            raise ValueError(
                f"CanonicalTransaction.amount must be positive (direction is carried by "
                f"transaction_type); got {amt}"
            )
        if self.transaction_type not in VALID_TXN_TYPES:
            raise ValueError(
                f"CanonicalTransaction.transaction_type must be one of {VALID_TXN_TYPES}, "
                f"got {self.transaction_type!r}"
            )
        if self.category_type is not None and self.category_type not in VALID_CATEGORY_TYPES:
            raise ValueError(
                f"CanonicalTransaction.category_type must be one of {VALID_CATEGORY_TYPES} or None, "
                f"got {self.category_type!r}"
            )
        return self


class BalanceKind(str, Enum):
    """Which side of net worth a balance snapshot sits on (T022)."""

    ASSET = "asset"
    LIABILITY = "liability"


@dataclass
class BalanceSnapshot:
    """
    One net-worth ledger line emitted by a connector — a crypto holding (asset)
    or a Splitwise/loan balance (asset if owed to the user, liability if owed by).

    `amount` is the absolute value in `currency`; `kind` carries the side.
    These feed net worth (T022), NOT the transaction/spend tables — keeping a
    holding's market value out of "spend" avoids double counting.
    """

    external_id: str
    label: str
    amount: float
    kind: BalanceKind
    currency: str = "USD"
    as_of: date | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "BalanceSnapshot":
        """Enforce the contract; raise ValueError on violation. Returns self."""
        if not str(self.external_id).strip():
            raise ValueError("BalanceSnapshot.external_id must be non-empty")
        if not str(self.label).strip():
            raise ValueError("BalanceSnapshot.label must be non-empty")
        try:
            amt = float(self.amount)
        except (TypeError, ValueError):
            raise ValueError(f"BalanceSnapshot.amount must be numeric, got {self.amount!r}")
        if amt < 0:
            raise ValueError(
                f"BalanceSnapshot.amount must be non-negative (side is carried by kind); got {amt}"
            )
        if not isinstance(self.kind, BalanceKind):
            # Allow the string form too, but normalize so downstream sees the enum.
            try:
                self.kind = BalanceKind(self.kind)
            except ValueError:
                raise ValueError(
                    f"BalanceSnapshot.kind must be a BalanceKind, got {self.kind!r}"
                )
        return self


@dataclass
class SyncResult:
    """
    Envelope returned by `BaseConnector.sync()`.

    - `transactions` — spend/income records to upsert into the transaction store.
    - `balances`     — net-worth ledger lines for the current point in time.
    - `cursor`       — opaque watermark to persist on the connection and pass
      back as `since` next sync (incremental polling, ADR D4). `None` means a
      full sync with no resumable position.
    """

    transactions: list[CanonicalTransaction] = field(default_factory=list)
    balances: list[BalanceSnapshot] = field(default_factory=list)
    cursor: str | None = None

    def validate(self) -> "SyncResult":
        """Validate every contained record. Returns self."""
        for txn in self.transactions:
            txn.validate()
        for bal in self.balances:
            bal.validate()
        return self

    @property
    def is_empty(self) -> bool:
        return not self.transactions and not self.balances


# ------------------------------------------------------------------ #
#  BASE CONNECTOR                                                     #
# ------------------------------------------------------------------ #
class BaseConnector(ABC):
    """
    Abstract base class for all external connectors.

    Lifecycle:
        c = SomeConnector()
        c.authenticate(credentials)          # decrypted creds from the connections row
        result = c.sync(user_id, since=...)  # pull + normalize to canonical records

    Subclasses must set a unique `provider` key and register themselves with
    `@register` so the sync worker can resolve them by name.
    """

    #: Unique provider key, e.g. "splitwise", "crypto_wallet", "crypto_exchange".
    provider: str = ""

    #: False for secret-less connectors (e.g. a public crypto address).
    requires_credentials: bool = True

    #: True for connectors that must only ever be given read-only API keys
    #: (exchanges). The link flow surfaces this in the consent disclosure, and
    #: implementations should reject write-capable keys in `authenticate()`.
    requires_read_only_key: bool = False

    #: First-sync history cap in days, set by the sync worker from the
    #: connection's `sync_lookback_days` (P009) before `sync()` is called.
    #: 0 / None = no cap. Only connectors that backfill full history (Plaid)
    #: honor it; balance-only connectors ignore it.
    sync_lookback_days: int | None = None

    @abstractmethod
    def authenticate(self, credentials: dict[str, Any]) -> None:
        """
        Establish an authenticated session from the (decrypted) stored credentials.

        Implementations should raise `AuthenticationError` on missing/invalid
        credentials rather than failing later inside `sync()`.
        """
        raise NotImplementedError

    @abstractmethod
    def sync(self, user_id: str, cursor: str | None = None) -> SyncResult:
        """
        Pull data from the provider and return normalized canonical records.

        `cursor` is the opaque watermark this connector returned on the previous
        sync (None on first run → full backfill). It is symmetric with
        `SyncResult.cursor`: whatever a connector emits is handed straight back
        next time, so each provider chooses its own encoding (an ISO timestamp,
        an API page token, etc.). Implementations should return a `SyncResult`
        whose `cursor` advances the watermark, and should raise `SyncError` on
        failure. Callers are expected to `.validate()` the result before writing.
        """
        raise NotImplementedError

    def revoke(self, credentials: dict[str, Any]) -> None:
        """
        Best-effort upstream revocation of the stored credential (OAuth token,
        API key) when a connection is unlinked or the account is deleted.

        Default is a no-op — secret-less connectors (public addresses) and
        providers without a revocation API need do nothing; the encrypted row is
        destroyed by the DB cascade regardless. Override for providers that
        expose a token-revoke endpoint so the grant is also killed on their side.
        Implementations should be idempotent and may raise on failure (callers
        treat revocation as best-effort and never block erasure on it).
        """
        return None

    def verify(self) -> None:
        """
        Optional lightweight credential check after `authenticate()`.

        Connectors that can cheaply validate a token without importing data
        should override this so link-time validation catches bad credentials
        before they are encrypted and stored.
        """
        return None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # `provider` is required on concrete (non-abstract) subclasses; enforced
        # lazily at registration time so abstract intermediates are allowed.

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<{type(self).__name__} provider={self.provider!r}>"


# ------------------------------------------------------------------ #
#  REGISTRY  (mirrors pipeline.detector.get_parser)                  #
# ------------------------------------------------------------------ #
_REGISTRY: dict[str, type[BaseConnector]] = {}


def register(cls: type[BaseConnector]) -> type[BaseConnector]:
    """
    Class decorator that registers a connector under its `provider` key.

    Usage:
        @register
        class SplitwiseConnector(BaseConnector):
            provider = "splitwise"
            ...
    """
    if not isinstance(cls, type) or not issubclass(cls, BaseConnector):
        raise TypeError("register() expects a BaseConnector subclass")
    provider = getattr(cls, "provider", "")
    if not provider:
        raise ValueError(f"{cls.__name__} must set a non-empty `provider` before registration")
    existing = _REGISTRY.get(provider)
    if existing is not None and existing is not cls:
        raise ValueError(
            f"Connector provider {provider!r} already registered to {existing.__name__}"
        )
    _REGISTRY[provider] = cls
    return cls


def get_connector(provider: str) -> BaseConnector:
    """Instantiate the connector registered under `provider`. Raises KeyError if unknown."""
    try:
        cls = _REGISTRY[provider]
    except KeyError:
        raise KeyError(
            f"No connector registered for provider {provider!r}. "
            f"Available: {available_providers()}"
        )
    return cls()


def available_providers() -> list[str]:
    """Sorted list of registered provider keys."""
    return sorted(_REGISTRY)
