"""
AI usage repository — token accounting and cost computation for /ai/chat (T036).

Each LLM call is recorded as one ai_usage row. Monthly aggregates drive the
per-user budget cap enforced in api/routes/ai.py.

Pricing
-------
Anthropic bills per million tokens (MTok), with separate input/output rates.
_PRICING maps model → (input $/MTok, output $/MTok). Unknown models fall back
to the Sonnet rate so cost is never silently zero.
"""

import os
import uuid
from typing import Any

from sqlalchemy import text


# $/MTok (input, output). Keep in sync with https://www.anthropic.com/pricing
_PRICING: dict[str, tuple[float, float]] = {
    "claude-sonnet-4-6":  (3.0, 15.0),
    "claude-opus-4-8":    (15.0, 75.0),
    "claude-haiku-4-6":   (1.0, 5.0),
}
_DEFAULT_PRICING = (3.0, 15.0)  # fall back to Sonnet rates


def compute_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return the USD cost of a call given its token counts."""
    in_rate, out_rate = _PRICING.get(model, _DEFAULT_PRICING)
    cost = (input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate
    return round(cost, 6)


def monthly_token_cap(plan: str | None = None) -> int:
    """
    Per-user monthly token cap (input + output).

    Plan-aware (T037): Pro uses AI_MONTHLY_TOKEN_CAP (default 500,000 — the historical
    cap); Free uses AI_FREE_TOKEN_CAP (default 20,000 — a small taste). A value of 0
    disables enforcement. When `plan` is None we fall back to the Pro/global cap so
    existing callers and non-plan contexts are unchanged.
    """
    from core.plans import ai_token_cap

    if plan is not None:
        return max(0, ai_token_cap(plan))

    raw = os.getenv("AI_MONTHLY_TOKEN_CAP", "500000").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 500_000


def record_usage(
    conn,
    *,
    user_id: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    """Insert one usage row and return it (with computed cost)."""
    cost = compute_cost(model, input_tokens, output_tokens)
    new_id = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO ai_usage "
            "(id, user_id, model, input_tokens, output_tokens, cost_usd) "
            "VALUES (:id, :uid, :model, :in, :out, :cost)"
        ),
        {
            "id":    new_id,
            "uid":   user_id,
            "model": model,
            "in":    int(input_tokens),
            "out":   int(output_tokens),
            "cost":  cost,
        },
    )
    return {
        "id":            new_id,
        "model":         model,
        "input_tokens":  int(input_tokens),
        "output_tokens": int(output_tokens),
        "cost_usd":      cost,
    }


def monthly_usage(conn, user_id: str, plan: str | None = None) -> dict[str, Any]:
    """
    Aggregate the current calendar month's usage for a user.
    Returns request count, token totals, cost, the active (plan-aware) cap, and plan.
    """
    row = conn.execute(
        text(
            "SELECT "
            "  COUNT(*)::int                         AS requests, "
            "  COALESCE(SUM(input_tokens), 0)::int   AS input_tokens, "
            "  COALESCE(SUM(output_tokens), 0)::int  AS output_tokens, "
            "  COALESCE(SUM(cost_usd), 0)::float     AS cost_usd "
            "FROM ai_usage "
            "WHERE user_id = :uid "
            "  AND created_at >= date_trunc('month', now())"
        ),
        {"uid": user_id},
    ).fetchone()

    requests      = int(row.requests) if row else 0
    input_tokens  = int(row.input_tokens) if row else 0
    output_tokens = int(row.output_tokens) if row else 0
    total_tokens  = input_tokens + output_tokens
    cost_usd      = round(float(row.cost_usd) if row else 0.0, 6)

    cap = monthly_token_cap(plan)
    return {
        "requests":       requests,
        "input_tokens":   input_tokens,
        "output_tokens":  output_tokens,
        "total_tokens":   total_tokens,
        "cost_usd":       cost_usd,
        "token_cap":      cap,
        "cap_enabled":    cap > 0,
        "remaining":      max(0, cap - total_tokens) if cap > 0 else None,
        "over_cap":       cap > 0 and total_tokens >= cap,
        "plan":           plan or "pro",
    }
