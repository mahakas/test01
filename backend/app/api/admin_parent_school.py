"""Admin CMS API for Parent School courses, lessons & safety guard lab (Phase 12 — T12.2)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.api import admin as _admin
from app.models.parent_school import (
    ParentSchoolCourse,
    ParentSchoolLesson,
    ParentSchoolProgress,
)
from app.services.admin_action_log import log_admin_action
from app.services.parent_school_service import (
    DEFAULT_SAFETY_DISCLAIMER_FA,
    VALID_AGE_GROUPS,
    VALID_CATEGORIES,
    VALID_CONTENT_TYPES,
    VALID_COURSE_STATUSES,
    build_admin_parent_school_overview,
    evaluate_parent_advisor_safety,
    normalize_checklist,
    normalize_quiz,
    normalize_slug,
    seed_sample_courses,
    serialize_course,
    serialize_lesson,
    validate_safe_url,
)

router = APIRouter(
    prefix="/api/v1/admin/parent-school",
    tags=["admin-parent-school"],
    dependencies=[Depends(_admin.require_admin)],
)


class CourseCreateBody(BaseModel):
    slug: str = Field(min_length=2, max_length=100)
    title_fa: str = Field(min_length=2, max_length=180)
    subtitle_fa: str | None = Field(default=None, max_length=280)
    description_md: str = Field(default="", max_length=12_000)
    cover_image_url: str | None = Field(default=None, max_length=512)
    category: str = Field(default="parenting", max_length=48)
    age_group: str = Field(default="all", max_length=40)
    min_grade: int = Field(default=1, ge=1, le=12)
    max_grade: int = Field(default=12, ge=1, le=12)
    estimated_minutes: int = Field(default=25, ge=1, le=600)
    difficulty: str = Field(default="beginner", pattern="^(beginner|intermediate|advanced)$")
    allowed_plans: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(
        default_factory=lambda: ["guardian", "admin", "super_admin"]
    )
    status: str = Field(default="draft", pattern="^(draft|published|archived)$")
    is_featured: bool = False
    sort_order: int = Field(default=10, ge=0, le=9999)
    author_name: str | None = Field(default=None, max_length=120)
    safety_disclaimer_fa: str | None = Field(default=None, max_length=400)


class CourseUpdateBody(BaseModel):
    title_fa: str | None = Field(default=None, min_length=2, max_length=180)
    subtitle_fa: str | None = Field(default=None, max_length=280)
    description_md: str | None = Field(default=None, max_length=12_000)
    cover_image_url: str | None = Field(default=None, max_length=512)
    category: str | None = Field(default=None, max_length=48)
    age_group: str | None = Field(default=None, max_length=40)
    min_grade: int | None = Field(default=None, ge=1, le=12)
    max_grade: int | None = Field(default=None, ge=1, le=12)
    estimated_minutes: int | None = Field(default=None, ge=1, le=600)
    difficulty: str | None = Field(default=None, pattern="^(beginner|intermediate|advanced)$")
    allowed_plans: list[str] | None = None
    allowed_roles: list[str] | None = None
    status: str | None = Field(default=None, pattern="^(draft|published|archived)$")
    is_featured: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    author_name: str | None = Field(default=None, max_length=120)
    safety_disclaimer_fa: str | None = Field(default=None, max_length=400)


class LessonCreateBody(BaseModel):
    title_fa: str = Field(min_length=2, max_length=180)
    summary_fa: str | None = Field(default=None, max_length=320)
    content_type: str = Field(default="article", max_length=24)
    body_md: str = Field(default="", max_length=40_000)
    media_url: str | None = Field(default=None, max_length=512)
    media_kind: str | None = Field(default=None, pattern="^(video|audio|none)$")
    attachment_url: str | None = Field(default=None, max_length=512)
    attachment_title_fa: str | None = Field(default=None, max_length=160)
    checklist: list[dict[str, Any]] = Field(default_factory=list)
    quiz: list[dict[str, Any]] = Field(default_factory=list)
    duration_minutes: int = Field(default=8, ge=1, le=240)
    sort_order: int = Field(default=1, ge=0, le=9999)
    is_preview: bool = False
    is_published: bool = True


class LessonUpdateBody(BaseModel):
    title_fa: str | None = Field(default=None, min_length=2, max_length=180)
    summary_fa: str | None = Field(default=None, max_length=320)
    content_type: str | None = Field(default=None, max_length=24)
    body_md: str | None = Field(default=None, max_length=40_000)
    media_url: str | None = Field(default=None, max_length=512)
    media_kind: str | None = Field(default=None, pattern="^(video|audio|none)$")
    attachment_url: str | None = Field(default=None, max_length=512)
    attachment_title_fa: str | None = Field(default=None, max_length=160)
    checklist: list[dict[str, Any]] | None = None
    quiz: list[dict[str, Any]] | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=240)
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    is_preview: bool | None = None
    is_published: bool | None = None


class SafetyTestBody(BaseModel):
    question: str = Field(min_length=1, max_length=1500)


@router.get("/overview")
async def get_admin_parent_school_overview() -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        return await build_admin_parent_school_overview(session)


@router.get("/courses")
async def list_admin_parent_school_courses(
    status: str | None = Query(default=None, max_length=24),
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        stmt = select(ParentSchoolCourse)
        if status and status.strip().lower() in VALID_COURSE_STATUSES:
            stmt = stmt.where(ParentSchoolCourse.status == status.strip().lower())
        courses = list(
            (
                await session.scalars(
                    stmt.order_by(
                        ParentSchoolCourse.sort_order.asc(),
                        ParentSchoolCourse.created_at.desc(),
                    )
                )
            ).all()
        )
        cids = [c.id for c in courses]
        lesson_counts: dict[str, int] = {}
        learner_counts: dict[str, int] = {}
        if cids:
            for cid, cnt in (
                await session.execute(
                    select(ParentSchoolLesson.course_id, func.count(ParentSchoolLesson.id))
                    .where(ParentSchoolLesson.course_id.in_(cids))
                    .group_by(ParentSchoolLesson.course_id)
                )
            ).all():
                lesson_counts[str(cid)] = int(cnt or 0)
            for cid, cnt in (
                await session.execute(
                    select(
                        ParentSchoolProgress.course_id,
                        func.count(func.distinct(ParentSchoolProgress.user_id)),
                    )
                    .where(ParentSchoolProgress.course_id.in_(cids))
                    .group_by(ParentSchoolProgress.course_id)
                )
            ).all():
                learner_counts[str(cid)] = int(cnt or 0)
        return {
            "total": len(courses),
            "categories": sorted(VALID_CATEGORIES),
            "age_groups": sorted(VALID_AGE_GROUPS),
            "content_types": sorted(VALID_CONTENT_TYPES),
            "items": [
                serialize_course(
                    c,
                    lesson_count=lesson_counts.get(c.id, 0),
                    learner_count=learner_counts.get(c.id, 0),
                )
                for c in courses
            ],
        }


@router.post("/courses", status_code=201)
async def create_admin_parent_school_course(
    request: Request,
    body: CourseCreateBody,
    actor: Any = Depends(_admin.require_admin),
) -> dict[str, Any]:
    if body.min_grade > body.max_grade:
        raise HTTPException(status_code=400, detail="حداقل پایه نمی‌تواند بزرگ‌تر از حداکثر پایه باشد.")
    cat = body.category.strip().lower()
    if cat not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail="دسته‌بندی دوره نامعتبر است.")
    ag = body.age_group.strip().lower()
    if ag not in VALID_AGE_GROUPS:
        raise HTTPException(status_code=400, detail="گروه سنی نامعتبر است.")
    try:
        slug = normalize_slug(body.slug)
        cover = validate_safe_url(body.cover_image_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    actor_label = str(getattr(actor, "label", "admin") or "admin")
    now = datetime.now(timezone.utc)
    async with _admin.async_session_factory() as session:
        dup = await session.scalar(
            select(ParentSchoolCourse.id).where(ParentSchoolCourse.slug == slug)
        )
        if dup is not None:
            raise HTTPException(status_code=409, detail="دوره‌ای با این شناسه (slug) قبلاً ثبت شده است.")
        course = ParentSchoolCourse(
            slug=slug,
            title_fa=body.title_fa.strip(),
            subtitle_fa=(body.subtitle_fa or "").strip() or None,
            description_md=body.description_md.strip(),
            cover_image_url=cover,
            category=cat,
            age_group=ag,
            min_grade=body.min_grade,
            max_grade=body.max_grade,
            estimated_minutes=body.estimated_minutes,
            difficulty=body.difficulty,
            allowed_plans_json=[
                p.strip().lower() for p in dict.fromkeys(body.allowed_plans) if p.strip()
            ],
            allowed_roles_json=[
                r.strip().lower() for r in dict.fromkeys(body.allowed_roles) if r.strip()
            ],
            status=body.status,
            is_featured=body.is_featured,
            sort_order=body.sort_order,
            author_name=(body.author_name or "").strip() or None,
            safety_disclaimer_fa=(body.safety_disclaimer_fa or "").strip()
            or DEFAULT_SAFETY_DISCLAIMER_FA,
            published_at=now if body.status == "published" else None,
            created_by=actor_label,
            created_at=now,
            updated_at=now,
        )
        session.add(course)
        await session.commit()
        await session.refresh(course)
        await log_admin_action(
            session,
            request,
            action="parent_school.course.create",
            target=f"parent_school_course:{course.id}",
            payload={"slug": course.slug, "status": course.status},
        )
        return {"course": serialize_course(course, lesson_count=0, learner_count=0)}


@router.get("/courses/{course_id}")
async def get_admin_parent_school_course(course_id: str) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        course = await session.get(ParentSchoolCourse, course_id)
        if course is None:
            raise HTTPException(status_code=404, detail="دوره یافت نشد.")
        lessons = list(
            (
                await session.scalars(
                    select(ParentSchoolLesson)
                    .where(ParentSchoolLesson.course_id == course.id)
                    .order_by(
                        ParentSchoolLesson.sort_order.asc(),
                        ParentSchoolLesson.created_at.asc(),
                    )
                )
            ).all()
        )
        learners = int(
            await session.scalar(
                select(func.count(func.distinct(ParentSchoolProgress.user_id))).where(
                    ParentSchoolProgress.course_id == course.id
                )
            )
            or 0
        )
        return {
            "course": serialize_course(course, lesson_count=len(lessons), learner_count=learners),
            "lessons": [serialize_lesson(ls, include_answer_keys=True) for ls in lessons],
        }


@router.patch("/courses/{course_id}")
async def update_admin_parent_school_course(
    course_id: str,
    request: Request,
    body: CourseUpdateBody,
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        course = await session.get(ParentSchoolCourse, course_id)
        if course is None:
            raise HTTPException(status_code=404, detail="دوره یافت نشد.")
        fields = body.model_fields_set
        if "title_fa" in fields and body.title_fa is not None:
            course.title_fa = body.title_fa.strip()
        if "subtitle_fa" in fields:
            course.subtitle_fa = (body.subtitle_fa or "").strip() or None
        if "description_md" in fields and body.description_md is not None:
            course.description_md = body.description_md.strip()
        if "cover_image_url" in fields:
            try:
                course.cover_image_url = validate_safe_url(body.cover_image_url)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if "category" in fields and body.category is not None:
            cat = body.category.strip().lower()
            if cat not in VALID_CATEGORIES:
                raise HTTPException(status_code=400, detail="دسته‌بندی نامعتبر است.")
            course.category = cat
        if "age_group" in fields and body.age_group is not None:
            ag = body.age_group.strip().lower()
            if ag not in VALID_AGE_GROUPS:
                raise HTTPException(status_code=400, detail="گروه سنی نامعتبر است.")
            course.age_group = ag
        if "min_grade" in fields and body.min_grade is not None:
            course.min_grade = body.min_grade
        if "max_grade" in fields and body.max_grade is not None:
            course.max_grade = body.max_grade
        if course.min_grade > course.max_grade:
            raise HTTPException(status_code=400, detail="بازهٔ پایه نامعتبر است.")
        if "estimated_minutes" in fields and body.estimated_minutes is not None:
            course.estimated_minutes = body.estimated_minutes
        if "difficulty" in fields and body.difficulty is not None:
            course.difficulty = body.difficulty
        if "allowed_plans" in fields and body.allowed_plans is not None:
            course.allowed_plans_json = [
                p.strip().lower() for p in dict.fromkeys(body.allowed_plans) if p.strip()
            ]
        if "allowed_roles" in fields and body.allowed_roles is not None:
            course.allowed_roles_json = [
                r.strip().lower() for r in dict.fromkeys(body.allowed_roles) if r.strip()
            ]
        if "status" in fields and body.status is not None:
            course.status = body.status
            if body.status == "published" and course.published_at is None:
                course.published_at = datetime.now(timezone.utc)
        if "is_featured" in fields and body.is_featured is not None:
            course.is_featured = body.is_featured
        if "sort_order" in fields and body.sort_order is not None:
            course.sort_order = body.sort_order
        if "author_name" in fields:
            course.author_name = (body.author_name or "").strip() or None
        if "safety_disclaimer_fa" in fields:
            course.safety_disclaimer_fa = (body.safety_disclaimer_fa or "").strip() or None
        course.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(course)
        await log_admin_action(
            session,
            request,
            action="parent_school.course.update",
            target=f"parent_school_course:{course.id}",
            payload={"status": course.status, "fields": sorted(fields)},
        )
        cnt = int(
            await session.scalar(
                select(func.count(ParentSchoolLesson.id)).where(
                    ParentSchoolLesson.course_id == course.id
                )
            )
            or 0
        )
        return {"course": serialize_course(course, lesson_count=cnt)}


@router.delete("/courses/{course_id}")
async def delete_admin_parent_school_course(course_id: str, request: Request) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        course = await session.get(ParentSchoolCourse, course_id)
        if course is None:
            raise HTTPException(status_code=404, detail="دوره یافت نشد.")
        slug = course.slug
        await session.execute(
            delete(ParentSchoolProgress).where(ParentSchoolProgress.course_id == course.id)
        )
        await session.execute(
            delete(ParentSchoolLesson).where(ParentSchoolLesson.course_id == course.id)
        )
        await session.delete(course)
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="parent_school.course.delete",
            target=f"parent_school_course:{course_id}",
            payload={"slug": slug},
        )
        return {"deleted": True, "id": course_id}


@router.post("/courses/{course_id}/lessons", status_code=201)
async def create_admin_parent_school_lesson(
    course_id: str,
    request: Request,
    body: LessonCreateBody,
) -> dict[str, Any]:
    ctype = body.content_type.strip().lower()
    if ctype not in VALID_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="نوع محتوای درس نامعتبر است.")
    try:
        media_url = validate_safe_url(body.media_url)
        att_url = validate_safe_url(body.attachment_url)
        checklist = normalize_checklist(body.checklist)
        quiz = normalize_quiz(body.quiz)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    async with _admin.async_session_factory() as session:
        course = await session.get(ParentSchoolCourse, course_id)
        if course is None:
            raise HTTPException(status_code=404, detail="دوره یافت نشد.")
        lesson = ParentSchoolLesson(
            course_id=course.id,
            title_fa=body.title_fa.strip(),
            summary_fa=(body.summary_fa or "").strip() or None,
            content_type=ctype,
            body_md=body.body_md,
            media_url=media_url,
            media_kind=body.media_kind,
            attachment_url=att_url,
            attachment_title_fa=(body.attachment_title_fa or "").strip() or None,
            checklist_json=checklist,
            quiz_json=quiz,
            duration_minutes=body.duration_minutes,
            sort_order=body.sort_order,
            is_preview=body.is_preview,
            is_published=body.is_published,
            created_at=now,
            updated_at=now,
        )
        session.add(lesson)
        await session.commit()
        await session.refresh(lesson)
        await log_admin_action(
            session,
            request,
            action="parent_school.lesson.create",
            target=f"parent_school_lesson:{lesson.id}",
            payload={"course_id": course.id, "content_type": ctype},
        )
        return {"lesson": serialize_lesson(lesson, include_answer_keys=True)}


@router.patch("/lessons/{lesson_id}")
async def update_admin_parent_school_lesson(
    lesson_id: str,
    request: Request,
    body: LessonUpdateBody,
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        lesson = await session.get(ParentSchoolLesson, lesson_id)
        if lesson is None:
            raise HTTPException(status_code=404, detail="درس یافت نشد.")
        fields = body.model_fields_set
        try:
            if "media_url" in fields:
                lesson.media_url = validate_safe_url(body.media_url)
            if "attachment_url" in fields:
                lesson.attachment_url = validate_safe_url(body.attachment_url)
            if "checklist" in fields and body.checklist is not None:
                lesson.checklist_json = normalize_checklist(body.checklist)
            if "quiz" in fields and body.quiz is not None:
                lesson.quiz_json = normalize_quiz(body.quiz)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if "title_fa" in fields and body.title_fa is not None:
            lesson.title_fa = body.title_fa.strip()
        if "summary_fa" in fields:
            lesson.summary_fa = (body.summary_fa or "").strip() or None
        if "content_type" in fields and body.content_type is not None:
            ctype = body.content_type.strip().lower()
            if ctype not in VALID_CONTENT_TYPES:
                raise HTTPException(status_code=400, detail="نوع محتوای درس نامعتبر است.")
            lesson.content_type = ctype
        if "body_md" in fields and body.body_md is not None:
            lesson.body_md = body.body_md
        if "media_kind" in fields:
            lesson.media_kind = body.media_kind
        if "attachment_title_fa" in fields:
            lesson.attachment_title_fa = (body.attachment_title_fa or "").strip() or None
        if "duration_minutes" in fields and body.duration_minutes is not None:
            lesson.duration_minutes = body.duration_minutes
        if "sort_order" in fields and body.sort_order is not None:
            lesson.sort_order = body.sort_order
        if "is_preview" in fields and body.is_preview is not None:
            lesson.is_preview = body.is_preview
        if "is_published" in fields and body.is_published is not None:
            lesson.is_published = body.is_published
        lesson.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(lesson)
        await log_admin_action(
            session,
            request,
            action="parent_school.lesson.update",
            target=f"parent_school_lesson:{lesson.id}",
            payload={"fields": sorted(fields)},
        )
        return {"lesson": serialize_lesson(lesson, include_answer_keys=True)}


@router.delete("/lessons/{lesson_id}")
async def delete_admin_parent_school_lesson(lesson_id: str, request: Request) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        lesson = await session.get(ParentSchoolLesson, lesson_id)
        if lesson is None:
            raise HTTPException(status_code=404, detail="درس یافت نشد.")
        cid = lesson.course_id
        await session.execute(
            delete(ParentSchoolProgress).where(ParentSchoolProgress.lesson_id == lesson.id)
        )
        await session.delete(lesson)
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="parent_school.lesson.delete",
            target=f"parent_school_lesson:{lesson_id}",
            payload={"course_id": cid},
        )
        return {"deleted": True, "id": lesson_id}


@router.post("/seed-samples")
async def admin_seed_sample_parent_courses(
    request: Request,
    actor: Any = Depends(_admin.require_admin),
) -> dict[str, Any]:
    actor_label = str(getattr(actor, "label", "admin") or "admin")
    async with _admin.async_session_factory() as session:
        res = await seed_sample_courses(session, actor=actor_label)
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="parent_school.seed_samples",
            target="parent_school:samples",
            payload=res,
        )
        return res


@router.post("/advisor/safety-test")
async def admin_test_parent_advisor_safety(body: SafetyTestBody) -> dict[str, Any]:
    return evaluate_parent_advisor_safety(body.question)
