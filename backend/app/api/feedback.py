"""Student feedback API: report a wrong or unclear AI answer (Phase 1, Rule 3).

Reports land directly in the admin **Flag Queue** (`ai_audit_logs.status=flagged`),
which is the same queue surfaced by `/admin` -> Observability.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime, timezone

from sqlalchemy import select

from app.db.session import get_session
from app.models.governance import AiAuditLog, AnswerFeedback
from app.services.rbac import get_optional_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/feedback", tags=["feedback"])

VALID_REASONS = ("wrong_answer", "not_from_book", "unclear", "inappropriate", "other")

# Thumbs-down reasons shown in the «ارائهٔ بازخورد» sheet. Thumbs-up needs none.
FEEDBACK_REASONS = (
    "wrong_answer",
    "not_from_book",
    "unclear",
    "inappropriate",
    "other",
)
ANSWER_PREVIEW_CHARS = 400


class FlagAnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=48)
    note: str | None = Field(default=None, max_length=500)


@router.post("/flag")
async def flag_ai_answer(
    body: FlagAnswerBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Attribute a report to the calling student and flag the audit record."""
    user = await get_optional_user(request, session)
    if user is None:
        raise HTTPException(status_code=401, detail="برای ثبت گزارش باید وارد شوید.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="حساب کاربری شما غیرفعال شده است.")

    if not body.audit_id:
        raise HTTPException(status_code=422, detail="شناسهٔ پاسخ (audit_id) لازم است.")

    row = await session.get(AiAuditLog, body.audit_id)
    if row is None:
        raise HTTPException(status_code=404, detail="پاسخ موردنظر پیدا نشد.")
    if row.user_id is not None and row.user_id != user.id:
        raise HTTPException(status_code=403, detail="این پاسخ به حساب شما تعلق ندارد.")

    reason = (body.reason or "other").strip().lower()
    if reason not in VALID_REASONS:
        reason = "other"
    note = (body.note or "").strip()[:200]
    row.status = "flagged"
    row.flag_reason = (f"student_report:{reason}" + (f" — {note}" if note else ""))[:255]
    row.flagged_by = user.id
    await session.commit()

    logger.info(
        "feedback.flag audit_id=%s user=%s reason=%s", row.id, user.id[:8], reason
    )
    return {
        "flagged": True,
        "audit_id": row.id,
        "status": row.status,
        "reason": reason,
    }


class AnswerFeedbackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: str = Field(pattern="^(up|down)$")
    audit_id: str | None = Field(default=None, max_length=64)
    chat_session_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    feature_key: str | None = Field(default=None, max_length=64)
    mode: str | None = Field(default=None, max_length=32)
    reason: str | None = Field(default=None, max_length=48)
    note: str | None = Field(default=None, max_length=500)
    answer_preview: str | None = Field(default=None, max_length=ANSWER_PREVIEW_CHARS)


@router.post("/answer")
async def submit_answer_feedback(
    body: AnswerFeedbackBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Record (or change) the calling student's vote on one AI answer.

    The same student voting again on the same answer updates the existing row —
    switching 👍 to 👎 must never inflate the queue with duplicates.
    """
    user = await get_optional_user(request, session)
    if user is None:
        raise HTTPException(status_code=401, detail="برای ثبت بازخورد باید وارد شوید.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="حساب کاربری شما غیرفعال شده است.")

    reason = (body.reason or "").strip().lower() or None
    if reason is not None and reason not in FEEDBACK_REASONS:
        raise HTTPException(status_code=422, detail="دلیل بازخورد معتبر نیست.")
    note = (body.note or "").strip()[:500] or None
    preview = (body.answer_preview or "").strip()[:ANSWER_PREVIEW_CHARS] or None

    audit_id = body.audit_id or None
    audit_row: AiAuditLog | None = None
    if audit_id:
        audit_row = await session.get(AiAuditLog, audit_id)
        if audit_row is None:
            # The stream may finish before its audit row is flushed; keep the vote.
            audit_id = None
        elif audit_row.user_id is not None and audit_row.user_id != user.id:
            raise HTTPException(status_code=403, detail="این پاسخ به حساب شما تعلق ندارد.")

    existing: AnswerFeedback | None = None
    if audit_id:
        existing = await session.scalar(
            select(AnswerFeedback).where(
                AnswerFeedback.user_id == user.id,
                AnswerFeedback.audit_id == audit_id,
            )
        )
    if existing is None and not audit_id and body.chat_session_id:
        # Streamed answers without an audit id are matched on their chat session
        # plus the answer preview, so a second tap edits instead of duplicating.
        existing = await session.scalar(
            select(AnswerFeedback)
            .where(
                AnswerFeedback.user_id == user.id,
                AnswerFeedback.chat_session_id == body.chat_session_id,
                AnswerFeedback.answer_preview == preview,
            )
            .order_by(AnswerFeedback.created_at.desc())
        )

    reason_for_verdict = reason if body.verdict == "down" else None
    if existing is not None:
        existing.verdict = body.verdict
        existing.reason = reason_for_verdict
        existing.note = note
        existing.answer_preview = preview or existing.answer_preview
        # A changed verdict reopens triage; the reviewer must see the new state.
        if existing.verdict != body.verdict or existing.review_status == "closed":
            existing.review_status = "open"
            existing.reviewed_by = None
            existing.reviewed_at = None
        row = existing
    else:
        row = AnswerFeedback(
            user_id=user.id,
            audit_id=audit_id,
            session_id=body.session_id or (audit_row.session_id if audit_row else None),
            chat_session_id=body.chat_session_id,
            feature_key=body.feature_key or (audit_row.feature_key if audit_row else "chat"),
            mode=body.mode,
            verdict=body.verdict,
            reason=reason_for_verdict,
            note=note,
            answer_preview=preview,
        )
        session.add(row)

    if body.verdict == "down" and audit_row is not None:
        # Keep the glass-box queue in sync with the student's report: an explicit
        # thumbs-down is a review request, exactly like the legacy /flag call.
        audit_row.status = "flagged"
        audit_row.flag_reason = (
            f"student_feedback:{reason_for_verdict or 'down'}" + (f" — {note}" if note else "")
        )[:255]
        audit_row.flagged_by = user.id

    await session.flush()
    if audit_id:
        from app.services.answer_verifier import link_feedback_to_verification

        await link_feedback_to_verification(
            session,
            feedback_id=row.id,
            audit_id=audit_id,
            verdict=body.verdict,
        )

    await session.commit()
    await session.refresh(row)

    logger.info(
        "feedback.answer id=%s user=%s verdict=%s reason=%s",
        row.id,
        user.id[:8],
        row.verdict,
        row.reason,
    )
    return {
        "id": row.id,
        "verdict": row.verdict,
        "reason": row.reason,
        "review_status": row.review_status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.delete("/answer/{feedback_id}", status_code=204)
async def withdraw_answer_feedback(
    feedback_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Withdraw a vote (tapping the same thumb again)."""
    user = await get_optional_user(request, session)
    if user is None:
        raise HTTPException(status_code=401, detail="برای تغییر بازخورد باید وارد شوید.")
    row = await session.get(AnswerFeedback, feedback_id)
    if row is None:
        raise HTTPException(status_code=404, detail="بازخورد موردنظر پیدا نشد.")
    if row.user_id != user.id:
        raise HTTPException(status_code=403, detail="این بازخورد به حساب شما تعلق ندارد.")
    await session.delete(row)
    await session.commit()
    logger.info("feedback.answer_withdrawn id=%s user=%s", feedback_id, user.id[:8])


@router.get("/answer/mine")
async def my_answer_feedback(
    request: Request,
    session: AsyncSession = Depends(get_session),
    chat_session_id: str | None = None,
    audit_ids: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Votes already cast, so the bubble can render its own state on reload.

    ``audit_ids`` is a comma-separated list; ``chat_session_id`` scopes the
    streamed answers that have no audit id yet.
    """
    user = await get_optional_user(request, session)
    if user is None:
        raise HTTPException(status_code=401, detail="برای مشاهدهٔ بازخورد باید وارد شوید.")
    stmt = select(AnswerFeedback).where(AnswerFeedback.user_id == user.id)
    ids = [item.strip() for item in (audit_ids or "").split(",") if item.strip()]
    if ids:
        stmt = stmt.where(AnswerFeedback.audit_id.in_(ids[:100]))
    elif chat_session_id:
        stmt = stmt.where(AnswerFeedback.chat_session_id == chat_session_id)
    else:
        raise HTTPException(
            status_code=422,
            detail="برای خواندن بازخوردها یکی از audit_ids یا chat_session_id لازم است.",
        )
    rows = (
        await session.scalars(
            stmt.order_by(AnswerFeedback.created_at.desc()).limit(max(1, min(limit, 200)))
        )
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "audit_id": row.audit_id,
                "chat_session_id": row.chat_session_id,
                "verdict": row.verdict,
                "reason": row.reason,
                "answer_preview": row.answer_preview,
                "review_status": row.review_status,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }
