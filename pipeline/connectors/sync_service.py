"""
Connector sync engine (TC03, ADR 0002 D5).

Orchestrates a single connection's pull → normalize → upsert → refresh cycle,
plus per-user and global fan-out for the scheduled sweep.

Design notes
------------
- **Network happens outside the DB transaction.** We read the connection's
  cursor + credentials in a short txn, do the (potentially slow) provider call
  with no DB txn held, then write the results in a SERIALIZABLE pipeline txn —
  mirroring how `orchestrator.run_pipeline` isolates the slow parse from the
  Silver INSERT + view REFRESH.
- **Failures are recorded, not swallowed.** A `ConnectorError` flips the
  connection to status='error' with `last_error`; a success clears it. The
  sweep continues past a single failing connection.
- **Balances** (crypto holdings, Splitwise net balances) are validated and
  counted here but net-worth persistence lands with the first balance-emitting
  connector (TC05); they are not dropped silently — the count is returned and
  logged.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from cryptography.fernet import InvalidToken

from core.logging import get_logger
from core import plans
from database.connection import get_conn, get_pipeline_conn
from database.repos import account_repo, balance_repo, connection_repo, subscription_repo, transaction_repo, user_repo
from pipeline.connectors import (
    ConnectorError,
    SyncResult,
    get_connector,
)

logger = get_logger(__name__)

_CREDENTIAL_DECRYPT_ERROR = (
    "Stored connector credential could not be decrypted. "
    "Unlink and reconnect this account."
)


def _canon_to_dict(txn) -> dict[str, Any]:
    """CanonicalTransaction → the dict shape transaction_repo.upsert expects."""
    original = txn.metadata.get("original_amount") if txn.metadata else None
    return {
        "external_id":      txn.external_id,
        "date":             txn.date,
        "description":      txn.description,
        "amount":           txn.amount,
        "transaction_type": txn.transaction_type,
        "category":         txn.category,
        "category_type":    txn.category_type,
        "payment_mode":     txn.payment_mode,
        "currency_code":    getattr(txn, "currency", "USD") or "USD",
        "amount_original":  original,
    }


def _balance_to_dict(bal) -> dict[str, Any]:
    """BalanceSnapshot → the dict shape balance_repo.replace expects (kind as str)."""
    kind = bal.kind.value if hasattr(bal.kind, "value") else str(bal.kind)
    return {
        "external_id": bal.external_id,
        "label":       bal.label,
        "amount":      bal.amount,
        "kind":        kind,
        "currency":    bal.currency,
        "as_of":       bal.as_of,
    }


def _invalidate_gold_cache(user_id: str) -> None:
    """Best-effort Gold cache bust. Lazy import keeps pipeline free of an api dep."""
    try:
        from api import cache as gold_cache
        gold_cache.invalidate_user(user_id)
    except Exception:  # pragma: no cover - cache is optional infra
        logger.debug("gold_cache_invalidate_skipped", user_id=user_id)


def revoke_credentials(provider: str, credentials: dict | None) -> bool:
    """
    Best-effort upstream revocation of a connection's credential (TC04).

    Used on unlink and on account deletion, BEFORE the DB row (and its encrypted
    credential) is destroyed. Returns True if a revoke was actually performed,
    False if the provider is unknown/unregistered or revocation failed — callers
    never block erasure on the result.
    """
    try:
        connector = get_connector(provider)
    except KeyError:
        return False
    try:
        connector.revoke(credentials or {})
        return True
    except Exception as exc:  # provider down, token already dead, etc.
        logger.warning("connector_revoke_failed", provider=provider, error=str(exc))
        return False


def sync_connection(user_id: str, connection_id: str) -> dict[str, Any]:
    """
    Sync one connection. Returns a summary dict; never raises for provider/sync
    failures (they are recorded on the connection and reported in the summary).
    """
    # 1. Read connection state in a short txn (no network while holding it).
    with get_conn(user_id) as conn:
        meta = connection_repo.get_connection(conn, user_id, connection_id)
        if not meta:
            raise KeyError(f"connection {connection_id!r} not found for user")
        cursor = meta["sync_cursor"]
        provider = meta["provider"]
        log = logger.bind(user_id=user_id, connection_id=connection_id, provider=provider)
        try:
            credentials = connection_repo.get_credentials(conn, user_id, connection_id)
        except InvalidToken as exc:
            log.warning("connector_credentials_decrypt_failed", error=exc.__class__.__name__)
            connection_repo.update_sync_state(
                conn,
                user_id,
                connection_id,
                status="error",
                last_error=_CREDENTIAL_DECRYPT_ERROR,
            )
            return {
                "connection_id": connection_id,
                "provider": provider,
                "ok": False,
                "error": _CREDENTIAL_DECRYPT_ERROR,
            }

    # 2. Pull from the provider with no DB txn held.
    try:
        connector = get_connector(provider)
        connector.authenticate(credentials or {})
        # First-sync history cap (P009) — only backfilling connectors (Plaid) use it.
        connector.sync_lookback_days = meta.get("sync_lookback_days")
        result: SyncResult = connector.sync(user_id, cursor=cursor)
        result.validate()
    except (ConnectorError, KeyError, ValueError) as exc:
        log.warning("connector_sync_failed", error=str(exc))
        with get_conn(user_id) as conn:
            connection_repo.update_sync_state(
                conn, user_id, connection_id, status="error", last_error=str(exc),
            )
        return {
            "connection_id": connection_id,
            "provider": provider,
            "ok": False,
            "error": str(exc),
        }

    # 3. Persist transactions + advance the watermark atomically.
    txn_dicts = [_canon_to_dict(t) for t in result.transactions]
    with get_pipeline_conn(user_id) as conn:
        counts = transaction_repo.upsert_connector_batch(
            conn, user_id, connection_id, provider, txn_dicts,
        )
        if txn_dicts:
            transaction_repo.refresh_views(conn)
        # Replace this connection's net-worth balances with the fresh snapshot
        # (empty → clears stale ones, e.g. an emptied wallet).
        balance_repo.replace_connection_balances(
            conn, user_id, connection_id,
            [_balance_to_dict(b) for b in result.balances],
        )
        connection_repo.update_sync_state(
            conn, user_id, connection_id,
            cursor=result.cursor,
            last_synced_at=datetime.now(timezone.utc),
            status="active",
            last_error="",      # clear any prior failure
        )

    if txn_dicts:
        _invalidate_gold_cache(user_id)

    summary = {
        "connection_id": connection_id,
        "provider": provider,
        "ok": True,
        "inserted": counts["inserted"],
        "updated": counts["updated"],
        "balances": len(result.balances),
        "cursor": result.cursor,
    }
    log.info("connector_sync_ok", **{k: summary[k] for k in ("inserted", "updated", "balances")})
    return summary


def sync_user(user_id: str) -> list[dict[str, Any]]:
    """
    Sync every active connection owned by one user. Returns per-connection
    summaries. Connectors are Pro-only (TC08): a non-Pro user (e.g. lapsed
    subscription) is skipped here too, so the scheduled sweep honors the gate.
    After syncing, runs notification checks (budget, large txn, low balance, bill due).
    """
    with get_conn(user_id) as conn:
        if not plans.connectors_enabled(user_repo.get_plan(conn, user_id)):
            logger.info("connector_sync_skipped_non_pro", user_id=user_id)
            return []
        connections = connection_repo.list_connections(conn, user_id)
    results = []
    for c in connections:
        if c["status"] != "active":
            continue
        results.append(sync_connection(user_id, c["id"]))

    # Best-effort notification checks after sync — never block the sync result.
    try:
        _run_notification_checks(user_id)
    except Exception as exc:
        logger.warning("notification_check_error_post_sync", user_id=user_id, error=str(exc))

    return results


def _run_notification_checks(user_id: str) -> None:
    """Load all data needed for alert checks and dispatch."""
    from pipeline.notification_dispatcher import check_and_dispatch
    with get_conn(user_id) as conn:
        email = user_repo.get_email(conn, user_id)
        monthly_summary = transaction_repo.get_monthly_summary(conn)
        all_transactions = transaction_repo.get_all_transactions(conn)
        accounts = account_repo.list_accounts(conn, user_id)
        subscriptions = subscription_repo.list_subscriptions(conn, user_id, status="active")
        check_and_dispatch(conn, user_id, email, monthly_summary, all_transactions, accounts, subscriptions)


def sync_all() -> dict[str, Any]:
    """
    Global scheduled sweep (cron entrypoint): sync every user's active
    connections. Enumerates owners on a non-RLS pipeline connection, then
    re-enters per-user with RLS via `sync_user`.
    """
    with get_pipeline_conn(None) as conn:
        user_ids = connection_repo.list_due_user_ids(conn)
    logger.info("connector_sweep_start", users=len(user_ids))
    total = {"users": len(user_ids), "connections": 0, "ok": 0, "failed": 0}
    for uid in user_ids:
        for summary in sync_user(uid):
            total["connections"] += 1
            total["ok" if summary.get("ok") else "failed"] += 1
    logger.info("connector_sweep_done", **total)
    return total


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint for the scheduler
    import json

    from dotenv import load_dotenv

    from core.logging import configure_logging
    from core.sentry import init_sentry

    load_dotenv()
    configure_logging()
    init_sentry(component="connector_sync")
    print(json.dumps(sync_all(), indent=2))
