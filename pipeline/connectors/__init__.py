"""
SpendTrail — External Connectors framework (ADR 0002, Sprint 5 / TC01).

Connectors are **pull-based, API** sources (Splitwise, crypto wallets/exchanges)
— the opposite shape to the one-shot PDF ingest path. Each connector
authenticates once (OAuth / API key, stored encrypted) and is polled on a
schedule, emitting rows in the canonical transaction schema that flow through
the same Silver→Gold machinery `pipeline/manual_transactions.py` already uses.

This package defines the framework contract only (TC01). Concrete connectors
(crypto wallet, Splitwise, crypto exchange) land in TC05–TC07.
"""

from pipeline.connectors.base_connector import (
    AuthenticationError,
    BalanceKind,
    BalanceSnapshot,
    BaseConnector,
    CanonicalTransaction,
    ConnectorError,
    KNOWN_PROVIDERS,
    SyncError,
    SyncResult,
    available_providers,
    get_connector,
    register,
)

__all__ = [
    "AuthenticationError",
    "BalanceKind",
    "BalanceSnapshot",
    "BaseConnector",
    "CanonicalTransaction",
    "ConnectorError",
    "KNOWN_PROVIDERS",
    "SyncError",
    "SyncResult",
    "available_providers",
    "get_connector",
    "register",
]

# Register concrete connectors for side effects (their @register runs on import).
# Kept at the bottom so the framework exports above exist before connectors
# import them.
from pipeline.connectors import crypto_wallet  # noqa: E402,F401
from pipeline.connectors import splitwise  # noqa: E402,F401
from pipeline.connectors import crypto_exchange  # noqa: E402,F401
from pipeline.connectors import plaid  # noqa: E402,F401
