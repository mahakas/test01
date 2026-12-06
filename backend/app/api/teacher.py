"""Teacher portal (`/api/v1/teacher/*`) & Student classroom (`/api/v1/classes/*`) routes (Phase 10 — T10.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_student, require_teacher
from app.db.session import get_session
from app.models.auth import User
from app.services import rbac_matrix_service, teacher_service
from app.services.auth_billing_service import utc_iso

router = APIRouter(tags=["teacher"])


class ClassroomCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field("", max_length=2000)
    subject_title: str | None = Field(None, max_length=120)
    grade_number: int | None = Field(None, ge=1, le=12)
    major_code: str | None = Field(None, max_length=40)
    book_id: int | None = Field(None, ge=1)
    max_members: int = Field(100, ge=1, le=500)


class ClassroomPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)
    subject_title: str | None = Field(None, max_length=120)
    is_active: bool | None = None
    is_archived: bool | None = None
    max_members: int | None = Field(None, ge=1, le=500)
    regenerate_join_code: bool = False


class AssignmentCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=240)
    instructions_md: str = Field("", max_length=10000)
    assignment_type: str = Field("homework", max_length=24)
    book_id: int | None = Field(None, ge=1)
    chapter_number: int | None = Field(None, ge=1, le=50)
    max_score: float = Field(20.0, ge=1.0, le=100.0)
    due_at: datetime | None = None
    exam_config: dict[str, Any] | None = None
    status: str = Field("published", max_length=24)


class GradeSubmissionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    score: float = Field(..., ge=0.0, le=100.0)
    feedback_fa: str | None = Field(None, max_length=4000)


class JoinClassroomBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    join_code: str = Field(..., min_length=3, max_length=24)


class SubmitAssignmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_md: str = Field("", max_length=20000)
    answers: dict[str, Any] | None = None
    exam_session_id: str | None = Field(None, max_length=36)


# ---------------------------------------------------------------------------
# Teacher endpoints (`/api/v1/teacher/*`)
# ---------------------------------------------------------------------------


@router.get("/api/v1/teacher/me")
async def get_teacher_me(
    response: Response,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, private"
    perms = await rbac_matrix_service.get_role_permissions_for_role(session, current_user.role)
    classrooms = await teacher_service.list_teacher_classrooms(session, teacher=current_user)
    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "phone_number": current_user.phone_number,
            "email": current_user.email,
            "role": current_user.role,
            "created_at": utc_iso(current_user.created_at),
        },
        "permissions": sorted(perms),
        "summary": {
            "classrooms_count": len(classrooms),
            "total_students": sum(int(c["member_count"]) for c in classrooms),
            "total_assignments": sum(int(c["assignment_count"]) for c in classrooms),
        },
        "classrooms": classrooms,
    }


@router.get("/api/v1/teacher/classrooms")
async def list_classrooms(
    include_archived: bool = Query(False),
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await teacher_service.list_teacher_classrooms(
        session, teacher=current_user, include_archived=include_archived
    )
    return {"items": items, "total": len(items)}


@router.post("/api/v1/teacher/classrooms", status_code=201)
async def create_classroom(
    body: ClassroomCreateBody,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    room = await teacher_service.create_classroom(
        session,
        teacher=current_user,
        title=body.title,
        description=body.description,
        subject_title=body.subject_title,
        grade_number=body.grade_number,
        major_code=body.major_code,
        book_id=body.book_id,
        max_members=body.max_members,
    )
    await session.commit()
    return {"classroom": room}


@router.patch("/api/v1/teacher/classrooms/{classroom_id}")
async def patch_classroom(
    classroom_id: str,
    body: ClassroomPatchBody,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    room = await teacher_service.update_classroom(
        session,
        classroom_id=classroom_id,
        teacher=current_user,
        patch=body.model_dump(exclude_unset=True),
    )
    await session.commit()
    return {"classroom": room}


@router.get("/api/v1/teacher/classrooms/{classroom_id}/members")
async def list_members(
    classroom_id: str,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await teacher_service.list_classroom_members(
        session, classroom_id=classroom_id, teacher=current_user
    )
    return {"items": items, "total": len(items)}


@router.delete("/api/v1/teacher/classrooms/{classroom_id}/members/{student_id}")
async def remove_member(
    classroom_id: str,
    student_id: str,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await teacher_service.remove_classroom_member(
        session, classroom_id=classroom_id, student_id=student_id, teacher=current_user
    )
    await session.commit()
    return {"removed": True, "student_id": student_id}


@router.get("/api/v1/teacher/classrooms/{classroom_id}/assignments")
async def list_teacher_assignments(
    classroom_id: str,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await teacher_service.list_classroom_assignments_for_teacher(
        session, classroom_id=classroom_id, teacher=current_user
    )
    return {"items": items, "total": len(items)}


@router.post("/api/v1/teacher/classrooms/{classroom_id}/assignments", status_code=201)
async def create_assignment(
    classroom_id: str,
    body: AssignmentCreateBody,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    asgn = await teacher_service.create_assignment(
        session,
        classroom_id=classroom_id,
        teacher=current_user,
        title=body.title,
        instructions_md=body.instructions_md,
        assignment_type=body.assignment_type,
        book_id=body.book_id,
        chapter_number=body.chapter_number,
        max_score=body.max_score,
        due_at=body.due_at,
        exam_config=body.exam_config,
        status=body.status,
    )
    await session.commit()
    return {"assignment": asgn}


@router.get("/api/v1/teacher/assignments/{assignment_id}/submissions")
async def list_submissions(
    assignment_id: str,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await teacher_service.list_assignment_submissions(
        session, assignment_id=assignment_id, teacher=current_user
    )


@router.post("/api/v1/teacher/submissions/{submission_id}/grade")
async def grade_submission(
    submission_id: str,
    body: GradeSubmissionBody,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    sub = await teacher_service.grade_submission(
        session,
        submission_id=submission_id,
        teacher=current_user,
        score=body.score,
        feedback_fa=body.feedback_fa,
    )
    await session.commit()
    return {"submission": sub}


@router.get("/api/v1/teacher/classrooms/{classroom_id}/report")
async def get_classroom_report(
    classroom_id: str,
    current_user: User = Depends(require_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await teacher_service.classroom_collective_report(
        session, classroom_id=classroom_id, teacher=current_user
    )


# ---------------------------------------------------------------------------
# Student classroom endpoints (`/api/v1/classes/*`)
# ---------------------------------------------------------------------------


@router.post("/api/v1/classes/join")
async def student_join_classroom(
    body: JoinClassroomBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    res = await teacher_service.join_classroom_by_code(
        session, student=current_user, join_code=body.join_code
    )
    await session.commit()
    return res


@router.get("/api/v1/classes")
async def student_list_classrooms(
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await teacher_service.list_student_classrooms(session, student=current_user)
    return {"items": items, "total": len(items)}


@router.get("/api/v1/classes/{classroom_id}/assignments")
async def student_list_assignments(
    classroom_id: str,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await teacher_service.list_classroom_assignments_for_student(
        session, classroom_id=classroom_id, student=current_user
    )
    return {"items": items, "total": len(items)}


@router.post("/api/v1/classes/assignments/{assignment_id}/submit")
async def student_submit_assignment(
    assignment_id: str,
    body: SubmitAssignmentBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    sub = await teacher_service.submit_assignment(
        session,
        assignment_id=assignment_id,
        student=current_user,
        content_md=body.content_md,
        answers=body.answers,
        exam_session_id=body.exam_session_id,
    )
    await session.commit()
    return {"submission": sub}
