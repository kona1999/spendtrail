"""
LLM analyst — builds a compact financial context from the Gold layer
and calls Claude to answer user questions about their spending.
"""

import os
from dataclasses import dataclass

import anthropic
from anthropic import Anthropic

from database.connection import get_conn
from database.repos import embedding_repo, transaction_repo
from pipeline import embeddings

_MODEL = "claude-sonnet-4-6"


def _rag_top_k() -> int:
    """How many transactions to retrieve per question (env RAG_TOP_K, default 12)."""
    try:
        return max(1, int(os.getenv("RAG_TOP_K", "12")))
    except ValueError:
        return 12

_client: Anthropic | None = None


@dataclass
class ChatResult:
    """Claude's reply plus the token accounting for the call (T036)."""
    reply: str
    model: str
    input_tokens: int
    output_tokens: int


def _get_client() -> Anthropic:
    global _client
    if _client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        _client = Anthropic(api_key=api_key)
    return _client


_SYSTEM = """\
You are SpendTrail's personal finance AI analyst. You have access to the user's \
real spending data from their connected bank accounts (amounts are in their local currency).

Be concise, specific, and actionable. Reference actual numbers from the data. \
Do not repeat raw tables back — interpret them and give insight. \
If data is missing or sparse, say so rather than making things up.\
"""


def _retrieve_transactions(user_id: str, query: str) -> list[str]:
    """RAG (T035): return content lines for the transactions most relevant to the
    question. No-op (empty list) when RAG is disabled or anything fails — callers
    degrade gracefully to aggregate-only context."""
    if not embeddings.is_enabled() or not query.strip():
        return []
    try:
        qvec = embeddings.embed_query(query)
        with get_conn(user_id) as conn:
            hits = embedding_repo.search_similar(conn, user_id, qvec, _rag_top_k())
        return [h["content"] for h in hits]
    except Exception:  # noqa: BLE001 — retrieval is best-effort
        return []


def _build_context(user_id: str, query: str | None = None) -> str:
    """Load Gold views and format as a compact Markdown context block.

    When `query` is provided and RAG is enabled, semantically-relevant individual
    transactions are appended so the model can answer specific questions."""
    with get_conn(user_id) as conn:
        monthly_totals  = transaction_repo.get_monthly_totals(conn)
        category_totals = transaction_repo.get_category_totals(conn)
        top_merchants   = transaction_repo.get_top_merchants(conn)
        monthly_summary = transaction_repo.get_monthly_summary(conn)

    parts: list[str] = []

    if monthly_totals.empty and category_totals.empty:
        # No aggregate Gold data yet — but RAG may still surface individual
        # transactions, so fall through to the retrieval section below.
        relevant = _retrieve_transactions(user_id, query) if query else []
        if not relevant:
            return "No financial data available yet."
        parts.append("### Relevant Transactions (matched to your question)")
        parts.append("Date | Description | Category | Type | Amount")
        parts.extend(f"- {line}" for line in relevant)
        return "\n".join(parts)

    # Monthly totals — last 6 months
    if not monthly_totals.empty:
        recent = monthly_totals.tail(6)
        parts.append("### Monthly Totals (last 6 months)")
        parts.append("Month | Expenses | Income | Net")
        parts.append("------|----------|--------|----")
        for _, r in recent.iterrows():
            net = float(r.get("income", 0)) - float(r.get("debit", 0))
            sign = "+" if net >= 0 else ""
            parts.append(
                f"{r['year_month']} | {float(r['debit']):.0f} | "
                f"{float(r.get('income', 0)):.0f} | {sign}{net:.0f}"
            )

    # All-time category totals — top 10
    if not category_totals.empty:
        parts.append("\n### All-Time Spending by Category (top 10)")
        for _, r in category_totals.head(10).iterrows():
            parts.append(f"- {r['category']}: {float(r['total_spend']):.0f}")

    # Top merchants — top 10
    if not top_merchants.empty:
        parts.append("\n### Top Merchants")
        for _, r in top_merchants.head(10).iterrows():
            parts.append(
                f"- {r['description']}: {float(r['total_spend']):.0f} "
                f"({int(r['transaction_count'])} txns)"
            )

    # Recent monthly breakdown by category (last 3 months, top 5 categories)
    if not monthly_summary.empty and not category_totals.empty:
        recent_months = sorted(monthly_summary["year_month"].unique())[-3:]
        top_cats = category_totals.head(5)["category"].tolist()
        subset = monthly_summary[
            monthly_summary["year_month"].isin(recent_months) &
            monthly_summary["category"].isin(top_cats)
        ]
        if not subset.empty:
            pivot = subset.pivot_table(
                index="category", columns="year_month",
                values="total_spend", fill_value=0,
                aggfunc="sum",
            ).round(0).astype(int)
            parts.append("\n### Category Breakdown (last 3 months, top 5 categories)")
            parts.append(pivot.to_string())

    # RAG (T035): individual transactions semantically matched to the question.
    if query:
        relevant = _retrieve_transactions(user_id, query)
        if relevant:
            parts.append("\n### Relevant Transactions (matched to your question)")
            parts.append("Date | Description | Category | Type | Amount")
            parts.extend(f"- {line}" for line in relevant)

    return "\n".join(parts)


# Message shape matches the Anthropic SDK: {"role": "user"|"assistant", "content": str}
Message = dict[str, str]


def chat(user_id: str, message: str, history: list[Message]) -> ChatResult:
    """
    Send a message to Claude with the user's Gold-layer context prepended.
    `history` is the prior conversation (alternating user/assistant turns).
    Returns a ChatResult (reply + token counts) so the caller can record usage.
    """
    context = _build_context(user_id, query=message)

    system = _SYSTEM + f"\n\n### User's Financial Data\n\n{context}"

    messages: list[Message] = list(history) + [{"role": "user", "content": message}]

    try:
        response = _get_client().messages.create(
            model=_MODEL,
            max_tokens=1024,
            system=system,
            messages=messages,
        )
    except anthropic.AuthenticationError:
        raise RuntimeError("Invalid Anthropic API key. Check ANTHROPIC_API_KEY in App Service settings.")
    except anthropic.PermissionDeniedError as exc:
        raise RuntimeError(f"Anthropic API access denied: {exc}")
    except anthropic.BadRequestError as exc:
        # Surfaces billing errors clearly (low credit balance, etc.)
        msg = str(exc)
        if "credit balance" in msg.lower():
            raise RuntimeError("Anthropic credit balance is too low. Add credits at console.anthropic.com → Plans & Billing.")
        raise RuntimeError(f"Anthropic request error: {exc}")
    except anthropic.RateLimitError:
        raise RuntimeError("Anthropic rate limit hit. Please try again in a moment.")
    except anthropic.APIError as exc:
        raise RuntimeError(f"Anthropic API error: {exc}")

    return ChatResult(
        reply=response.content[0].text,
        model=_MODEL,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
