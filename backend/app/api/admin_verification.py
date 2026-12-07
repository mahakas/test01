"""Phase 8 (T8.3): Admin Answer Verification Center API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.db.session import get_session
from app.models.governance import AnswerFeedback
from app.models.verification import AnswerVerificationLog, AnswerVerificationPolicy
from app.services.admin_action_log import log_admin_action
from app.services.admin_user_service import actor_for_request
from app.services.answer_verifier import (
    EffectivePolicy,
    ensure_verification_policies_seeded,
    get_verification_overview,
    resolve_verification_policy,
    serialize_policy,
    serialize_verification_log,
    verify_answer_pipeline,
)

router = APIRouter(
    prefix="/api/v1/admin/verification",
    tags=["admin-verification"],
    dependencies=[Depends(_admin.require_admin)],
)


class VerificationPolicyUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=160)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    subject_key: str | None = Field(default=None, max_length=120)
    strictness_mode: Literal["off", "advisory", "standard", "strict"] = "standard"
    enable_citation_check: bool = True
    enable_quote_check: bool = True
    enable_math_check: bool = True
    enable_llm_verifier: bool = False
    enable_auto_repair: bool = True
    min_quote_overlap: float = Field(default=0.72, ge=0.0, le=1.0)
    min_confidence_score: float = Field(default=0.65, ge=0.0, le=1.0)
    fail_closed_on_math_error: bool = True
    fail_closed_on_quote_mismatch: bool = False
    max_repair_attempts: int = Field(default=1, ge=0, le=2)
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=400)


class VerificationReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: Literal["pending", "approved", "rejected", "escalated"]
    reviewer_note: str | None = Field(default=None, max_length=500)


class VerificationPlaygroundBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=8000)
    source_texts: list[str] = Field(default_factory=list, max_length=12)
    citations: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    subject_key: str | None = Field(default=None, max_length=120)
    strictness_override: Literal["off", "advisory", "standard", "strict"] | None = None
    run_llm_verifier: bool = False
    persist_log: bool = False


@router.get("/overview")
async def admin_verification_overview(
    days: int = Query(default=30, ge=1, le=365),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    data = await get_verification_overview(session, days=days)
    await session.commit()
    return data


@router.get("/policies")
async def admin_list_verification_policies(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await ensure_verification_policies_seeded(session)
    rows = (
        await session.scalars(
            select(AnswerVerificationPolicy).order_by(AnswerVerificationPolicy.policy_key.asc())
        )
    ).all()
    await session.commit()
    return {"items": [serialize_policy(r) for r in rows]}


@router.put("/policies/{policy_key:path}")
async def admin_upsert_verification_policy(
    policy_key: str,
    body: VerificationPolicyUpsertBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    key = policy_key.strip()
    if not key or len(key) > 120:
        raise HTTPException(status_code=400, detail="شناسهٔ سیاست نامعتبر است.")

    await ensure_verification_policies_seeded(session)
    actor = await actor_for_request(request, session)
    row = await session.scalar(
        select(AnswerVerificationPolicy).where(AnswerVerificationPolicy.policy_key == key)
    )
    created = row is None
    if row is None:
        row = AnswerVerificationPolicy(policy_key=key, display_name=body.display_name)
        session.add(row)

    row.display_name = body.display_name.strip()
    row.grade_number = body.grade_number
    row.subject_key = body.subject_key.strip() if body.subject_key else None
    row.strictness_mode = body.strictness_mode
    row.enable_citation_check = body.enable_citation_check
    row.enable_quote_check = body.enable_quote_check
    row.enable_math_check = body.enable_math_check
    row.enable_llm_verifier = body.enable_llm_verifier
    row.enable_auto_repair = body.enable_auto_repair
    row.min_quote_overlap = body.min_quote_overlap
    row.min_confidence_score = body.min_confidence_score
    row.fail_closed_on_math_error = body.fail_closed_on_math_error
    row.fail_closed_on_quote_mismatch = body.fail_closed_on_quote_mismatch
    row.max_repair_attempts = body.max_repair_attempts
    row.is_active = body.is_active
    row.notes = body.notes
    row.updated_by = actor.label
    await session.flush()

    await log_admin_action(
        session,
        request,
        action="verification.policy.upsert",
        target=f"verification_policy:{key}",
        payload={
            "created": created,
            "strictness_mode": row.strictness_mode,
            "grade_number": row.grade_number,
            "subject_key": row.subject_key,
        },
    )
    await session.commit()
    return serialize_policy(row)


@router.delete("/policies/{policy_key:path}")
async def admin_delete_verification_policy(
    policy_key: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    key = policy_key.strip()
    if key == "default":
        raise HTTPException(status_code=400, detail="سیاست پایهٔ default قابل حذف نیست.")
    row = await session.scalar(
        select(AnswerVerificationPolicy).where(AnswerVerificationPolicy.policy_key == key)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="سیاست مورد نظر یافت نشد.")
    await session.delete(row)
    await log_admin_action(
        session,
        request,
        action="verification.policy.delete",
        target=f"verification_policy:{key}",
        payload={},
    )
    await session.commit()
    return {"deleted": True, "policy_key": key}


@router.get("/logs")
async def admin_list_verification_logs(
    verdict: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    grade_number: int | None = Query(default=None, ge=1, le=12),
    subject_key: str | None = Query(default=None),
    only_with_feedback: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = select(AnswerVerificationLog)
    count_stmt = select(func.count(AnswerVerificationLog.id))

    if verdict:
        stmt = stmt.where(AnswerVerificationLog.verdict == verdict)
        count_stmt = count_stmt.where(AnswerVerificationLog.verdict == verdict)
    if review_status:
        stmt = stmt.where(AnswerVerificationLog.review_status == review_status)
        count_stmt = count_stmt.where(AnswerVerificationLog.review_status == review_status)
    if grade_number is not None:
        stmt = stmt.where(AnswerVerificationLog.grade_number == grade_number)
        count_stmt = count_stmt.where(AnswerVerificationLog.grade_number == grade_number)
    if subject_key:
        stmt = stmt.where(AnswerVerificationLog.subject_key.ilike(f"%{subject_key.strip()}%"))
        count_stmt = count_stmt.where(
            AnswerVerificationLog.subject_key.ilike(f"%{subject_key.strip()}%")
        )
    if only_with_feedback:
        stmt = stmt.where(AnswerVerificationLog.feedback_id.is_not(None))
        count_stmt = count_stmt.where(AnswerVerificationLog.feedback_id.is_not(None))

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        await session.scalars(
            stmt.order_by(desc(AnswerVerificationLog.created_at)).limit(limit).offset(offset)
        )
    ).all()

    fb_ids = [r.feedback_id for r in rows if r.feedback_id]
    fb_map: dict[str, AnswerFeedback] = {}
    if fb_ids:
        fb_rows = (
            await session.scalars(select(AnswerFeedback).where(AnswerFeedback.id.in_(fb_ids)))
        ).all()
        fb_map = {f.id: f for f in fb_rows}

    return {
        "total": total,
        "items": [
            serialize_verification_log(r, feedback=fb_map.get(r.feedback_id or ""))
            for r in rows
        ],
    }


@router.patch("/logs/{log_id}/review")
async def admin_review_verification_log(
    log_id: str,
    body: VerificationReviewBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(AnswerVerificationLog, log_id)
    if row is None:
        raise HTTPException(status_code=404, detail="لاگ راستی‌آزمایی یافت نشد.")
    actor = await actor_for_request(request, session)
    row.review_status = body.review_status
    row.reviewer_note = body.reviewer_note.strip() if body.reviewer_note else None
    row.reviewed_by = actor.label
    row.reviewed_at = datetime.now(timezone.utc)
    await session.flush()

    await log_admin_action(
        session,
        request,
        action="verification.log.review",
        target=f"verification_log:{log_id}",
        payload={"review_status": row.review_status},
    )
    await session.commit()
    fb = await session.get(AnswerFeedback, row.feedback_id) if row.feedback_id else None
    return serialize_verification_log(row, feedback=fb)


@router.post("/test")
async def admin_test_verification_pipeline(
    body: VerificationPlaygroundBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await ensure_verification_policies_seeded(session)
    base_policy = await resolve_verification_policy(
        session, grade_number=body.grade_number, subject_key=body.subject_key
    )
    eff = EffectivePolicy(
        policy_key=base_policy.policy_key,
        display_name=base_policy.display_name,
        strictness_mode=body.strictness_override or base_policy.strictness_mode,
        enable_citation_check=base_policy.enable_citation_check,
        enable_quote_check=base_policy.enable_quote_check,
        enable_math_check=base_policy.enable_math_check,
        enable_llm_verifier=bool(body.run_llm_verifier),
        enable_auto_repair=False,
        min_quote_overlap=base_policy.min_quote_overlap,
        min_confidence_score=base_policy.min_confidence_score,
        fail_closed_on_math_error=base_policy.fail_closed_on_math_error,
        fail_closed_on_quote_mismatch=(
            base_policy.fail_closed_on_quote_mismatch
            or (body.strictness_override == "strict")
        ),
        max_repair_attempts=0,
    )
    outcome = await verify_answer_pipeline(
        question=body.question,
        answer=body.answer,
        citations=body.citations,
        source_texts=body.source_texts,
        grade_number=body.grade_number,
        subject_key=body.subject_key,
        policy=eff,
        session=session,
        feature_key="admin_verification_playground",
        persist=body.persist_log,
    )
    await log_admin_action(
        session,
        request,
        action="verification.playground.run",
        target=f"verification:{outcome.log_id or 'dry-run'}",
        payload={"verdict": outcome.verdict, "issues_count": len(outcome.issues)},
    )
    await session.commit()
    return {
        "log_id": outcome.log_id,
        "verdict": outcome.verdict,
        "confidence_score": outcome.confidence_score,
        "confidence_label": outcome.confidence_label,
        "refusal_reason": outcome.refusal_reason,
        "final_answer": outcome.final_answer,
        "policy_key": outcome.policy_key,
        "strictness_mode": outcome.strictness_mode,
        "math_engine": outcome.math_engine,
        "latency_ms": outcome.latency_ms,
        "issues": outcome.issues,
        "layer_results": outcome.layer_results,
        "summary": outcome.to_student_summary(),
    }
