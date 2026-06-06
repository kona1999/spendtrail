"""
GDPR account deletion (T011) — "right to erasure".

Hard-deletes everything tied to a user, in priority order (most sensitive
financial data first):

  1. Azure blobs — raw bank-statement PDFs (Bronze) + parsed CSVs (Silver).
     Bronze paths aren't user-namespaced, so exact paths are read from the
     upload rows BEFORE the DB delete; Silver is also swept by the
     silver/{user_id} prefix to catch any stragglers.
  2. PostgreSQL — the users row. Every child table (transactions, uploads,
     accounts, debts, subscriptions, budgets, savings_goals, ai_usage,
     sessions, card_accounts) cascades via ON DELETE CASCADE. login_attempts
     is keyed by email and cleaned up explicitly.
  3. Supabase Auth — the login identity (email only; least sensitive).

The order is deliberate: financial PII (1, 2) is destroyed before the auth
record (3). If Supabase deletion fails (e.g. service-role key missing), the
financial data is already gone and the error is surfaced for manual cleanup —
the user's sensitive data is not held hostage to the auth step.
"""

from core.logging import get_logger
from database.connection import get_conn
from database.repos import connection_repo, upload_repo, user_repo
from pipeline.connectors import sync_service
from storage.azure_client import AzureStorageClient

logger = get_logger("spendtrail.account_deletion")


def _collect_blob_paths(user_id: str) -> set[str]:
    """Gather every blob path owned by the user, from upload rows + prefix sweep."""
    paths: set[str] = set()
    with get_conn(user_id) as conn:
        uploads = upload_repo.list_uploads(conn, user_id)
    for u in uploads:
        if u.get("azure_bronze_blob"):
            paths.add(u["azure_bronze_blob"])
        if u.get("azure_silver_blob"):
            paths.add(u["azure_silver_blob"])
    return paths


def delete_account(user_id: str) -> dict:
    """
    Erase all data for `user_id`. Returns a summary:
        {
          user_found, db_deleted, supabase_deleted,
          blobs_deleted, errors: [str, ...]
        }
    Never raises for partial failures — each step records its own error so the
    caller can report what did/didn't get cleaned up.
    """
    summary: dict = {
        "user_found":          False,
        "db_deleted":          False,
        "supabase_deleted":    False,
        "blobs_deleted":       0,
        "connections_revoked": 0,
        "errors":              [],
    }

    # ── Look up auth info before anything is deleted ──────────────────────
    with get_conn(user_id) as conn:
        info = user_repo.get_auth_info(conn, user_id)
    if not info:
        logger.warning("account_deletion_user_not_found", user_id=user_id)
        return summary
    summary["user_found"] = True
    email       = info.get("email")
    supabase_id = info.get("supabase_id")

    # ── 1. Azure blobs (collect paths first, then delete) ─────────────────
    blob_paths = _collect_blob_paths(user_id)
    try:
        az = AzureStorageClient()
        # Sweep the user's Silver prefix for anything not captured above.
        try:
            blob_paths.update(az.list_blobs(f"silver/{user_id}"))
        except Exception as exc:
            summary["errors"].append(f"blob_list: {exc}")
        for path in blob_paths:
            try:
                az.delete_blob_by_path(path)
                summary["blobs_deleted"] += 1
            except Exception as exc:
                summary["errors"].append(f"blob_delete {path}: {exc}")
    except Exception as exc:
        # Azure unavailable entirely — record and continue with DB deletion.
        summary["errors"].append(f"azure_unavailable: {exc}")

    # ── 1.5 Revoke external connector grants (need creds before the cascade) ─
    # The connections row (with its encrypted credential) is destroyed by the
    # ON DELETE CASCADE in step 2; revoke upstream first so the grant also dies
    # on the provider's side. Best-effort — never blocks erasure.
    try:
        with get_conn(user_id) as conn:
            conns = connection_repo.list_connections(conn, user_id)
            for c in conns:
                creds = connection_repo.get_credentials(conn, user_id, c["id"])
                if sync_service.revoke_credentials(c["provider"], creds):
                    summary["connections_revoked"] += 1
    except Exception as exc:
        summary["errors"].append(f"connector_revoke: {exc}")

    # ── 2. PostgreSQL (cascades to all child tables) ──────────────────────
    try:
        with get_conn(user_id) as conn:
            summary["db_deleted"] = user_repo.delete_user(conn, user_id, email)
    except Exception as exc:
        summary["errors"].append(f"db_delete: {exc}")

    # ── 3. Supabase Auth identity ─────────────────────────────────────────
    if supabase_id:
        try:
            from dashboard.supabase_client import get_supabase_admin
            get_supabase_admin().auth.admin.delete_user(supabase_id)
            summary["supabase_deleted"] = True
        except Exception as exc:
            summary["errors"].append(f"supabase_delete: {exc}")
    else:
        # No linked Supabase identity (e.g. legacy password-only account).
        summary["supabase_deleted"] = True

    logger.info(
        "account_deletion_complete",
        user_id=user_id,
        db_deleted=summary["db_deleted"],
        blobs_deleted=summary["blobs_deleted"],
        supabase_deleted=summary["supabase_deleted"],
        error_count=len(summary["errors"]),
    )
    return summary
