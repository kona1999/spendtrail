"""
/ai — LLM-powered financial Q&A backed by the user's Gold layer.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.deps.auth import current_user_id
from api.errors import APIError
from fastapi import status
from pipeline.llm_analyst import Message, chat

router = APIRouter(prefix="/ai", tags=["ai"])


class ChatRequest(BaseModel):
    message: str
    history: list[Message] = []


class ChatResponse(BaseModel):
    reply: str


@router.post("/chat")
def ai_chat(
    req: ChatRequest,
    user_id: str = Depends(current_user_id),
) -> ChatResponse:
    if not req.message.strip():
        raise APIError(status.HTTP_422_UNPROCESSABLE_ENTITY, "Message cannot be empty", code="empty_message")
    try:
        reply = chat(user_id, req.message, req.history)
    except RuntimeError as exc:
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc), code="ai_unavailable")
    except Exception as exc:
        raise APIError(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Unexpected error: {exc}", code="ai_error")
    return ChatResponse(reply=reply)
