"""
Transaction repository — Silver inserts, materialized view refresh, Gold queries.
Replaces pipeline/crypto.read_df() CSV loads and pipeline/transformer.py file writes.
"""

import hashlib
import uuid
from datetime import datetime

import pandas as pd
from sqlalchemy import text


# ------------------------------------------------------------------ #
#  SILVER INSERT                                                       #
# ------------------------------------------------------------------ #
def _dedup_hash(date, description: str, amount) -> str:
    raw = f"{date}|{str(description).upper().strip()}|{float(amount):.2f}"
    return hashlib.md5(raw.encode()).hexdigest()


def insert_silver_batch(
    conn,
    user_id: str,
    statement_id: str,
    silver_df: pd.DataFrame,
) -> int:
    """
    Bulk-insert Silver rows into transactions. Uses ON CONFLICT DO NOTHING for dedup.
    Returns number of rows actually inserted.
    """
    if silver_df.empty:
        return 0

    rows = []
    for _, r in silver_df.iterrows():
        dh = _dedup_hash(r["date"], r.get("description", ""), r["amount"])
        rows.append({
            "id":               str(uuid.uuid4()),
            "user_id":          user_id,
            "statement_id":     statement_id,
            "date":             pd.Timestamp(r["date"]).date(),
            "description":      str(r.get("description", "")).strip(),
            "amount":           float(r["amount"]),
            "transaction_type": str(r.get("transaction_type", "debit")).lower(),
            "source":           str(r.get("source", "bank")),
            "year":             int(r.get("year", pd.Timestamp(r["date"]).year)),
            "month":            int(r.get("month", pd.Timestamp(r["date"]).month)),
            "month_name":       str(r.get("month_name", pd.Timestamp(r["date"]).strftime("%B"))),
            "week":             int(r.get("week", pd.Timestamp(r["date"]).isocalendar().week)),
            "year_month":       str(r.get("year_month", pd.Timestamp(r["date"]).to_period("M"))),
            "category":         r.get("category") or None,
            "sub_category":     r.get("sub_category") or None,
            "category_type":    r.get("category_type") or None,
            "payment_mode":     None,
            "dedup_hash":       dh,
        })

    inserted = 0
    for row in rows:
        result = conn.execute(
            text(
                "INSERT INTO transactions "
                "(id, user_id, statement_id, date, description, amount, transaction_type, source, "
                " year, month, month_name, week, year_month, category, sub_category, "
                " category_type, payment_mode, dedup_hash) "
                "VALUES "
                "(:id, :user_id, :statement_id, :date, :description, :amount, :transaction_type, "
                " :source, :year, :month, :month_name, :week, :year_month, :category, "
                " :sub_category, :category_type, :payment_mode, :dedup_hash) "
                "ON CONFLICT (user_id, dedup_hash) DO NOTHING"
            ),
            row,
        )
        inserted += result.rowcount

    return inserted


# ------------------------------------------------------------------ #
#  MANUAL TRANSACTION INSERT / DELETE                                  #
# ------------------------------------------------------------------ #
def insert_manual(conn, user_id: str, row_dict: dict) -> None:
    """Insert a single manual transaction row."""
    dt = pd.Timestamp(row_dict["date"])
    dh = _dedup_hash(dt.date(), row_dict.get("description", ""), row_dict["amount"])
    txn_type = str(row_dict.get("transaction_type", "expense")).lower()
    cat_type = "income" if txn_type == "income" else "expense"
    db_type  = "credit" if txn_type == "income" else "debit"

    conn.execute(
        text(
            "INSERT INTO transactions "
            "(id, user_id, date, description, amount, transaction_type, source, "
            " year, month, month_name, week, year_month, category, category_type, "
            " payment_mode, dedup_hash) "
            "VALUES "
            "(:id, :uid, :date, :desc, :amount, :tt, 'manual', "
            " :year, :month, :mname, :week, :ym, :cat, :ct, :pm, :dh) "
            "ON CONFLICT (user_id, dedup_hash) DO NOTHING"
        ),
        {
            "id":    str(row_dict.get("id", uuid.uuid4())),
            "uid":   user_id,
            "date":  dt.date(),
            "desc":  str(row_dict.get("description", "")).strip(),
            "amount": float(row_dict["amount"]),
            "tt":    db_type,
            "year":  dt.year,
            "month": dt.month,
            "mname": dt.strftime("%B"),
            "week":  int(dt.isocalendar().week),
            "ym":    dt.to_period("M").strftime("%Y-%m"),
            "cat":   row_dict.get("category"),
            "ct":    cat_type,
            "pm":    row_dict.get("payment_mode"),
            "dh":    dh,
        },
    )


def delete_transaction(conn, user_id: str, txn_id: str) -> bool:
    """Delete a manual transaction by id. Returns True if a row was deleted."""
    result = conn.execute(
        text(
            "DELETE FROM transactions "
            "WHERE id = :id AND user_id = :uid AND source = 'manual'"
        ),
        {"id": txn_id, "uid": user_id},
    )
    return result.rowcount > 0


# ------------------------------------------------------------------ #
#  MATERIALIZED VIEW REFRESH                                           #
# ------------------------------------------------------------------ #
def refresh_views(conn) -> None:
    """
    Refresh all five Gold materialized views.
    Plain REFRESH runs inside the caller's transaction (safe for all cases).
    CONCURRENTLY requires being outside a transaction block, so we use
    a dedicated AUTOCOMMIT connection via the engine for that path.
    """
    from database.connection import _get_engine

    views = (
        "mv_monthly_summary",
        "mv_category_totals",
        "mv_top_merchants",
        "mv_monthly_totals",
        "mv_income_summary",
    )

    # Check which views are already populated (have at least one row or relispopulated)
    populated = set()
    rows = conn.execute(text(
        "SELECT matviewname FROM pg_matviews "
        "WHERE schemaname = 'public' AND ispopulated = true"
    )).fetchall()
    populated = {r[0] for r in rows}

    engine = _get_engine()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as ac_conn:
        for view in views:
            if view in populated:
                ac_conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))
            else:
                ac_conn.execute(text(f"REFRESH MATERIALIZED VIEW {view}"))


# ------------------------------------------------------------------ #
#  GOLD QUERIES (read from materialized views)                         #
# ------------------------------------------------------------------ #
def _to_float(df: pd.DataFrame, *cols: str) -> pd.DataFrame:
    """Cast decimal.Decimal DB columns to float64 so arithmetic never raises TypeError."""
    for col in cols:
        if col in df.columns:
            df[col] = df[col].astype(float)
    return df


# Per-user isolation filter (T041). Matviews can't carry RLS and the prod app role
# bypasses RLS (it must, to REFRESH matviews), so every user-scoped Gold/transaction
# read filters explicitly on the GUC that get_conn sets via SET LOCAL app.user_id.
# Safe-by-default: when app.user_id is unset, NULLIF -> NULL -> no rows.
_USER_FILTER = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"


def get_all_transactions(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT date, description, amount, transaction_type, source, "
            "year, month, month_name, week, year_month, category, sub_category, category_type "
            f"FROM transactions WHERE {_USER_FILTER} ORDER BY date DESC"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=[
        "date", "description", "amount", "transaction_type", "source",
        "year", "month", "month_name", "week", "year_month",
        "category", "sub_category", "category_type",
    ])
    return _to_float(df, "amount")


def get_monthly_summary(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT year_month, category, sub_category, total_spend "
            f"FROM mv_monthly_summary WHERE {_USER_FILTER} ORDER BY year_month, category"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=["year_month", "category", "sub_category", "total_spend"])
    return _to_float(df, "total_spend")


def get_category_totals(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT category, total_spend "
            f"FROM mv_category_totals WHERE {_USER_FILTER} ORDER BY total_spend DESC"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=["category", "total_spend"])
    return _to_float(df, "total_spend")


def get_top_merchants(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT description, total_spend, transaction_count "
            f"FROM mv_top_merchants WHERE rnk <= 20 AND {_USER_FILTER} ORDER BY total_spend DESC"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=["description", "total_spend", "transaction_count"])
    return _to_float(df, "total_spend")


def get_monthly_totals(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT year_month, debit, credit, income "
            f"FROM mv_monthly_totals WHERE {_USER_FILTER} ORDER BY year_month"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=["year_month", "debit", "credit", "income"])
    return _to_float(df, "debit", "credit", "income")


def get_income_summary(conn) -> pd.DataFrame:
    rows = conn.execute(
        text(
            "SELECT year_month, category, total_income "
            f"FROM mv_income_summary WHERE {_USER_FILTER} ORDER BY year_month, category"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=["year_month", "category", "total_income"])
    return _to_float(df, "total_income")


def get_manual_transactions(conn, user_id: str) -> pd.DataFrame:
    """Return manual transactions in the same schema as the flat-file SCHEMA list."""
    rows = conn.execute(
        text(
            "SELECT id, date, description, amount, category, "
            "       CASE WHEN transaction_type = 'credit' THEN 'income' ELSE 'expense' END "
            "           AS transaction_type, "
            "       payment_mode, created_at "
            "FROM transactions "
            "WHERE source = 'manual' AND user_id = :uid "
            "ORDER BY date DESC"
        ),
        {"uid": user_id},
    ).fetchall()
    return pd.DataFrame(rows, columns=[
        "id", "date", "description", "amount", "category",
        "transaction_type", "payment_mode", "created_at",
    ])
