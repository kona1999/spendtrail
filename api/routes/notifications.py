"""
/notifications — list + mark-read for in-app notification panel.
"""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from api.deps.auth import current_user_id
from database.connection import get_conn
from database.repos import notification_repo

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: str
    type: str
    channel: str
    payload: dict
    dedup_key: str
    sent_at: str | None
    read_at: str | None
    created_at: str


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int


class MarkReadIn(BaseModel):
    ids: list[str] = []
    all: bool = False


@router.get("", response_model=NotificationList)
def list_notifications(
    unread_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(current_user_id),
) -> NotificationList:
    with get_conn(user_id) as conn:
        items = notification_repo.list_notifications(
            conn, user_id, unread_only=unread_only, limit=limit, offset=offset
        )
        unread = notification_repo.count_unread(conn, user_id)
    return NotificationList(items=items, unread=unread)


@router.post("/read")
def mark_read(
    body: MarkReadIn,
    user_id: str = Depends(current_user_id),
) -> dict:
    with get_conn(user_id) as conn:
        if body.all:
            updated = notification_repo.mark_all_read(conn, user_id)
        else:
            updated = notification_repo.mark_read(conn, user_id, body.ids)
    return {"updated": updated}
