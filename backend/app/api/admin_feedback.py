"""Admin answer feedback review & moderation summary routes (Phase 1 — T1.3)."""

from __future__ import annotations

from app.db.session import get_session
from app.models.governance import AiAuditLog, AnswerFeedback
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal

from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

class FeedbackReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: Literal["open", "reviewing", "closed"] = "closed"
    admin_note: str | None = Field(default=None, max_length=500)


def _serialize_feedback(row: AnswerFeedback, audit: AiAuditLog | None = None) -> dict[str, object]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "audit_id": row.audit_id,
        "chat_session_id": row.chat_session_id,
        "feature_key": row.feature_key,
        "mode": row.mode,
        "verdict": row.verdict,
        "reason": row.reason,
        "note": row.note,
        "answer_preview": row.answer_preview,
        "review_status": row.review_status,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "admin_note": row.admin_note,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        # Enough of the audit record to triage without opening the drawer.
        "model_name": audit.model_name if audit else None,
        "rag_hit_count": audit.rag_hit_count if audit else None,
        "audit_status": audit.status if audit else None,
        "audit_flag_reason": audit.flag_reason if audit else None,
    }


@router.get("/feedback")
async def list_answer_feedback(
    session: AsyncSession = Depends(get_session),
    verdict: Literal["up", "down"] | None = Query(default=None),
    review_status: Literal["open", "reviewing", "closed"] | None = Query(default=None),
    reason: str | None = Query(default=None, max_length=48),
    feature_key: str | None = Query(default=None, max_length=64),
    user_id: str | None = Query(default=None, max_length=36),
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """Student votes on AI answers, newest first, for the review queue."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    conditions = [AnswerFeedback.created_at >= since]
    if verdict:
        conditions.append(AnswerFeedback.verdict == verdict)
    if review_status:
        conditions.append(AnswerFeedback.review_status == review_status)
    if reason:
        conditions.append(AnswerFeedback.reason == reason)
    if feature_key:
        conditions.append(AnswerFeedback.feature_key == feature_key)
    if user_id:
        conditions.append(AnswerFeedback.user_id == user_id)

    stmt = select(AnswerFeedback, AiAuditLog).outerjoin(
        AiAuditLog, AiAuditLog.id == AnswerFeedback.audit_id
    )
    count_stmt = select(func.count()).select_from(AnswerFeedback)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        await session.execute(
            stmt.order_by(AnswerFeedback.created_at.desc()).limit(limit).offset(offset)
        )
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_feedback(feedback, audit) for feedback, audit in rows],
    }


@router.get("/feedback/summary")
async def answer_feedback_summary(
    session: AsyncSession = Depends(get_session),
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, object]:
    """Totals and breakdowns that feed the «بازخورد پاسخ‌ها» cards."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    totals = (
        await session.execute(
            select(
                AnswerFeedback.verdict,
                AnswerFeedback.review_status,
                func.count(),
            )
            .where(AnswerFeedback.created_at >= since)
            .group_by(AnswerFeedback.verdict, AnswerFeedback.review_status)
        )
    ).all()
    by_reason = (
        await session.execute(
            select(AnswerFeedback.reason, func.count())
            .where(AnswerFeedback.created_at >= since, AnswerFeedback.verdict == "down")
            .group_by(AnswerFeedback.reason)
        )
    ).all()

    up = sum(int(count) for verdict, _status, count in totals if verdict == "up")
    down = sum(int(count) for verdict, _status, count in totals if verdict == "down")
    open_down = sum(
        int(count)
        for verdict, status, count in totals
        if verdict == "down" and status in {"open", "reviewing"}
    )
    return {
        "days": days,
        "totals": {
            "up": up,
            "down": down,
            "open": open_down,
            "closed": sum(int(count) for _v, status, count in totals if status == "closed"),
            "satisfaction": (up / (up + down)) if (up + down) else None,
        },
        "by_reason": {
            (reason or "unspecified"): int(count) for reason, count in by_reason
        },
    }


@router.patch("/feedback/{feedback_id}")
async def review_answer_feedback(
    feedback_id: str,
    body: FeedbackReviewBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Move one vote through the review queue (open → reviewing → closed)."""
    row = await session.get(AnswerFeedback, feedback_id)
    if row is None:
        raise HTTPException(status_code=404, detail="بازخورد موردنظر پیدا نشد.")
    identity = getattr(request.state, "admin_identity", None) or {}
    row.review_status = body.review_status
    row.admin_note = (body.admin_note or "").strip()[:500] or None
    row.reviewed_by = identity.get("user_id")
    row.reviewed_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    audit = await session.get(AiAuditLog, row.audit_id) if row.audit_id else None
    return {"item": _serialize_feedback(row, audit)}

