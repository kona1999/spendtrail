"""
Account repository — user-maintained accounts with current balance.

T015. Distinct from card_repo (card_accounts table): that one stores
credit-card statement snapshots parsed from PDFs. This one is a general
account ledger with user-entered balances for any account type.
"""

import uuid
from typing import Any

from sqlalchemy import text


VALID_TYPES = {"checking", "savings", "credit_card", "investment", "other"}


def _row_to_dict(row) -> dict[str, Any]:
    return {
        "id":                 str(row.id),
        "bank":               row.bank,
        "account_type":       row.account_type,
        "last4":              row.last4,
        "nickname":           row.nickname or "",
        "current_balance":    float(row.current_balance),
        "balance_updated_at": row.balance_updated_at.isoformat(),
        "created_at":         row.created_at.isoformat(),
    }


def create_account(
    conn,
    *,
    user_id: str,
    bank: str,
    account_type: str = "checking",
    last4: str | None = None,
    nickname: str | None = None,
    current_balance: float = 0.0,
) -> dict:
    """Insert a new account; returns the created row as a dict."""
    if account_type not in VALID_TYPES:
        raise ValueError(f"Invalid account_type '{account_type}'. Allowed: {sorted(VALID_TYPES)}")
    if last4 is not None and (len(last4) != 4 or not last4.isdigit()):
        raise ValueError("last4 must be exactly 4 digits")

    new_id = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO accounts (id, user_id, bank, account_type, last4, nickname, current_balance) "
            "VALUES (:id, :uid, :bank, :at, :l4, :nn, :bal)"
        ),
        {
            "id":   new_id,
            "uid":  user_id,
            "bank": bank,
            "at":   account_type,
            "l4":   last4,
            "nn":   nickname,
            "bal":  round(float(current_balance), 2),
        },
    )
    return get_account(conn, user_id, new_id)


def list_accounts(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT id, bank, account_type, last4, nickname, current_balance, "
            "       balance_updated_at, created_at "
            "FROM accounts WHERE user_id = :uid "
            "ORDER BY created_at"
        ),
        {"uid": user_id},
    ).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_account(conn, user_id: str, account_id: str) -> dict | None:
    row = conn.execute(
        text(
            "SELECT id, bank, account_type, last4, nickname, current_balance, "
            "       balance_updated_at, created_at "
            "FROM accounts WHERE user_id = :uid AND id = :id"
        ),
        {"uid": user_id, "id": account_id},
    ).fetchone()
    return _row_to_dict(row) if row else None


def update_balance(conn, user_id: str, account_id: str, new_balance: float) -> dict | None:
    """Update current_balance and stamp balance_updated_at to now()."""
    result = conn.execute(
        text(
            "UPDATE accounts SET current_balance = :bal, balance_updated_at = now() "
            "WHERE user_id = :uid AND id = :id"
        ),
        {"bal": round(float(new_balance), 2), "uid": user_id, "id": account_id},
    )
    if result.rowcount == 0:
        return None
    return get_account(conn, user_id, account_id)


def update_account(
    conn,
    user_id: str,
    account_id: str,
    *,
    nickname: str | None = None,
    account_type: str | None = None,
    last4: str | None = None,
) -> dict | None:
    """Patch fields on an existing account. Pass None to leave a field unchanged."""
    sets: list[str] = []
    params: dict[str, Any] = {"uid": user_id, "id": account_id}

    if nickname is not None:
        sets.append("nickname = :nn")
        params["nn"] = nickname
    if account_type is not None:
        if account_type not in VALID_TYPES:
            raise ValueError(f"Invalid account_type '{account_type}'")
        sets.append("account_type = :at")
        params["at"] = account_type
    if last4 is not None:
        if last4 != "" and (len(last4) != 4 or not last4.isdigit()):
            raise ValueError("last4 must be exactly 4 digits or empty")
        sets.append("last4 = :l4")
        params["l4"] = last4 or None

    if not sets:
        return get_account(conn, user_id, account_id)

    result = conn.execute(
        text(f"UPDATE accounts SET {', '.join(sets)} WHERE user_id = :uid AND id = :id"),
        params,
    )
    if result.rowcount == 0:
        return None
    return get_account(conn, user_id, account_id)


def delete_account(conn, user_id: str, account_id: str) -> bool:
    result = conn.execute(
        text("DELETE FROM accounts WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": account_id},
    )
    return result.rowcount > 0


def total_net_worth(conn, user_id: str) -> float:
    """Sum of all current balances. Credit-card balances counted as negative."""
    rows = conn.execute(
        text(
            "SELECT account_type, current_balance "
            "FROM accounts WHERE user_id = :uid"
        ),
        {"uid": user_id},
    ).fetchall()
    total = 0.0
    for r in rows:
        bal = float(r.current_balance)
        total += -bal if r.account_type == "credit_card" else bal
    return round(total, 2)
