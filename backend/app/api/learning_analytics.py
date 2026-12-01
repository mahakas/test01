"""Phase 11 personal learning analytics API.

All routes require an authenticated user (``require_student``, the same
student-facing dependency used by flashcards) and every query filters by
``learning_events.user_id == current_user.id``. No client-supplied user id is
accepted anywhere. Read-only: the ledger is never written here.

Response payloads contain no provenance JSON, no idempotency keys, no internal
source references and no other users' identifiers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_student
from app.db.session import get_session
from app.services import learning_analytics_service as las

router = APIRouter(prefix="/api/v1/learning-analytics", tags=["learning-analytics"])


def _parse_cursor(
    before: str | None, before_id: str | None
) -> tuple[datetime, str] | None:
    """Validate the optional keyset cursor; malformed cursors fail closed (422)."""
    if (before is None) != (before_id is None):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail="پارامترهای صفحه‌بندی ناقص هستند.",
        )
    if before is None or before_id is None:
        return None
    try:
        parsed = datetime.fromisoformat(before)
    except ValueError:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="نشانهٔ صفحه‌بندی نامعتبر است.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed, before_id


@router.get("")
async def learning_analytics(
    days: int = Query(las.DEFAULT_RANGE_DAYS),
    timeline_limit: int = Query(las.DEFAULT_TIMELINE_LIMIT, ge=1, le=las.MAX_TIMELINE_LIMIT),
    before: str | None = Query(default=None),
    before_id: str | None = Query(default=None),
    current_user: Any = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Combined dashboard payload: summary + daily series + first timeline page."""
    if days not in las.ALLOWED_RANGE_DAYS:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail="بازهٔ زمانی باید یکی از مقادیر ۷، ۳۰ یا ۹۰ روز باشد.",
        )
    cursor = _parse_cursor(before, before_id)
    window = las.compute_window(days)
    summary = await las.activity_summary(session, current_user.id, window)
    daily = await las.daily_series(session, current_user.id, window)
    timeline = await las.recent_events(
        session,
        current_user.id,
        limit=timeline_limit,
        **({"before": cursor[0], "before_id": cursor[1]} if cursor else {}),
    )
    return {
        "range": {
            "days": window["days"],
            "start": window["start_iso"],
            "end": window["end_iso"],
            "timezone": window["timezone"],
        },
        "summary": summary,
        "daily": daily,
        "timeline": timeline["items"],
        "timeline_has_more": timeline["has_more"],
        "timeline_next_before": timeline["next_before"],
        "timeline_next_before_id": timeline["next_before_id"],
    }


@router.get("/events")
async def learning_analytics_events(
    timeline_limit: int = Query(las.DEFAULT_TIMELINE_LIMIT, ge=1, le=las.MAX_TIMELINE_LIMIT),
    before: str | None = Query(default=None),
    before_id: str | None = Query(default=None),
    current_user: Any = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Timeline-only endpoint for pagination (load-more)."""
    cursor = _parse_cursor(before, before_id)
    return await las.recent_events(
        session,
        current_user.id,
        limit=timeline_limit,
        **({"before": cursor[0], "before_id": cursor[1]} if cursor else {}),
    )
