"""
Card Accounts repository — stores per-card credit summary data.
One row per (user, bank); overwritten on each statement upload.
"""

from datetime import date
from sqlalchemy import text


# ── UPSERT ─────────────────────────────────────────────────────────────────── #

def upsert_card_account(
    conn,
    user_id: str,
    bank: str,
    statement_month: str,
    *,
    nickname: str | None = None,
    credit_limit: float | None = None,
    credit_limit_source: str = "parsed",
    statement_balance: float | None = None,
    min_payment: float | None = None,
    payment_due_date: date | None = None,
    available_credit: float | None = None,
) -> None:
    """
    Insert or update the card account row for (user_id, bank, COALESCE(nickname, '')).

    Multiple cards of the same bank are distinguished by nickname.
    A new statement upload resets amount_paid to 0 (new billing cycle).

    Credit-limit logic:
      - If the PDF provided a credit limit (credit_limit_source='parsed'), always overwrite.
      - If credit_limit_source='manual', only set it when the column is currently NULL.
    """
    conn.execute(
        text(
            """
            INSERT INTO card_accounts
                (user_id, bank, nickname, statement_balance, min_payment, payment_due_date,
                 available_credit, statement_month, credit_limit, credit_limit_source,
                 amount_paid, updated_at)
            VALUES
                (:uid, :bank, :nick, :sb, :mp, :pdd, :ac, :sm, :cl, :cls, 0, now())
            ON CONFLICT (user_id, bank, COALESCE(nickname, '')) DO UPDATE SET
                statement_balance   = EXCLUDED.statement_balance,
                min_payment         = EXCLUDED.min_payment,
                payment_due_date    = EXCLUDED.payment_due_date,
                available_credit    = EXCLUDED.available_credit,
                statement_month     = EXCLUDED.statement_month,
                amount_paid         = 0,
                payment_recorded_at = NULL,
                credit_limit = CASE
                    WHEN EXCLUDED.credit_limit_source = 'parsed'
                         THEN EXCLUDED.credit_limit
                    WHEN card_accounts.credit_limit IS NULL
                         THEN EXCLUDED.credit_limit
                    ELSE card_accounts.credit_limit
                END,
                credit_limit_source = CASE
                    WHEN EXCLUDED.credit_limit_source = 'parsed'
                         THEN 'parsed'
                    WHEN card_accounts.credit_limit IS NULL
                         THEN EXCLUDED.credit_limit_source
                    ELSE card_accounts.credit_limit_source
                END,
                updated_at = now()
            """
        ),
        {
            "uid":  user_id,
            "bank": bank,
            "nick": nickname or None,
            "sb":   statement_balance,
            "mp":   min_payment,
            "pdd":  payment_due_date,
            "ac":   available_credit,
            "sm":   statement_month,
            "cl":   credit_limit,
            "cls":  credit_limit_source,
        },
    )


def clear_statement_balance(conn, user_id: str, bank: str) -> None:
    """NULL out statement_balance for all cards of this bank when no uploads remain."""
    conn.execute(
        text(
            "UPDATE card_accounts SET statement_balance = NULL, updated_at = now() "
            "WHERE user_id = :uid AND bank = :bank"
        ),
        {"uid": user_id, "bank": bank},
    )


def set_credit_limit(
    conn, user_id: str, bank: str, credit_limit: float, nickname: str | None = None
) -> None:
    """
    Save a user-supplied credit limit for a specific card (identified by bank + nickname).
    Creates the row if it doesn't exist yet.
    """
    conn.execute(
        text(
            """
            INSERT INTO card_accounts (user_id, bank, nickname, credit_limit, credit_limit_source)
            VALUES (:uid, :bank, :nick, :cl, 'manual')
            ON CONFLICT (user_id, bank, COALESCE(nickname, '')) DO UPDATE
                SET credit_limit        = EXCLUDED.credit_limit,
                    credit_limit_source = 'manual',
                    updated_at          = now()
            """
        ),
        {"uid": user_id, "bank": bank, "nick": nickname or None, "cl": credit_limit},
    )


def record_payment(
    conn, user_id: str, bank: str, amount: float, nickname: str | None = None
) -> float:
    """
    Add a payment amount to amount_paid for this card.
    Returns the new amount_paid total.
    """
    row = conn.execute(
        text(
            """
            UPDATE card_accounts
               SET amount_paid         = amount_paid + :amount,
                   payment_recorded_at = now(),
                   updated_at          = now()
             WHERE user_id = :uid
               AND bank    = :bank
               AND COALESCE(nickname, '') = COALESCE(:nick, '')
            RETURNING amount_paid
            """
        ),
        {"uid": user_id, "bank": bank, "amount": amount, "nick": nickname or None},
    ).fetchone()
    return float(row.amount_paid) if row else 0.0


# ── QUERIES ────────────────────────────────────────────────────────────────── #

def get_card_accounts(conn, user_id: str) -> list[dict]:
    """Return all card account rows for the user, ordered by latest due date."""
    rows = conn.execute(
        text(
            """
            SELECT bank, nickname, credit_limit, credit_limit_source,
                   statement_balance, min_payment, payment_due_date,
                   available_credit, statement_month, amount_paid,
                   payment_recorded_at, updated_at
            FROM card_accounts
            WHERE user_id = :uid
            ORDER BY payment_due_date ASC NULLS LAST, bank
            """
        ),
        {"uid": user_id},
    ).fetchall()
    return [_to_dict(r) for r in rows]


def _to_dict(row) -> dict:
    return {
        "bank":                 row.bank,
        "nickname":             row.nickname,
        "credit_limit":         float(row.credit_limit)         if row.credit_limit         is not None else None,
        "credit_limit_source":  row.credit_limit_source,
        "statement_balance":    float(row.statement_balance)    if row.statement_balance    is not None else None,
        "min_payment":          float(row.min_payment)          if row.min_payment          is not None else None,
        "payment_due_date":     row.payment_due_date,
        "available_credit":     float(row.available_credit)     if row.available_credit     is not None else None,
        "statement_month":      row.statement_month,
        "amount_paid":          float(row.amount_paid)          if row.amount_paid          is not None else 0.0,
        "payment_recorded_at":  row.payment_recorded_at,
        "updated_at":           row.updated_at,
    }
