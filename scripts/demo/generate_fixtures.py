"""
Generate the sample dataset for the static portfolio demo (web/src/demo/fixtures.json).

The transactions are synthetic: a made-up persona with bank-style descriptions.
They go through the *real* pipeline code (categorizer, recurring-expense detector,
health score, forecast), so the demo shows real pipeline output, not hand-typed
numbers. No real user data is read.

Re-run after changing categories, bucket maps, budgets or analytics:

    .venv/bin/python scripts/demo/generate_fixtures.py

Dates are anchored to ANCHOR_MONTH / ANCHOR_DAY. At runtime the demo adapter
(web/src/demo/adapter.ts) shifts every date forward so the newest month is always
"this month" for the visitor.
"""
from __future__ import annotations

import calendar
import json
import random
import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import plans  # noqa: E402
from database.repos import budget_repo, tax_repo  # noqa: E402
from pipeline import analytics, forecast, health_score, manual_transactions  # noqa: E402
from pipeline.categorizer import categorize  # noqa: E402
from pipeline.category_taxonomy import LEGACY_ALIASES  # noqa: E402
from pipeline.connectors import KNOWN_PROVIDERS  # noqa: E402
from pipeline.connectors import consent as consent_disclosures  # noqa: E402

ANCHOR_MONTH = "2026-12"   # newest (partial) month in the dataset
ANCHOR_DAY = 11            # data runs up to this day of ANCHOR_MONTH
N_FULL_MONTHS = 12         # full months before the anchor month
OUT = ROOT / "web" / "src" / "demo" / "fixtures.json"

rng = random.Random(42)
_ns = uuid.UUID("5e1d7a11-0000-4000-8000-000000000000")


def uid(*parts: object) -> str:
    """Deterministic UUID so regenerating doesn't churn the fixture diff."""
    return str(uuid.uuid5(_ns, "|".join(map(str, parts))))


def months() -> list[str]:
    y, m = map(int, ANCHOR_MONTH.split("-"))
    out = []
    for i in range(N_FULL_MONTHS, -1, -1):
        mm = m - i
        yy = y + (mm - 1) // 12
        mm = (mm - 1) % 12 + 1
        out.append(f"{yy:04d}-{mm:02d}")
    return out


def last_day(ym: str) -> int:
    y, m = map(int, ym.split("-"))
    return ANCHOR_DAY if ym == ANCHOR_MONTH else calendar.monthrange(y, m)[1]


# ── Persona: a salaried renter in a mid-size US city ─────────────────────────
# (description, amount, day_of_month) — fixed monthly items
MONTHLY_FIXED = [
    ("ACME CORP DES:PAYROLL ID:88231", 3150.00, 1, "credit"),
    ("ACME CORP DES:PAYROLL ID:88231", 3150.00, 15, "credit"),
    ("RENT PAYMENT - MAPLE COURT APTS", 1650.00, 1, "debit"),
    ("COMCAST XFINITY INTERNET", 70.00, 6, "debit"),
    ("T-MOBILE AUTOPAY", 55.00, 9, "debit"),
    ("GEICO AUTO INSURANCE", 118.40, 12, "debit"),
    ("LEMONADE RENTERS INS", 14.00, 3, "debit"),
    ("NETFLIX.COM", 15.49, 7, "debit"),
    ("SPOTIFY USA", 11.99, 14, "debit"),
    ("ICLOUD STORAGE APPLE.COM/BILL", 2.99, 18, "debit"),
    ("PLANET FITNESS CLUB FEES", 24.99, 17, "debit"),
    ("CHATGPT SUBSCRIPTION OPENAI", 20.00, 21, "debit"),
    ("VANGUARD BUY INVESTMENT", 500.00, 16, "debit"),
    ("TOYOTA FINANCIAL AUTO LOAN", 385.00, 20, "debit"),
]

# (description pool, amount range, avg times per month)
VARIABLE = [
    (["WHOLE FOODS MKT #10234", "TRADER JOE'S #552", "SAFEWAY STORE 1893"], (38, 142), 5),
    (["STARBUCKS STORE 05521", "DUNKIN #348811"], (4.5, 8.9), 6),
    (["DOORDASH*THAI BASIL", "UBER EATS ORDER", "DOORDASH*CHIPOTLE"], (18, 46), 3),
    (["OLIVE BISTRO", "MAIN ST DINER", "SAKURA RESTAURANT"], (28, 96), 2.5),
    (["SHELL OIL 57442", "CHEVRON 0091"], (34, 58), 3),
    (["UBER TRIP HELP.UBER.COM", "LYFT RIDE"], (12, 31), 2),
    (["AMAZON.COM*MK3", "AMZN MKTP US*2K"], (12, 89), 3),
    (["TARGET 00012", "WALMART SUPERCENTER"], (22, 110), 1.5),
    (["CVS PHARMACY #2231", "WALGREENS #9912"], (9, 42), 1),
    (["ELECTRIC BILL CITY POWER"], (62, 128), 1),
    (["AMC THEATRES 0441", "STEAM GAMES", "TICKETMASTER"], (14, 85), 1),
    (["PARKMOBILE PARKING"], (3, 14), 1.5),
]

SUB_NAMES = {
    "GEICO": "GEICO Auto", "COMCAST": "Xfinity Internet", "T-MOBILE": "T-Mobile",
    "PLANET FITNESS": "Planet Fitness", "CHATGPT": "ChatGPT Plus", "NETFLIX": "Netflix",
    "LEMONADE": "Lemonade Renters", "SPOTIFY": "Spotify", "ICLOUD": "iCloud+",
}

# Occasional one-offs keyed by month index (0 = oldest)
ONE_OFFS = {
    1: [("DELTA AIR LINES", 412.30), ("MARRIOTT HOTEL DENVER", 538.00)],
    2: [("BEST BUY 00321", 249.99), ("TURBOTAX ONLINE", 89.00)],
    3: [("IRS TREAS 310 TAX REF", 1240.00, "credit")],
    4: [("IKEA SEATTLE", 318.45)],
    5: [("AIRBNB HMK2Q8", 690.00), ("UNITED AIRLINES", 356.20)],
    6: [("ACME CORP BONUS PAYMENT", 2500.00, "credit"), ("DENTAL CARE OF MAPLE", 180.00)],
    7: [("REI CO-OP #77", 214.60), ("UPWORK PAYOUT", 860.00, "credit")],
    8: [("JIFFY LUBE OIL CHANGE", 79.99), ("COURSERA PLUS", 59.00)],
    9: [("ZARA USA", 146.20), ("GOFUNDME DONATION", 50.00)],
    10: [("UPWORK PAYOUT", 1120.00, "credit"), ("APPLE STORE R092", 129.00)],
    11: [("CHRISTMAS GIFT CARD PURCHASE", 200.00), ("EXPEDIA TRAVEL", 488.00)],
    12: [("HOLIDAY GIFT SHOP", 74.00)],
}


def make_row(d: date, desc: str, amount: float, ttype: str, source: str = "bank") -> dict:
    cat, sub, ctype = categorize(desc)
    # Same direction guard the transformer applies: a debit can't be income.
    if ttype == "debit" and ctype == "income":
        cat, sub, ctype = "Misc", "Other", "expense"
    ym = d.strftime("%Y-%m")
    return {
        "id": uid("txn", d.isoformat(), desc, amount),
        "date": d.isoformat(),
        "description": desc,
        "amount": round(float(amount), 2),
        "transaction_type": ttype,
        "source": source,
        "year": d.year,
        "month": d.month,
        "month_name": d.strftime("%B"),
        "week": int(d.strftime("%V")),
        "year_month": ym,
        "category": cat,
        "sub_category": sub,
        "category_type": ctype,
        "is_split": False,
    }


def build_transactions() -> list[dict]:
    rows: list[dict] = []
    for idx, ym in enumerate(months()):
        y, m = map(int, ym.split("-"))
        end = last_day(ym)
        for desc, amt, day, ttype in MONTHLY_FIXED:
            if day <= end:
                rows.append(make_row(date(y, m, day), desc, amt, ttype))
        frac = end / calendar.monthrange(y, m)[1]
        for pool, (lo, hi), per_month in VARIABLE:
            n = max(0, round(rng.gauss(per_month * frac, 0.8)))
            for _ in range(n):
                d = date(y, m, rng.randint(1, end))
                rows.append(make_row(d, rng.choice(pool), rng.uniform(lo, hi), "debit"))
        for item in ONE_OFFS.get(idx, []):
            desc, amt = item[0], item[1]
            ttype = item[2] if len(item) > 2 else "debit"
            rows.append(make_row(date(y, m, rng.randint(1, end)), desc, amt, ttype))
        # A few Splitwise shared expenses (non-cash, owed share)
        if idx % 2 == 0 and idx < N_FULL_MONTHS:
            d = date(y, m, rng.randint(1, end))
            r = make_row(d, "SPLITWISE: GROUP DINNER", rng.uniform(25, 60), "debit", "splitwise")
            r.update(category="Food", sub_category="Dining", category_type="expense")
            rows.append(r)
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


def iso(ym: str, day: int) -> str:
    y, m = map(int, ym.split("-"))
    return date(y, m, min(day, calendar.monthrange(y, m)[1])).isoformat()


def ts(ym: str, day: int) -> str:
    return iso(ym, day) + "T09:30:00Z"


def main() -> None:
    txns = build_transactions()
    df = pd.DataFrame(txns)
    ms = months()
    first, anchor = ms[0], ms[-1]

    expense = df[df["category_type"] == "expense"]
    monthly_summary = (
        expense.groupby(["year_month", "category", "sub_category"], as_index=False)["amount"]
        .sum().rename(columns={"amount": "total_spend"})
    )
    monthly_totals = df.groupby("year_month").apply(
        lambda g: pd.Series({
            "debit": g.loc[g.transaction_type == "debit", "amount"].sum(),
            "credit": g.loc[g.transaction_type == "credit", "amount"].sum(),
            "income": g.loc[g.category_type == "income", "amount"].sum(),
        }), include_groups=False,
    ).reset_index()
    income_df = df[df["category_type"] == "income"].copy()
    income_df["source"] = "bank"

    budgets = {
        "Housing & Bills": 2100.0, "Food": 850.0, "Transport": 400.0, "Shopping": 300.0,
        "Health": 120.0, "Subscriptions": 90.0, "Entertainment": 80.0, "Travel": 400.0,
        "Charity & Gifts": 75.0, "Misc": 450.0,
    }
    budgets = {c: budgets.get(c, 0.0) for c in budget_repo.ALL_CATEGORIES}

    accounts = [
        {"id": uid("acct", 1), "bank": "Bank of America", "account_type": "checking", "last4": "4821",
         "nickname": "Everyday Checking", "current_balance": 4382.17,
         "balance_updated_at": ts(anchor, 10), "created_at": ts(first, 2)},
        {"id": uid("acct", 2), "bank": "Ally", "account_type": "savings", "last4": "0937",
         "nickname": "Emergency Fund", "current_balance": 12650.00,
         "balance_updated_at": ts(anchor, 10), "created_at": ts(first, 2)},
        {"id": uid("acct", 3), "bank": "Vanguard", "account_type": "investment", "last4": "7710",
         "nickname": "Roth IRA", "current_balance": 23410.55,
         "balance_updated_at": ts(anchor, 8), "created_at": ts(first, 3)},
        {"id": uid("acct", 4), "bank": "Chase", "account_type": "credit_card", "last4": "3304",
         "nickname": "Sapphire", "current_balance": -842.39,
         "balance_updated_at": ts(anchor, 9), "created_at": ts(first, 3)},
    ]
    debts = [
        {"id": uid("debt", 1), "name": "Car loan", "debt_type": "car", "lender": "Toyota Financial",
         "principal_amount": 22000.0, "current_balance": 11840.0, "interest_rate_pct": 5.9,
         "emi_amount": 385.0, "emi_due_day": 20, "start_date": "2024-03-01", "tenure_months": 60,
         "notes": "", "balance_updated_at": ts(anchor, 1), "created_at": ts(first, 3)},
        {"id": uid("debt", 2), "name": "Student loan", "debt_type": "student", "lender": "Nelnet",
         "principal_amount": 18000.0, "current_balance": 9420.0, "interest_rate_pct": 4.5,
         "emi_amount": 210.0, "emi_due_day": 5, "start_date": "2021-09-01", "tenure_months": 120,
         "notes": "Income-driven plan", "balance_updated_at": ts(anchor, 1), "created_at": ts(first, 3)},
    ]

    # Goals: stored definitions; progress is computed at runtime by the adapter.
    goals = [
        {"id": uid("goal", 1), "goal_type": "spending_limit", "name": None, "category": "Food",
         "amount": 850.0, "timeframe_months": 1, "timeframe_label": "1 Month",
         "start_date": iso(anchor, 1), "created_at": ts(ms[-2], 28)},
        {"id": uid("goal", 2), "goal_type": "spending_limit", "name": None, "category": "Shopping",
         "amount": 300.0, "timeframe_months": 1, "timeframe_label": "1 Month",
         "start_date": iso(anchor, 1), "created_at": ts(ms[-2], 28)},
        {"id": uid("goal", 3), "goal_type": "savings_target", "name": "Japan trip", "category": "Savings",
         "amount": 4000.0, "timeframe_months": 6, "timeframe_label": "6 Months",
         "start_date": iso(ms[-4], 1), "created_at": ts(ms[-4], 1), "saved": 2350.0},
        {"id": uid("goal", 4), "goal_type": "debt_payoff", "name": "Car loan", "category": "Debt",
         "amount": 11840.0, "timeframe_months": 31, "timeframe_label": "Payoff",
         "start_date": iso(ms[-2], 1), "created_at": ts(ms[-2], 1), "linked_debt_id": uid("debt", 1)},
    ]

    # Subscriptions seeded from the real recurring-expense detector.
    recurring = analytics.detect_recurring_expenses(df)
    sub_cats = {"Subscriptions", "Health", "Housing & Bills"}
    subscriptions = []
    for _, r in recurring.iterrows():
        if r["category"] not in sub_cats or r["avg_amount"] > 200:
            continue
        name = next((v for k, v in SUB_NAMES.items() if k in r["description"]),
                    r["description"].split(" ")[0].title())
        subscriptions.append({
            "id": uid("sub", r["description"]), "name": name, "merchant": r["description"],
            "amount": round(float(r["avg_amount"]), 2), "billing_cycle": "monthly",
            "monthly_cost": round(float(r["avg_amount"]), 2),
            "next_due_date": None, "category": r["category"], "status": "active",
            "notes": "Detected from recurring transactions",
            "created_at": ts(ms[-3], 2), "updated_at": ts(ms[-3], 2),
        })
    subscriptions.append({
        "id": uid("sub", "adobe"), "name": "Adobe Lightroom", "merchant": "ADOBE *PHOTOGPHY",
        "amount": 119.88, "billing_cycle": "yearly", "monthly_cost": 9.99, "next_due_date": iso(ms[-1], 27),
        "category": "Subscriptions", "status": "paused", "notes": "Paused until spring",
        "created_at": ts(ms[-6], 3), "updated_at": ts(ms[-2], 3),
    })

    health = {
        str(n): health_score.compute_health_score(
            monthly_summary=monthly_summary, monthly_totals=monthly_totals,
            goals=[g for g in goals if g["goal_type"] != "spending_limit"],
            all_transactions=df, income_df=income_df, n_months=n,
            accounts=accounts, debts=debts,
        )
        for n in (1, 3, 6, 12)
    }
    fc = forecast.forecast_month_end(monthly_summary, year_month=anchor, budgets=budgets)
    fc["day_of_month"] = ANCHOR_DAY

    manual = [
        {"id": uid("man", 1), "date": iso(ms[-2], 18), "description": "Farmers market (cash)",
         "amount": 42.0, "category": "Groceries", "transaction_type": "expense",
         "payment_mode": "Cash", "created_at": ts(ms[-2], 18)},
        {"id": uid("man", 2), "date": iso(ms[-3], 9), "description": "Sold old bike",
         "amount": 180.0, "category": "Other", "transaction_type": "income",
         "payment_mode": "Cash", "created_at": ts(ms[-3], 9)},
        {"id": uid("man", 3), "date": iso(anchor, 4), "description": "Haircut tip",
         "amount": 10.0, "category": "Personal Care" if "Personal Care" in manual_transactions.EXPENSE_CATEGORIES else "Misc",
         "transaction_type": "expense", "payment_mode": "Cash", "created_at": ts(anchor, 4)},
    ]

    uploads = []
    for i, ym in enumerate(ms[-4:]):
        n = int((df["year_month"] == ym).sum())
        uploads.append({"id": uid("up", ym), "bank": "bofa", "statement_month": ym,
                        "transaction_count": n, "uploaded_at": ts(ym, last_day(ym)) if ym != anchor else ts(anchor, ANCHOR_DAY),
                        "use_azure": True})
    uploads.reverse()

    connections = [
        {"id": uid("conn", 1), "provider": "splitwise", "display_name": "Splitwise — roommates",
         "status": "active", "has_credentials": True, "sync_cursor": None,
         "last_synced_at": ts(anchor, 10), "last_error": None, "sync_lookback_days": 180,
         "created_at": ts(ms[-6], 2), "updated_at": ts(anchor, 10)},
        {"id": uid("conn", 2), "provider": "crypto_wallet", "display_name": "ETH wallet",
         "status": "active", "has_credentials": False, "sync_cursor": None,
         "last_synced_at": ts(anchor, 9), "last_error": None, "sync_lookback_days": 90,
         "created_at": ts(ms[-3], 5), "updated_at": ts(anchor, 9)},
    ]

    card_accounts = [{
        "bank": "Chase", "nickname": "Sapphire", "credit_limit": 12000.0,
        "statement_balance": 842.39, "min_payment": 35.0, "payment_due_date": iso(anchor, 24),
        "available_credit": 11157.61, "statement_month": ms[-2],
    }]

    notifications = [
        {"id": uid("n", 1), "type": "budget_breach", "channel": "in_app",
         "payload": {"category": "Food", "pct_used": 86, "message": "Food is at 86% of this month's budget."},
         "dedup_key": "bb-food", "sent_at": ts(anchor, 10), "read_at": None, "created_at": ts(anchor, 10)},
        {"id": uid("n", 2), "type": "bill_due", "channel": "in_app",
         "payload": {"name": "Chase Sapphire", "amount": 842.39, "message": "Chase Sapphire payment due in 13 days."},
         "dedup_key": "bill-chase", "sent_at": ts(anchor, 11), "read_at": None, "created_at": ts(anchor, 11)},
        {"id": uid("n", 3), "type": "large_transaction", "channel": "in_app",
         "payload": {"description": "EXPEDIA TRAVEL", "amount": 488.0, "message": "Large purchase: $488.00 at EXPEDIA TRAVEL."},
         "dedup_key": "lt-exp", "sent_at": ts(ms[-2], 14), "read_at": ts(ms[-2], 15), "created_at": ts(ms[-2], 14)},
    ]

    audit = [
        {"id": uid("au", i), "event_type": e, "metadata": md, "created_at": ts(ym, d)}
        for i, (e, md, ym, d) in enumerate([
            ("LOGIN", {"ip": "203.0.113.24"}, anchor, 11),
            ("STATEMENT_UPLOADED", {"bank": "bofa", "statement_month": ms[-2]}, anchor, 2),
            ("AI_QUERY", {"tokens": 1834}, ms[-2], 22),
            ("CONNECTION_LINKED", {"provider": "crypto_wallet"}, ms[-3], 5),
            ("DATA_EXPORT", {"format": "zip"}, ms[-4], 12),
            ("CONNECTION_LINKED", {"provider": "splitwise"}, ms[-6], 2),
        ])
    ]

    tax_tags = {}
    for r in txns:
        if "TURBOTAX" in r["description"]:
            tax_tags[r["id"]] = "other"
        elif "GOFUNDME" in r["description"]:
            tax_tags[r["id"]] = "charity"
        elif "COURSERA" in r["description"]:
            tax_tags[r["id"]] = "education"
    tax_tags = {k: v for k, v in tax_tags.items() if v in tax_repo.TAX_CATEGORIES}

    out = {
        "_note": "Synthetic demo data generated by scripts/demo/generate_fixtures.py. Not real.",
        "anchor_month": anchor,
        "anchor_day": ANCHOR_DAY,
        "bucket_map": analytics.BUCKET_MAP,
        "bucket_targets": analytics.BUCKET_TARGETS,
        "budget_categories": list(budget_repo.ALL_CATEGORIES),
        "category_aliases": LEGACY_ALIASES,
        "budgets": budgets,
        "goal_timeframes": {"1 Month": 1, "3 Months": 3, "6 Months": 6, "1 Year": 12},
        "transactions": txns,
        "manual": manual,
        "manual_meta": {
            "income_categories": manual_transactions.INCOME_CATEGORIES,
            "expense_categories": manual_transactions.EXPENSE_CATEGORIES,
            "payment_modes": manual_transactions.PAYMENT_MODES,
        },
        "accounts": accounts,
        "debts": debts,
        "goals": goals,
        "subscriptions": subscriptions,
        "health": health,
        "forecast": fc,
        "uploads": uploads,
        "connections": connections,
        "providers": list(KNOWN_PROVIDERS),
        "consent": consent_disclosures.all_disclosures(),
        "card_accounts": card_accounts,
        "notifications": notifications,
        "audit": audit,
        "tax_categories": [{"id": k, "label": tax_repo.CATEGORY_LABELS[k]} for k in tax_repo.TAX_CATEGORIES],
        "tax_tags": tax_tags,
        "plans": plans.public_catalog(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(txns)} transactions, {len(subscriptions)} subscriptions")


if __name__ == "__main__":
    main()
