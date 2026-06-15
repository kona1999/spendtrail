"""
Pipeline Orchestrator — end-to-end runner.

Flow:
  PDF upload → Bronze (Azure) → parse → Silver → categorize → DB INSERT → refresh views

Key features:
  - Per-user data isolation enforced via PostgreSQL Row-Level Security
  - SERIALIZABLE transaction: Silver INSERT + materialized view REFRESH are atomic
  - Duplicate detection: same bank + statement_month → warn before overwriting
  - Delete: removes DB rows (CASCADE), Azure blobs, then refreshes views
"""

import os
from datetime import datetime

import pandas as pd
from dotenv import load_dotenv
from structlog.contextvars import bind_contextvars, unbind_contextvars

from core.logging import configure_logging, get_logger
from core.retry import retry_db
from core.sentry import init_sentry
from pipeline.detector import detect_bank, get_parser
from pipeline.rag_indexer import index_new_for_user
from pipeline.tax_classifier import classify_dataframe
from pipeline.transformer import bronze_to_silver, silver_to_gold
from storage.azure_client import AzureStorageClient
from database.connection import get_conn, get_pipeline_conn
from database.repos import transaction_repo, upload_repo, card_repo

load_dotenv()
configure_logging()
init_sentry(component="pipeline")
logger = get_logger(__name__)


# ------------------------------------------------------------------ #
#  PUBLIC MANIFEST API (same signatures as before — callers unchanged) #
# ------------------------------------------------------------------ #
def load_manifest(user_id: str = "default") -> list:
    """Return list of statement entries from the DB uploads table."""
    with get_conn(user_id) as conn:
        return upload_repo.list_uploads(conn, user_id)


def find_duplicate(bank: str, statement_month: str,
                   user_id: str = "default") -> dict | None:
    """Return upload entry if the same bank+month already exists for this user, else None."""
    with get_conn(user_id) as conn:
        return upload_repo.find_duplicate(conn, user_id, bank, statement_month)


def sync_manifest_with_silver(user_id: str = "default") -> list:
    """No-op with DB storage — returns current manifest from DB."""
    return load_manifest(user_id)


# ------------------------------------------------------------------ #
#  GOLD REBUILD                                                        #
# ------------------------------------------------------------------ #
def rebuild_gold(user_id: str = "default", use_azure: bool = False, az=None) -> dict:
    """Refresh all materialized views. Returns a sentinel dict indicating success."""
    with get_conn(user_id) as conn:
        transaction_repo.refresh_views(conn)
    logger.info(f"Gold views refreshed for user {user_id}.")
    return {"views_refreshed": True}


# ------------------------------------------------------------------ #
#  MAIN PIPELINE                                                       #
# ------------------------------------------------------------------ #
def run_pipeline(
    pdf_path: str,
    use_azure: bool = True,
    overwrite: bool = False,
    user_id: str = "default",
    card_nickname: str | None = None,
) -> dict:
    """
    Run the full Bronze → Silver → Gold pipeline for a given PDF.

    Returns a dict with keys:
      bank, statement_month, transactions_count, gold_files
      duplicate (present if duplicate detected and overwrite=False)
    """
    pdf_path = str(pdf_path)
    bind_contextvars(user_id=user_id, pdf=os.path.basename(pdf_path))
    logger.info("pipeline_start")
    az = None

    # ── STEP 1: Detect bank ────────────────────────────────────────── #
    bank_key = detect_bank(pdf_path)
    parser   = get_parser(bank_key)
    bind_contextvars(bank=bank_key)

    # ── STEP 2: Parse PDF → raw DataFrame + account summary ──────── #
    raw_df  = parser.parse(pdf_path)
    summary = parser.parse_summary(pdf_path)   # credit limit, balance, due date, etc.
    if raw_df.empty:
        logger.error("pipeline_aborted", reason="empty_parse")
        unbind_contextvars("user_id", "pdf", "bank")
        return {"bank": bank_key, "transactions_count": 0, "gold_files": [],
                "statement_month": ""}

    # Detect statement month from actual transaction dates
    if "date" in raw_df.columns:
        dates = pd.to_datetime(raw_df["date"], errors="coerce").dropna()
        statement_month = dates.min().strftime("%Y-%m") if not dates.empty \
            else datetime.now().strftime("%Y-%m")
    else:
        statement_month = datetime.now().strftime("%Y-%m")

    bind_contextvars(statement_month=statement_month)
    logger.info("pipeline_parsed", raw_rows=len(raw_df))

    # ── STEP 3: Duplicate check ────────────────────────────────────── #
    duplicate = find_duplicate(bank_key, statement_month, user_id)
    if duplicate and not overwrite:
        logger.info("pipeline_duplicate_detected")
        return {
            "bank": bank_key,
            "statement_month": statement_month,
            "transactions_count": 0,
            "gold_files": [],
            "duplicate": duplicate,
        }

    # ── STEP 4: Bronze — upload raw PDF to Azure ───────────────────── #
    azure_bronze_blob = ""
    if use_azure:
        try:
            az = AzureStorageClient()
            azure_bronze_blob = az.upload_pdf(pdf_path, bank_key, statement_month)
        except Exception as e:
            logger.warning(f"Azure upload failed (continuing locally): {e}")
            use_azure = False

    # ── STEP 5: Silver — clean & categorize ───────────────────────── #
    silver_df    = bronze_to_silver(raw_df)
    # Run through silver_to_gold to apply direction correction + categorization.
    # We only need all_transactions (the enriched DataFrame with category columns).
    gold_result  = silver_to_gold(silver_df)
    enriched_df  = gold_result.get("all_transactions", silver_df)

    # Pre-tag high-confidence tax-deductible transactions (I010).
    # Best-effort: any error skips tagging without blocking ingestion.
    try:
        enriched_df = classify_dataframe(enriched_df)
    except Exception as e:
        logger.warning("tax_classify_failed", error=str(e))

    azure_silver_blob = ""
    if use_azure and az:
        try:
            silver_filename = f"silver_{bank_key}_{statement_month}.csv"
            # Strip source_file before upload — it contains the original PDF filename
            # which may include the user's name or other PII (e.g. "JohnDoe_Dec2024.pdf").
            _PII_COLS = {"source_file"}
            silver_upload_df = silver_df.drop(
                columns=[c for c in _PII_COLS if c in silver_df.columns],
                errors="ignore",
            )
            azure_silver_blob = az.upload_dataframe(
                silver_upload_df, f"silver/{user_id}", silver_filename
            )
        except Exception as e:
            logger.warning(f"Silver Azure upload failed: {e}")

    # ── STEP 6: DB INSERT (SERIALIZABLE transaction — commits on exit) ── #
    # IMPORTANT: refresh_views() must run AFTER this block closes so the
    # AUTOCOMMIT refresh connection can see the newly committed transactions.
    # Running REFRESH inside the SERIALIZABLE transaction causes it to read
    # from a snapshot that pre-dates the inserts, producing empty views.
    #
    # Wrapped in @retry_db so SERIALIZABLE serialization_failure (SQLSTATE
    # 40001) or transient connection loss restarts the whole transaction
    # with a fresh connection — single-attempt retries inside the same
    # invalidated session would just fail again.
    inserted = _persist_statement(
        user_id=user_id,
        bank_key=bank_key,
        statement_month=statement_month,
        enriched_df=enriched_df,
        azure_bronze_blob=azure_bronze_blob,
        azure_silver_blob=azure_silver_blob,
        use_azure=use_azure,
        az=az,
        duplicate=duplicate,
        overwrite=overwrite,
    )

    # ── Transaction committed — now refresh Gold views ─────────────── #
    # Runs on a separate AUTOCOMMIT connection so it sees the committed rows.
    _refresh_gold_views(user_id)

    # ── STEP 7: Upsert credit card account summary ─────────────────── #
    # Only for credit-card bank keys (checking/savings have no credit limit).
    _CREDIT_CARD_BANKS = {
        "amex", "bofa_cc", "chase", "discover", "citi",
        "capital_one", "zolve", "icici", "sbi",
    }
    if bank_key in _CREDIT_CARD_BANKS and any(v is not None for v in summary.values()):
        try:
            with get_conn(user_id) as conn:
                card_repo.upsert_card_account(
                    conn,
                    user_id=user_id,
                    bank=bank_key,
                    statement_month=statement_month,
                    nickname=card_nickname or None,
                    credit_limit=summary.get("credit_limit"),
                    credit_limit_source="parsed" if summary.get("credit_limit") else "manual",
                    statement_balance=summary.get("statement_balance"),
                    min_payment=summary.get("min_payment"),
                    payment_due_date=summary.get("payment_due_date"),
                    available_credit=summary.get("available_credit"),
                )
            logger.info(f"Card account summary upserted for {bank_key} / {user_id}.")
        except Exception as e:
            logger.warning(f"Card account upsert failed (non-critical): {e}")

    gold_view_names = [
        "mv_monthly_summary", "mv_category_totals", "mv_top_merchants",
        "mv_monthly_totals", "mv_income_summary",
    ]

    # ── Embed the newly-inserted transactions for RAG (T035) ───────── #
    # Best-effort: no-op when RAG is disabled, never raises.
    index_new_for_user(user_id)

    logger.info("pipeline_complete", inserted=inserted)
    unbind_contextvars("user_id", "pdf", "bank", "statement_month")
    return {
        "bank":               bank_key,
        "statement_month":    statement_month,
        "transactions_count": inserted,
        "gold_files":         gold_view_names,
    }


# ------------------------------------------------------------------ #
#  DELETE STATEMENT                                                    #
# ------------------------------------------------------------------ #
def delete_statement(statement_id: str, user_id: str = "default") -> dict:
    """
    Delete a statement by ID:
      1. Delete Azure blobs if applicable
      2. Delete from DB (CASCADE removes associated transactions)
      3. Refresh Gold materialized views
    """
    manifest = load_manifest(user_id)
    entry    = next((e for e in manifest if e["id"] == statement_id), None)
    if not entry:
        return {"success": False, "message": "Statement not found."}

    # 1. Delete from Azure
    if entry.get("use_azure"):
        try:
            az = AzureStorageClient()
            _delete_azure_blobs(az, entry)
            logger.info("Azure blobs deleted for statement.")
        except Exception as e:
            logger.warning(f"Azure delete failed (continuing): {e}")

    # 2. Delete from DB (transactions CASCADE from uploads).
    # Refresh views AFTER the delete commits — same AUTOCOMMIT requirement
    # as the insert path. Both calls are wrapped in @retry_db.
    bank_key = entry.get("bank")
    _delete_upload_row(user_id, statement_id)
    _refresh_gold_views(user_id)

    # 3. If no statements remain for this bank, clear the stale card_accounts
    #    balance so it no longer appears as a liability in net worth.
    if bank_key:
        with get_conn(user_id) as conn:
            remaining = upload_repo.count_uploads_by_bank(conn, user_id, bank_key)
            if remaining == 0:
                card_repo.clear_statement_balance(conn, user_id, bank_key)

    remaining = len(manifest) - 1
    logger.info(f"Statement deleted. {remaining} statement(s) remaining for user {user_id}.")
    return {
        "success": True,
        "message": f"Statement deleted. {remaining} statement(s) remain.",
        "remaining": remaining,
    }


# ------------------------------------------------------------------ #
#  INTERNAL HELPERS                                                    #
# ------------------------------------------------------------------ #
@retry_db
def _persist_statement(
    *,
    user_id: str,
    bank_key: str,
    statement_month: str,
    enriched_df,
    azure_bronze_blob: str,
    azure_silver_blob: str,
    use_azure: bool,
    az,
    duplicate: dict | None,
    overwrite: bool,
) -> int:
    """
    Create the upload row + bulk-insert silver transactions inside a single
    SERIALIZABLE transaction. Returns the number of rows actually inserted.

    Decorated with @retry_db: on serialization_failure / deadlock / dropped
    connection the entire transaction restarts with a fresh connection.
    Side effects inside the `with` block (Azure delete) only happen on the
    successful attempt because earlier attempts would have raised before the
    block exits — Azure ops are only performed when overwriting a duplicate,
    which is rare.
    """
    with get_pipeline_conn(user_id) as conn:
        if duplicate and overwrite:
            upload_repo.delete_upload(conn, duplicate["id"])
            if use_azure and az:
                _delete_azure_blobs(az, duplicate)

        silver_filename = f"silver_{bank_key}_{statement_month}.csv"
        upload_entry = upload_repo.create_upload(
            conn,
            user_id=user_id,
            bank=bank_key,
            statement_month=statement_month,
            silver_filename=silver_filename,
            azure_bronze_blob=azure_bronze_blob,
            azure_silver_blob=azure_silver_blob,
            transaction_count=len(enriched_df),
            use_azure=use_azure,
        )

        inserted = transaction_repo.insert_silver_batch(
            conn, user_id, upload_entry["id"], enriched_df
        )
        logger.info("silver_inserted", inserted=inserted, total=len(enriched_df))
    return inserted


@retry_db
def _refresh_gold_views(user_id: str) -> None:
    """Refresh all Gold materialized views; retried on transient DB errors."""
    with get_conn(user_id) as conn:
        transaction_repo.refresh_views(conn)


@retry_db
def _delete_upload_row(user_id: str, statement_id: str) -> None:
    """Delete an upload row (CASCADE removes transactions); retried on transient DB errors."""
    with get_pipeline_conn(user_id) as conn:
        upload_repo.delete_upload(conn, statement_id)


def _delete_azure_blobs(az, entry: dict) -> None:
    if entry.get("azure_silver_blob"):
        try:
            az.delete_blob_by_path(entry["azure_silver_blob"])
        except Exception as e:
            logger.warning(f"Azure Silver delete failed: {e}")
    if entry.get("azure_bronze_blob"):
        try:
            az.delete_blob_by_path(entry["azure_bronze_blob"])
        except Exception as e:
            logger.warning(f"Azure Bronze delete failed: {e}")
