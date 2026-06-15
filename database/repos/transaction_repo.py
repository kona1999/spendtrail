"""
Transaction repository — Silver inserts, materialized view refresh, Gold queries.
Replaces pipeline/crypto.read_df() CSV loads and pipeline/transformer.py file writes.
"""

import hashlib
import uuid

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
            # Tax classifier pre-tags high-confidence deductible transactions (I010)
            "tax_deductible":   bool(r.get("tax_deductible", False)),
            "tax_category":     r.get("tax_category") or None,
        })

    inserted = 0
    for row in rows:
        result = conn.execute(
            text(
                "INSERT INTO transactions "
                "(id, user_id, statement_id, date, description, amount, transaction_type, source, "
                " year, month, month_name, week, year_month, category, sub_category, "
                " category_type, payment_mode, dedup_hash, tax_deductible, tax_category) "
                "VALUES "
                "(:id, :user_id, :statement_id, :date, :description, :amount, :transaction_type, "
                " :source, :year, :month, :month_name, :week, :year_month, :category, "
                " :sub_category, :category_type, :payment_mode, :dedup_hash, "
                " :tax_deductible, :tax_category) "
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


# ------------------------------------------------------------------ #
#  CONNECTOR UPSERT  (TC02, ADR 0002)                                  #
# ------------------------------------------------------------------ #
def _connector_dedup_hash(source: str, external_id: str) -> str:
    """
    Stable dedup_hash for connector rows, derived from the provider's record id
    rather than date|desc|amount. Keeps the legacy UNIQUE(user_id, dedup_hash)
    satisfied without false-colliding two distinct external records that happen
    to share the same amount/description.
    """
    return hashlib.md5(f"{source}|{external_id}".encode()).hexdigest()


def upsert_connector_batch(
    conn,
    user_id: str,
    connection_id: str,
    source: str,
    txns: list[dict],
) -> dict:
    """
    Upsert connector-sourced transactions keyed by (user_id, source, external_id).

    `txns` are canonical-transaction dicts (see
    pipeline.connectors.CanonicalTransaction): external_id, date, description,
    amount (positive), transaction_type ('debit'|'credit'), and optional
    category / category_type / payment_mode.

    Re-syncing a mutable source updates the existing row in place rather than
    duplicating. Returns {"inserted": n, "updated": m}.
    """
    inserted = updated = 0
    for t in txns:
        ext = str(t["external_id"]).strip()
        if not ext:
            raise ValueError("connector transaction is missing external_id")
        ts = pd.Timestamp(t["date"])
        row = {
            "id":         str(uuid.uuid4()),
            "uid":        user_id,
            "cid":        connection_id,
            "date":       ts.date(),
            "desc":       str(t.get("description", "")).strip(),
            "amount":     float(t["amount"]),
            "tt":         str(t.get("transaction_type", "debit")).lower(),
            "source":     source,
            "ext":        ext,
            "year":       ts.year,
            "month":      ts.month,
            "mname":      ts.strftime("%B"),
            "week":       int(ts.isocalendar().week),
            "ym":         ts.to_period("M").strftime("%Y-%m"),
            "cat":        t.get("category") or None,
            "ct":         t.get("category_type") or None,
            "pm":         t.get("payment_mode") or None,
            "dh":         _connector_dedup_hash(source, ext),
            "cc":         str(t.get("currency_code") or "USD").upper(),
            "ao":         t.get("amount_original") or None,
        }
        result = conn.execute(
            text(
                "INSERT INTO transactions "
                "(id, user_id, connection_id, date, description, amount, transaction_type, "
                " source, external_id, year, month, month_name, week, year_month, "
                " category, category_type, payment_mode, dedup_hash, currency_code, amount_original) "
                "VALUES "
                "(:id, :uid, :cid, :date, :desc, :amount, :tt, :source, :ext, "
                " :year, :month, :mname, :week, :ym, :cat, :ct, :pm, :dh, :cc, :ao) "
                "ON CONFLICT (user_id, source, external_id) WHERE external_id IS NOT NULL "
                "DO UPDATE SET "
                "  date = EXCLUDED.date, description = EXCLUDED.description, "
                "  amount = EXCLUDED.amount, transaction_type = EXCLUDED.transaction_type, "
                "  year = EXCLUDED.year, month = EXCLUDED.month, month_name = EXCLUDED.month_name, "
                "  week = EXCLUDED.week, year_month = EXCLUDED.year_month, "
                "  category = EXCLUDED.category, category_type = EXCLUDED.category_type, "
                "  payment_mode = EXCLUDED.payment_mode, connection_id = EXCLUDED.connection_id, "
                "  currency_code = EXCLUDED.currency_code, amount_original = EXCLUDED.amount_original "
                "RETURNING (xmax = 0) AS inserted"
            ),
            row,
        ).fetchone()
        if row_inserted(result):
            inserted += 1
        else:
            updated += 1
    return {"inserted": inserted, "updated": updated}


def row_inserted(result) -> bool:
    """True if the upsert RETURNING row indicates an INSERT (xmax = 0) vs an UPDATE."""
    return bool(result.inserted)


def update_category(
    conn,
    user_id: str,
    txn_id: str,
    category: str,
    sub_category: str = "",
) -> bool:
    """Update category/sub_category for a single transaction. Returns True if row found."""
    result = conn.execute(
        text(
            "UPDATE transactions SET category = :cat, sub_category = :sub "
            "WHERE id = :id AND user_id = :uid"
        ),
        {"cat": category, "sub": sub_category, "id": txn_id, "uid": user_id},
    )
    return result.rowcount > 0


def get_transaction_by_id(conn, user_id: str, txn_id: str) -> dict | None:
    """Return a single transaction dict (id, description, category) or None."""
    row = conn.execute(
        text(
            "SELECT id, description, category, sub_category "
            "FROM transactions WHERE id = :id AND user_id = :uid"
        ),
        {"id": txn_id, "uid": user_id},
    ).fetchone()
    if row is None:
        return None
    return {"id": str(row[0]), "description": row[1], "category": row[2], "sub_category": row[3]}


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
    Refresh all five Gold materialized views via the SECURITY DEFINER
    ``refresh_gold_views()`` function (migration 008).

    The app's runtime role (``spendtrail_app_rt``) is RLS-bound and owns nothing,
    so it cannot REFRESH a matview directly — REFRESH requires ownership. The
    function runs as its owner (the privileged migrate role), which owns the
    matviews and sees all users' rows, then returns control to the low-priv
    caller. This keeps base-table RLS a genuine second layer while still letting
    an ordinary request refresh Gold. Runs inside the caller's transaction
    (the function uses plain, non-CONCURRENT REFRESH).
    """
    conn.execute(text("SELECT refresh_gold_views()"))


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

# Sources that are NOT real account cash movements — accrual/derived spend that
# must be excluded from the Cash Flow view (but kept in spend/budget analytics).
# Splitwise records your owed_share (what you consumed), not money leaving your
# account. Bank/manual are genuine cash channels; a future bank-sync connector
# would also be cash and must NOT be listed here.
NON_CASH_SOURCES = ("splitwise",)


def get_all_transactions(conn) -> pd.DataFrame:
    """
    Return all transactions for the current user.

    Transactions that have been split (I008) are expanded: the parent row is
    replaced by one row per split, each carrying the parent's date/description/
    source/year/month/year_month but with the split's amount/category. Unsplit
    transactions are returned as-is.

    The `id` column is the parent transaction UUID (useful for the split editor).
    For split rows it is the parent id repeated — the frontend can group/detect
    splits by checking for `is_split = true`.
    """
    rows = conn.execute(
        text(
            # Unsplit parent rows (no matching split rows)
            "SELECT t.id, t.date, t.description, t.amount, t.transaction_type, t.source, "
            "       t.year, t.month, t.month_name, t.week, t.year_month, "
            "       t.category, t.sub_category, t.category_type, false AS is_split "
            f"FROM transactions t WHERE {_USER_FILTER} "
            "  AND NOT EXISTS (SELECT 1 FROM transaction_splits s WHERE s.transaction_id = t.id) "
            "UNION ALL "
            # Split rows — each split replaces the parent in analytics
            "SELECT t.id, t.date, t.description, s.amount, t.transaction_type, t.source, "
            "       t.year, t.month, t.month_name, t.week, t.year_month, "
            "       s.category, s.sub_category, t.category_type, true AS is_split "
            # `transaction_splits` also has a user_id, so the shared _USER_FILTER's
            # bare `user_id` is ambiguous in this join — qualify it to the parent.
            f"FROM transactions t JOIN transaction_splits s ON s.transaction_id = t.id AND t.{_USER_FILTER} "
            "ORDER BY date DESC"
        )
    ).fetchall()
    df = pd.DataFrame(rows, columns=[
        "id", "date", "description", "amount", "transaction_type", "source",
        "year", "month", "month_name", "week", "year_month",
        "category", "sub_category", "category_type", "is_split",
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


def get_cashflow_summary(conn) -> pd.DataFrame:
    """
    Month × category expense summary for the **Cash Flow** view (ADR 0002).

    Same shape as get_monthly_summary, but excludes NON_CASH_SOURCES (Splitwise
    owed-shares are accrual consumption, not money leaving your account). Computed
    live from the base transactions table rather than mv_monthly_summary, which
    has no source dimension. Splitwise stays in Overview/Budget via the matview;
    only Cash Flow is account-cash-only.
    """
    rows = conn.execute(
        text(
            "SELECT year_month, category, sub_category, SUM(amount) AS total_spend "
            f"FROM transactions WHERE category_type = 'expense' AND {_USER_FILTER} "
            "AND source <> ALL(:excl) "
            "GROUP BY year_month, category, sub_category ORDER BY year_month, category"
        ),
        {"excl": list(NON_CASH_SOURCES)},
    ).fetchall()
    df = pd.DataFrame(rows, columns=["year_month", "category", "sub_category", "total_spend"])
    return _to_float(df, "total_spend")


def get_splitwise_summary(conn) -> pd.DataFrame:
    """
    Month × category expense summary for **Splitwise-only** spend.

    Complement of get_cashflow_summary — returns only rows where source='splitwise'.
    Used by CashFlowTab's "show shared expenses" toggle so the frontend can render
    Splitwise amounts as visually distinct nodes in the Sankey chart.
    """
    rows = conn.execute(
        text(
            "SELECT year_month, category, sub_category, SUM(amount) AS total_spend "
            f"FROM transactions WHERE category_type = 'expense' AND {_USER_FILTER} "
            "AND source = 'splitwise' "
            "GROUP BY year_month, category, sub_category ORDER BY year_month, category"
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
