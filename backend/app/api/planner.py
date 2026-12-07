"""Study planner routes (`/api/v1/planner/*`, Phase 10 — T10.3)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_student
from app.db.session import get_session
from app.models.auth import User
from app.services import planner_service

router = APIRouter(prefix="/api/v1/planner", tags=["planner"])


class PlanCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=200)
    week_start_date: str | None = Field(None, max_length=10)
    exam_date: str | None = Field(None, max_length=10)
    exam_title: str | None = Field(None, max_length=200)
    book_id: int | None = Field(None, ge=1)
    daily_target_minutes: int = Field(90, ge=15, le=600)
    notes: str = Field("", max_length=2000)


class PlanGenerateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    week_start_date: str | None = Field(None, max_length=10)
    daily_target_minutes: int = Field(90, ge=30, le=480)
    book_id: int | None = Field(None, ge=1)
    exam_date: str | None = Field(None, max_length=10)
    exam_title: str | None = Field(None, max_length=200)


class TaskCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_date: str = Field(..., min_length=10, max_length=10)
    title: str = Field(..., min_length=1, max_length=240)
    task_type: str = Field("read", max_length=24)
    book_id: int | None = Field(None, ge=1)
    chapter_number: int | None = Field(None, ge=1, le=50)
    duration_minutes: int = Field(30, ge=5, le=360)
    priority: int = Field(2, ge=1, le=3)


class TaskPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, min_length=1, max_length=240)
    status: str | None = Field(None, max_length=16)
    duration_minutes: int | None = Field(None, ge=5, le=360)
    task_date: str | None = Field(None, min_length=10, max_length=10)
    priority: int | None = Field(None, ge=1, le=3)


class ExamTargetCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=200)
    exam_date: str = Field(..., min_length=10, max_length=10)
    book_id: int | None = Field(None, ge=1)
    target_score: float | None = Field(None, ge=0.0, le=100.0)
    notes: str = Field("", max_length=2000)


@router.get("/plans")
async def list_plans(
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await planner_service.list_plans(session, user=current_user)
    return {"items": items, "total": len(items)}


@router.post("/plans", status_code=201)
async def create_plan(
    body: PlanCreateBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    plan = await planner_service.create_plan(
        session,
        user=current_user,
        title=body.title,
        week_start_date=body.week_start_date,
        exam_date=body.exam_date,
        exam_title=body.exam_title,
        book_id=body.book_id,
        daily_target_minutes=body.daily_target_minutes,
        notes=body.notes,
    )
    await session.commit()
    return {"plan": plan}


@router.post("/plans/generate", status_code=201)
async def generate_plan(
    body: PlanGenerateBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    plan = await planner_service.generate_weekly_plan(
        session,
        user=current_user,
        week_start_date=body.week_start_date,
        daily_target_minutes=body.daily_target_minutes,
        book_id=body.book_id,
        exam_date=body.exam_date,
        exam_title=body.exam_title,
    )
    await session.commit()
    return {"plan": plan}


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: str,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await planner_service.delete_plan(session, user=current_user, plan_id=plan_id)
    await session.commit()
    return {"deleted": True, "plan_id": plan_id}


@router.post("/plans/{plan_id}/tasks", status_code=201)
async def create_task(
    plan_id: str,
    body: TaskCreateBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    task = await planner_service.add_task(
        session,
        user=current_user,
        plan_id=plan_id,
        task_date=body.task_date,
        title=body.title,
        task_type=body.task_type,
        book_id=body.book_id,
        chapter_number=body.chapter_number,
        duration_minutes=body.duration_minutes,
        priority=body.priority,
    )
    await session.commit()
    return {"task": task}


@router.patch("/tasks/{task_id}")
async def patch_task(
    task_id: str,
    body: TaskPatchBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    task = await planner_service.update_task(
        session,
        user=current_user,
        task_id=task_id,
        patch=body.model_dump(exclude_unset=True),
    )
    await session.commit()
    return {"task": task}


@router.delete("/tasks/{task_id}")
async def remove_task(
    task_id: str,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await planner_service.delete_task(session, user=current_user, task_id=task_id)
    await session.commit()
    return {"deleted": True, "task_id": task_id}


@router.get("/exam-targets")
async def list_exam_targets(
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    items = await planner_service.list_exam_targets(session, user=current_user)
    return {"items": items, "total": len(items)}


@router.post("/exam-targets", status_code=201)
async def create_exam_target(
    body: ExamTargetCreateBody,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    target = await planner_service.create_exam_target(
        session,
        user=current_user,
        title=body.title,
        exam_date=body.exam_date,
        book_id=body.book_id,
        target_score=body.target_score,
        notes=body.notes,
    )
    await session.commit()
    return {"target": target}


@router.delete("/exam-targets/{target_id}")
async def remove_exam_target(
    target_id: str,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await planner_service.delete_exam_target(session, user=current_user, target_id=target_id)
    await session.commit()
    return {"deleted": True, "target_id": target_id}


@router.get("/today")
async def get_today_plan(
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await planner_service.today_summary_for_user(session, user_id=current_user.id)
