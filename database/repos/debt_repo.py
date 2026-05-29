"""
Debt repository — user-maintained debts (loans, EMIs, credit-card balances).

T017. Mirrors the shape of account_repo (T015) — both represent persistent
financial entities with a user-updated current balance and aggregate views
on the home screen.
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import text


VALID_TYPES = {"home", "car", "personal", "credit_card", "student", "other"}


def _validate(
    *,
    debt_type: str | None = None,
    emi_due_day: int | None = None,
    principal_amount: float | None = None,
    current_balance: float | None = None,
    interest_rate_pct: float | None = None,
    emi_amount: float | None = None,
    tenure_months: int | None = None,
) -> None:
    if debt_type is not None and debt_type not in VALID_TYPES:
        raise ValueError(f"Invalid debt_type '{debt_type}'. Allowed: {sorted(VALID_TYPES)}")
    if emi_due_day is not None and not (1 <= emi_due_day <= 28):
        raise ValueError("emi_due_day must be between 1 and 28")
    for field, value in (
        ("principal_amount",  principal_amount),
        ("current_balance",   current_balance),
        ("interest_rate_pct", interest_rate_pct),
        ("emi_amount",        emi_amount),
    ):
        if value is not None and float(value) < 0:
            raise ValueError(f"{field} must be non-negative")
    if tenure_months is not None and tenure_months <= 0:
        raise ValueError("tenure_months must be positive")


def _row_to_dict(row) -> dict[str, Any]:
    return {
        "id":                 str(row.id),
        "name":               row.name,
        "debt_type":          row.debt_type,
        "lender":             row.lender or "",
        "principal_amount":   float(row.principal_amount),
        "current_balance":    float(row.current_balance),
        "interest_rate_pct":  float(row.interest_rate_pct),
        "emi_amount":         float(row.emi_amount),
        "emi_due_day":        int(row.emi_due_day) if row.emi_due_day is not None else None,
        "start_date":         row.start_date.isoformat() if row.start_date else None,
        "tenure_months":      int(row.tenure_months) if row.tenure_months is not None else None,
        "notes":              row.notes or "",
        "balance_updated_at": row.balance_updated_at.isoformat(),
        "created_at":         row.created_at.isoformat(),
    }


def create_debt(
    conn,
    *,
    user_id: str,
    name: str,
    debt_type: str = "personal",
    lender: str | None = None,
    principal_amount: float = 0.0,
    current_balance: float = 0.0,
    interest_rate_pct: float = 0.0,
    emi_amount: float = 0.0,
    emi_due_day: int | None = None,
    start_date: date | str | None = None,
    tenure_months: int | None = None,
    notes: str | None = None,
) -> dict:
    _validate(
        debt_type=debt_type, emi_due_day=emi_due_day,
        principal_amount=principal_amount, current_balance=current_balance,
        interest_rate_pct=interest_rate_pct, emi_amount=emi_amount,
        tenure_months=tenure_months,
    )
    new_id = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO debts "
            "(id, user_id, name, debt_type, lender, principal_amount, current_balance, "
            " interest_rate_pct, emi_amount, emi_due_day, start_date, tenure_months, notes) "
            "VALUES (:id, :uid, :name, :dt, :ld, :pa, :cb, :rate, :emi, :dd, :sd, :tm, :nt)"
        ),
        {
            "id":   new_id,
            "uid":  user_id,
            "name": name,
            "dt":   debt_type,
            "ld":   lender,
            "pa":   round(float(principal_amount), 2),
            "cb":   round(float(current_balance), 2),
            "rate": round(float(interest_rate_pct), 3),
            "emi":  round(float(emi_amount), 2),
            "dd":   emi_due_day,
            "sd":   start_date,
            "tm":   tenure_months,
            "nt":   notes,
        },
    )
    return get_debt(conn, user_id, new_id)


def list_debts(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT id, name, debt_type, lender, principal_amount, current_balance, "
            "       interest_rate_pct, emi_amount, emi_due_day, start_date, "
            "       tenure_months, notes, balance_updated_at, created_at "
            "FROM debts WHERE user_id = :uid "
            "ORDER BY created_at"
        ),
        {"uid": user_id},
    ).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_debt(conn, user_id: str, debt_id: str) -> dict | None:
    row = conn.execute(
        text(
            "SELECT id, name, debt_type, lender, principal_amount, current_balance, "
            "       interest_rate_pct, emi_amount, emi_due_day, start_date, "
            "       tenure_months, notes, balance_updated_at, created_at "
            "FROM debts WHERE user_id = :uid AND id = :id"
        ),
        {"uid": user_id, "id": debt_id},
    ).fetchone()
    return _row_to_dict(row) if row else None


def update_balance(conn, user_id: str, debt_id: str, new_balance: float) -> dict | None:
    _validate(current_balance=new_balance)
    result = conn.execute(
        text(
            "UPDATE debts SET current_balance = :cb, balance_updated_at = now() "
            "WHERE user_id = :uid AND id = :id"
        ),
        {"cb": round(float(new_balance), 2), "uid": user_id, "id": debt_id},
    )
    if result.rowcount == 0:
        return None
    return get_debt(conn, user_id, debt_id)


def update_debt(
    conn,
    user_id: str,
    debt_id: str,
    *,
    name: str | None = None,
    debt_type: str | None = None,
    lender: str | None = None,
    principal_amount: float | None = None,
    interest_rate_pct: float | None = None,
    emi_amount: float | None = None,
    emi_due_day: int | None = None,
    start_date: date | str | None = None,
    tenure_months: int | None = None,
    notes: str | None = None,
) -> dict | None:
    _validate(
        debt_type=debt_type, emi_due_day=emi_due_day,
        principal_amount=principal_amount, interest_rate_pct=interest_rate_pct,
        emi_amount=emi_amount, tenure_months=tenure_months,
    )
    sets: list[str] = []
    params: dict[str, Any] = {"uid": user_id, "id": debt_id}
    field_map = {
        "name": ("name", name),
        "debt_type": ("dt", debt_type),
        "lender": ("ld", lender),
        "principal_amount": ("pa", round(float(principal_amount), 2) if principal_amount is not None else None),
        "interest_rate_pct": ("rate", round(float(interest_rate_pct), 3) if interest_rate_pct is not None else None),
        "emi_amount": ("emi", round(float(emi_amount), 2) if emi_amount is not None else None),
        "emi_due_day": ("dd", emi_due_day),
        "start_date": ("sd", start_date),
        "tenure_months": ("tm", tenure_months),
        "notes": ("nt", notes),
    }
    for col, (param_key, value) in field_map.items():
        if value is not None:
            sets.append(f"{col} = :{param_key}")
            params[param_key] = value

    if not sets:
        return get_debt(conn, user_id, debt_id)

    result = conn.execute(
        text(f"UPDATE debts SET {', '.join(sets)} WHERE user_id = :uid AND id = :id"),
        params,
    )
    if result.rowcount == 0:
        return None
    return get_debt(conn, user_id, debt_id)


def delete_debt(conn, user_id: str, debt_id: str) -> bool:
    result = conn.execute(
        text("DELETE FROM debts WHERE user_id = :uid AND id = :id"),
        {"uid": user_id, "id": debt_id},
    )
    return result.rowcount > 0


def total_outstanding(conn, user_id: str) -> float:
    row = conn.execute(
        text("SELECT COALESCE(SUM(current_balance), 0) AS total "
             "FROM debts WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return round(float(row.total), 2) if row else 0.0


def total_monthly_emi(conn, user_id: str) -> float:
    row = conn.execute(
        text("SELECT COALESCE(SUM(emi_amount), 0) AS total "
             "FROM debts WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return round(float(row.total), 2) if row else 0.0
