"""Study planner service: weekly plans, tasks, exam targets & BKT-driven auto-generator (Phase 10 — T10.3).

Directly feeds real task counts and nearest upcoming exam countdowns into the
``today_plan`` dashboard widget (``services/widget_service.py``).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.curriculum import Book
from app.models.flashcards import FlashcardReview
from app.models.learning_sciences import BktSkillState
from app.models.phase5 import MistakeBankItem
from app.models.roles_hub import (
    STUDY_PLAN_STATUSES,
    STUDY_TASK_STATUSES,
    STUDY_TASK_TYPES,
    Assignment,
    AssignmentSubmission,
    ClassroomMember,
    StudyExamTarget,
    StudyPlan,
    StudyPlanTask,
)
from app.services.auth_billing_service import utc_iso


def _parse_iso_date(raw: str, *, field_name: str = "date") -> date:
    try:
        return date.fromisoformat(raw.strip()[:10])
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"فرمت تاریخ {field_name} باید YYYY-MM-DD باشد."
        ) from exc


def serialize_task(task: StudyPlanTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "plan_id": task.plan_id,
        "task_date": task.task_date,
        "title": task.title,
        "task_type": task.task_type,
        "book_id": task.book_id,
        "chapter_number": task.chapter_number,
        "duration_minutes": int(task.duration_minutes),
        "priority": int(task.priority),
        "status": task.status,
        "completed_at": utc_iso(task.completed_at),
        "sort_order": int(task.sort_order),
    }


def serialize_plan(
    plan: StudyPlan,
    *,
    tasks: list[StudyPlanTask] | None = None,
) -> dict[str, Any]:
    task_list = tasks or []
    done = sum(1 for t in task_list if t.status == "done")
    total_min = sum(int(t.duration_minutes) for t in task_list)
    done_min = sum(int(t.duration_minutes) for t in task_list if t.status == "done")
    return {
        "id": plan.id,
        "title": plan.title,
        "week_start_date": plan.week_start_date,
        "exam_date": plan.exam_date,
        "exam_title": plan.exam_title,
        "book_id": plan.book_id,
        "daily_target_minutes": int(plan.daily_target_minutes),
        "status": plan.status,
        "notes": plan.notes or "",
        "stats": {
            "total_tasks": len(task_list),
            "done_tasks": done,
            "completion_pct": round((done / len(task_list)) * 100.0, 1) if task_list else 0.0,
            "total_minutes": total_min,
            "done_minutes": done_min,
        },
        "tasks": [serialize_task(t) for t in task_list],
        "created_at": utc_iso(plan.created_at),
        "updated_at": utc_iso(plan.updated_at),
    }


def serialize_exam_target(row: StudyExamTarget, *, today: date | None = None) -> dict[str, Any]:
    ref = today or datetime.now(timezone.utc).date()
    try:
        dt = date.fromisoformat(row.exam_date)
        days_left = (dt - ref).days
    except Exception:
        days_left = 0
    return {
        "id": row.id,
        "title": row.title,
        "book_id": row.book_id,
        "exam_date": row.exam_date,
        "days_left": days_left,
        "target_score": row.target_score,
        "notes": row.notes or "",
        "created_at": utc_iso(row.created_at),
    }


async def list_plans(session: AsyncSession, *, user: User) -> list[dict[str, Any]]:
    plans = list(
        (
            await session.scalars(
                select(StudyPlan)
                .where(StudyPlan.user_id == user.id)
                .order_by(desc(StudyPlan.week_start_date), desc(StudyPlan.created_at))
                .limit(20)
            )
        ).all()
    )
    if not plans:
        return []
    plan_ids = [p.id for p in plans]
    tasks = list(
        (
            await session.scalars(
                select(StudyPlanTask)
                .where(StudyPlanTask.plan_id.in_(plan_ids), StudyPlanTask.user_id == user.id)
                .order_by(asc(StudyPlanTask.task_date), asc(StudyPlanTask.sort_order), asc(StudyPlanTask.created_at))
            )
        ).all()
    )
    by_plan: dict[str, list[StudyPlanTask]] = {}
    for t in tasks:
        by_plan.setdefault(t.plan_id, []).append(t)
    return [serialize_plan(p, tasks=by_plan.get(p.id, [])) for p in plans]


async def create_plan(
    session: AsyncSession,
    *,
    user: User,
    title: str,
    week_start_date: str | None = None,
    exam_date: str | None = None,
    exam_title: str | None = None,
    book_id: int | None = None,
    daily_target_minutes: int = 90,
    notes: str = "",
) -> dict[str, Any]:
    start = _parse_iso_date(week_start_date, field_name="week_start_date") if week_start_date else datetime.now(timezone.utc).date()
    ex_dt = _parse_iso_date(exam_date, field_name="exam_date").isoformat() if exam_date else None
    clean_title = title.strip() or f"برنامهٔ هفتگی از {start.isoformat()}"
    plan = StudyPlan(
        user_id=user.id,
        title=clean_title[:200],
        week_start_date=start.isoformat(),
        exam_date=ex_dt,
        exam_title=exam_title.strip()[:200] if exam_title else None,
        book_id=book_id,
        daily_target_minutes=max(15, min(600, int(daily_target_minutes))),
        notes=notes.strip(),
    )
    session.add(plan)
    await session.flush()
    return serialize_plan(plan, tasks=[])


async def generate_weekly_plan(
    session: AsyncSession,
    *,
    user: User,
    week_start_date: str | None = None,
    daily_target_minutes: int = 90,
    book_id: int | None = None,
    exam_date: str | None = None,
    exam_title: str | None = None,
) -> dict[str, Any]:
    """Generate a deterministic 7-day study plan grounded in REAL student evidence."""
    now = datetime.now(timezone.utc)
    start = _parse_iso_date(week_start_date, field_name="week_start_date") if week_start_date else now.date()
    ex_dt_str = _parse_iso_date(exam_date, field_name="exam_date").isoformat() if exam_date else None
    target_min = max(30, min(480, int(daily_target_minutes)))

    # 1) Pull real signals from DB
    due_fc = int(
        await session.scalar(
            select(func.count(FlashcardReview.id)).where(
                FlashcardReview.user_id == user.id,
                FlashcardReview.next_review_at <= now,
            )
        )
        or 0
    )
    unresolved_mistakes = int(
        await session.scalar(
            select(func.count(MistakeBankItem.id)).where(
                MistakeBankItem.user_id == user.id,
                MistakeBankItem.status == "unresolved",
            )
        )
        or 0
    )
    weak_bkt_stmt = (
        select(BktSkillState, Book.title)
        .outerjoin(Book, Book.id == BktSkillState.book_id)
        .where(BktSkillState.user_id == user.id)
        .order_by(asc(BktSkillState.p_know))
        .limit(7)
    )
    if book_id is not None:
        weak_bkt_stmt = weak_bkt_stmt.where(BktSkillState.book_id == book_id)
    weak_bkt = (await session.execute(weak_bkt_stmt)).all()

    # Pending classroom assignments
    room_ids = list(
        (
            await session.scalars(
                select(ClassroomMember.classroom_id).where(
                    ClassroomMember.user_id == user.id,
                    ClassroomMember.status == "active",
                )
            )
        ).all()
    )
    pending_asgns: list[Assignment] = []
    if room_ids:
        submitted_ids = set(
            (
                await session.scalars(
                    select(AssignmentSubmission.assignment_id).where(
                        AssignmentSubmission.student_id == user.id
                    )
                )
            ).all()
        )
        all_asgns = list(
            (
                await session.scalars(
                    select(Assignment)
                    .where(Assignment.classroom_id.in_(room_ids), Assignment.status == "published")
                    .order_by(asc(Assignment.due_at))
                    .limit(7)
                )
            ).all()
        )
        pending_asgns = [a for a in all_asgns if a.id not in submitted_ids]

    # Nearest exam target if not supplied
    if ex_dt_str is None:
        nearest = await session.scalar(
            select(StudyExamTarget)
            .where(
                StudyExamTarget.user_id == user.id,
                StudyExamTarget.exam_date >= start.isoformat(),
            )
            .order_by(asc(StudyExamTarget.exam_date))
            .limit(1)
        )
        if nearest is not None:
            ex_dt_str = nearest.exam_date
            exam_title = exam_title or nearest.title

    plan_title = (
        f"برنامهٔ هوشمند آمادگی «{exam_title}»"
        if exam_title
        else f"برنامهٔ هوشمند هفتگی ({start.isoformat()})"
    )
    plan = StudyPlan(
        user_id=user.id,
        title=plan_title[:200],
        week_start_date=start.isoformat(),
        exam_date=ex_dt_str,
        exam_title=exam_title,
        book_id=book_id,
        daily_target_minutes=target_min,
        notes=(
            f"ساخته‌شده بر اساس داده‌های واقعی: {due_fc} فلش‌کارت سررسید، "
            f"{unresolved_mistakes} اشتباه حل‌نشده، {len(weak_bkt)} مهارت BKT و "
            f"{len(pending_asgns)} تکلیف کلاسی."
        ),
    )
    session.add(plan)
    await session.flush()

    created_tasks: list[StudyPlanTask] = []
    fc_min = max(15, min(30, target_min // 4))
    core_min = max(25, min(60, target_min - fc_min))

    for day_offset in range(7):
        day_iso = (start + timedelta(days=day_offset)).isoformat()
        order = 0

        # Daily spaced repetition slot (FSRS/SM-2)
        fc_title = (
            f"مرور {due_fc} فلش‌کارت سررسید"
            if (day_offset == 0 and due_fc > 0)
            else "مرور روزانهٔ فلش‌کارت‌های فعال (FSRS)"
        )
        t_fc = StudyPlanTask(
            plan_id=plan.id,
            user_id=user.id,
            task_date=day_iso,
            title=fc_title,
            task_type="flashcards",
            book_id=book_id,
            duration_minutes=fc_min,
            priority=1 if (day_offset == 0 and due_fc > 0) else 2,
            sort_order=order,
        )
        order += 1
        session.add(t_fc)
        created_tasks.append(t_fc)

        # Core topic from weakest BKT or pending assignment or exam review
        if day_offset < len(pending_asgns):
            asgn = pending_asgns[day_offset]
            t_core = StudyPlanTask(
                plan_id=plan.id,
                user_id=user.id,
                task_date=day_iso,
                title=f"انجام تکلیف کلاسی: {asgn.title}"[:240],
                task_type="assignment",
                book_id=asgn.book_id,
                chapter_number=asgn.chapter_number,
                duration_minutes=core_min,
                priority=1,
                sort_order=order,
            )
            order += 1
            session.add(t_core)
            created_tasks.append(t_core)
        elif weak_bkt and day_offset < 6:
            st, b_title = weak_bkt[day_offset % len(weak_bkt)]
            ch_num = None
            if st.skill_key.startswith("chapter:"):
                raw_ch = st.skill_key.split(":", 1)[1]
                if raw_ch.isdigit():
                    ch_num = int(raw_ch)
            pct = round(float(st.p_know) * 100)
            t_core = StudyPlanTask(
                plan_id=plan.id,
                user_id=user.id,
                task_date=day_iso,
                title=f"تقویت {st.skill_key} — {b_title or 'کتاب درسی'} (تسلط BKT: {pct}٪)"[:240],
                task_type="deep_solve" if pct < 50 else "read",
                book_id=st.book_id,
                chapter_number=ch_num,
                duration_minutes=core_min,
                priority=1 if pct < 50 else 2,
                sort_order=order,
            )
            order += 1
            session.add(t_core)
            created_tasks.append(t_core)
        elif day_offset == 6:
            t_exam = StudyPlanTask(
                plan_id=plan.id,
                user_id=user.id,
                task_date=day_iso,
                title=(
                    f"آزمون جامع شبیه‌ساز برای «{exam_title}»"
                    if exam_title
                    else "آزمون جامع پایان هفته (تستی + تشریحی)"
                )[:240],
                task_type="exam",
                book_id=book_id,
                duration_minutes=max(30, core_min),
                priority=1,
                sort_order=order,
            )
            order += 1
            session.add(t_exam)
            created_tasks.append(t_exam)
        else:
            t_read = StudyPlanTask(
                plan_id=plan.id,
                user_id=user.id,
                task_date=day_iso,
                title="مطالعهٔ عمیق یک درس و حل ۲ نمونه سؤال تشریحی",
                task_type="read",
                book_id=book_id,
                duration_minutes=core_min,
                priority=2,
                sort_order=order,
            )
            order += 1
            session.add(t_read)
            created_tasks.append(t_read)

        # Mistake bank review on day 1 & day 4 if unresolved mistakes exist
        if unresolved_mistakes > 0 and day_offset in (1, 4):
            t_m = StudyPlanTask(
                plan_id=plan.id,
                user_id=user.id,
                task_date=day_iso,
                title=f"مرور ۵ اشتباه از بانک اشتباهات ({unresolved_mistakes} مورد باز)",
                task_type="mistakes",
                book_id=book_id,
                duration_minutes=20,
                priority=1,
                sort_order=order,
            )
            session.add(t_m)
            created_tasks.append(t_m)

    await session.flush()
    return serialize_plan(plan, tasks=created_tasks)


async def delete_plan(session: AsyncSession, *, user: User, plan_id: str) -> bool:
    plan = await session.scalar(
        select(StudyPlan).where(StudyPlan.id == plan_id, StudyPlan.user_id == user.id)
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="برنامهٔ مطالعه یافت نشد.")
    await session.delete(plan)
    await session.flush()
    return True


async def add_task(
    session: AsyncSession,
    *,
    user: User,
    plan_id: str,
    task_date: str,
    title: str,
    task_type: str = "read",
    book_id: int | None = None,
    chapter_number: int | None = None,
    duration_minutes: int = 30,
    priority: int = 2,
) -> dict[str, Any]:
    plan = await session.scalar(
        select(StudyPlan).where(StudyPlan.id == plan_id, StudyPlan.user_id == user.id)
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="برنامهٔ مطالعه یافت نشد.")
    day = _parse_iso_date(task_date, field_name="task_date").isoformat()
    safe_type = task_type if task_type in STUDY_TASK_TYPES else "custom"
    clean = title.strip()
    if not clean:
        raise HTTPException(status_code=422, detail="عنوان فعالیت الزامی است.")
    task = StudyPlanTask(
        plan_id=plan.id,
        user_id=user.id,
        task_date=day,
        title=clean[:240],
        task_type=safe_type,
        book_id=book_id,
        chapter_number=chapter_number,
        duration_minutes=max(5, min(360, int(duration_minutes))),
        priority=max(1, min(3, int(priority))),
    )
    session.add(task)
    await session.flush()
    return serialize_task(task)


async def update_task(
    session: AsyncSession,
    *,
    user: User,
    task_id: str,
    patch: dict[str, Any],
) -> dict[str, Any]:
    task = await session.scalar(
        select(StudyPlanTask).where(StudyPlanTask.id == task_id, StudyPlanTask.user_id == user.id)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="فعالیت مورد نظر یافت نشد.")
    if "title" in patch and patch["title"] is not None:
        clean = str(patch["title"]).strip()
        if not clean:
            raise HTTPException(status_code=422, detail="عنوان فعالیت نمی‌تواند خالی باشد.")
        task.title = clean[:240]
    if "status" in patch and patch["status"] is not None:
        st = str(patch["status"])
        if st not in STUDY_TASK_STATUSES:
            raise HTTPException(status_code=422, detail="وضعیت فعالیت نامعتبر است.")
        task.status = st
        task.completed_at = datetime.now(timezone.utc) if st == "done" else None
    if "duration_minutes" in patch and patch["duration_minutes"] is not None:
        task.duration_minutes = max(5, min(360, int(patch["duration_minutes"])))
    if "task_date" in patch and patch["task_date"] is not None:
        task.task_date = _parse_iso_date(str(patch["task_date"]), field_name="task_date").isoformat()
    if "priority" in patch and patch["priority"] is not None:
        task.priority = max(1, min(3, int(patch["priority"])))
    await session.flush()
    return serialize_task(task)


async def delete_task(session: AsyncSession, *, user: User, task_id: str) -> bool:
    task = await session.scalar(
        select(StudyPlanTask).where(StudyPlanTask.id == task_id, StudyPlanTask.user_id == user.id)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="فعالیت مورد نظر یافت نشد.")
    await session.delete(task)
    await session.flush()
    return True


async def list_exam_targets(session: AsyncSession, *, user: User) -> list[dict[str, Any]]:
    today = datetime.now(timezone.utc).date()
    rows = list(
        (
            await session.scalars(
                select(StudyExamTarget)
                .where(StudyExamTarget.user_id == user.id)
                .order_by(asc(StudyExamTarget.exam_date))
                .limit(30)
            )
        ).all()
    )
    return [serialize_exam_target(r, today=today) for r in rows]


async def create_exam_target(
    session: AsyncSession,
    *,
    user: User,
    title: str,
    exam_date: str,
    book_id: int | None = None,
    target_score: float | None = None,
    notes: str = "",
) -> dict[str, Any]:
    dt = _parse_iso_date(exam_date, field_name="exam_date").isoformat()
    clean = title.strip()
    if not clean:
        raise HTTPException(status_code=422, detail="عنوان امتحان الزامی است.")
    row = StudyExamTarget(
        user_id=user.id,
        title=clean[:200],
        book_id=book_id,
        exam_date=dt,
        target_score=target_score,
        notes=notes.strip(),
    )
    session.add(row)
    await session.flush()
    return serialize_exam_target(row)


async def delete_exam_target(session: AsyncSession, *, user: User, target_id: str) -> bool:
    row = await session.scalar(
        select(StudyExamTarget).where(
            StudyExamTarget.id == target_id, StudyExamTarget.user_id == user.id
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="هدف امتحانی یافت نشد.")
    await session.delete(row)
    await session.flush()
    return True


async def today_summary_for_user(session: AsyncSession, *, user_id: str) -> dict[str, Any]:
    """Compact summary used by ``/api/v1/planner/today`` and the ``today_plan`` widget."""
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    tasks = list(
        (
            await session.scalars(
                select(StudyPlanTask)
                .where(StudyPlanTask.user_id == user_id, StudyPlanTask.task_date == today_iso)
                .order_by(asc(StudyPlanTask.sort_order))
            )
        ).all()
    )
    next_exam = await session.scalar(
        select(StudyExamTarget)
        .where(StudyExamTarget.user_id == user_id, StudyExamTarget.exam_date >= today_iso)
        .order_by(asc(StudyExamTarget.exam_date))
        .limit(1)
    )
    done = sum(1 for t in tasks if t.status == "done")
    pending = sum(1 for t in tasks if t.status in ("pending", "in_progress"))
    return {
        "date": today_iso,
        "planned_tasks_total": len(tasks),
        "planned_tasks_done": done,
        "planned_tasks_pending": pending,
        "planned_minutes_today": sum(int(t.duration_minutes) for t in tasks),
        "tasks": [serialize_task(t) for t in tasks],
        "next_exam": serialize_exam_target(next_exam, today=today) if next_exam else None,
    }


__all__ = [
    "STUDY_PLAN_STATUSES",
    "list_plans",
    "create_plan",
    "generate_weekly_plan",
    "delete_plan",
    "add_task",
    "update_task",
    "delete_task",
    "list_exam_targets",
    "create_exam_target",
    "delete_exam_target",
    "today_summary_for_user",
]
