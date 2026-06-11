"""
/ai — LLM-powered financial Q&A backed by the user's Gold layer.

Token usage is tracked per user (T036): every call records input/output tokens
and the computed USD cost into ai_usage. A per-user monthly token cap
(AI_MONTHLY_TOKEN_CAP) is enforced before each call — when exceeded, the
endpoint returns 429 instead of spending more.
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from api import audit
from api.deps.auth import current_user_id
from api.errors import APIError
from database.connection import get_conn
from database.repos import ai_usage_repo, embedding_repo, user_repo
from pipeline import embeddings, rag_indexer
from pipeline.llm_analyst import Message, chat

router = APIRouter(prefix="/ai", tags=["ai"])


class ConsentStatus(BaseModel):
    consented: bool


class ChatRequest(BaseModel):
    message: str
    history: list[Message] = []


class UsageInfo(BaseModel):
    requests: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float
    token_cap: int
    cap_enabled: bool
    remaining: int | None
    over_cap: bool
    plan: str = "pro"


class ChatResponse(BaseModel):
    reply: str
    usage: UsageInfo


class ReindexResponse(BaseModel):
    enabled: bool
    indexed: int
    total: int


@router.get("/consent-status")
def ai_consent_status(user_id: str = Depends(current_user_id)) -> ConsentStatus:
    """Return whether this user has acknowledged the AI data-sharing disclosure."""
    with get_conn(user_id) as conn:
        consented = user_repo.get_ai_consent(conn, user_id)
    return ConsentStatus(consented=consented)


@router.post("/consent", status_code=204)
def ai_consent_accept(user_id: str = Depends(current_user_id)) -> None:
    """Record that the user has read and accepted the AI data-sharing disclosure."""
    with get_conn(user_id) as conn:
        user_repo.set_ai_consent(conn, user_id)


@router.post("/chat")
def ai_chat(
    req: ChatRequest,
    user_id: str = Depends(current_user_id),
) -> ChatResponse:
    if not req.message.strip():
        raise APIError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Message cannot be empty", code="empty_message")

    # Enforce AI consent before any data leaves the server (P001).
    with get_conn(user_id) as conn:
        if not user_repo.get_ai_consent(conn, user_id):
            raise APIError(
                status.HTTP_403_FORBIDDEN,
                "You must acknowledge the AI data-sharing disclosure before using Ask AI.",
                code="ai_consent_required",
            )

    # Enforce the plan-aware monthly token cap before spending anything (T037).
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
        usage = ai_usage_repo.monthly_usage(conn, user_id, plan)
    if usage["over_cap"]:
        hint = " Upgrade to Pro for the full AI analyst." if plan != "pro" else ""
        raise APIError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Monthly AI token limit reached ({usage['total_tokens']:,}/{usage['token_cap']:,}). "
            f"Resets at the start of next month.{hint}",
            code="ai_quota_exceeded",
        )

    try:
        result = chat(user_id, req.message, req.history)
    except RuntimeError as exc:
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc), code="ai_unavailable")
    except Exception as exc:
        raise APIError(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Unexpected error: {exc}", code="ai_error")

    # Record usage and return the refreshed monthly totals.
    with get_conn(user_id) as conn:
        ai_usage_repo.record_usage(
            conn,
            user_id=user_id,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
        )
        fresh = ai_usage_repo.monthly_usage(conn, user_id, plan)

    # Audit (P011): record that an AI query happened — token count + model only,
    # NEVER the prompt or reply text.
    audit.record(user_id, audit.EVENT_AI_QUERY, {
        "model": result.model,
        "total_tokens": result.input_tokens + result.output_tokens,
    })

    return ChatResponse(reply=result.reply, usage=UsageInfo(**fresh))


@router.get("/usage")
def ai_usage(user_id: str = Depends(current_user_id)) -> UsageInfo:
    """Current-month token usage + cost for the authenticated user."""
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
        usage = ai_usage_repo.monthly_usage(conn, user_id, plan)
    return UsageInfo(**usage)


@router.post("/reindex", response_model=ReindexResponse)
def ai_reindex(user_id: str = Depends(current_user_id)) -> ReindexResponse:
    """
    Backfill RAG embeddings for the user's existing transactions (T035).
    Used to index data uploaded before RAG was enabled. Idempotent — only
    not-yet-embedded transactions are processed.
    """
    if not embeddings.is_enabled():
        raise APIError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Semantic search is not configured (VOYAGE_API_KEY unset).",
            code="rag_disabled",
        )
    try:
        result = rag_indexer.index_user(user_id)
    except Exception as exc:
        raise APIError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"Reindex failed: {exc}",
            code="rag_unavailable",
        )
    with get_conn(user_id) as conn:
        total = embedding_repo.count_embeddings(conn, user_id)
    return ReindexResponse(enabled=True, indexed=result["indexed"], total=total)
