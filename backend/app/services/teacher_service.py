"""Teacher portal service: classrooms, join codes, assignments, grading & collective reports (Phase 10 — T10.1).

All queries enforce strict owner/member isolation so a teacher can NEVER read, edit,
grade, or report on another teacher's classroom or students, and a student can NEVER
view or submit to a classroom they are not an active member of.
"""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.curriculum import Book
from app.models.exam import ExamSession, ExamStatus
from app.models.learning_sciences import BktSkillState
from app.models.roles_hub import (
    ASSIGNMENT_STATUSES,
    ASSIGNMENT_TYPES,
    Assignment,
    AssignmentSubmission,
    Classroom,
    ClassroomMember,
)
from app.services.auth_billing_service import utc_iso
from app.services.notification_service import dispatch_notification

_JOIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _mask_phone(phone: str | None) -> str | None:
    if not phone or len(phone) < 7:
        return phone
    return f"{phone[:4]}***{phone[-4:]}"


async def _generate_unique_join_code(session: AsyncSession) -> str:
    for _ in range(20):
        code = "DR-" + "".join(secrets.choice(_JOIN_ALPHABET) for _ in range(6))
        exists = await session.scalar(select(Classroom.id).where(Classroom.join_code == code))
        if exists is None:
            return code
    raise RuntimeError("Could not allocate unique classroom join code")


def _serialize_classroom(
    room: Classroom,
    *,
    member_count: int = 0,
    assignment_count: int = 0,
    book_title: str | None = None,
    teacher_name: str | None = None,
    include_join_code: bool = True,
) -> dict[str, Any]:
    return {
        "id": room.id,
        "teacher_id": room.teacher_id,
        "teacher_name": teacher_name,
        "title": room.title,
        "description": room.description or "",
        "subject_title": room.subject_title,
        "grade_number": room.grade_number,
        "major_code": room.major_code,
        "book_id": room.book_id,
        "book_title": book_title,
        "join_code": room.join_code if include_join_code else None,
        "is_active": bool(room.is_active),
        "is_archived": bool(room.is_archived),
        "max_members": int(room.max_members),
        "member_count": int(member_count),
        "assignment_count": int(assignment_count),
        "created_at": utc_iso(room.created_at),
        "updated_at": utc_iso(room.updated_at),
    }


def _serialize_assignment(
    asgn: Assignment,
    *,
    submission_count: int = 0,
    graded_count: int = 0,
    my_submission: AssignmentSubmission | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": asgn.id,
        "classroom_id": asgn.classroom_id,
        "teacher_id": asgn.teacher_id,
        "title": asgn.title,
        "instructions_md": asgn.instructions_md or "",
        "assignment_type": asgn.assignment_type,
        "book_id": asgn.book_id,
        "chapter_number": asgn.chapter_number,
        "max_score": float(asgn.max_score),
        "due_at": utc_iso(asgn.due_at),
        "exam_config": asgn.exam_config_json,
        "status": asgn.status,
        "submission_count": int(submission_count),
        "graded_count": int(graded_count),
        "created_at": utc_iso(asgn.created_at),
        "updated_at": utc_iso(asgn.updated_at),
    }
    if my_submission is not None:
        data["my_submission"] = _serialize_submission(my_submission)
    return data


def _serialize_submission(
    sub: AssignmentSubmission,
    *,
    student_name: str | None = None,
    student_phone_masked: str | None = None,
) -> dict[str, Any]:
    return {
        "id": sub.id,
        "assignment_id": sub.assignment_id,
        "student_id": sub.student_id,
        "student_name": student_name,
        "student_phone_masked": student_phone_masked,
        "exam_session_id": sub.exam_session_id,
        "content_md": sub.content_md or "",
        "answers": sub.answers_json,
        "status": sub.status,
        "score": float(sub.score) if sub.score is not None else None,
        "feedback_fa": sub.feedback_fa,
        "graded_by_id": sub.graded_by_id,
        "submitted_at": utc_iso(sub.submitted_at),
        "graded_at": utc_iso(sub.graded_at),
    }


async def _require_owned_classroom(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
) -> Classroom:
    room = await session.get(Classroom, classroom_id)
    if room is None:
        raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد.")
    is_admin = (teacher.role or "").lower() in {"admin", "super_admin"}
    if room.teacher_id != teacher.id and not is_admin:
        # Return 404 to avoid disclosing whether another teacher's classroom ID exists.
        raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد.")
    return room


async def _require_active_member(
    session: AsyncSession,
    *,
    classroom_id: str,
    student: User,
) -> tuple[Classroom, ClassroomMember]:
    room = await session.get(Classroom, classroom_id)
    if room is None or room.is_archived:
        raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد.")
    member = await session.scalar(
        select(ClassroomMember).where(
            ClassroomMember.classroom_id == classroom_id,
            ClassroomMember.user_id == student.id,
            ClassroomMember.status == "active",
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد.")
    return room, member


# ---------------------------------------------------------------------------
# Teacher Classroom CRUD
# ---------------------------------------------------------------------------


async def create_classroom(
    session: AsyncSession,
    *,
    teacher: User,
    title: str,
    description: str = "",
    subject_title: str | None = None,
    grade_number: int | None = None,
    major_code: str | None = None,
    book_id: int | None = None,
    max_members: int = 100,
) -> dict[str, Any]:
    clean_title = title.strip()
    if not clean_title:
        raise HTTPException(status_code=422, detail="عنوان کلاس نمی‌تواند خالی باشد.")
    book_title: str | None = None
    if book_id is not None:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="کتاب انتخاب‌شده یافت نشد.")
        book_title = book.title

    room = Classroom(
        teacher_id=teacher.id,
        title=clean_title[:200],
        description=description.strip(),
        subject_title=subject_title.strip()[:120] if subject_title else None,
        grade_number=grade_number,
        major_code=major_code.strip()[:40] if major_code else None,
        book_id=book_id,
        join_code=await _generate_unique_join_code(session),
        max_members=max(1, min(500, int(max_members))),
    )
    session.add(room)
    await session.flush()
    return _serialize_classroom(
        room,
        book_title=book_title,
        teacher_name=teacher.full_name,
    )


async def list_teacher_classrooms(
    session: AsyncSession,
    *,
    teacher: User,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    stmt = select(Classroom).where(Classroom.teacher_id == teacher.id)
    if not include_archived:
        stmt = stmt.where(Classroom.is_archived.is_(False))
    rooms = list((await session.scalars(stmt.order_by(desc(Classroom.created_at)))).all())
    if not rooms:
        return []
    room_ids = [r.id for r in rooms]
    mem_counts = dict(
        (
            await session.execute(
                select(ClassroomMember.classroom_id, func.count(ClassroomMember.id))
                .where(
                    ClassroomMember.classroom_id.in_(room_ids),
                    ClassroomMember.status == "active",
                )
                .group_by(ClassroomMember.classroom_id)
            )
        ).all()
    )
    asgn_counts = dict(
        (
            await session.execute(
                select(Assignment.classroom_id, func.count(Assignment.id))
                .where(Assignment.classroom_id.in_(room_ids))
                .group_by(Assignment.classroom_id)
            )
        ).all()
    )
    book_ids = {r.book_id for r in rooms if r.book_id is not None}
    book_titles: dict[int, str] = {}
    if book_ids:
        book_titles = dict(
            (await session.execute(select(Book.id, Book.title).where(Book.id.in_(book_ids)))).all()
        )
    return [
        _serialize_classroom(
            r,
            member_count=int(mem_counts.get(r.id, 0)),
            assignment_count=int(asgn_counts.get(r.id, 0)),
            book_title=book_titles.get(r.book_id) if r.book_id else None,
            teacher_name=teacher.full_name,
        )
        for r in rooms
    ]


async def update_classroom(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
    patch: dict[str, Any],
) -> dict[str, Any]:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    if "title" in patch and patch["title"] is not None:
        clean = str(patch["title"]).strip()
        if not clean:
            raise HTTPException(status_code=422, detail="عنوان کلاس نمی‌تواند خالی باشد.")
        room.title = clean[:200]
    if "description" in patch and patch["description"] is not None:
        room.description = str(patch["description"]).strip()
    if "subject_title" in patch:
        room.subject_title = str(patch["subject_title"]).strip()[:120] if patch["subject_title"] else None
    if "is_active" in patch and patch["is_active"] is not None:
        room.is_active = bool(patch["is_active"])
    if "is_archived" in patch and patch["is_archived"] is not None:
        room.is_archived = bool(patch["is_archived"])
    if "max_members" in patch and patch["max_members"] is not None:
        room.max_members = max(1, min(500, int(patch["max_members"])))
    if patch.get("regenerate_join_code"):
        room.join_code = await _generate_unique_join_code(session)
    room.updated_at = datetime.now(timezone.utc)
    await session.flush()

    m_cnt = int(
        await session.scalar(
            select(func.count(ClassroomMember.id)).where(
                ClassroomMember.classroom_id == room.id,
                ClassroomMember.status == "active",
            )
        )
        or 0
    )
    a_cnt = int(
        await session.scalar(select(func.count(Assignment.id)).where(Assignment.classroom_id == room.id)) or 0
    )
    book_title = None
    if room.book_id:
        b = await session.get(Book, room.book_id)
        book_title = b.title if b else None
    return _serialize_classroom(room, member_count=m_cnt, assignment_count=a_cnt, book_title=book_title)


async def list_classroom_members(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
) -> list[dict[str, Any]]:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    rows = (
        await session.execute(
            select(ClassroomMember, User)
            .join(User, User.id == ClassroomMember.user_id)
            .where(ClassroomMember.classroom_id == room.id, ClassroomMember.status == "active")
            .order_by(ClassroomMember.joined_at)
        )
    ).all()
    return [
        {
            "member_id": m.id,
            "user_id": u.id,
            "full_name": u.full_name or "دانش‌آموز",
            "masked_phone": _mask_phone(u.phone_number),
            "grade_level": getattr(u, "grade_level", None),
            "member_role": m.member_role,
            "joined_at": utc_iso(m.joined_at),
        }
        for m, u in rows
    ]


async def remove_classroom_member(
    session: AsyncSession,
    *,
    classroom_id: str,
    student_id: str,
    teacher: User,
) -> bool:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    member = await session.scalar(
        select(ClassroomMember).where(
            ClassroomMember.classroom_id == room.id,
            ClassroomMember.user_id == student_id,
            ClassroomMember.status == "active",
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="عضو مورد نظر در این کلاس یافت نشد.")
    member.status = "removed"
    await session.flush()
    return True


# ---------------------------------------------------------------------------
# Student Join & Class View
# ---------------------------------------------------------------------------


async def join_classroom_by_code(
    session: AsyncSession,
    *,
    student: User,
    join_code: str,
) -> dict[str, Any]:
    normalized = join_code.strip().upper()
    if not normalized:
        raise HTTPException(status_code=422, detail="کد عضویت الزامی است.")
    room = await session.scalar(
        select(Classroom).where(
            Classroom.join_code == normalized,
            Classroom.is_active.is_(True),
            Classroom.is_archived.is_(False),
        )
    )
    if room is None:
        raise HTTPException(status_code=404, detail="کد عضویت نامعتبر است یا کلاس بسته شده است.")

    existing = await session.scalar(
        select(ClassroomMember).where(
            ClassroomMember.classroom_id == room.id,
            ClassroomMember.user_id == student.id,
        )
    )
    if existing is not None:
        if existing.status == "active":
            return {"joined": True, "already_member": True, "classroom": _serialize_classroom(room, include_join_code=False)}
        existing.status = "active"
        existing.joined_at = datetime.now(timezone.utc)
        await session.flush()
        return {"joined": True, "already_member": False, "classroom": _serialize_classroom(room, include_join_code=False)}

    active_count = int(
        await session.scalar(
            select(func.count(ClassroomMember.id)).where(
                ClassroomMember.classroom_id == room.id,
                ClassroomMember.status == "active",
            )
        )
        or 0
    )
    if active_count >= room.max_members:
        raise HTTPException(status_code=409, detail="ظرفیت این کلاس تکمیل شده است.")

    session.add(ClassroomMember(classroom_id=room.id, user_id=student.id, member_role="student", status="active"))
    await session.flush()

    teacher_user = await session.get(User, room.teacher_id)
    if teacher_user is not None:
        await dispatch_notification(
            session,
            user=teacher_user,
            category="classroom",
            title=f"عضو جدید در کلاس «{room.title}»",
            body=f"{student.full_name or 'یک دانش‌آموز'} با کد عضویت به کلاس پیوست.",
            action_url="/app/teacher",
            channels=("in_app",),
        )
    return {
        "joined": True,
        "already_member": False,
        "classroom": _serialize_classroom(
            room,
            member_count=active_count + 1,
            teacher_name=teacher_user.full_name if teacher_user else None,
            include_join_code=False,
        ),
    }


async def list_student_classrooms(session: AsyncSession, *, student: User) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(Classroom, User.full_name)
            .join(ClassroomMember, ClassroomMember.classroom_id == Classroom.id)
            .join(User, User.id == Classroom.teacher_id)
            .where(
                ClassroomMember.user_id == student.id,
                ClassroomMember.status == "active",
                Classroom.is_archived.is_(False),
            )
            .order_by(desc(ClassroomMember.joined_at))
        )
    ).all()
    if not rows:
        return []
    room_ids = [r.id for r, _ in rows]
    asgn_counts = dict(
        (
            await session.execute(
                select(Assignment.classroom_id, func.count(Assignment.id))
                .where(Assignment.classroom_id.in_(room_ids), Assignment.status == "published")
                .group_by(Assignment.classroom_id)
            )
        ).all()
    )
    return [
        _serialize_classroom(
            room,
            assignment_count=int(asgn_counts.get(room.id, 0)),
            teacher_name=t_name,
            include_join_code=False,
        )
        for room, t_name in rows
    ]


# ---------------------------------------------------------------------------
# Assignments & Submissions
# ---------------------------------------------------------------------------


async def create_assignment(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
    title: str,
    instructions_md: str = "",
    assignment_type: str = "homework",
    book_id: int | None = None,
    chapter_number: int | None = None,
    max_score: float = 20.0,
    due_at: datetime | None = None,
    exam_config: dict[str, Any] | None = None,
    status: str = "published",
) -> dict[str, Any]:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    if assignment_type not in ASSIGNMENT_TYPES:
        raise HTTPException(status_code=422, detail="نوع تکلیف معتبر نیست.")
    if status not in ASSIGNMENT_STATUSES:
        raise HTTPException(status_code=422, detail="وضعیت تکلیف معتبر نیست.")
    clean_title = title.strip()
    if not clean_title:
        raise HTTPException(status_code=422, detail="عنوان تکلیف الزامی است.")
    asgn = Assignment(
        classroom_id=room.id,
        teacher_id=room.teacher_id,
        title=clean_title[:240],
        instructions_md=instructions_md.strip(),
        assignment_type=assignment_type,
        book_id=book_id if book_id is not None else room.book_id,
        chapter_number=chapter_number,
        max_score=max(1.0, min(100.0, float(max_score))),
        due_at=due_at,
        exam_config_json=exam_config,
        status=status,
    )
    session.add(asgn)
    await session.flush()

    if status == "published":
        student_rows = list(
            (
                await session.scalars(
                    select(User)
                    .join(ClassroomMember, ClassroomMember.user_id == User.id)
                    .where(
                        ClassroomMember.classroom_id == room.id,
                        ClassroomMember.status == "active",
                    )
                )
            ).all()
        )
        kind_fa = "آزمون کلاسی" if assignment_type == "quiz" else "تکلیف جدید"
        for st in student_rows:
            await dispatch_notification(
                session,
                user=st,
                category="classroom",
                title=f"{kind_fa}: {asgn.title}",
                body=f"در کلاس «{room.title}» ثبت شد.",
                action_url="/app/classes",
                channels=("in_app",),
            )
    return _serialize_assignment(asgn)


async def list_classroom_assignments_for_teacher(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
) -> list[dict[str, Any]]:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    asgns = list(
        (
            await session.scalars(
                select(Assignment)
                .where(Assignment.classroom_id == room.id)
                .order_by(desc(Assignment.created_at))
            )
        ).all()
    )
    if not asgns:
        return []
    ids = [a.id for a in asgns]
    sub_counts = dict(
        (
            await session.execute(
                select(AssignmentSubmission.assignment_id, func.count(AssignmentSubmission.id))
                .where(AssignmentSubmission.assignment_id.in_(ids))
                .group_by(AssignmentSubmission.assignment_id)
            )
        ).all()
    )
    graded_counts = dict(
        (
            await session.execute(
                select(AssignmentSubmission.assignment_id, func.count(AssignmentSubmission.id))
                .where(
                    AssignmentSubmission.assignment_id.in_(ids),
                    AssignmentSubmission.score.is_not(None),
                )
                .group_by(AssignmentSubmission.assignment_id)
            )
        ).all()
    )
    return [
        _serialize_assignment(
            a,
            submission_count=int(sub_counts.get(a.id, 0)),
            graded_count=int(graded_counts.get(a.id, 0)),
        )
        for a in asgns
    ]


async def list_classroom_assignments_for_student(
    session: AsyncSession,
    *,
    classroom_id: str,
    student: User,
) -> list[dict[str, Any]]:
    room, _ = await _require_active_member(session, classroom_id=classroom_id, student=student)
    asgns = list(
        (
            await session.scalars(
                select(Assignment)
                .where(Assignment.classroom_id == room.id, Assignment.status != "draft")
                .order_by(desc(Assignment.created_at))
            )
        ).all()
    )
    if not asgns:
        return []
    ids = [a.id for a in asgns]
    subs = {
        s.assignment_id: s
        for s in (
            await session.scalars(
                select(AssignmentSubmission).where(
                    AssignmentSubmission.assignment_id.in_(ids),
                    AssignmentSubmission.student_id == student.id,
                )
            )
        ).all()
    }
    return [_serialize_assignment(a, my_submission=subs.get(a.id)) for a in asgns]


async def submit_assignment(
    session: AsyncSession,
    *,
    assignment_id: str,
    student: User,
    content_md: str = "",
    answers: dict[str, Any] | None = None,
    exam_session_id: str | None = None,
) -> dict[str, Any]:
    asgn = await session.get(Assignment, assignment_id)
    if asgn is None or asgn.status == "draft":
        raise HTTPException(status_code=404, detail="تکلیف مورد نظر یافت نشد.")
    await _require_active_member(session, classroom_id=asgn.classroom_id, student=student)
    if asgn.status == "closed":
        raise HTTPException(status_code=409, detail="مهلت ارسال این تکلیف بسته شده است.")

    auto_score: float | None = None
    if exam_session_id:
        exam = await session.get(ExamSession, exam_session_id)
        if exam is None or exam.user_id != student.id:
            raise HTTPException(status_code=404, detail="نشست آزمون متعلق به شما نیست.")
        if exam.status == ExamStatus.submitted and isinstance(exam.report_card, dict):
            raw_score = exam.report_card.get("score")
            scale = exam.report_card.get("scale", "out_of_20")
            if isinstance(raw_score, (int, float)):
                auto_score = (
                    round((float(raw_score) / 100.0) * asgn.max_score, 2)
                    if scale == "percent"
                    else round((float(raw_score) / 20.0) * asgn.max_score, 2)
                )

    now = datetime.now(timezone.utc)
    existing = await session.scalar(
        select(AssignmentSubmission).where(
            AssignmentSubmission.assignment_id == asgn.id,
            AssignmentSubmission.student_id == student.id,
        )
    )
    if existing is not None:
        if existing.status == "graded":
            raise HTTPException(status_code=409, detail="این تکلیف قبلاً توسط معلم تصحیح شده است.")
        existing.content_md = content_md.strip()
        existing.answers_json = answers
        existing.exam_session_id = exam_session_id or existing.exam_session_id
        existing.submitted_at = now
        existing.updated_at = now
        if auto_score is not None:
            existing.score = auto_score
            existing.status = "graded"
            existing.graded_at = now
        await session.flush()
        return _serialize_submission(existing, student_name=student.full_name)

    sub = AssignmentSubmission(
        assignment_id=asgn.id,
        student_id=student.id,
        exam_session_id=exam_session_id,
        content_md=content_md.strip(),
        answers_json=answers,
        status="graded" if auto_score is not None else "submitted",
        score=auto_score,
        graded_at=now if auto_score is not None else None,
        submitted_at=now,
    )
    session.add(sub)
    await session.flush()
    return _serialize_submission(sub, student_name=student.full_name)


async def list_assignment_submissions(
    session: AsyncSession,
    *,
    assignment_id: str,
    teacher: User,
) -> dict[str, Any]:
    asgn = await session.get(Assignment, assignment_id)
    if asgn is None:
        raise HTTPException(status_code=404, detail="تکلیف مورد نظر یافت نشد.")
    await _require_owned_classroom(session, classroom_id=asgn.classroom_id, teacher=teacher)
    rows = (
        await session.execute(
            select(AssignmentSubmission, User)
            .join(User, User.id == AssignmentSubmission.student_id)
            .where(AssignmentSubmission.assignment_id == asgn.id)
            .order_by(desc(AssignmentSubmission.submitted_at))
        )
    ).all()
    return {
        "assignment": _serialize_assignment(asgn, submission_count=len(rows)),
        "items": [
            _serialize_submission(
                s,
                student_name=u.full_name or "دانش‌آموز",
                student_phone_masked=_mask_phone(u.phone_number),
            )
            for s, u in rows
        ],
    }


async def grade_submission(
    session: AsyncSession,
    *,
    submission_id: str,
    teacher: User,
    score: float,
    feedback_fa: str | None = None,
) -> dict[str, Any]:
    sub = await session.get(AssignmentSubmission, submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="پاسخ ارسال‌شده یافت نشد.")
    asgn = await session.get(Assignment, sub.assignment_id)
    if asgn is None:
        raise HTTPException(status_code=404, detail="تکلیف یافت نشد.")
    await _require_owned_classroom(session, classroom_id=asgn.classroom_id, teacher=teacher)
    if score < 0 or score > asgn.max_score:
        raise HTTPException(
            status_code=422,
            detail=f"نمره باید بین ۰ تا {asgn.max_score} باشد.",
        )
    sub.score = round(float(score), 2)
    sub.feedback_fa = feedback_fa.strip() if feedback_fa else None
    sub.status = "graded"
    sub.graded_by_id = teacher.id
    sub.graded_at = datetime.now(timezone.utc)
    await session.flush()

    student = await session.get(User, sub.student_id)
    if student is not None:
        await dispatch_notification(
            session,
            user=student,
            category="exam_reminders",
            title=f"نمرهٔ تکلیف «{asgn.title}» ثبت شد",
            body=f"نمرهٔ شما: {sub.score} از {asgn.max_score}"
            + (f" — بازخورد: {sub.feedback_fa[:120]}" if sub.feedback_fa else ""),
            severity="success" if sub.score >= 0.6 * asgn.max_score else "warning",
            action_url="/app/classes",
            channels=("in_app", "email"),
        )
    return _serialize_submission(
        sub,
        student_name=student.full_name if student else None,
        student_phone_masked=_mask_phone(student.phone_number) if student else None,
    )


# ---------------------------------------------------------------------------
# Collective Classroom Report Card (Assignments + Exams + BKT)
# ---------------------------------------------------------------------------


async def classroom_collective_report(
    session: AsyncSession,
    *,
    classroom_id: str,
    teacher: User,
) -> dict[str, Any]:
    room = await _require_owned_classroom(session, classroom_id=classroom_id, teacher=teacher)
    member_rows = (
        await session.execute(
            select(ClassroomMember.user_id, User.full_name, User.phone_number)
            .join(User, User.id == ClassroomMember.user_id)
            .where(ClassroomMember.classroom_id == room.id, ClassroomMember.status == "active")
            .order_by(ClassroomMember.joined_at)
        )
    ).all()
    student_ids = [uid for uid, _, _ in member_rows]
    asgns = list(
        (await session.scalars(select(Assignment).where(Assignment.classroom_id == room.id))).all()
    )
    asgn_map = {a.id: a for a in asgns}
    asgn_ids = list(asgn_map.keys())

    subs: list[AssignmentSubmission] = []
    if asgn_ids and student_ids:
        subs = list(
            (
                await session.scalars(
                    select(AssignmentSubmission).where(
                        AssignmentSubmission.assignment_id.in_(asgn_ids),
                        AssignmentSubmission.student_id.in_(student_ids),
                    )
                )
            ).all()
        )

    bkt_by_skill: dict[str, list[float]] = {}
    bkt_by_student: dict[str, list[float]] = {}
    if student_ids:
        bkt_stmt = select(BktSkillState).where(BktSkillState.user_id.in_(student_ids))
        if room.book_id is not None:
            bkt_stmt = bkt_stmt.where(BktSkillState.book_id == room.book_id)
        for st in (await session.scalars(bkt_stmt)).all():
            bkt_by_skill.setdefault(st.skill_key, []).append(float(st.p_know))
            bkt_by_student.setdefault(st.user_id, []).append(float(st.p_know))

    per_student = []
    all_pct_scores: list[float] = []
    for uid, full_name, phone in member_rows:
        my_subs = [s for s in subs if s.student_id == uid]
        graded = [s for s in my_subs if s.score is not None and s.assignment_id in asgn_map]
        norm_20 = [
            (float(s.score) / max(1.0, float(asgn_map[s.assignment_id].max_score))) * 20.0
            for s in graded
            if s.score is not None
        ]
        avg_20 = round(sum(norm_20) / len(norm_20), 2) if norm_20 else None
        if avg_20 is not None:
            all_pct_scores.append(avg_20)
        b_vals = bkt_by_student.get(uid, [])
        per_student.append(
            {
                "student_id": uid,
                "full_name": full_name or "دانش‌آموز",
                "masked_phone": _mask_phone(phone),
                "submitted_count": len(my_subs),
                "graded_count": len(graded),
                "avg_score_out_of_20": avg_20,
                "avg_bkt_p_know": round(sum(b_vals) / len(b_vals), 3) if b_vals else None,
            }
        )

    total_expected = len(student_ids) * len([a for a in asgns if a.status != "draft"])
    submission_rate = round((len(subs) / total_expected) * 100.0, 1) if total_expected > 0 else 0.0
    weak_skills = sorted(
        [
            {
                "skill_key": k,
                "avg_p_know": round(sum(vals) / len(vals), 3),
                "student_count": len(vals),
            }
            for k, vals in bkt_by_skill.items()
        ],
        key=lambda x: x["avg_p_know"],
    )[:10]

    return {
        "classroom": _serialize_classroom(
            room,
            member_count=len(student_ids),
            assignment_count=len(asgns),
        ),
        "summary": {
            "active_students": len(student_ids),
            "assignments_count": len(asgns),
            "submissions_count": len(subs),
            "submission_rate_pct": submission_rate,
            "class_avg_out_of_20": round(sum(all_pct_scores) / len(all_pct_scores), 2) if all_pct_scores else None,
        },
        "weak_skills": weak_skills,
        "students": per_student,
    }


# ---------------------------------------------------------------------------
# Admin Supervision
# ---------------------------------------------------------------------------


async def admin_supervision_overview(session: AsyncSession) -> dict[str, Any]:
    from app.models.roles_hub import Notification, NotificationDelivery, ParentStudentLink

    total_rooms = int(await session.scalar(select(func.count(Classroom.id))) or 0)
    active_rooms = int(
        await session.scalar(
            select(func.count(Classroom.id)).where(
                Classroom.is_active.is_(True), Classroom.is_archived.is_(False)
            )
        )
        or 0
    )
    active_members = int(
        await session.scalar(
            select(func.count(ClassroomMember.id)).where(ClassroomMember.status == "active")
        )
        or 0
    )
    assignments_total = int(await session.scalar(select(func.count(Assignment.id))) or 0)
    submissions_total = int(await session.scalar(select(func.count(AssignmentSubmission.id))) or 0)
    graded_total = int(
        await session.scalar(
            select(func.count(AssignmentSubmission.id)).where(AssignmentSubmission.score.is_not(None))
        )
        or 0
    )
    links_active = int(
        await session.scalar(
            select(func.count(ParentStudentLink.id)).where(ParentStudentLink.status == "active")
        )
        or 0
    )
    links_pending = int(
        await session.scalar(
            select(func.count(ParentStudentLink.id)).where(ParentStudentLink.status == "pending_student")
        )
        or 0
    )
    notif_total = int(await session.scalar(select(func.count(Notification.id))) or 0)
    deliveries_sent = int(
        await session.scalar(
            select(func.count(NotificationDelivery.id)).where(NotificationDelivery.status == "sent")
        )
        or 0
    )
    deliveries_skipped = int(
        await session.scalar(
            select(func.count(NotificationDelivery.id)).where(
                NotificationDelivery.status.in_(("skipped_preference", "skipped_no_contact"))
            )
        )
        or 0
    )
    return {
        "classrooms_total": total_rooms,
        "classrooms_active": active_rooms,
        "active_members": active_members,
        "assignments_total": assignments_total,
        "submissions_total": submissions_total,
        "graded_submissions": graded_total,
        "parent_links_active": links_active,
        "parent_links_pending": links_pending,
        "notifications_total": notif_total,
        "deliveries_sent": deliveries_sent,
        "deliveries_skipped": deliveries_skipped,
    }


async def admin_list_classrooms(
    session: AsyncSession,
    *,
    limit: int = 50,
    include_archived: bool = True,
) -> list[dict[str, Any]]:
    stmt = (
        select(Classroom, User.full_name)
        .join(User, User.id == Classroom.teacher_id)
        .order_by(desc(Classroom.created_at))
        .limit(min(max(1, limit), 200))
    )
    if not include_archived:
        stmt = stmt.where(Classroom.is_archived.is_(False))
    rows = (await session.execute(stmt)).all()
    if not rows:
        return []
    room_ids = [r.id for r, _ in rows]
    mem_counts = dict(
        (
            await session.execute(
                select(ClassroomMember.classroom_id, func.count(ClassroomMember.id))
                .where(ClassroomMember.classroom_id.in_(room_ids), ClassroomMember.status == "active")
                .group_by(ClassroomMember.classroom_id)
            )
        ).all()
    )
    asgn_counts = dict(
        (
            await session.execute(
                select(Assignment.classroom_id, func.count(Assignment.id))
                .where(Assignment.classroom_id.in_(room_ids))
                .group_by(Assignment.classroom_id)
            )
        ).all()
    )
    return [
        _serialize_classroom(
            room,
            member_count=int(mem_counts.get(room.id, 0)),
            assignment_count=int(asgn_counts.get(room.id, 0)),
            teacher_name=t_name,
        )
        for room, t_name in rows
    ]
