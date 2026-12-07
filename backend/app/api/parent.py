"""Parent / guardian portal routes (`/api/v1/parent/*`, Phase 10 — T10.2).

Extends the Phase 1 foundation with verified two-way parent-student linking, weekly
progress reports (exams, BKT, FSRS flashcards, mistakes, planner), AI Credit spending
caps enforced inside ``credit_ledger_service``, and family-scoped IDOR isolation.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_guardian, require_student
from app.db.session import get_session
from app.models.auth import User
from app.services import parent_service, rbac_matrix_service
from app.services.auth_billing_service import utc_iso

router = APIRouter(prefix="/api/v1/parent", tags=["parent"])


class ParentLinkRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_phone: str = Field(..., min_length=10, max_length=20)
    relationship_label: str = Field("والد", min_length=1, max_length=40)


class StudentLinkRespondBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    code: str | None = Field(None, max_length=12)


class ChildLimitsPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_credit_limit: int | None = Field(None, ge=0, le=10_000_000)
    monthly_credit_limit: int | None = Field(None, ge=0, le=100_000_000)
    alert_on_low_score: float | None = Field(None, ge=0.0, le=20.0)
    alert_on_credit_pct: int | None = Field(None, ge=10, le=100)


@router.get("/me")
async def get_parent_me(
    response: Response,
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return the authenticated guardian's profile, permissions, and verified child links."""
    response.headers["Cache-Control"] = "no-store, private"
    perms = await rbac_matrix_service.get_role_permissions_for_role(session, current_user.role)
    active_links, pending_links = await parent_service.list_guardian_links(
        session, guardian=current_user
    )
    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "first_name": current_user.first_name,
            "last_name": current_user.last_name,
            "phone_number": current_user.phone_number,
            "email": current_user.email,
            "role": current_user.role,
            "is_active": current_user.is_active,
            "created_at": utc_iso(current_user.created_at),
        },
        "permissions": sorted(perms),
        "linked_students": active_links,
        "pending_links": pending_links,
        "linking": {
            "enabled": True,
            "status": "active",
            "message_fa": (
                "اتصال امن دوطرفه فعال است. شماره موبایل دانش‌آموز را وارد کنید تا کد تأیید "
                "۶ رقمی به صندوق اعلان او ارسال شود؛ تا پیش از تأیید دانش‌آموز هیچ داده‌ای نمایش داده نمی‌شود."
            ),
        },
    }


@router.post("/links", status_code=201)
async def create_parent_link_request(
    body: ParentLinkRequestBody,
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    res = await parent_service.request_student_link(
        session,
        guardian=current_user,
        student_phone=body.student_phone,
        relationship_label=body.relationship_label,
    )
    await session.commit()
    return res


@router.delete("/links/{link_id}")
async def delete_parent_link(
    link_id: str,
    current_user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Allow either the linked guardian or the linked student to revoke access."""
    res = await parent_service.revoke_link(session, actor=current_user, link_id=link_id)
    await session.commit()
    return res


@router.get("/children/{student_id}/report")
async def get_child_report(
    student_id: str,
    days: int = Query(7, ge=1, le=90),
    response: Response = None,  # type: ignore[assignment]
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if response is not None:
        response.headers["Cache-Control"] = "no-store, private"
    return await parent_service.get_child_weekly_report(
        session, guardian=current_user, student_id=student_id, days=days
    )


@router.patch("/children/{student_id}/limits")
async def patch_child_limits(
    student_id: str,
    body: ChildLimitsPatchBody,
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    updated = await parent_service.update_child_limits(
        session,
        guardian=current_user,
        student_id=student_id,
        daily_credit_limit=body.daily_credit_limit,
        monthly_credit_limit=body.monthly_credit_limit,
        alert_on_low_score=body.alert_on_low_score,
        alert_on_credit_pct=body.alert_on_credit_pct,
    )
    await session.commit()
    return {"link": updated}


@router.get("/children/{student_id}/alerts")
async def get_child_alerts(
    student_id: str,
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    report = await parent_service.get_child_weekly_report(
        session, guardian=current_user, student_id=student_id, days=days
    )
    return {"student_id": student_id, "items": report["alerts"], "total": len(report["alerts"])}


# ---------------------------------------------------------------------------
# Student-side consent endpoints
# ---------------------------------------------------------------------------


@router.get("/student/links")
async def get_student_parent_links(
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await parent_service.list_student_links(session, student=current_user)
    return {"items": items, "total": len(items)}


@router.post("/student/links/{link_id}/respond")
async def respond_to_parent_link(
    link_id: str,
    body: StudentLinkRespondBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    updated = await parent_service.respond_student_link(
        session,
        student=current_user,
        link_id=link_id,
        action=body.action,
        code=body.code,
    )
    await session.commit()
    return {"link": updated}
