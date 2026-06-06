"""
Stripe billing columns on the users table (T038).

Intentionally thin — the webhook handler and checkout route are the only
callers, so we keep this to the exact operations they need.
"""

from sqlalchemy import text


def get_stripe_customer_id(conn, user_id: str) -> str | None:
    row = conn.execute(
        text("SELECT stripe_customer_id FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.stripe_customer_id if row else None


def set_stripe_customer_id(conn, user_id: str, customer_id: str) -> None:
    conn.execute(
        text("UPDATE users SET stripe_customer_id = :cid WHERE id = :uid"),
        {"cid": customer_id, "uid": user_id},
    )


def set_subscription(
    conn,
    user_id: str,
    subscription_id: str | None,
    status: str | None,
) -> None:
    conn.execute(
        text(
            "UPDATE users "
            "SET stripe_subscription_id = :sid, subscription_status = :st "
            "WHERE id = :uid"
        ),
        {"sid": subscription_id, "st": status, "uid": user_id},
    )


def get_user_id_by_stripe_customer(conn, customer_id: str) -> str | None:
    """Reverse-lookup for webhook events keyed by Stripe customer ID."""
    row = conn.execute(
        text("SELECT id FROM users WHERE stripe_customer_id = :cid"),
        {"cid": customer_id},
    ).fetchone()
    return str(row.id) if row else None


def get_email(conn, user_id: str) -> str | None:
    row = conn.execute(
        text("SELECT email FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.email if row else None
