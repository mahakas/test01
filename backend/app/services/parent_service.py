"""Parent / Guardian portal service with strict two-way verification & IDOR isolation (Phase 10 — T10.2).

Security invariants:
- No student progress, exam score, BKT skill, or wallet balance is EVER exposed until
  a ``ParentStudentLink`` row has ``status == "active"`` after explicit student confirmation
  with the 6-digit hashed verification code.
- Every guardian child endpoint checks ``guardian_id == current_user.id AND status == "active"``
  and returns HTTP 404 for unlinked/pending/revoked/non-existent students (no enumeration).
- Spending caps (``daily_credit_limit``, ``monthly_credit_limit``) are enforced inside
  ``check_parent_credit_cap`` when reserving AI Credits.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.credits import AiCreditLedger, AiCreditWallet
from app.models.curriculum import Book
from app.models.exam import ExamSession, ExamStatus
from app.models.flashcards import FlashcardReview
from app.models.learning_sciences import BktSkillState
from app.models.phase5 import MistakeBankItem
from app.models.roles_hub import ParentStudentLink, StudyPlanTask
from app.services.auth_billing_service import utc_iso
from app.services.notification_service import dispatch_notification

_CODE_TTL_HOURS = 24
_MAX_FAILED_ATTEMPTS = 5


def _hash_code(link_id: str, code: str) -> str:
    return hashlib.sha256(f"{link_id}:{code.strip()}".encode("utf-8")).hexdigest()


def _mask_phone(phone: str | None) -> str | None:
    if not phone or len(phone) < 7:
        return phone
    return f"{phone[:4]}***{phone[-4:]}"


def _serialize_link_for_guardian(link: ParentStudentLink, student: User | None) -> dict[str, Any]:
    is_active = link.status == "active"
    return {
        "link_id": link.id,
        "student_id": link.student_id if is_active else None,
        "status": link.status,
        "relationship_label": link.relationship_label,
        "student_name": (student.full_name if student and is_active else None),
        "masked_phone": _mask_phone(student.phone_number) if student else None,
        "grade_level": getattr(student, "grade_level", None) if (student and is_active) else None,
        "daily_credit_limit": link.daily_credit_limit,
        "monthly_credit_limit": link.monthly_credit_limit,
        "alert_on_low_score": link.alert_on_low_score,
        "alert_on_credit_pct": link.alert_on_credit_pct,
        "verified_at": utc_iso(link.verified_at),
        "expires_at": utc_iso(link.code_expires_at) if link.status == "pending_student" else None,
        "created_at": utc_iso(link.created_at),
    }


def _serialize_link_for_student(link: ParentStudentLink, guardian: User | None) -> dict[str, Any]:
    return {
        "link_id": link.id,
        "guardian_id": link.guardian_id,
        "guardian_name": guardian.full_name if guardian else "والد / ولی",
        "guardian_phone_masked": _mask_phone(guardian.phone_number) if guardian else None,
        "relationship_label": link.relationship_label,
        "status": link.status,
        "daily_credit_limit": link.daily_credit_limit,
        "monthly_credit_limit": link.monthly_credit_limit,
        "expires_at": utc_iso(link.code_expires_at) if link.status == "pending_student" else None,
        "verified_at": utc_iso(link.verified_at),
        "created_at": utc_iso(link.created_at),
    }


async def _require_active_link(
    session: AsyncSession,
    *,
    guardian: User,
    student_id: str,
) -> tuple[ParentStudentLink, User]:
    link = await session.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.guardian_id == guardian.id,
            ParentStudentLink.student_id == student_id,
            ParentStudentLink.status == "active",
        )
    )
    if link is None:
        raise HTTPException(status_code=404, detail="دانش‌آموز متصل‌شده با این شناسه یافت نشد.")
    student = await session.get(User, student_id)
    if student is None or getattr(student, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail="دانش‌آموز متصل‌شده با این شناسه یافت نشد.")
    return link, student


# ---------------------------------------------------------------------------
# Two-Way Linking Workflow
# ---------------------------------------------------------------------------


async def list_guardian_links(session: AsyncSession, *, guardian: User) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = (
        await session.execute(
            select(ParentStudentLink, User)
            .join(User, User.id == ParentStudentLink.student_id)
            .where(ParentStudentLink.guardian_id == guardian.id)
            .order_by(desc(ParentStudentLink.created_at))
        )
    ).all()
    active: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for link, student in rows:
        if link.status == "active":
            active.append(_serialize_link_for_guardian(link, student))
        elif link.status == "pending_student":
            pending.append(_serialize_link_for_guardian(link, student))
    return active, pending


async def request_student_link(
    session: AsyncSession,
    *,
    guardian: User,
    student_phone: str,
    relationship_label: str = "والد",
) -> dict[str, Any]:
    clean_phone = student_phone.strip().replace(" ", "").replace("-", "")
    if len(clean_phone) < 10:
        raise HTTPException(status_code=422, detail="شماره موبایل دانش‌آموز معتبر نیست.")
    student = await session.scalar(
        select(User).where(User.phone_number == clean_phone, User.role == "student")
    )
    if student is None or getattr(student, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail="حساب دانش‌آموزی با این شماره موبایل یافت نشد.")
    if student.id == guardian.id:
        raise HTTPException(status_code=422, detail="امکان اتصال حساب به خودش وجود ندارد.")

    now = datetime.now(timezone.utc)
    code = f"{secrets.randbelow(1_000_000):06d}"
    label = (relationship_label or "والد").strip()[:40]

    existing = await session.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.guardian_id == guardian.id,
            ParentStudentLink.student_id == student.id,
        )
    )
    if existing is not None:
        if existing.status == "active":
            raise HTTPException(status_code=409, detail="این دانش‌آموز قبلاً به حساب شما متصل شده است.")
        existing.status = "pending_student"
        existing.relationship_label = label
        existing.failed_attempts = 0
        existing.revoked_at = None
        existing.revoked_by_id = None
        existing.code_expires_at = now + timedelta(hours=_CODE_TTL_HOURS)
        existing.verification_code_hash = _hash_code(existing.id, code)
        existing.updated_at = now
        link = existing
    else:
        link = ParentStudentLink(
            guardian_id=guardian.id,
            student_id=student.id,
            relationship_label=label,
            status="pending_student",
            initiated_by="guardian",
            code_expires_at=now + timedelta(hours=_CODE_TTL_HOURS),
            verification_code_hash="",
        )
        session.add(link)
        await session.flush()
        link.verification_code_hash = _hash_code(link.id, code)

    await session.flush()

    # Mandatory in-app verification notification sent ONLY to the student (never exposes code to guardian).
    await dispatch_notification(
        session,
        user=student,
        category="parent_link",
        title="درخواست اتصال حساب والد / ولی",
        body=(
            f"{guardian.full_name or 'یک ولی'} ({label}) درخواست اتصال به حساب شما را ثبت کرده است. "
            f"در صورت تأیید، کد ۶ رقمی «{code}» را در بخش اعلان‌ها وارد کنید."
        ),
        severity="warning",
        action_url="/app/notifications",
        metadata={"link_id": link.id, "verification_code": code, "relationship_label": label},
        channels=("in_app",),
        bypass_preference=True,
    )

    return {
        "link": _serialize_link_for_guardian(link, student),
        "message_fa": "درخواست اتصال و کد تأیید ۶ رقمی به صندوق اعلان دانش‌آموز ارسال شد. تا پیش از تأیید دانش‌آموز هیچ داده‌ای نمایش داده نمی‌شود.",
    }


async def list_student_links(session: AsyncSession, *, student: User) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(ParentStudentLink, User)
            .join(User, User.id == ParentStudentLink.guardian_id)
            .where(ParentStudentLink.student_id == student.id)
            .order_by(desc(ParentStudentLink.created_at))
        )
    ).all()
    return [_serialize_link_for_student(link, g) for link, g in rows]


async def respond_student_link(
    session: AsyncSession,
    *,
    student: User,
    link_id: str,
    action: str,
    code: str | None = None,
) -> dict[str, Any]:
    link = await session.scalar(
        select(ParentStudentLink).where(
            ParentStudentLink.id == link_id,
            ParentStudentLink.student_id == student.id,
        )
    )
    if link is None:
        raise HTTPException(status_code=404, detail="درخواست اتصال یافت نشد.")
    if link.status != "pending_student":
        raise HTTPException(status_code=409, detail="این درخواست دیگر در انتظار تأیید نیست.")

    now = datetime.now(timezone.utc)
    guardian = await session.get(User, link.guardian_id)

    if action == "reject":
        link.status = "rejected"
        link.verification_code_hash = ""
        link.updated_at = now
        await session.flush()
        if guardian is not None:
            await dispatch_notification(
                session,
                user=guardian,
                category="parent_link",
                title="درخواست اتصال رد شد",
                body="دانش‌آموز درخواست اتصال حساب والد را رد کرد.",
                severity="info",
                action_url="/app/parent",
                channels=("in_app",),
                bypass_preference=True,
            )
        return _serialize_link_for_student(link, guardian)

    if action != "approve":
        raise HTTPException(status_code=422, detail="عملیات باید approve یا reject باشد.")

    if link.code_expires_at is not None:
        exp = link.code_expires_at if link.code_expires_at.tzinfo else link.code_expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(status_code=410, detail="کد تأیید منقضی شده است؛ ولی باید دوباره درخواست بدهد.")
    if link.failed_attempts >= _MAX_FAILED_ATTEMPTS:
        raise HTTPException(status_code=429, detail="تعداد تلاش‌های نادرست بیش از حد مجاز است.")

    candidate = (code or "").strip()
    expected_hash = link.verification_code_hash or ""
    if not candidate or not hmac.compare_digest(_hash_code(link.id, candidate), expected_hash):
        link.failed_attempts += 1
        await session.flush()
        raise HTTPException(status_code=422, detail="کد تأیید ۶ رقمی نادرست است.")

    link.status = "active"
    link.verified_at = now
    link.verification_code_hash = ""
    link.failed_attempts = 0
    link.updated_at = now
    await session.flush()

    if guardian is not None:
        await dispatch_notification(
            session,
            user=guardian,
            category="parent_link",
            title="اتصال فرزند تأیید شد",
            body=f"اتصال حساب {student.full_name or 'دانش‌آموز'} با موفقیت تأیید شد و گزارش هفتگی در دسترس است.",
            severity="success",
            action_url="/app/parent",
            channels=("in_app", "email"),
            bypass_preference=True,
        )
    return _serialize_link_for_student(link, guardian)


async def revoke_link(
    session: AsyncSession,
    *,
    actor: User,
    link_id: str,
) -> dict[str, Any]:
    link = await session.get(ParentStudentLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="اتصال مورد نظر یافت نشد.")
    is_admin = (actor.role or "").lower() in {"admin", "super_admin"}
    if actor.id not in (link.guardian_id, link.student_id) and not is_admin:
        raise HTTPException(status_code=404, detail="اتصال مورد نظر یافت نشد.")
    now = datetime.now(timezone.utc)
    link.status = "revoked"
    link.revoked_at = now
    link.revoked_by_id = actor.id
    link.verification_code_hash = ""
    link.updated_at = now
    await session.flush()
    return {"revoked": True, "link_id": link.id, "status": link.status}


# ---------------------------------------------------------------------------
# Credit Spend Computation & Enforcement
# ---------------------------------------------------------------------------


async def get_student_credit_spend(session: AsyncSession, *, student_id: str) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)

    wallet = await session.scalar(
        select(AiCreditWallet).where(AiCreditWallet.user_id == student_id)
    )
    balance = int(wallet.balance_credits) if wallet is not None else 0
    reserved = int(wallet.reserved_credits) if wallet is not None else 0

    daily_delta = int(
        await session.scalar(
            select(func.coalesce(func.sum(AiCreditLedger.delta_credits), 0)).where(
                AiCreditLedger.user_id == student_id,
                AiCreditLedger.delta_credits < 0,
                AiCreditLedger.created_at >= day_start,
            )
        )
        or 0
    )
    monthly_delta = int(
        await session.scalar(
            select(func.coalesce(func.sum(AiCreditLedger.delta_credits), 0)).where(
                AiCreditLedger.user_id == student_id,
                AiCreditLedger.delta_credits < 0,
                AiCreditLedger.created_at >= month_start,
            )
        )
        or 0
    )
    return {
        "balance_credits": balance,
        "reserved_credits": reserved,
        "daily_spent_credits": abs(daily_delta),
        "monthly_spent_credits": abs(monthly_delta),
    }


async def check_parent_credit_cap(
    session: AsyncSession,
    *,
    user_id: str,
    requested_credits: int,
) -> tuple[bool, str | None]:
    """Check whether any active guardian link blocks ``requested_credits`` due to daily/monthly caps."""
    if requested_credits <= 0:
        return True, None
    links = list(
        (
            await session.scalars(
                select(ParentStudentLink).where(
                    ParentStudentLink.student_id == user_id,
                    ParentStudentLink.status == "active",
                )
            )
        ).all()
    )
    daily_caps = [l.daily_credit_limit for l in links if l.daily_credit_limit is not None]
    monthly_caps = [l.monthly_credit_limit for l in links if l.monthly_credit_limit is not None]
    if not daily_caps and not monthly_caps:
        return True, None

    spend = await get_student_credit_spend(session, student_id=user_id)
    if daily_caps:
        strictest_daily = min(daily_caps)
        if spend["daily_spent_credits"] + requested_credits > strictest_daily:
            return False, f"سقف مصرف روزانهٔ AI Credit تعیین‌شده توسط ولی ({strictest_daily}) تکمیل شده است."
    if monthly_caps:
        strictest_monthly = min(monthly_caps)
        if spend["monthly_spent_credits"] + requested_credits > strictest_monthly:
            return False, f"سقف مصرف ماهانهٔ AI Credit تعیین‌شده توسط ولی ({strictest_monthly}) تکمیل شده است."
    return True, None


# ---------------------------------------------------------------------------
# Weekly Progress Report, Limits & Alerts
# ---------------------------------------------------------------------------


async def get_child_weekly_report(
    session: AsyncSession,
    *,
    guardian: User,
    student_id: str,
    days: int = 7,
) -> dict[str, Any]:
    link, student = await _require_active_link(session, guardian=guardian, student_id=student_id)
    window_days = max(1, min(90, int(days)))
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=window_days)

    exams = list(
        (
            await session.scalars(
                select(ExamSession)
                .where(
                    ExamSession.user_id == student.id,
                    ExamSession.status == ExamStatus.submitted,
                    ExamSession.submitted_at >= since,
                )
                .order_by(desc(ExamSession.submitted_at))
            )
        ).all()
    )
    scores_20: list[float] = []
    exam_items = []
    for ex in exams:
        rc = ex.report_card if isinstance(ex.report_card, dict) else {}
        sc = rc.get("score")
        scale = rc.get("scale", "out_of_20")
        if isinstance(sc, (int, float)):
            scores_20.append(float(sc) if scale == "out_of_20" else round(float(sc) * 0.2, 2))
        exam_items.append(
            {
                "id": ex.id,
                "title": ex.title,
                "exam_type": ex.exam_type,
                "score": sc,
                "scale": scale,
                "submitted_at": utc_iso(ex.submitted_at),
            }
        )

    fc_reviewed = int(
        await session.scalar(
            select(func.count(FlashcardReview.id)).where(
                FlashcardReview.user_id == student.id,
                FlashcardReview.reviewed_at >= since,
            )
        )
        or 0
    )
    unresolved_mistakes = int(
        await session.scalar(
            select(func.count(MistakeBankItem.id)).where(
                MistakeBankItem.user_id == student.id,
                MistakeBankItem.status == "unresolved",
            )
        )
        or 0
    )

    bkt_rows = list(
        (
            await session.execute(
                select(BktSkillState, Book.title)
                .outerjoin(Book, Book.id == BktSkillState.book_id)
                .where(BktSkillState.user_id == student.id)
                .order_by(BktSkillState.p_know)
            )
        ).all()
    )
    weak_areas = [
        {
            "book_id": st.book_id,
            "book_title": b_title or f"کتاب #{st.book_id}",
            "skill_key": st.skill_key,
            "p_know": round(float(st.p_know), 3),
            "observations": int(st.observations),
        }
        for st, b_title in bkt_rows[:5]
    ]
    strong_areas = [
        {
            "book_id": st.book_id,
            "book_title": b_title or f"کتاب #{st.book_id}",
            "skill_key": st.skill_key,
            "p_know": round(float(st.p_know), 3),
            "observations": int(st.observations),
        }
        for st, b_title in reversed(bkt_rows[-5:])
        if float(st.p_know) >= 0.7
    ]

    since_iso = since.date().isoformat()
    tasks_total = int(
        await session.scalar(
            select(func.count(StudyPlanTask.id)).where(
                StudyPlanTask.user_id == student.id,
                StudyPlanTask.task_date >= since_iso,
            )
        )
        or 0
    )
    tasks_done = int(
        await session.scalar(
            select(func.count(StudyPlanTask.id)).where(
                StudyPlanTask.user_id == student.id,
                StudyPlanTask.task_date >= since_iso,
                StudyPlanTask.status == "done",
            )
        )
        or 0
    )

    spend = await get_student_credit_spend(session, student_id=student.id)

    alerts = _build_child_alerts(
        link=link,
        student_name=student.full_name or "دانش‌آموز",
        exams=exams,
        unresolved_mistakes=unresolved_mistakes,
        spend=spend,
    )

    return {
        "window_days": window_days,
        "link": _serialize_link_for_guardian(link, student),
        "student": {
            "id": student.id,
            "full_name": student.full_name or "دانش‌آموز",
            "grade_level": getattr(student, "grade_level", None),
            "masked_phone": _mask_phone(student.phone_number),
        },
        "kpis": {
            "exams_completed": len(exams),
            "avg_exam_score_out_of_20": round(sum(scores_20) / len(scores_20), 2) if scores_20 else None,
            "flashcards_reviewed": fc_reviewed,
            "unresolved_mistakes": unresolved_mistakes,
            "planner_tasks_total": tasks_total,
            "planner_tasks_done": tasks_done,
            "planner_completion_pct": round((tasks_done / tasks_total) * 100.0, 1) if tasks_total else 0.0,
            "avg_bkt_p_know": (
                round(sum(float(st.p_know) for st, _ in bkt_rows) / len(bkt_rows), 3) if bkt_rows else None
            ),
        },
        "credits": {
            **spend,
            "daily_credit_limit": link.daily_credit_limit,
            "monthly_credit_limit": link.monthly_credit_limit,
        },
        "recent_exams": exam_items[:10],
        "weak_areas": weak_areas,
        "strong_areas": strong_areas,
        "alerts": alerts,
    }


def _build_child_alerts(
    *,
    link: ParentStudentLink,
    student_name: str,
    exams: list[ExamSession],
    unresolved_mistakes: int,
    spend: dict[str, int],
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    low_thresh = link.alert_on_low_score if link.alert_on_low_score is not None else 12.0
    for ex in exams[:5]:
        rc = ex.report_card if isinstance(ex.report_card, dict) else {}
        sc = rc.get("score")
        scale = rc.get("scale", "out_of_20")
        if isinstance(sc, (int, float)):
            score_20 = float(sc) if scale == "out_of_20" else float(sc) * 0.2
            if score_20 < low_thresh:
                alerts.append(
                    {
                        "code": "low_exam_score",
                        "severity": "warning",
                        "title": f"نمرهٔ پایین در آزمون «{ex.title}»",
                        "detail": f"نمرهٔ معادل {round(score_20, 1)} از ۲۰ (کمتر از آستانهٔ {low_thresh}).",
                    }
                )
    pct_thresh = link.alert_on_credit_pct if link.alert_on_credit_pct is not None else 80
    if link.daily_credit_limit and link.daily_credit_limit > 0:
        used_pct = round((spend["daily_spent_credits"] / link.daily_credit_limit) * 100.0, 1)
        if used_pct >= pct_thresh:
            alerts.append(
                {
                    "code": "daily_credit_threshold",
                    "severity": "urgent" if used_pct >= 100 else "warning",
                    "title": f"مصرف روزانه AI Credit {student_name} به {used_pct}٪ رسید",
                    "detail": f"{spend['daily_spent_credits']} از {link.daily_credit_limit} کردیت.",
                }
            )
    if link.monthly_credit_limit and link.monthly_credit_limit > 0:
        used_pct = round((spend["monthly_spent_credits"] / link.monthly_credit_limit) * 100.0, 1)
        if used_pct >= pct_thresh:
            alerts.append(
                {
                    "code": "monthly_credit_threshold",
                    "severity": "urgent" if used_pct >= 100 else "warning",
                    "title": f"مصرف ماهانه AI Credit {student_name} به {used_pct}٪ رسید",
                    "detail": f"{spend['monthly_spent_credits']} از {link.monthly_credit_limit} کردیت.",
                }
            )
    if unresolved_mistakes >= 10:
        alerts.append(
            {
                "code": "unresolved_mistakes_high",
                "severity": "info",
                "title": f"{unresolved_mistakes} اشتباه مرورنشده در بانک اشتباهات",
                "detail": "توصیه می‌شود مرور اشتباهات در برنامهٔ هفتگی قرار گیرد.",
            }
        )
    return alerts


async def update_child_limits(
    session: AsyncSession,
    *,
    guardian: User,
    student_id: str,
    daily_credit_limit: int | None,
    monthly_credit_limit: int | None,
    alert_on_low_score: float | None,
    alert_on_credit_pct: int | None,
) -> dict[str, Any]:
    link, student = await _require_active_link(session, guardian=guardian, student_id=student_id)
    if daily_credit_limit is not None and daily_credit_limit < 0:
        raise HTTPException(status_code=422, detail="سقف روزانه نمی‌تواند منفی باشد.")
    if monthly_credit_limit is not None and monthly_credit_limit < 0:
        raise HTTPException(status_code=422, detail="سقف ماهانه نمی‌تواند منفی باشد.")
    if alert_on_low_score is not None and not (0.0 <= alert_on_low_score <= 20.0):
        raise HTTPException(status_code=422, detail="آستانهٔ نمره باید بین ۰ تا ۲۰ باشد.")
    if alert_on_credit_pct is not None and not (10 <= alert_on_credit_pct <= 100):
        raise HTTPException(status_code=422, detail="درصد هشدار مصرف باید بین ۱۰ تا ۱۰۰ باشد.")

    link.daily_credit_limit = daily_credit_limit
    link.monthly_credit_limit = monthly_credit_limit
    link.alert_on_low_score = alert_on_low_score
    link.alert_on_credit_pct = alert_on_credit_pct
    link.updated_at = datetime.now(timezone.utc)
    await session.flush()

    await dispatch_notification(
        session,
        user=student,
        category="usage_alerts",
        title="سقف مصرف AI Credit توسط ولی به‌روزرسانی شد",
        body=(
            f"سقف روزانه: {daily_credit_limit if daily_credit_limit is not None else 'بدون محدودیت'} · "
            f"سقف ماهانه: {monthly_credit_limit if monthly_credit_limit is not None else 'بدون محدودیت'}"
        ),
        severity="info",
        action_url="/app/account/usage",
        channels=("in_app",),
    )
    return _serialize_link_for_guardian(link, student)
