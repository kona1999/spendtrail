"""
Generate rich synthetic demo data for SpendTrail Loom walkthrough.
Inserts directly into Postgres and refreshes materialized views.

Usage:
    python scripts/generate_demo_data.py          # inject demo data
    python scripts/generate_demo_data.py --restore # delete demo rows & refresh
"""

import sys
import uuid
import random
import argparse
import hashlib
from pathlib import Path
from datetime import date

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent.parent))
from database.connection import get_conn
from database.repos import transaction_repo

# ── Config ───────────────────────────────────────────────────────────────────
UID = "a372854e-a10c-48e0-b3ef-0634a34e699f"  # kona.manu123@gmail.com
DEMO_SOURCE = "demo"   # lets us delete all demo rows cleanly

MONTHS = [
    "2025-08", "2025-09", "2025-10",
    "2025-11", "2025-12", "2026-01",
]

random.seed(42)

# ── Merchant catalog ──────────────────────────────────────────────────────────
# (description, category, sub_category, (lo, hi), txn_type, monthly_freq)
MERCHANTS = [
    # Food & Dining
    ("WHOLE FOODS MARKET",        "Food & Dining", "Groceries",       (60, 180),   "debit",  4),
    ("TRADER JOE'S",              "Food & Dining", "Groceries",       (40, 120),   "debit",  3),
    ("CHIPOTLE MEXICAN GRILL",    "Food & Dining", "Restaurants",     (12,  25),   "debit",  5),
    ("STARBUCKS",                 "Food & Dining", "Coffee & Cafes",  ( 5,   9),   "debit",  8),
    ("DOORDASH",                  "Food & Dining", "Delivery",        (25,  65),   "debit",  4),
    ("UBER EATS",                 "Food & Dining", "Delivery",        (20,  55),   "debit",  3),
    ("SWEETGREEN",                "Food & Dining", "Restaurants",     (14,  20),   "debit",  4),
    ("THE CHEESECAKE FACTORY",    "Food & Dining", "Restaurants",     (35,  90),   "debit",  1),
    # Shopping
    ("AMAZON.COM",                "Shopping",      "Online Retail",   (25, 200),   "debit",  6),
    ("TARGET",                    "Shopping",      "General Retail",  (30, 150),   "debit",  3),
    ("COSTCO WHOLESALE",          "Shopping",      "Wholesale",       (80, 250),   "debit",  2),
    ("APPLE.COM/BILL",            "Shopping",      "Electronics",     (10,  99),   "debit",  1),
    ("NORDSTROM",                 "Shopping",      "Clothing",        (60, 300),   "debit",  1),
    # Transport
    ("UBER",                      "Transport",     "Rideshare",       (12,  40),   "debit",  6),
    ("LYFT",                      "Transport",     "Rideshare",       (10,  35),   "debit",  4),
    ("SHELL OIL",                 "Transport",     "Gas",             (45,  80),   "debit",  3),
    ("METRO TRANSIT",             "Transport",     "Public Transit",  ( 2,   5),   "debit", 10),
    # Entertainment (subscriptions — always exactly freq=1)
    ("NETFLIX.COM",               "Entertainment", "Streaming",       (15,  15),   "debit",  1),
    ("SPOTIFY USA",               "Entertainment", "Streaming",       (10,  10),   "debit",  1),
    ("HULU",                      "Entertainment", "Streaming",       (18,  18),   "debit",  1),
    ("AMC THEATRES",              "Entertainment", "Movies",          (15,  35),   "debit",  2),
    ("STEAM GAMES",               "Entertainment", "Gaming",          (20,  60),   "debit",  1),
    # Health & Fitness
    ("EQUINOX FITNESS",           "Health & Fitness", "Gym",          (85,  85),   "debit",  1),
    ("CVS PHARMACY",              "Health & Fitness", "Pharmacy",     (15,  80),   "debit",  2),
    ("CALM APP",                  "Health & Fitness", "Wellness",     (15,  15),   "debit",  1),
    # Utilities & Bills (fixed subscriptions)
    ("COMCAST XFINITY",           "Utilities & Bills", "Internet",    (75,  75),   "debit",  1),
    ("PG&E UTILITY",              "Utilities & Bills", "Electricity", (60, 140),   "debit",  1),
    ("T-MOBILE",                  "Utilities & Bills", "Phone",       (55,  55),   "debit",  1),
    ("GEICO INSURANCE",           "Utilities & Bills", "Insurance",   (120, 120),  "debit",  1),
    ("RENT PAYMENT VIA ZELLE",    "Utilities & Bills", "Rent",        (2100, 2100),"debit",  1),
    # Travel (sparse — not every month)
    ("DELTA AIRLINES",            "Travel",        "Flights",         (180, 550),  "debit",  1),
    ("AIRBNB",                    "Travel",        "Hotels",          (90,  400),  "debit",  1),
    # Savings
    ("ROBINHOOD DEPOSIT",         "Savings & Investments", "Brokerage",(200, 500), "debit",  1),
    ("FIDELITY NETBENEFITS",      "Savings & Investments", "401k",     (800, 800), "debit",  1),
    # Income (credits)
    ("DIRECT DEPOSIT PAYROLL",    "Income",        "Salary",          (5200, 5200),"credit", 2),
    ("ZELLE PAYMENT FROM ALEX",   "Income",        "Reimbursement",   (50,  200),  "credit", 1),
    ("BANK INTEREST PAYMENT",     "Income",        "Interest",        (8,    25),  "credit", 1),
]

# Merchants that appear every month exactly (subscriptions / rent / salary)
FIXED_MONTHLY = {
    "NETFLIX.COM", "SPOTIFY USA", "HULU", "EQUINOX FITNESS",
    "COMCAST XFINITY", "T-MOBILE", "GEICO INSURANCE",
    "RENT PAYMENT VIA ZELLE", "FIDELITY NETBENEFITS",
    "DIRECT DEPOSIT PAYROLL", "CALM APP", "APPLE.COM/BILL",
}

# Travel only appears in 3 of 6 months
TRAVEL_MONTHS = {"2025-09", "2025-11", "2026-01"}


def _random_date(year_month: str) -> str:
    y, m = map(int, year_month.split("-"))
    day = random.randint(1, 28)
    return date(y, m, day).isoformat()


def _dedup_hash(txn_date, description: str, amount: float) -> str:
    raw = f"{txn_date}|{str(description).upper().strip()}|{float(amount):.2f}"
    return hashlib.md5(raw.encode()).hexdigest()


def build_rows() -> list[dict]:
    rows = []
    for ym in MONTHS:
        y, m = map(int, ym.split("-"))

        for (desc, cat, sub, (lo, hi), txn_type, freq) in MERCHANTS:
            # Travel: only in selected months
            if cat == "Travel" and ym not in TRAVEL_MONTHS:
                continue

            # Fixed monthly = always exactly freq occurrences
            if desc in FIXED_MONTHLY:
                count = freq
            else:
                count = max(1, round(random.gauss(freq, freq * 0.25)))
                count = min(count, freq + 2)

            for _ in range(count):
                amount = round(random.uniform(lo, hi), 2)
                txn_date = _random_date(ym)
                dt = pd.Timestamp(txn_date)
                dh = _dedup_hash(txn_date, desc, amount)
                cat_type = "income" if txn_type == "credit" else "expense"

                rows.append({
                    "id":               str(uuid.uuid4()),
                    "user_id":          UID,
                    "statement_id":     None,
                    "date":             txn_date,
                    "description":      desc,
                    "amount":           amount,
                    "transaction_type": txn_type,
                    "source":           DEMO_SOURCE,
                    "year":             y,
                    "month":            m,
                    "month_name":       dt.strftime("%B"),
                    "week":             int(dt.isocalendar().week),
                    "year_month":       ym,
                    "category":         cat,
                    "sub_category":     sub,
                    "category_type":    cat_type,
                    "payment_mode":     None,
                    "dedup_hash":       dh,
                })

    return rows


def inject():
    rows = build_rows()
    print(f"Generated {len(rows)} synthetic transactions across {len(MONTHS)} months")

    inserted = 0
    with get_conn(UID) as conn:
        for row in rows:
            result = conn.execute(
                text(
                    "INSERT INTO transactions "
                    "(id, user_id, statement_id, date, description, amount, transaction_type, "
                    " source, year, month, month_name, week, year_month, category, sub_category, "
                    " category_type, payment_mode, dedup_hash) "
                    "VALUES "
                    "(:id, :user_id, :statement_id, :date, :description, :amount, "
                    " :transaction_type, :source, :year, :month, :month_name, :week, "
                    " :year_month, :category, :sub_category, :category_type, :payment_mode, "
                    " :dedup_hash) "
                    "ON CONFLICT (user_id, dedup_hash) DO NOTHING"
                ),
                row,
            )
            inserted += result.rowcount

        print(f"Inserted {inserted} rows — refreshing materialized views...")
        transaction_repo.refresh_views(conn)

    print("Done! Reload the Streamlit app (press R or rerun in browser).")
    print("To remove demo data: python scripts/generate_demo_data.py --restore")


def restore():
    with get_conn(UID) as conn:
        result = conn.execute(
            text("DELETE FROM transactions WHERE user_id = :uid AND source = :src"),
            {"uid": UID, "src": DEMO_SOURCE},
        )
        deleted = result.rowcount
        print(f"Deleted {deleted} demo rows — refreshing views...")
        transaction_repo.refresh_views(conn)
    print("Restored — demo data removed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore", action="store_true", help="Remove demo data from DB")
    args = parser.parse_args()
    if args.restore:
        restore()
    else:
        inject()
