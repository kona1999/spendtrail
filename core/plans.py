"""
Freemium plan tiers (T037) — the single source of truth for what each tier gets.

Free vs Pro. Pro ($5/mo, $48/yr) unlocks Ask AI (RAG chat), unlimited bank-statement
uploads, and exports. Free keeps all dashboards, manual entry, budgets, forecasting,
net worth, goals, etc., plus a small AI "taste" and a monthly upload cap.

Enforcement reads the helpers here:
- AI cap          -> database/repos/ai_usage_repo.monthly_token_cap(plan)
- upload cap      -> api/routes/ingest.py
- exports gate    -> api/routes/exports.py

Limits are tunable via env so they can be adjusted without a deploy of new code:
- AI_MONTHLY_TOKEN_CAP  (Pro AI tokens/month, default 500_000 — also the historical T036 cap)
- AI_FREE_TOKEN_CAP     (Free AI tokens/month, default 20_000 — a handful of questions)
- PLAN_FREE_UPLOADS     (Free statement uploads/month, default 3)
"""

import os

PLAN_FREE = "free"
PLAN_PRO = "pro"
VALID_PLANS = {PLAN_FREE, PLAN_PRO}

# Sentinel for "no limit" (Pro uploads).
UNLIMITED = -1

# Pricing (USD). Stripe wiring is T038; this is just the published catalog.
PRO_PRICE_MONTHLY = 5
PRO_PRICE_YEARLY = 48


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def ai_token_cap(plan: str) -> int:
    """Monthly AI token cap for a plan. 0 disables enforcement (see ai_usage_repo)."""
    if is_pro(plan):
        return _int_env("AI_MONTHLY_TOKEN_CAP", 500_000)
    return _int_env("AI_FREE_TOKEN_CAP", 20_000)


def uploads_per_month(plan: str) -> int:
    """Statement uploads allowed per calendar month. UNLIMITED for Pro."""
    if is_pro(plan):
        return UNLIMITED
    return _int_env("PLAN_FREE_UPLOADS", 3)


def exports_enabled(plan: str) -> bool:
    return is_pro(plan)


def connectors_enabled(plan: str) -> bool:
    """External connectors (Splitwise, crypto) are Pro-only (ADR 0002, TC08)."""
    return is_pro(plan)


def ai_enabled(plan: str) -> bool:
    """Free gets a small taste (cap > 0); Pro full. False only if a cap is set to 0."""
    return ai_token_cap(plan) != 0


def is_pro(plan: str | None) -> bool:
    return plan == PLAN_PRO


def normalize(plan: str | None) -> str:
    return plan if plan in VALID_PLANS else PLAN_FREE


def plan_limits(plan: str) -> dict:
    """Machine-readable limits/features for a plan (used by GET /plan)."""
    plan = normalize(plan)
    return {
        "uploads_per_month": uploads_per_month(plan),
        "ai_monthly_tokens": ai_token_cap(plan),
        "exports": exports_enabled(plan),
        "connectors": connectors_enabled(plan),
        "ai": ai_enabled(plan),
        "unlimited_uploads": uploads_per_month(plan) == UNLIMITED,
    }


def public_catalog() -> list[dict]:
    """The tier catalog for the marketing/pricing page (GET /plans, T039)."""
    free_uploads = uploads_per_month(PLAN_FREE)
    return [
        {
            "id": PLAN_FREE,
            "name": "Free",
            "price_monthly": 0,
            "price_yearly": 0,
            "tagline": "Track every account, for free.",
            "features": [
                "All dashboards & charts",
                "Manual income & expense entry",
                "Budgets & 50/30/20",
                "Forecasting & net worth",
                "Goals, debts & subscription tracking",
                f"Up to {free_uploads} statement uploads / month",
                "A taste of Ask AI",
            ],
        },
        {
            "id": PLAN_PRO,
            "name": "Pro",
            "price_monthly": PRO_PRICE_MONTHLY,
            "price_yearly": PRO_PRICE_YEARLY,
            "tagline": "Unlimited uploads, full AI, and exports.",
            "features": [
                "Everything in Free",
                "Unlimited bank-statement uploads",
                "Ask AI — the Claude-powered analyst, in full",
                "Excel & PDF exports",
                "External connectors — Splitwise & crypto auto-sync",
            ],
        },
    ]
