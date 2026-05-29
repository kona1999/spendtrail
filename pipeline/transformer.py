"""
Bronze → Silver Transformer.

Takes raw extracted transactions (Bronze) and produces a clean,
normalized, masked, de-duplicated DataFrame (Silver).
"""

import re
import logging
import hashlib

import pandas as pd
from pipeline.masker import mask_dataframe
from pipeline.categorizer import categorize_dataframe

logger = logging.getLogger(__name__)

# ── Direction-correction patterns ─────────────────────────────────────────── #
# Descriptions that UNAMBIGUOUSLY indicate a credit (money coming IN).
# Matched against the uppercased description before categorisation so that
# legacy silver rows (where the cross-page section-state bug made every row
# transaction_type="debit") are corrected transparently at Gold-build time.
_CREDIT_PATTERN = re.compile(
    r"DES:PAYROLL"
    r"|\bPAYROLL\b"
    r"|\bSALARY\b"
    r"|DIRECT DEP(?:OSIT)?"          # "DIRECT DEP" or "DIRECT DEPOSIT"
    r"|\bDIR DEP\b"
    r"|ZELLE PAYMENT FROM"           # BofA Zelle-received format
    r"|\bACH CREDIT\b"
    r"|\bWIRE CREDIT\b"
    r"|\bINTEREST EARNED\b"
    r"|\bINTEREST PAID\b"
    r"|\bDIVIDEND\b"
    r"|\bIRS TREAS\b"                # federal tax refund
    r"|\bSTRIPE PAYOUT\b"
    r"|\bUPWORK\b"
    r"|\bFIVERR\b"
    r"|\bREFUND\b"
    r"|\bREVERSAL\b",
)

# Descriptions that UNAMBIGUOUSLY indicate a debit (money going OUT).
_DEBIT_PATTERN = re.compile(
    r"ZELLE PAYMENT TO"              # BofA Zelle-sent format
    r"|\bREMITLY\b"
    r"|\bRMTLY\b"
    r"|\bPMNT SENT\b"
    r"|\bACH DEBIT\b"
    r"|\bACH PMT\b"
    r"|\bDES:SALE\b"                 # BofA card-purchase DES: tag
    r"|\bDES:PURCHASE\b"
    r"|\bCHECKCARD\b"
    r"|\bPOS PURCHASE\b"
    r"|\bPOS DEBIT\b"
    r"|\bATM WITHDRAWAL\b"
    r"|\bWITHDRWL\b"
    r"|\bCASH WD\b"
    r"|\bCASH WITHDRAWAL\b"
    r"|\bTRANSFER TO\b"
    r"|\bBILL PAY(?:MENT)?\b",
)


def _correct_direction(df: pd.DataFrame) -> pd.DataFrame:
    """Heuristically correct transaction_type based on description patterns.

    Fixes legacy Silver rows where cross-page section-state loss in the BofA
    configurable parser caused every transaction to be tagged 'debit'.  Safe
    to run on already-correct data — only overrides rows whose description
    unambiguously matches a credit OR debit pattern (never both).

    Called at the start of silver_to_gold() so the correction is applied to
    existing Silver files without needing a re-upload.
    """
    if df.empty or "description" not in df.columns:
        return df

    df = df.copy()
    desc_upper = df["description"].str.upper().fillna("")

    is_credit = desc_upper.str.contains(_CREDIT_PATTERN.pattern, regex=True, na=False)
    is_debit  = desc_upper.str.contains(_DEBIT_PATTERN.pattern,  regex=True, na=False)

    # Only override when exactly one pattern matches (unambiguous).
    unambig_credit = is_credit & ~is_debit
    unambig_debit  = is_debit  & ~is_credit

    corrected = df["transaction_type"].copy()
    corrected[unambig_credit] = "credit"
    corrected[unambig_debit]  = "debit"

    n_to_credit = (unambig_credit & (df["transaction_type"] != "credit")).sum()
    n_to_debit  = (unambig_debit  & (df["transaction_type"] != "debit" )).sum()
    if n_to_credit or n_to_debit:
        logger.info(
            f"_correct_direction: corrected {n_to_credit + n_to_debit} rows "
            f"({n_to_credit} → credit, {n_to_debit} → debit)."
        )

    df["transaction_type"] = corrected
    return df


def bronze_to_silver(df: pd.DataFrame) -> pd.DataFrame:
    """
    Clean and normalize raw Bronze transactions into Silver layer.
    Steps:
      1. Drop rows with null date or amount
      2. Normalize text fields
      3. Mask sensitive data
      4. Deduplicate
      5. Add derived columns (month, year, week)
    """
    logger.info(f"Bronze→Silver: starting with {len(df)} rows")

    # 1. Drop nulls
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "amount"])
    df = df[df["amount"] > 0]

    # 2. Normalize text
    df["description"] = df["description"].astype(str).str.strip().str.upper()

    # 3. Mask sensitive data
    df = mask_dataframe(df)

    # 4. Deduplicate — same date + description + amount = duplicate
    df["_dedup_key"] = df.apply(
        lambda r: hashlib.md5(
            f"{r['date']}|{r['description']}|{r['amount']}".encode()
        ).hexdigest(),
        axis=1,
    )
    before = len(df)
    df = df.drop_duplicates(subset=["_dedup_key"])
    df = df.drop(columns=["_dedup_key"])
    after = len(df)
    if before != after:
        logger.info(f"  Removed {before - after} duplicate transactions.")

    # 5. Derived columns
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["month_name"] = df["date"].dt.strftime("%B")
    df["week"] = df["date"].dt.isocalendar().week.astype(int)
    df["year_month"] = df["date"].dt.to_period("M").astype(str)

    df = df.sort_values("date").reset_index(drop=True)
    logger.info(f"Bronze→Silver: done — {len(df)} clean transactions.")
    return df


def silver_to_gold(df: pd.DataFrame, income_df: pd.DataFrame | None = None) -> dict:
    """
    Transform Silver transactions into Gold aggregation tables.

    Direction-aware pipeline:
      1. Heuristic direction correction (_correct_direction) fixes legacy silver
         rows where the BofA cross-page section-state bug tagged everything debit.
      2. Both debits (expenses / movements) AND credits (income / refunds) are
         categorised and stored in all_transactions.
      3. Bank income (payroll, freelance payouts, etc.) is extracted from credit
         transactions whose category_type == "income" and merged with any manual
         income rows to produce income_summary.

    Tables produced:
      - monthly_summary  : total spend per month per category (expense-type only)
      - category_totals  : all-time spend per category (expense-type only)
      - top_merchants    : top 20 merchants by spend (expense-type only)
      - monthly_totals   : debit / credit / income totals per month
      - income_summary   : total income per month per source category
      - all_transactions : every transaction enriched with category columns
    """
    logger.info(f"Silver→Gold: aggregating {len(df)} transactions.")

    # ── 1. Heuristic direction correction ─────────────────────────────── #
    df = _correct_direction(df)

    # ── 2. Split and categorise ───────────────────────────────────────── #
    debits  = df[df["transaction_type"] == "debit"].copy()
    credits = df[df["transaction_type"] == "credit"].copy()

    # Categorise debits — skip manual rows (they already carry the user's category)
    if "source" in debits.columns:
        bank_mask     = debits["source"] != "manual"
        bank_debits   = categorize_dataframe(debits[bank_mask].copy()) if bank_mask.any() else pd.DataFrame()
        manual_debits = debits[~bank_mask].copy()
        if "category" not in manual_debits.columns:
            manual_debits["category"] = "Misc"
        _parts = [x for x in [bank_debits, manual_debits] if not x.empty]
        debits_cat = pd.concat(_parts, ignore_index=True) if _parts else pd.DataFrame()
    else:
        debits_cat = categorize_dataframe(debits) if not debits.empty else debits.copy()

    # Categorise credits — all come from bank statements; manual income is
    # passed in separately as income_df and never appears as a credit row here.
    credits_cat = categorize_dataframe(credits) if not credits.empty else credits.copy()

    # ── 3. Combined transaction table ─────────────────────────────────── #
    _all_parts = [x for x in [debits_cat, credits_cat] if not x.empty]
    all_transactions = pd.concat(_all_parts, ignore_index=True) if _all_parts else pd.DataFrame()
    if not all_transactions.empty and "date" in all_transactions.columns:
        all_transactions = all_transactions.sort_values("date").reset_index(drop=True)

    # ── 4. Spend rollup (expense-type only) ───────────────────────────── #
    # Only rows tagged 'expense' count as real spending.  Movement rows
    # (card payments, transfers, Zelle) and income rows (payroll, refunds)
    # are excluded so they don't inflate spend totals.
    if "category_type" in all_transactions.columns:
        spend_only = all_transactions[all_transactions["category_type"] == "expense"].copy()
    elif not all_transactions.empty:
        # Backward compat for silver rows produced before category_type existed
        _LEGACY_EXCLUDED = {"Salary", "Refund/Credit", "Card Payment",
                            "Money Transfer", "Income", "Financial Movement"}
        spend_only = all_transactions[~all_transactions["category"].isin(_LEGACY_EXCLUDED)].copy()
    else:
        spend_only = pd.DataFrame()

    # --- monthly_summary (real spending only — excludes income/transfers) ---
    _ms_group_cols = ["year_month", "category"]
    if "sub_category" in spend_only.columns:
        _ms_group_cols.append("sub_category")
    monthly_summary = (
        spend_only.groupby(_ms_group_cols)["amount"]
        .sum()
        .reset_index()
        .rename(columns={"amount": "total_spend"})
        .sort_values(["year_month", "total_spend"], ascending=[True, False])
    ) if not spend_only.empty else pd.DataFrame(columns=_ms_group_cols + ["total_spend"])

    # --- category_totals (real spending only) ---
    category_totals = (
        spend_only.groupby("category")["amount"]
        .sum()
        .reset_index()
        .rename(columns={"amount": "total_spend"})
        .sort_values("total_spend", ascending=False)
    ) if not spend_only.empty else pd.DataFrame(columns=["category", "total_spend"])

    # --- top_merchants (real spending only) ---
    top_merchants = (
        spend_only.groupby("description")["amount"]
        .agg(total_spend="sum", transaction_count="count")
        .reset_index()
        .sort_values("total_spend", ascending=False)
        .head(20)
    ) if not spend_only.empty else pd.DataFrame(
        columns=["description", "total_spend", "transaction_count"]
    )

    # --- monthly_totals (uses direction-corrected df) ---
    monthly_totals = (
        df.groupby(["year_month", "transaction_type"])["amount"]
        .sum()
        .unstack(fill_value=0)
        .reset_index()
    )
    monthly_totals.columns.name = None

    # ── 5. Income summary (bank credit income + manual income) ────────── #
    # Extract income from credit transactions that the categoriser tagged as
    # income-type (payroll, freelance payouts, tax refunds, etc.).
    bank_income_df = pd.DataFrame()
    if not all_transactions.empty and "category_type" in all_transactions.columns:
        bank_income_df = all_transactions[
            (all_transactions["category_type"] == "income") &
            (all_transactions["transaction_type"] == "credit")
        ].copy()
        if not bank_income_df.empty and "year_month" not in bank_income_df.columns:
            bank_income_df["year_month"] = (
                pd.to_datetime(bank_income_df["date"]).dt.to_period("M").astype(str)
            )

    # Merge bank income and manual income into a single source for income_summary
    _income_parts = [
        x for x in [
            bank_income_df if not bank_income_df.empty else None,
            income_df,
        ]
        if x is not None and not (hasattr(x, "empty") and x.empty)
    ]
    combined_income = pd.concat(_income_parts, ignore_index=True) if _income_parts else None

    if (
        combined_income is not None
        and not combined_income.empty
        and "year_month" in combined_income.columns
    ):
        income_summary = (
            combined_income.groupby(["year_month", "category"])["amount"]
            .sum()
            .reset_index()
            .rename(columns={"amount": "total_income"})
            .sort_values(["year_month", "total_income"], ascending=[True, False])
        )
        # Also surface income as its own column in monthly_totals
        monthly_income = (
            combined_income.groupby("year_month")["amount"].sum().reset_index()
            .rename(columns={"amount": "income"})
        )
        monthly_totals = monthly_totals.merge(monthly_income, on="year_month", how="outer").fillna(0)
    else:
        income_summary = pd.DataFrame(columns=["year_month", "category", "total_income"])

    gold = {
        "monthly_summary":  monthly_summary,
        "category_totals":  category_totals,
        "top_merchants":    top_merchants,
        "monthly_totals":   monthly_totals,
        "income_summary":   income_summary,
        "all_transactions": all_transactions,
    }

    logger.info("Silver→Gold: aggregation complete.")
    return gold
