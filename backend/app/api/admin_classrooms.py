"""Admin oversight routes for classrooms, parent links & notifications (Phase 10 — T10.1/T10.5)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.db.session import get_session
from app.models.auth import User
from app.models.roles_hub import Classroom, ParentStudentLink
from app.services import notification_service, teacher_service
from app.services.admin_action_log import log_admin_action
from app.services.auth_billing_service import utc_iso

router = APIRouter(prefix="/api/v1/admin/classrooms", tags=["admin-classrooms"])


class AdminClassroomPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool | None = None
    is_archived: bool | None = None
    reason: str | None = Field(None, max_length=300)


class AdminBroadcastBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_role: str = Field("all", max_length=24)
    category: str = Field("system", max_length=40)
    title: str = Field(..., min_length=1, max_length=240)
    body: str = Field(..., min_length=1, max_length=2000)
    severity: str = Field("info", max_length=16)
    action_url: str | None = Field(None, max_length=300)
    channels: list[str] = Field(default_factory=lambda: ["in_app"])


@router.get("/overview")
async def get_admin_roles_overview(
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ = actor
    return await teacher_service.admin_supervision_overview(session)


@router.get("")
async def list_admin_classrooms(
    include_archived: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ = actor
    items = await teacher_service.admin_list_classrooms(
        session, limit=limit, include_archived=include_archived
    )
    return {"items": items, "total": len(items)}


@router.patch("/{classroom_id}")
async def patch_admin_classroom(
    classroom_id: str,
    body: AdminClassroomPatchBody,
    request: Request,
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    room = await session.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد.")
    if body.is_active is not None:
        room.is_active = body.is_active
    if body.is_archived is not None:
        room.is_archived = body.is_archived
    room.updated_at = datetime.now(timezone.utc)
    await log_admin_action(
        session,
        request,
        action="admin.classroom.update",
        target=f"classroom:{room.id}",
        payload={
            "actor": getattr(actor, "label", "admin"),
            "is_active": room.is_active,
            "is_archived": room.is_archived,
            "reason": body.reason,
        },
    )
    await session.commit()
    return {
        "classroom": {
            "id": room.id,
            "title": room.title,
            "is_active": room.is_active,
            "is_archived": room.is_archived,
            "updated_at": utc_iso(room.updated_at),
        }
    }


@router.get("/parent-links")
async def list_admin_parent_links(
    status: str | None = Query(None, max_length=24),
    limit: int = Query(50, ge=1, le=200),
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    _ = actor
    stmt = select(ParentStudentLink).order_by(desc(ParentStudentLink.created_at)).limit(limit)
    if status:
        stmt = stmt.where(ParentStudentLink.status == status)
    links = list((await session.scalars(stmt)).all())
    user_ids = {l.guardian_id for l in links} | {l.student_id for l in links}
    users = (
        {
            u.id: u
            for u in (await session.scalars(select(User).where(User.id.in_(user_ids)))).all()
        }
        if user_ids
        else {}
    )
    items = [
        {
            "id": l.id,
            "guardian_id": l.guardian_id,
            "guardian_name": users[l.guardian_id].full_name if l.guardian_id in users else None,
            "student_id": l.student_id,
            "student_name": users[l.student_id].full_name if l.student_id in users else None,
            "relationship_label": l.relationship_label,
            "status": l.status,
            "daily_credit_limit": l.daily_credit_limit,
            "monthly_credit_limit": l.monthly_credit_limit,
            "verified_at": utc_iso(l.verified_at),
            "created_at": utc_iso(l.created_at),
        }
        for l in links
    ]
    return {"items": items, "total": len(items)}


@router.post("/parent-links/{link_id}/revoke")
async def admin_revoke_parent_link(
    link_id: str,
    request: Request,
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    link = await session.get(ParentStudentLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="اتصال والد-فرزند یافت نشد.")
    now = datetime.now(timezone.utc)
    link.status = "revoked"
    link.revoked_at = now
    link.verification_code_hash = ""
    link.updated_at = now
    await log_admin_action(
        session,
        request,
        action="admin.parent_link.revoke",
        target=f"parent_link:{link.id}",
        payload={"actor": getattr(actor, "label", "admin"), "guardian_id": link.guardian_id, "student_id": link.student_id},
    )
    await session.commit()
    return {"revoked": True, "link_id": link.id}


@router.post("/notifications/broadcast")
async def admin_broadcast_notification(
    body: AdminBroadcastBody,
    request: Request,
    actor: Any = Depends(_admin.require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Send a preference-respecting announcement to users of ``target_role`` (or ``all``)."""
    stmt = select(User).where(User.is_active.is_(True))
    if body.target_role and body.target_role != "all":
        stmt = stmt.where(User.role == body.target_role)
    users = list((await session.scalars(stmt.limit(500))).all())
    sent = 0
    suppressed = 0
    for u in users:
        res = await notification_service.dispatch_notification(
            session,
            user=u,
            category=body.category,
            title=body.title,
            body=body.body,
            severity=body.severity,
            action_url=body.action_url,
            channels=body.channels,
        )
        if res["sent"]:
            sent += 1
        else:
            suppressed += 1
    await log_admin_action(
        session,
        request,
        action="admin.notifications.broadcast",
        target=f"role:{body.target_role}",
        payload={
            "actor": getattr(actor, "label", "admin"),
            "category": body.category,
            "recipients": len(users),
            "sent": sent,
            "suppressed": suppressed,
        },
    )
    await session.commit()
    return {"recipients": len(users), "sent": sent, "suppressed": suppressed}
