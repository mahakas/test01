"""Notification Center routes (`/api/v1/notifications/*`, Phase 10 — T10.5).

Accessible to every authenticated role (``student``, ``teacher``, ``guardian``,
``admin``) strictly scoped to ``current_user.id``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user
from app.db.session import get_session
from app.models.auth import User
from app.models.roles_hub import Notification
from app.services import notification_service
from app.services.account_service import normalize_preferences

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class TestDispatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field("exam_reminders", max_length=40)
    title: str = Field("اعلان آزمایشی درسیار", min_length=1, max_length=240)
    body: str = Field("این پیام برای بررسی تنظیمات کانال‌های اعلان شما ارسال شده است.", min_length=1, max_length=2000)
    channels: list[str] = Field(default_factory=lambda: ["in_app", "email", "sms"])


@router.get("")
async def list_notifications(
    unread_only: bool = Query(False),
    category: str | None = Query(None, max_length=40),
    limit: int = Query(40, ge=1, le=100),
    offset: int = Query(0, ge=0),
    response: Response = None,  # type: ignore[assignment]
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if response is not None:
        response.headers["Cache-Control"] = "no-store, private"
    data = await notification_service.list_user_notifications(
        session,
        user_id=current_user.id,
        unread_only=unread_only,
        category=category,
        limit=limit,
        offset=offset,
    )
    prefs = normalize_preferences(getattr(current_user, "preferences", None))
    data["preferences"] = prefs.get("notifications", {})
    return data


@router.get("/unread-count")
async def get_unread_count(
    response: Response,
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, private"
    cnt = int(
        await session.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == current_user.id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    return {"unread_count": cnt}


@router.post("/{notification_id}/read")
async def mark_read(
    notification_id: str,
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await notification_service.mark_notification_read(
        session, user_id=current_user.id, notification_id=notification_id
    )
    if row is None:
        raise HTTPException(status_code=404, detail="اعلان مورد نظر یافت نشد.")
    await session.commit()
    return {"notification": notification_service.serialize_notification(row)}


@router.post("/read-all")
async def mark_all_read(
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    updated = await notification_service.mark_all_read(session, user_id=current_user.id)
    await session.commit()
    return {"marked_read": updated}


@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: str,
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    ok = await notification_service.delete_notification(
        session, user_id=current_user.id, notification_id=notification_id
    )
    if not ok:
        raise HTTPException(status_code=404, detail="اعلان مورد نظر یافت نشد.")
    await session.commit()
    return {"deleted": True, "notification_id": notification_id}


@router.post("/test-dispatch")
async def test_dispatch_notification(
    body: TestDispatchBody,
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Send a preference-gated test notification to the authenticated user's own account."""
    result = await notification_service.dispatch_notification(
        session,
        user=current_user,
        category=body.category,
        title=body.title,
        body=body.body,
        severity="info",
        action_url="/app/account/settings/notifications",
        channels=body.channels,
    )
    await session.commit()
    return result
