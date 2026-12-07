"""Guardian-facing Parent School learning & Parent Advisor API (Phase 12 — T12.3)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_guardian
from app.db.session import get_session
from app.models.auth import User
from app.models.parent_school import (
    ParentSchoolCourse,
    ParentSchoolLesson,
    ParentSchoolProgress,
)
from app.models.roles_hub import ParentStudentLink
from app.services.parent_school_service import (
    DEFAULT_SAFETY_DISCLAIMER_FA,
    ask_parent_advisor,
    can_user_access_course,
    seed_sample_courses,
    serialize_course,
    serialize_lesson,
)

router = APIRouter(prefix="/api/v1/parent/school", tags=["parent-school"])


class LessonProgressBody(BaseModel):
    status: str | None = Field(default=None, pattern="^(not_started|in_progress|completed)$")
    checked_items: list[str] | None = None
    time_spent_delta_seconds: int = Field(default=0, ge=0, le=14_400)
    reflection_note: str | None = Field(default=None, max_length=2000)


class LessonQuizSubmitBody(BaseModel):
    answers: dict[str, int] = Field(default_factory=dict)
    mark_complete_if_passed: bool = True


class ParentAdvisorAskBody(BaseModel):
    question: str = Field(min_length=3, max_length=1500)
    student_id: str | None = Field(default=None, max_length=64)
    course_id: str | None = Field(default=None, max_length=64)
    lesson_id: str | None = Field(default=None, max_length=64)


async def _linked_children_grades(session: AsyncSession, guardian_id: str) -> set[int]:
    rows = (
        await session.execute(
            select(User.grade_level)
            .join(ParentStudentLink, ParentStudentLink.student_id == User.id)
            .where(
                ParentStudentLink.guardian_id == guardian_id,
                ParentStudentLink.status == "active",
            )
        )
    ).all()
    return {int(g) for (g,) in rows if g is not None}


@router.get("/courses")
async def list_parent_school_courses(
    response: Response,
    age_group: str | None = Query(default=None, max_length=40),
    category: str | None = Query(default=None, max_length=48),
    grade: int | None = Query(default=None, ge=1, le=12),
    search: str | None = Query(default=None, max_length=120),
    auto_seed: bool = Query(default=True),
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    total_any = int(
        await session.scalar(select(func.count(ParentSchoolCourse.id))) or 0
    )
    if total_any == 0 and auto_seed:
        await seed_sample_courses(session, actor="auto_seed")
        await session.commit()

    stmt = select(ParentSchoolCourse).where(ParentSchoolCourse.status == "published")
    if age_group and age_group.strip() != "all":
        ag = age_group.strip().lower()
        stmt = stmt.where(ParentSchoolCourse.age_group.in_([ag, "all"]))
    if category:
        stmt = stmt.where(ParentSchoolCourse.category == category.strip().lower())
    if grade is not None:
        stmt = stmt.where(
            ParentSchoolCourse.min_grade <= grade,
            ParentSchoolCourse.max_grade >= grade,
        )
    courses = list(
        (
            await session.scalars(
                stmt.order_by(
                    ParentSchoolCourse.is_featured.desc(),
                    ParentSchoolCourse.sort_order.asc(),
                    ParentSchoolCourse.created_at.desc(),
                )
            )
        ).all()
    )
    if search and search.strip():
        needle = search.strip().lower()
        courses = [
            c
            for c in courses
            if needle in (c.title_fa or "").lower()
            or needle in (c.subtitle_fa or "").lower()
            or needle in (c.description_md or "").lower()
        ]

    course_ids = [c.id for c in courses]
    lesson_counts: dict[str, int] = {}
    completed_counts: dict[str, int] = {}
    if course_ids:
        lc_rows = (
            await session.execute(
                select(ParentSchoolLesson.course_id, func.count(ParentSchoolLesson.id))
                .where(
                    ParentSchoolLesson.course_id.in_(course_ids),
                    ParentSchoolLesson.is_published.is_(True),
                )
                .group_by(ParentSchoolLesson.course_id)
            )
        ).all()
        lesson_counts = {str(cid): int(cnt or 0) for cid, cnt in lc_rows}

        cc_rows = (
            await session.execute(
                select(ParentSchoolProgress.course_id, func.count(ParentSchoolProgress.id))
                .join(
                    ParentSchoolLesson,
                    ParentSchoolLesson.id == ParentSchoolProgress.lesson_id,
                )
                .where(
                    ParentSchoolProgress.user_id == guardian.id,
                    ParentSchoolProgress.course_id.in_(course_ids),
                    ParentSchoolProgress.status == "completed",
                    ParentSchoolLesson.is_published.is_(True),
                )
                .group_by(ParentSchoolProgress.course_id)
            )
        ).all()
        completed_counts = {str(cid): int(cnt or 0) for cid, cnt in cc_rows}

    child_grades = await _linked_children_grades(session, guardian.id)
    items = []
    for c in courses:
        has_access, reason = can_user_access_course(c, guardian)
        recommended = any(c.min_grade <= g <= c.max_grade for g in child_grades)
        items.append(
            serialize_course(
                c,
                lesson_count=lesson_counts.get(c.id, 0),
                completed_lessons=completed_counts.get(c.id, 0),
                has_access=has_access,
                access_reason_fa=reason,
                recommended_for_child=recommended,
            )
        )

    return {
        "total": len(items),
        "plan_code": guardian.plan_code,
        "disclaimer_fa": DEFAULT_SAFETY_DISCLAIMER_FA,
        "items": items,
    }


@router.get("/courses/{course_id}")
async def get_parent_school_course(
    course_id: str,
    response: Response,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    course = await session.get(ParentSchoolCourse, course_id)
    if course is None or course.status != "published":
        raise HTTPException(status_code=404, detail="دوره مورد نظر یافت نشد یا هنوز منتشر نشده است.")

    lessons = list(
        (
            await session.scalars(
                select(ParentSchoolLesson)
                .where(
                    ParentSchoolLesson.course_id == course.id,
                    ParentSchoolLesson.is_published.is_(True),
                )
                .order_by(ParentSchoolLesson.sort_order.asc(), ParentSchoolLesson.created_at.asc())
            )
        ).all()
    )
    prog_rows = list(
        (
            await session.scalars(
                select(ParentSchoolProgress).where(
                    ParentSchoolProgress.user_id == guardian.id,
                    ParentSchoolProgress.course_id == course.id,
                )
            )
        ).all()
    )
    prog_by_lesson = {p.lesson_id: p for p in prog_rows}
    completed = sum(
        1
        for ls in lessons
        if prog_by_lesson.get(ls.id) is not None and prog_by_lesson[ls.id].status == "completed"
    )
    has_access, reason = can_user_access_course(course, guardian)
    return {
        "course": serialize_course(
            course,
            lesson_count=len(lessons),
            completed_lessons=completed,
            has_access=has_access,
            access_reason_fa=reason,
        ),
        "lessons": [
            serialize_lesson(
                ls,
                include_answer_keys=False,
                locked=not has_access,
                progress=prog_by_lesson.get(ls.id),
            )
            for ls in lessons
        ],
    }


async def _load_accessible_lesson(
    session: AsyncSession,
    *,
    lesson_id: str,
    guardian: User,
    allow_preview: bool,
) -> tuple[ParentSchoolCourse, ParentSchoolLesson]:
    lesson = await session.get(ParentSchoolLesson, lesson_id)
    if lesson is None or not lesson.is_published:
        raise HTTPException(status_code=404, detail="درس مورد نظر یافت نشد.")
    course = await session.get(ParentSchoolCourse, lesson.course_id)
    if course is None or course.status != "published":
        raise HTTPException(status_code=404, detail="دورهٔ مرتبط منتشر نشده است.")
    has_access, reason = can_user_access_course(course, guardian)
    if not has_access and not (allow_preview and lesson.is_preview):
        raise HTTPException(
            status_code=403,
            detail=reason or "برای دسترسی به این درس، ارتقای بستهٔ اشتراک لازم است.",
        )
    return course, lesson


@router.get("/lessons/{lesson_id}")
async def get_parent_school_lesson(
    lesson_id: str,
    response: Response,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    _, lesson = await _load_accessible_lesson(
        session, lesson_id=lesson_id, guardian=guardian, allow_preview=True
    )
    prog = await session.scalar(
        select(ParentSchoolProgress).where(
            ParentSchoolProgress.user_id == guardian.id,
            ParentSchoolProgress.lesson_id == lesson.id,
        )
    )
    return {"lesson": serialize_lesson(lesson, include_answer_keys=False, locked=False, progress=prog)}


@router.put("/lessons/{lesson_id}/progress")
async def update_parent_school_lesson_progress(
    lesson_id: str,
    body: LessonProgressBody,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    course, lesson = await _load_accessible_lesson(
        session, lesson_id=lesson_id, guardian=guardian, allow_preview=True
    )
    now = datetime.now(timezone.utc)
    prog = await session.scalar(
        select(ParentSchoolProgress).where(
            ParentSchoolProgress.user_id == guardian.id,
            ParentSchoolProgress.lesson_id == lesson.id,
        )
    )
    if prog is None:
        prog = ParentSchoolProgress(
            user_id=guardian.id,
            course_id=course.id,
            lesson_id=lesson.id,
            status="in_progress",
            checked_items_json=[],
            quiz_answers_json={},
            time_spent_seconds=0,
            created_at=now,
            updated_at=now,
        )
        session.add(prog)

    if body.checked_items is not None:
        valid_ids = {str(it.get("id")) for it in (lesson.checklist_json or []) if it.get("id")}
        prog.checked_items_json = [
            cid for cid in dict.fromkeys(body.checked_items) if not valid_ids or cid in valid_ids
        ]
    if body.time_spent_delta_seconds > 0:
        prog.time_spent_seconds = int(prog.time_spent_seconds or 0) + body.time_spent_delta_seconds
    if "reflection_note" in body.model_fields_set:
        prog.reflection_note = (body.reflection_note or "").strip() or None
    if body.status is not None:
        prog.status = body.status
        if body.status == "completed" and prog.completed_at is None:
            prog.completed_at = now
        elif body.status != "completed":
            prog.completed_at = None
    prog.updated_at = now
    await session.commit()
    await session.refresh(prog)

    total_lessons = int(
        await session.scalar(
            select(func.count(ParentSchoolLesson.id)).where(
                ParentSchoolLesson.course_id == course.id,
                ParentSchoolLesson.is_published.is_(True),
            )
        )
        or 0
    )
    completed_lessons = int(
        await session.scalar(
            select(func.count(ParentSchoolProgress.id))
            .join(ParentSchoolLesson, ParentSchoolLesson.id == ParentSchoolProgress.lesson_id)
            .where(
                ParentSchoolProgress.user_id == guardian.id,
                ParentSchoolProgress.course_id == course.id,
                ParentSchoolProgress.status == "completed",
                ParentSchoolLesson.is_published.is_(True),
            )
        )
        or 0
    )
    return {
        "lesson": serialize_lesson(lesson, include_answer_keys=False, locked=False, progress=prog),
        "course_progress": {
            "course_id": course.id,
            "lesson_count": total_lessons,
            "completed_lessons": completed_lessons,
            "progress_pct": round((completed_lessons / total_lessons) * 100.0, 1)
            if total_lessons > 0
            else 0.0,
            "is_completed": total_lessons > 0 and completed_lessons >= total_lessons,
        },
    }


@router.post("/lessons/{lesson_id}/quiz")
async def submit_parent_school_lesson_quiz(
    lesson_id: str,
    body: LessonQuizSubmitBody,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    course, lesson = await _load_accessible_lesson(
        session, lesson_id=lesson_id, guardian=guardian, allow_preview=True
    )
    questions = list(lesson.quiz_json or [])
    if not questions:
        raise HTTPException(status_code=400, detail="این درس آزمون کوتاه ندارد.")

    correct_count = 0
    feedback: list[dict[str, Any]] = []
    sanitized_answers: dict[str, int] = {}
    for q in questions:
        qid = str(q.get("id") or "")
        correct_idx = int(q.get("correct_index", 0) or 0)
        chosen = body.answers.get(qid)
        is_correct = chosen is not None and int(chosen) == correct_idx
        if chosen is not None:
            sanitized_answers[qid] = int(chosen)
        if is_correct:
            correct_count += 1
        feedback.append(
            {
                "id": qid,
                "chosen_index": chosen,
                "correct_index": correct_idx,
                "is_correct": is_correct,
                "explanation_fa": q.get("explanation_fa") or "",
            }
        )

    score_pct = round((correct_count / len(questions)) * 100.0, 1)
    passed = score_pct >= 60.0
    now = datetime.now(timezone.utc)
    prog = await session.scalar(
        select(ParentSchoolProgress).where(
            ParentSchoolProgress.user_id == guardian.id,
            ParentSchoolProgress.lesson_id == lesson.id,
        )
    )
    if prog is None:
        prog = ParentSchoolProgress(
            user_id=guardian.id,
            course_id=course.id,
            lesson_id=lesson.id,
            status="in_progress",
            checked_items_json=[],
            quiz_answers_json=sanitized_answers,
            quiz_score_pct=score_pct,
            quiz_attempts=1,
            created_at=now,
            updated_at=now,
        )
        session.add(prog)
    else:
        prog.quiz_answers_json = sanitized_answers
        prog.quiz_score_pct = score_pct
        prog.quiz_attempts = int(prog.quiz_attempts or 0) + 1
        prog.updated_at = now

    if passed and body.mark_complete_if_passed:
        prog.status = "completed"
        if prog.completed_at is None:
            prog.completed_at = now

    await session.commit()
    await session.refresh(prog)
    return {
        "score_pct": score_pct,
        "correct_count": correct_count,
        "total_questions": len(questions),
        "passed": passed,
        "status": prog.status,
        "attempts": prog.quiz_attempts,
        "feedback": feedback,
    }


@router.get("/progress/summary")
async def get_parent_school_progress_summary(
    response: Response,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    courses = list(
        (
            await session.scalars(
                select(ParentSchoolCourse).where(ParentSchoolCourse.status == "published")
            )
        ).all()
    )
    prog_rows = list(
        (
            await session.scalars(
                select(ParentSchoolProgress).where(ParentSchoolProgress.user_id == guardian.id)
            )
        ).all()
    )
    total_seconds = sum(int(p.time_spent_seconds or 0) for p in prog_rows)
    completed_lessons_rows = [p for p in prog_rows if p.status == "completed"]
    quiz_scores = [float(p.quiz_score_pct) for p in prog_rows if p.quiz_score_pct is not None]

    lc_rows = (
        await session.execute(
            select(ParentSchoolLesson.course_id, func.count(ParentSchoolLesson.id))
            .where(ParentSchoolLesson.is_published.is_(True))
            .group_by(ParentSchoolLesson.course_id)
        )
    ).all()
    lesson_counts = {str(cid): int(cnt or 0) for cid, cnt in lc_rows}

    comp_by_course: dict[str, int] = {}
    started_courses: set[str] = set()
    for p in prog_rows:
        started_courses.add(p.course_id)
        if p.status == "completed":
            comp_by_course[p.course_id] = comp_by_course.get(p.course_id, 0) + 1

    completed_courses: list[dict[str, str]] = []
    for c in courses:
        total_ls = lesson_counts.get(c.id, 0)
        if total_ls > 0 and comp_by_course.get(c.id, 0) >= total_ls:
            completed_courses.append({"course_id": c.id, "title_fa": c.title_fa})

    return {
        "courses_published": len(courses),
        "courses_started": len(started_courses),
        "courses_completed": len(completed_courses),
        "completed_courses": completed_courses,
        "lessons_completed": len(completed_lessons_rows),
        "total_study_minutes": round(total_seconds / 60.0, 1),
        "avg_quiz_score_pct": round(sum(quiz_scores) / len(quiz_scores), 1)
        if quiz_scores
        else None,
    }


@router.post("/advisor/ask")
async def parent_school_advisor_ask(
    body: ParentAdvisorAskBody,
    guardian: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        result = await ask_parent_advisor(
            session,
            guardian=guardian,
            question=body.question,
            student_id=body.student_id,
            course_id=body.course_id,
            lesson_id=body.lesson_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return result
