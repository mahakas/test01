"""Server-side dashboard widget registry & single-call batch aggregator (Phase 3 — T3.1–T3.4).

Every one of the 11 seeded widgets is backed strictly by real persisted database rows.
Zero fabricated metrics, zero N+1 query loops, and full enforcement of:
  * widget `is_enabled` + optional per-role override (`role_default_widget_configs`)
  * `allowed_roles_json` / `allowed_plans_json`
  * linked `capabilities` registry entry (`required_capability`)
  * `is_pinned` protection against user hiding
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import Plan, User
from app.models.capabilities import Capability
from app.models.catalog import StudentAcademicProfile
from app.models.chat import ChatSession
from app.models.curriculum import (
    AcademicYear,
    Book,
    BookStatus,
    EducationBranch,
    FieldOfStudy,
    Grade,
    Major,
)
from app.models.exam import ExamSession
from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview
from app.models.phase10 import LearningEvent
from app.models.phase5 import AdminActionLog, MasteryChapterProgress, MistakeBankItem
from app.models.phase6 import Notebook, NotebookBlock
from app.models.podcast import PodcastEpisode
from app.models.widgets import (
    RoleDefaultWidgetConfig,
    UserDashboardLayout,
    WidgetDefinition,
)
from app.services.auth_billing_service import get_user_today_tokens
from app.services.capability_service import (
    KNOWN_ROLES,
    is_capability_allowed,
    list_capabilities,
    seed_capabilities,
)
from app.services.curriculum_access import student_visible_book_clause

MASTERED_INTERVAL_DAYS = 21

# Canonical 11 real widgets (idempotent seed — existing admin edits are never overwritten).
SEED_WIDGETS: tuple[dict[str, Any], ...] = (
    {
        "key": "academic_identity",
        "title_fa": "هویت تحصیلی",
        "title_en": "Academic identity",
        "description_fa": "نمایش پایه، شاخه، رشتهٔ تحصیلی و سال تحصیلی فعال دانش‌آموز از پروفایل رسمی.",
        "icon": "GraduationCap",
        "category": "profile",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": True,
        "default_column": 1,
        "default_span": 1,
        "default_order": 10,
    },
    {
        "key": "continue_learning",
        "title_fa": "ادامه بده",
        "title_en": "Pick up where you left off",
        "description_fa": "ادامهٔ سریع آخرین آزمون نیمه‌تمام، آخرین گفت‌وگو، مرور فلش‌کارت یا تمرین اشتباهات.",
        "icon": "PlayCircle",
        "category": "core",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": True,
        "default_column": 2,
        "default_span": 1,
        "default_order": 20,
    },
    {
        "key": "today_plan",
        "title_fa": "برنامهٔ امروز",
        "title_en": "Today",
        "description_fa": "خلاصهٔ کارها و مرورهای واقعی امروز شامل فلش‌کارت‌های سررسید، اشتباهات باز و آزمون‌های در جریان.",
        "icon": "CalendarCheck",
        "category": "core",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 3,
        "default_span": 1,
        "default_order": 30,
    },
    {
        "key": "my_books",
        "title_fa": "کتاب‌های درسی من",
        "title_en": "My textbooks",
        "description_fa": "فهرست کتاب‌های آمادهٔ مطالعهٔ متناسب با پایه و رشتهٔ تحصیلی شما.",
        "icon": "BookOpen",
        "category": "curriculum",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 1,
        "default_span": 1,
        "default_order": 40,
    },
    {
        "key": "mastery_summary",
        "title_fa": "پیشرفت و تسلط دروس",
        "title_en": "Mastery & progress",
        "description_fa": "درصد واقعی تسلط فصل‌ها و کتاب‌ها بر اساس آزمون، فلش‌کارت و حل تمرین ثبت‌شده.",
        "icon": "TrendingUp",
        "category": "progress",
        "required_capability": "mastery_path",
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 2,
        "default_span": 1,
        "default_order": 50,
    },
    {
        "key": "due_flashcards",
        "title_fa": "فلش‌کارت‌های موعددار",
        "title_en": "Due flashcards",
        "description_fa": "تعداد کارت‌های آمادهٔ مرور (SM-2) و دسته‌های دارای سررسید با لینک مستقیم به تمرین.",
        "icon": "Layers",
        "category": "practice",
        "required_capability": "flashcards",
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 3,
        "default_span": 1,
        "default_order": 60,
    },
    {
        "key": "recent_exams",
        "title_fa": "آزمون‌های اخیر و آمادگی",
        "title_en": "Recent exams",
        "description_fa": "آزمون‌های در جریان و ثبت‌شده همراه با آخرین نمره و دسترسی سریع به کارنامه.",
        "icon": "ClipboardCheck",
        "category": "practice",
        "required_capability": "quiz",
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 1,
        "default_span": 1,
        "default_order": 70,
    },
    {
        "key": "unresolved_mistakes",
        "title_fa": "بانک اشتباهات حل‌نشده",
        "title_en": "Unresolved mistakes",
        "description_fa": "تعداد و فهرست آخرین اشتباهات باز یا در حال تمرین با لینک مستقیم به مرور.",
        "icon": "AlertTriangle",
        "category": "practice",
        "required_capability": "mistake_bank",
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 2,
        "default_span": 1,
        "default_order": 80,
    },
    {
        "key": "saved_notebook",
        "title_fa": "دفترچه و ذخیره‌شده‌ها",
        "title_en": "Saved items & notebook",
        "description_fa": "دفترچه‌های یادداشت و تعداد بلوک‌های ذخیره‌شده همراه با دسترسی سریع.",
        "icon": "NotebookPen",
        "category": "workspace",
        "required_capability": "learning_notebook",
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 3,
        "default_span": 1,
        "default_order": 90,
    },
    {
        "key": "plan_quota",
        "title_fa": "اشتراک و سهمیهٔ توکن",
        "title_en": "Plan & token quota",
        "description_fa": "وضعیت پلن فعال، توکن باقی‌مانده، مصرف امروز و تاریخ انقضا (آمادهٔ ارتقا به AI Credit).",
        "icon": "Crown",
        "category": "account",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 1,
        "default_span": 1,
        "default_order": 100,
    },
    {
        "key": "smart_suggestions",
        "title_fa": "پیشنهاد هوشمند و استریک",
        "title_en": "Smart suggestions & streak",
        "description_fa": "پیشنهادهای واقعی گام بعدی، آخرین پادکست‌های آموزشی (در صورت فعال‌بودن) و فعالیت متوالی از رویدادهای واقعی یادگیری.",
        "icon": "Sparkles",
        "category": "insights",
        "required_capability": None,
        "is_enabled": True,
        "is_pinned": False,
        "default_column": 2,
        "default_span": 2,
        "default_order": 110,
    },
)


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        item = str(raw or "").strip().lower()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


async def seed_widgets(session: AsyncSession) -> None:
    """Idempotently insert the 11 canonical widgets; never overwrite admin edits."""
    existing_keys = set(
        (await session.scalars(select(WidgetDefinition.key))).all()
    )
    now = datetime.now(timezone.utc)
    added = False
    for spec in SEED_WIDGETS:
        if spec["key"] in existing_keys:
            continue
        session.add(
            WidgetDefinition(
                key=spec["key"],
                title_fa=spec["title_fa"],
                title_en=spec["title_en"],
                description_fa=spec["description_fa"],
                icon=spec["icon"],
                category=spec["category"],
                required_capability=spec["required_capability"],
                is_enabled=spec["is_enabled"],
                is_pinned=spec["is_pinned"],
                default_column=spec["default_column"],
                default_span=spec["default_span"],
                default_order=spec["default_order"],
                allowed_roles_json=[],
                allowed_plans_json=[],
                config_json={},
                created_at=now,
                updated_at=now,
            )
        )
        added = True
    if added:
        await session.flush()


def _effective_role_defaults(
    defn: WidgetDefinition,
    override: RoleDefaultWidgetConfig | None,
) -> dict[str, Any]:
    if override is not None:
        return {
            "is_enabled": bool(defn.is_enabled and override.is_enabled),
            "is_pinned": bool(defn.is_pinned or override.is_pinned),
            "column": max(1, min(3, int(override.column_index or defn.default_column or 1))),
            "span": max(1, min(3, int(defn.default_span or 1))),
            "order": int(override.sort_order),
        }
    return {
        "is_enabled": bool(defn.is_enabled),
        "is_pinned": bool(defn.is_pinned),
        "column": max(1, min(3, int(defn.default_column or 1))),
        "span": max(1, min(3, int(defn.default_span or 1))),
        "order": int(defn.default_order),
    }


def is_widget_allowed_for(
    defn: WidgetDefinition,
    *,
    role: str,
    plan_code: str,
    capabilities_by_key: dict[str, Capability],
    role_override: RoleDefaultWidgetConfig | None = None,
) -> tuple[bool, str | None]:
    eff = _effective_role_defaults(defn, role_override)
    if not defn.is_enabled:
        return False, "disabled_globally"
    if not eff["is_enabled"]:
        return False, "disabled_for_role"

    allowed_roles = _normalize_str_list(defn.allowed_roles_json)
    if allowed_roles and role.lower() not in allowed_roles:
        return False, "role_restricted"

    allowed_plans = _normalize_str_list(defn.allowed_plans_json)
    if allowed_plans:
        from app.services.auth_billing_service import plan_matches_allowed_list

        if not plan_matches_allowed_list(plan_code, allowed_plans):
            return False, "plan_restricted"

    if defn.required_capability:
        cap = capabilities_by_key.get(defn.required_capability)
        if cap is None:
            return False, "capability_missing"
        if not is_capability_allowed(cap, role=role.lower(), plan_code=plan_code.lower()):
            return False, "capability_disabled"

    return True, None


def _compute_streak(event_dates: set[date], today: date) -> dict[str, Any]:
    """Compute honest consecutive active-day streak strictly from real LearningEvent dates."""
    if not event_dates:
        return {
            "current_days": 0,
            "active_last_7_days": 0,
            "last_active_date": None,
            "active_today": False,
        }
    active_today = today in event_dates
    cursor = today if active_today else (today - timedelta(days=1))
    streak = 0
    while cursor in event_dates:
        streak += 1
        cursor -= timedelta(days=1)

    seven_cutoff = today - timedelta(days=6)
    active_7 = sum(1 for d in event_dates if seven_cutoff <= d <= today)
    last_date = max(event_dates)
    return {
        "current_days": streak,
        "active_last_7_days": active_7,
        "last_active_date": last_date.isoformat(),
        "active_today": active_today,
    }


async def _load_allowed_definitions(
    session: AsyncSession,
    *,
    user: User,
) -> tuple[
    list[WidgetDefinition],
    dict[str, RoleDefaultWidgetConfig],
    dict[str, Capability],
    dict[str, bool],
]:
    from app.services.capability_service import SEED_CAPABILITIES

    caps = await list_capabilities(session)
    existing_cap_keys = {c.key for c in caps}
    if any(spec["key"] not in existing_cap_keys for spec in SEED_CAPABILITIES):
        await seed_capabilities(session)
        caps = await list_capabilities(session)

    defs = list(
        (
            await session.scalars(
                select(WidgetDefinition).order_by(
                    WidgetDefinition.default_order.asc(), WidgetDefinition.key.asc()
                )
            )
        ).all()
    )
    existing_widget_keys = {d.key for d in defs}
    if any(spec["key"] not in existing_widget_keys for spec in SEED_WIDGETS):
        await seed_widgets(session)
        defs = list(
            (
                await session.scalars(
                    select(WidgetDefinition).order_by(
                        WidgetDefinition.default_order.asc(), WidgetDefinition.key.asc()
                    )
                )
            ).all()
        )
    role = (user.role or "student").strip().lower()
    overrides = {
        row.widget_key: row
        for row in (
            await session.scalars(
                select(RoleDefaultWidgetConfig).where(RoleDefaultWidgetConfig.role_code == role)
            )
        ).all()
    }
    caps_by_key = {c.key: c for c in caps}
    plan_code = (user.plan_code or "trial").strip().lower()
    active_caps = {
        c.key: is_capability_allowed(c, role=role, plan_code=plan_code) for c in caps
    }
    return defs, overrides, caps_by_key, active_caps


async def _aggregate_widget_payloads(
    session: AsyncSession,
    *,
    user: User,
    allowed_keys: set[str],
    active_caps: dict[str, bool],
    now: datetime,
) -> dict[str, dict[str, Any]]:
    """Run compact, batched SQL queries (zero N+1) for only the allowed widgets."""
    data: dict[str, dict[str, Any]] = {}

    need_identity = bool(allowed_keys & {"academic_identity", "my_books"})
    need_chats = bool(allowed_keys & {"continue_learning", "smart_suggestions"})
    need_exams = bool(
        allowed_keys & {"continue_learning", "today_plan", "recent_exams", "smart_suggestions"}
    ) and active_caps.get("quiz", True)
    need_flashcards = bool(
        allowed_keys & {"continue_learning", "today_plan", "due_flashcards", "smart_suggestions"}
    ) and active_caps.get("flashcards", False)
    need_mistakes = bool(
        allowed_keys & {"continue_learning", "today_plan", "unresolved_mistakes", "smart_suggestions"}
    ) and active_caps.get("mistake_bank", False)

    # 1) Academic profile (single joined query)
    profile_info: dict[str, Any] = {
        "has_profile": False,
        "grade_number": user.grade_level,
        "grade_title": f"پایهٔ {user.grade_level}" if user.grade_level else None,
        "branch_code": None,
        "branch_title": None,
        "field_code": user.major,
        "field_title": None,
        "academic_year_title": None,
        "grade_id": None,
        "full_name": user.full_name,
    }
    if need_identity:
        row = (
            await session.execute(
                select(
                    StudentAcademicProfile,
                    Grade.number,
                    Grade.title,
                    EducationBranch.code,
                    EducationBranch.title,
                    FieldOfStudy.code,
                    FieldOfStudy.title,
                    AcademicYear.title,
                )
                .outerjoin(Grade, StudentAcademicProfile.grade_id == Grade.id)
                .outerjoin(EducationBranch, StudentAcademicProfile.branch_id == EducationBranch.id)
                .outerjoin(FieldOfStudy, StudentAcademicProfile.field_of_study_id == FieldOfStudy.id)
                .outerjoin(AcademicYear, StudentAcademicProfile.academic_year_id == AcademicYear.id)
                .where(StudentAcademicProfile.user_id == user.id)
                .limit(1)
            )
        ).first()
        if row is not None:
            prof, g_num, g_title, b_code, b_title, f_code, f_title, y_title = row
            profile_info.update(
                {
                    "has_profile": True,
                    "grade_id": prof.grade_id,
                    "grade_number": g_num if g_num is not None else user.grade_level,
                    "grade_title": g_title or profile_info["grade_title"],
                    "branch_code": b_code,
                    "branch_title": b_title,
                    "field_code": f_code or user.major,
                    "field_title": f_title,
                    "academic_year_title": y_title,
                }
            )
    if "academic_identity" in allowed_keys:
        data["academic_identity"] = {
            k: v for k, v in profile_info.items() if k != "grade_id"
        }

    # 2) Latest chat session (single query)
    latest_chat: ChatSession | None = None
    if need_chats:
        latest_chat = await session.scalar(
            select(ChatSession)
            .where(ChatSession.user_id == user.id, ChatSession.deleted_at.is_(None))
            .order_by(desc(ChatSession.updated_at))
            .limit(1)
        )

    # 3) Recent exams (single query + status counts)
    recent_exam_rows: list[ExamSession] = []
    active_exam_count = 0
    submitted_exam_count = 0
    if need_exams:
        recent_exam_rows = list(
            (
                await session.scalars(
                    select(ExamSession)
                    .where(ExamSession.user_id == user.id)
                    .order_by(desc(ExamSession.created_at))
                    .limit(5)
                )
            ).all()
        )
        exam_counts = (
            await session.execute(
                select(ExamSession.status, func.count(ExamSession.id))
                .where(ExamSession.user_id == user.id)
                .group_by(ExamSession.status)
            )
        ).all()
        for status_val, cnt in exam_counts:
            if status_val == "active":
                active_exam_count += int(cnt)
            else:
                submitted_exam_count += int(cnt)

    # 4) Flashcards due (at most 3 batched IN queries — zero N+1)
    due_total = 0
    total_cards = 0
    mastered_cards = 0
    deck_summaries: list[dict[str, Any]] = []
    if need_flashcards:
        decks = list(
            (
                await session.scalars(
                    select(FlashcardDeck)
                    .where(FlashcardDeck.user_id == user.id)
                    .order_by(desc(FlashcardDeck.id))
                )
            ).all()
        )
        deck_ids = [d.id for d in decks]
        stats: dict[int, dict[str, int]] = {
            did: {"total": 0, "due": 0, "new": 0, "mastered": 0} for did in deck_ids
        }
        if deck_ids:
            cards = (
                await session.execute(
                    select(Flashcard.id, Flashcard.deck_id).where(Flashcard.deck_id.in_(deck_ids))
                )
            ).all()
            card_ids = [cid for cid, _ in cards]
            reviews_by_card: dict[int, tuple[datetime, int]] = {}
            if card_ids:
                rev_rows = (
                    await session.execute(
                        select(
                            FlashcardReview.card_id,
                            FlashcardReview.next_review_at,
                            FlashcardReview.interval_days,
                        ).where(
                            FlashcardReview.user_id == user.id,
                            FlashcardReview.card_id.in_(card_ids),
                        )
                    )
                ).all()
                reviews_by_card = {cid: (nra, iv) for cid, nra, iv in rev_rows}
            for cid, did in cards:
                b = stats[did]
                b["total"] += 1
                total_cards += 1
                rev = reviews_by_card.get(cid)
                if rev is None:
                    b["new"] += 1
                    b["due"] += 1
                    due_total += 1
                else:
                    nra, iv = rev
                    nra_utc = _utc(nra)
                    if nra_utc is not None and nra_utc <= now:
                        b["due"] += 1
                        due_total += 1
                    if int(iv or 0) >= MASTERED_INTERVAL_DAYS:
                        b["mastered"] += 1
                        mastered_cards += 1
        for d in decks:
            st = stats[d.id]
            deck_summaries.append(
                {
                    "id": d.id,
                    "title": d.title,
                    "book_id": d.book_id,
                    "due": st["due"],
                    "new": st["new"],
                    "total": st["total"],
                    "mastered": st["mastered"],
                }
            )
        deck_summaries.sort(key=lambda item: (-item["due"], -item["id"]))

    if "due_flashcards" in allowed_keys:
        data["due_flashcards"] = {
            "due_count": due_total,
            "total_cards": total_cards,
            "mastered_cards": mastered_cards,
            "deck_count": len(deck_summaries),
            "decks": deck_summaries[:5],
        }

    # 5) Unresolved mistakes (1 group-by + 1 top-4 joined query)
    open_mistakes_count = 0
    practiced_mistakes_count = 0
    mastered_mistakes_count = 0
    recent_mistakes: list[dict[str, Any]] = []
    if need_mistakes:
        m_counts = (
            await session.execute(
                select(MistakeBankItem.status, func.count(MistakeBankItem.id))
                .where(MistakeBankItem.user_id == user.id)
                .group_by(MistakeBankItem.status)
            )
        ).all()
        for st_val, cnt in m_counts:
            if st_val == "mastered":
                mastered_mistakes_count += int(cnt)
            elif st_val == "practiced":
                practiced_mistakes_count += int(cnt)
            else:
                open_mistakes_count += int(cnt)
        if "unresolved_mistakes" in allowed_keys and (open_mistakes_count + practiced_mistakes_count) > 0:
            m_rows = (
                await session.execute(
                    select(
                        MistakeBankItem.id,
                        MistakeBankItem.book_id,
                        MistakeBankItem.chapter_title,
                        MistakeBankItem.topic_tag,
                        MistakeBankItem.error_tag,
                        MistakeBankItem.status,
                        MistakeBankItem.printed_page_number,
                        Book.title,
                    )
                    .outerjoin(Book, MistakeBankItem.book_id == Book.id)
                    .where(
                        MistakeBankItem.user_id == user.id,
                        MistakeBankItem.status != "mastered",
                    )
                    .order_by(desc(MistakeBankItem.updated_at))
                    .limit(4)
                )
            ).all()
            recent_mistakes = [
                {
                    "id": mid,
                    "book_id": bid,
                    "book_title": btitle,
                    "chapter_title": ctitle,
                    "topic_tag": ttag,
                    "error_tag": etag,
                    "status": st,
                    "printed_page_number": pnum,
                }
                for mid, bid, ctitle, ttag, etag, st, pnum, btitle in m_rows
            ]

    unresolved_total = open_mistakes_count + practiced_mistakes_count
    if "unresolved_mistakes" in allowed_keys:
        data["unresolved_mistakes"] = {
            "unresolved_count": unresolved_total,
            "open_count": open_mistakes_count,
            "practiced_count": practiced_mistakes_count,
            "mastered_count": mastered_mistakes_count,
            "items": recent_mistakes,
        }

    # 6) Recent exams payload
    active_exams = [e for e in recent_exam_rows if e.status == "active"]
    submitted_exams = [e for e in recent_exam_rows if e.status != "active"]
    if "recent_exams" in allowed_keys:
        exam_items: list[dict[str, Any]] = []
        scores_pct: list[float] = []
        for e in recent_exam_rows:
            rc = e.report_card if isinstance(e.report_card, dict) else {}
            score = rc.get("score")
            scale = 100 if e.exam_type == "konkur" else 20
            if isinstance(score, (int, float)):
                scores_pct.append(max(0.0, min(100.0, (float(score) / scale) * 100.0)))
            exam_items.append(
                {
                    "id": e.id,
                    "title": e.title,
                    "book_id": e.book_id,
                    "exam_type": e.exam_type,
                    "status": e.status,
                    "score": score,
                    "scale": scale,
                    "created_at": _utc(e.created_at).isoformat() if e.created_at else None,
                    "submitted_at": _utc(e.submitted_at).isoformat() if e.submitted_at else None,
                }
            )
        avg_readiness = round(sum(scores_pct) / len(scores_pct), 1) if scores_pct else None
        data["recent_exams"] = {
            "active_count": active_exam_count,
            "submitted_count": submitted_exam_count,
            "total_count": active_exam_count + submitted_exam_count,
            "avg_readiness_pct": avg_readiness,
            "items": exam_items,
        }

    # 7) Continue learning (exact same priority order as pickContinueTarget)
    if "continue_learning" in allowed_keys:
        target: dict[str, Any] | None = None
        if active_exams:
            ex = active_exams[0]
            target = {"kind": "exam", "id": ex.id, "title": ex.title, "status": "active"}
        elif latest_chat is not None:
            target = {
                "kind": "chat",
                "id": latest_chat.id,
                "title": latest_chat.title,
                "book_id": latest_chat.book_id,
                "updated_at": _utc(latest_chat.updated_at).isoformat() if latest_chat.updated_at else None,
            }
        elif need_flashcards and due_total > 0:
            target = {"kind": "flashcards", "due_count": due_total}
        elif need_mistakes and unresolved_total > 0:
            target = {"kind": "mistakes", "open_count": unresolved_total}
        elif submitted_exams:
            ex = submitted_exams[0]
            target = {"kind": "exam", "id": ex.id, "title": ex.title, "status": ex.status}
        data["continue_learning"] = {"target": target}

    # 8) Today plan (real counts + single batched study-planner / exam-target query)
    if "today_plan" in allowed_keys:
        from datetime import date as _date
        from sqlalchemy import case as _case
        from app.models.roles_hub import StudyExamTarget, StudyPlanTask

        today_dt = now.date()
        today_iso = today_dt.isoformat()
        next_exam_sub_title = (
            select(StudyExamTarget.title)
            .where(StudyExamTarget.user_id == user.id, StudyExamTarget.exam_date >= today_iso)
            .order_by(StudyExamTarget.exam_date.asc())
            .limit(1)
            .scalar_subquery()
        )
        next_exam_sub_date = (
            select(StudyExamTarget.exam_date)
            .where(StudyExamTarget.user_id == user.id, StudyExamTarget.exam_date >= today_iso)
            .order_by(StudyExamTarget.exam_date.asc())
            .limit(1)
            .scalar_subquery()
        )
        p_row = (
            await session.execute(
                select(
                    func.count(StudyPlanTask.id),
                    func.coalesce(
                        func.sum(_case((StudyPlanTask.status == "done", 1), else_=0)),
                        0,
                    ),
                    func.coalesce(
                        func.sum(
                            _case(
                                (StudyPlanTask.status.in_(("pending", "in_progress")), 1),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.coalesce(func.sum(StudyPlanTask.duration_minutes), 0),
                    next_exam_sub_title,
                    next_exam_sub_date,
                ).where(
                    StudyPlanTask.user_id == user.id,
                    StudyPlanTask.task_date == today_iso,
                )
            )
        ).one()
        next_exam_obj = None
        if p_row[4] and p_row[5]:
            try:
                days_left = (_date.fromisoformat(str(p_row[5])) - today_dt).days
            except Exception:
                days_left = 0
            next_exam_obj = {
                "title": str(p_row[4]),
                "exam_date": str(p_row[5]),
                "days_left": days_left,
            }
        data["today_plan"] = {
            "due_flashcards": due_total if need_flashcards else 0,
            "unresolved_mistakes": unresolved_total if need_mistakes else 0,
            "active_exams": active_exam_count if need_exams else 0,
            "first_active_exam_id": active_exams[0].id if active_exams else None,
            "flashcards_enabled": bool(active_caps.get("flashcards", False)),
            "mistake_bank_enabled": bool(active_caps.get("mistake_bank", False)),
            "quiz_enabled": bool(active_caps.get("quiz", False)),
            "planned_tasks_total": int(p_row[0] or 0),
            "planned_tasks_done": int(p_row[1] or 0),
            "planned_tasks_pending": int(p_row[2] or 0),
            "planned_minutes_today": int(p_row[3] or 0),
            "next_exam": next_exam_obj,
        }

    # 9) My books (single query of ready textbooks matching grade/major if set)
    if "my_books" in allowed_keys:
        b_stmt = (
            select(
                Book.id,
                Book.title,
                Book.total_pdf_pages,
                Book.edition_label,
                Grade.number,
                Grade.title,
                Major.code,
                Major.title,
            )
            .outerjoin(Grade, Book.grade_id == Grade.id)
            .outerjoin(Major, Book.major_id == Major.id)
            .where(student_visible_book_clause())
        )
        if profile_info["grade_number"] is not None:
            b_stmt = b_stmt.where(Grade.number == profile_info["grade_number"])
        if profile_info["field_code"]:
            b_stmt = b_stmt.where(
                (Major.code == profile_info["field_code"]) | (Book.major_id.is_(None))
            )
        b_rows = (await session.execute(b_stmt.order_by(desc(Book.id)).limit(6))).all()
        data["my_books"] = {
            "grade_number": profile_info["grade_number"],
            "field_code": profile_info["field_code"],
            "count": len(b_rows),
            "items": [
                {
                    "id": bid,
                    "title": title,
                    "total_pages": int(pages or 0),
                    "edition_label": edition,
                    "grade_number": gnum,
                    "grade_title": gtitle,
                    "major_code": mcode,
                    "major_title": mtitle,
                }
                for bid, title, pages, edition, gnum, gtitle, mcode, mtitle in b_rows
            ],
        }

    # 10) Mastery summary (single joined query)
    if "mastery_summary" in allowed_keys:
        p_rows = (
            await session.execute(
                select(
                    MasteryChapterProgress.book_id,
                    Book.title,
                    MasteryChapterProgress.chapter_number,
                    MasteryChapterProgress.exam_correct,
                    MasteryChapterProgress.exam_total,
                    MasteryChapterProgress.flash_correct,
                    MasteryChapterProgress.flash_total,
                    MasteryChapterProgress.solve_correct,
                    MasteryChapterProgress.solve_total,
                )
                .outerjoin(Book, MasteryChapterProgress.book_id == Book.id)
                .where(MasteryChapterProgress.user_id == user.id)
            )
        ).all()
        by_book: dict[int, dict[str, Any]] = {}
        total_correct_all = 0
        total_attempts_all = 0
        for bid, btitle, _chno, ec, et, fc, ft, sc, st in p_rows:
            corr = int(ec or 0) + int(fc or 0) + int(sc or 0)
            tot = int(et or 0) + int(ft or 0) + int(st or 0)
            if tot <= 0:
                continue
            total_correct_all += corr
            total_attempts_all += tot
            entry = by_book.setdefault(
                bid,
                {
                    "book_id": bid,
                    "book_title": btitle or f"کتاب #{bid}",
                    "chapters_tracked": 0,
                    "correct": 0,
                    "total": 0,
                },
            )
            entry["chapters_tracked"] += 1
            entry["correct"] += corr
            entry["total"] += tot

        book_items = [
            {
                "book_id": item["book_id"],
                "book_title": item["book_title"],
                "chapters_tracked": item["chapters_tracked"],
                "attempts": item["total"],
                "mastery_pct": round((item["correct"] / item["total"]) * 100.0, 1),
            }
            for item in by_book.values()
        ]
        book_items.sort(key=lambda x: (-x["mastery_pct"], x["book_id"]))
        overall_pct = (
            round((total_correct_all / total_attempts_all) * 100.0, 1)
            if total_attempts_all > 0
            else None
        )
        data["mastery_summary"] = {
            "overall_pct": overall_pct,
            "chapters_tracked": sum(item["chapters_tracked"] for item in book_items),
            "total_attempts": total_attempts_all,
            "books": book_items[:5],
        }

    # 11) Saved notebook (single grouped query)
    if "saved_notebook" in allowed_keys:
        nb_rows = (
            await session.execute(
                select(
                    Notebook.id,
                    Notebook.title,
                    Notebook.book_id,
                    Notebook.updated_at,
                    func.count(NotebookBlock.id),
                )
                .outerjoin(NotebookBlock, NotebookBlock.notebook_id == Notebook.id)
                .where(Notebook.user_id == user.id)
                .group_by(Notebook.id)
                .order_by(desc(Notebook.updated_at))
                .limit(5)
            )
        ).all()
        total_blocks = sum(int(bc or 0) for _, _, _, _, bc in nb_rows)
        total_notebooks = int(
            (
                await session.scalar(
                    select(func.count(Notebook.id)).where(Notebook.user_id == user.id)
                )
            )
            or 0
        )
        data["saved_notebook"] = {
            "notebook_count": total_notebooks,
            "recent_blocks_count": total_blocks,
            "items": [
                {
                    "id": nid,
                    "title": ntitle,
                    "book_id": nbid,
                    "block_count": int(bc or 0),
                    "updated_at": _utc(nupd).isoformat() if nupd else None,
                }
                for nid, ntitle, nbid, nupd, bc in nb_rows
            ],
        }

    # 12) Plan & token quota (ready for AI Credit upgrade in Phase 7)
    if "plan_quota" in allowed_keys:
        today_tokens = await get_user_today_tokens(session, user.id)
        plan_row = await session.get(Plan, user.plan_id) if user.plan_id else None
        expires_at = _utc(user.plan_expires_at)
        days_left: int | None = None
        if expires_at is not None:
            delta_s = (expires_at - now).total_seconds()
            days_left = max(0, int((delta_s + 86399) // 86400)) if delta_s > 0 else 0
        tokens_total = int(user.tokens_total or 0)
        tokens_remaining = int(user.tokens_remaining or 0)
        remaining_pct = (
            round(max(0.0, min(100.0, (tokens_remaining / tokens_total) * 100.0)), 1)
            if tokens_total > 0
            else None
        )
        data["plan_quota"] = {
            "plan_code": user.plan_code or "trial",
            "plan_title": (plan_row.name if plan_row else None) or user.plan_title or "پایه",
            "tokens_total": tokens_total,
            "tokens_remaining": tokens_remaining,
            "tokens_used_total": int(user.tokens_used_total or 0),
            "tokens_used_today": today_tokens,
            "remaining_pct": remaining_pct,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "days_left": days_left,
            "credit_ledger_ready": True,
        }

    # 13) Smart suggestions + optional Podcast + real Streak from learning_events
    if "smart_suggestions" in allowed_keys:
        window_start = now - timedelta(days=60)
        event_ts = (
            await session.scalars(
                select(LearningEvent.occurred_at).where(
                    LearningEvent.user_id == user.id,
                    LearningEvent.occurred_at >= window_start,
                )
            )
        ).all()
        event_dates = {
            _utc(ts).date()
            for ts in event_ts
            if ts is not None and _utc(ts) is not None
        }
        streak = _compute_streak(event_dates, now.date())

        podcast_enabled = bool(active_caps.get("audio_podcast", False))
        recent_podcasts: list[dict[str, Any]] = []
        if podcast_enabled:
            p_eps = (
                await session.execute(
                    select(
                        PodcastEpisode.id,
                        PodcastEpisode.title,
                        PodcastEpisode.status,
                        PodcastEpisode.duration_seconds,
                        PodcastEpisode.book_id,
                    )
                    .where(PodcastEpisode.user_id == user.id)
                    .order_by(desc(PodcastEpisode.created_at))
                    .limit(3)
                )
            ).all()
            recent_podcasts = [
                {
                    "id": pid,
                    "title": ptitle,
                    "status": pstatus,
                    "duration_seconds": dur,
                    "book_id": pbid,
                }
                for pid, ptitle, pstatus, dur, pbid in p_eps
            ]

        suggestions: list[dict[str, Any]] = []
        if active_exams:
            suggestions.append(
                {
                    "kind": "resume_exam",
                    "label_fa": f"ادامهٔ آزمون نیمه‌تمام «{active_exams[0].title}»",
                    "label_en": f"Resume exam “{active_exams[0].title}”",
                    "href": None,
                    "action": "continue_exam",
                    "target_id": active_exams[0].id,
                }
            )
        if need_flashcards and due_total > 0:
            suggestions.append(
                {
                    "kind": "review_flashcards",
                    "label_fa": f"مرور {due_total} فلش‌کارت سررسید برای تثبیت حافظه",
                    "label_en": f"Review {due_total} due flashcards",
                    "href": "/app/flashcards",
                    "action": "link",
                    "target_id": None,
                }
            )
        if need_mistakes and unresolved_total > 0:
            suggestions.append(
                {
                    "kind": "practice_mistakes",
                    "label_fa": f"برطرف‌کردن {unresolved_total} اشتباه حل‌نشده",
                    "label_en": f"Practice {unresolved_total} unresolved mistakes",
                    "href": "/app/mistakes",
                    "action": "link",
                    "target_id": None,
                }
            )
        ready_pods = [p for p in recent_podcasts if p["status"] == "ready"]
        if podcast_enabled and ready_pods:
            suggestions.append(
                {
                    "kind": "listen_podcast",
                    "label_fa": f"گوش‌دادن به پادکست «{ready_pods[0]['title']}»",
                    "label_en": f"Listen to “{ready_pods[0]['title']}”",
                    "href": "/app/podcast",
                    "action": "link",
                    "target_id": str(ready_pods[0]["id"]),
                }
            )
        if not suggestions and latest_chat is not None:
            suggestions.append(
                {
                    "kind": "continue_chat",
                    "label_fa": f"ادامهٔ گفت‌وگوی «{latest_chat.title}»",
                    "label_en": f"Continue “{latest_chat.title}”",
                    "href": None,
                    "action": "continue_chat",
                    "target_id": latest_chat.id,
                }
            )

        data["smart_suggestions"] = {
            "streak": streak,
            "podcast_enabled": podcast_enabled,
            "recent_podcasts": recent_podcasts,
            "suggestions": suggestions[:4],
        }

    return data


async def build_user_dashboard(
    session: AsyncSession,
    *,
    user: User,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return allowed widget definitions, merged layout, and real batched data in one call."""
    now = now or datetime.now(timezone.utc)
    defs, overrides, caps_by_key, active_caps = await _load_allowed_definitions(session, user=user)
    role = (user.role or "student").strip().lower()
    plan_code = (user.plan_code or "trial").strip().lower()

    allowed_defs: list[tuple[WidgetDefinition, dict[str, Any]]] = []
    for d in defs:
        ov = overrides.get(d.key)
        ok, _ = is_widget_allowed_for(
            d,
            role=role,
            plan_code=plan_code,
            capabilities_by_key=caps_by_key,
            role_override=ov,
        )
        if ok:
            allowed_defs.append((d, _effective_role_defaults(d, ov)))

    layout_row = await session.scalar(
        select(UserDashboardLayout).where(UserDashboardLayout.user_id == user.id)
    )
    saved_by_key: dict[str, dict[str, Any]] = {}
    if layout_row and isinstance(layout_row.items_json, list):
        for entry in layout_row.items_json:
            if isinstance(entry, dict) and isinstance(entry.get("key"), str):
                saved_by_key[entry["key"]] = entry

    allowed_keys = {d.key for d, _ in allowed_defs}
    payloads = await _aggregate_widget_payloads(
        session,
        user=user,
        allowed_keys=allowed_keys,
        active_caps=active_caps,
        now=now,
    )

    widgets_out: list[dict[str, Any]] = []
    hidden_keys: list[str] = []
    for d, eff in allowed_defs:
        saved = saved_by_key.get(d.key)
        is_pinned = bool(eff["is_pinned"])
        if saved is not None:
            visible = True if is_pinned else bool(saved.get("visible", True))
            column = max(1, min(3, int(saved.get("column", eff["column"]))))
            order = int(saved.get("order", eff["order"]))
        else:
            visible = True
            column = eff["column"]
            order = eff["order"]
        if not visible:
            hidden_keys.append(d.key)
        widgets_out.append(
            {
                "key": d.key,
                "title_fa": d.title_fa,
                "title_en": d.title_en or d.title_fa,
                "description_fa": d.description_fa,
                "icon": d.icon,
                "category": d.category,
                "required_capability": d.required_capability,
                "is_pinned": is_pinned,
                "visible": visible,
                "column": column,
                "span": eff["span"],
                "order": order,
                "data": payloads.get(d.key, {}),
            }
        )

    widgets_out.sort(key=lambda w: (w["order"], w["column"], w["key"]))
    await session.commit()

    return {
        "role": role,
        "plan_code": plan_code,
        "customized": layout_row is not None,
        "hidden_keys": hidden_keys,
        "active_capabilities": active_caps,
        "widgets": widgets_out,
        "generated_at": now.isoformat(),
    }


async def save_user_layout(
    session: AsyncSession,
    *,
    user: User,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate and persist a user's dashboard layout; reject disallowed or pinned-hidden items."""
    defs, overrides, caps_by_key, _ = await _load_allowed_definitions(session, user=user)
    role = (user.role or "student").strip().lower()
    plan_code = (user.plan_code or "trial").strip().lower()

    allowed_map: dict[str, tuple[WidgetDefinition, dict[str, Any]]] = {}
    for d in defs:
        ov = overrides.get(d.key)
        ok, _ = is_widget_allowed_for(
            d,
            role=role,
            plan_code=plan_code,
            capabilities_by_key=caps_by_key,
            role_override=ov,
        )
        if ok:
            allowed_map[d.key] = (d, _effective_role_defaults(d, ov))

    seen: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for raw in items:
        key = str(raw.get("key") or "").strip()
        if not key:
            raise HTTPException(status_code=422, detail="کلید ویجت نمی‌تواند خالی باشد.")
        if key in seen:
            raise HTTPException(status_code=422, detail=f"ویجت تکراری در چیدمان: {key}")
        if key not in allowed_map:
            raise HTTPException(
                status_code=422,
                detail=f"ویجت «{key}» برای نقش، پلن یا قابلیت‌های فعال شما مجاز نیست.",
            )
        _, eff = allowed_map[key]
        visible = bool(raw.get("visible", True))
        if eff["is_pinned"] and not visible:
            raise HTTPException(
                status_code=422,
                detail=f"ویجت قفل‌شده «{key}» قابل مخفی‌سازی نیست.",
            )
        column = int(raw.get("column", eff["column"]))
        if column not in (1, 2, 3):
            raise HTTPException(status_code=422, detail="شماره ستون باید ۱، ۲ یا ۳ باشد.")
        order = int(raw.get("order", eff["order"]))
        if order < 0 or order > 10000:
            raise HTTPException(status_code=422, detail="ترتیب ویجت خارج از بازهٔ مجاز است.")
        seen.add(key)
        cleaned.append({"key": key, "visible": visible, "column": column, "order": order})

    now = datetime.now(timezone.utc)
    existing = await session.scalar(
        select(UserDashboardLayout).where(UserDashboardLayout.user_id == user.id)
    )
    if existing is None:
        session.add(UserDashboardLayout(user_id=user.id, items_json=cleaned, updated_at=now))
    else:
        existing.items_json = cleaned
        existing.updated_at = now
    await session.flush()
    return await build_user_dashboard(session, user=user, now=now)


async def reset_user_layout(
    session: AsyncSession,
    *,
    user: User,
) -> dict[str, Any]:
    """Delete a user's saved layout row and return default server configuration."""
    existing = await session.scalar(
        select(UserDashboardLayout).where(UserDashboardLayout.user_id == user.id)
    )
    if existing is not None:
        await session.delete(existing)
        await session.flush()
    return await build_user_dashboard(session, user=user)


def _serialize_admin_widget(
    d: WidgetDefinition,
    role_overrides: list[RoleDefaultWidgetConfig],
    caps_by_key: dict[str, Capability],
) -> dict[str, Any]:
    cap = caps_by_key.get(d.required_capability) if d.required_capability else None
    return {
        "key": d.key,
        "title_fa": d.title_fa,
        "title_en": d.title_en,
        "description_fa": d.description_fa,
        "icon": d.icon,
        "category": d.category,
        "required_capability": d.required_capability,
        "required_capability_enabled": bool(cap.is_enabled) if cap is not None else None,
        "is_enabled": bool(d.is_enabled),
        "is_pinned": bool(d.is_pinned),
        "default_column": int(d.default_column),
        "default_span": int(d.default_span),
        "default_order": int(d.default_order),
        "allowed_roles": list(d.allowed_roles_json or []),
        "allowed_plans": list(d.allowed_plans_json or []),
        "role_overrides": [
            {
                "role_code": ov.role_code,
                "is_enabled": bool(ov.is_enabled),
                "is_pinned": bool(ov.is_pinned),
                "column_index": int(ov.column_index),
                "sort_order": int(ov.sort_order),
            }
            for ov in sorted(role_overrides, key=lambda r: r.role_code)
        ],
        "updated_at": _utc(d.updated_at).isoformat() if d.updated_at else None,
    }


async def admin_list_widgets(
    session: AsyncSession,
    *,
    preview_role: str | None = None,
    preview_plan: str | None = None,
) -> dict[str, Any]:
    """List all widget definitions, role overrides, plans & optional role layout preview."""
    await seed_capabilities(session)
    await seed_widgets(session)
    defs = list(
        (
            await session.scalars(
                select(WidgetDefinition).order_by(
                    WidgetDefinition.default_order.asc(), WidgetDefinition.key.asc()
                )
            )
        ).all()
    )
    overrides = list((await session.scalars(select(RoleDefaultWidgetConfig))).all())
    ov_by_widget: dict[str, list[RoleDefaultWidgetConfig]] = {}
    for ov in overrides:
        ov_by_widget.setdefault(ov.widget_key, []).append(ov)

    caps = await list_capabilities(session)
    caps_by_key = {c.key: c for c in caps}
    plans = list((await session.scalars(select(Plan).order_by(Plan.sort_order.asc(), Plan.id.asc()))).all())
    await session.commit()

    preview: list[dict[str, Any]] | None = None
    if preview_role:
        norm_role = preview_role.strip().lower()
        if norm_role not in KNOWN_ROLES:
            raise HTTPException(status_code=422, detail=f"نقش نامعتبر برای پیش‌نمایش: {preview_role}")
        norm_plan = (preview_plan or "trial").strip().lower()
        preview = []
        for d in defs:
            ov = next((r for r in ov_by_widget.get(d.key, []) if r.role_code == norm_role), None)
            allowed, reason = is_widget_allowed_for(
                d,
                role=norm_role,
                plan_code=norm_plan,
                capabilities_by_key=caps_by_key,
                role_override=ov,
            )
            eff = _effective_role_defaults(d, ov)
            preview.append(
                {
                    "key": d.key,
                    "title_fa": d.title_fa,
                    "visible": allowed,
                    "hidden_reason": reason,
                    "is_pinned": eff["is_pinned"],
                    "column": eff["column"],
                    "span": eff["span"],
                    "order": eff["order"],
                }
            )
        preview.sort(key=lambda x: (x["order"], x["column"], x["key"]))

    return {
        "widgets": [_serialize_admin_widget(d, ov_by_widget.get(d.key, []), caps_by_key) for d in defs],
        "known_roles": list(KNOWN_ROLES),
        "known_plans": [{"code": "trial", "name": "آزمایشی (trial)"}]
        + [{"code": p.code, "name": p.name} for p in plans],
        "capabilities": [{"key": c.key, "title_fa": c.title_fa, "is_enabled": bool(c.is_enabled)} for c in caps],
        "preview": preview,
    }


async def admin_update_widget(
    session: AsyncSession,
    *,
    widget_key: str,
    actor_label: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update a widget definition (and optional per-role override) and record AdminActionLog."""
    await seed_capabilities(session)
    await seed_widgets(session)
    defn = await session.get(WidgetDefinition, widget_key)
    if defn is None:
        raise HTTPException(status_code=404, detail=f"ویجت «{widget_key}» یافت نشد.")

    caps = await list_capabilities(session)
    caps_by_key = {c.key: c for c in caps}

    changes: dict[str, Any] = {}

    if "title_fa" in updates and updates["title_fa"] is not None:
        title_fa = str(updates["title_fa"]).strip()
        if not title_fa:
            raise HTTPException(status_code=422, detail="عنوان فارسی ویجت نمی‌تواند خالی باشد.")
        defn.title_fa = title_fa
        changes["title_fa"] = title_fa

    if "description_fa" in updates and updates["description_fa"] is not None:
        defn.description_fa = str(updates["description_fa"]).strip()
        changes["description_fa"] = defn.description_fa

    if "is_enabled" in updates and updates["is_enabled"] is not None:
        defn.is_enabled = bool(updates["is_enabled"])
        changes["is_enabled"] = defn.is_enabled

    if "is_pinned" in updates and updates["is_pinned"] is not None:
        defn.is_pinned = bool(updates["is_pinned"])
        changes["is_pinned"] = defn.is_pinned

    if "default_column" in updates and updates["default_column"] is not None:
        col = int(updates["default_column"])
        if col not in (1, 2, 3):
            raise HTTPException(status_code=422, detail="ستون پیش‌فرض باید ۱، ۲ یا ۳ باشد.")
        defn.default_column = col
        changes["default_column"] = col

    if "default_span" in updates and updates["default_span"] is not None:
        span = int(updates["default_span"])
        if span not in (1, 2, 3):
            raise HTTPException(status_code=422, detail="عرض پیش‌فرض باید ۱، ۲ یا ۳ باشد.")
        defn.default_span = span
        changes["default_span"] = span

    if "default_order" in updates and updates["default_order"] is not None:
        order = int(updates["default_order"])
        if order < 0 or order > 10000:
            raise HTTPException(status_code=422, detail="ترتیب پیش‌فرض خارج از بازهٔ مجاز است.")
        defn.default_order = order
        changes["default_order"] = order

    if "allowed_roles" in updates and updates["allowed_roles"] is not None:
        roles = _normalize_str_list(updates["allowed_roles"])
        invalid = [r for r in roles if r not in KNOWN_ROLES]
        if invalid:
            raise HTTPException(status_code=422, detail=f"نقش نامعتبر: {', '.join(invalid)}")
        defn.allowed_roles_json = roles
        changes["allowed_roles"] = roles

    if "allowed_plans" in updates and updates["allowed_plans"] is not None:
        plans = _normalize_str_list(updates["allowed_plans"])
        defn.allowed_plans_json = plans
        changes["allowed_plans"] = plans

    if "required_capability" in updates:
        req_cap = updates["required_capability"]
        if req_cap is None or str(req_cap).strip() == "":
            defn.required_capability = None
            changes["required_capability"] = None
        else:
            key = str(req_cap).strip()
            if key not in caps_by_key:
                raise HTTPException(status_code=422, detail=f"قابلیت «{key}» در رجیستری وجود ندارد.")
            defn.required_capability = key
            changes["required_capability"] = key

    now = datetime.now(timezone.utc)
    if "role_override" in updates and updates["role_override"] is not None:
        ov_data = updates["role_override"]
        rc = str(ov_data.get("role_code") or "").strip().lower()
        if rc not in KNOWN_ROLES:
            raise HTTPException(status_code=422, detail=f"نقش نامعتبر در override: {rc}")
        existing_ov = await session.scalar(
            select(RoleDefaultWidgetConfig).where(
                RoleDefaultWidgetConfig.role_code == rc,
                RoleDefaultWidgetConfig.widget_key == widget_key,
            )
        )
        if ov_data.get("clear"):
            if existing_ov is not None:
                await session.delete(existing_ov)
            changes["role_override_cleared"] = rc
        else:
            col_i = int(ov_data.get("column_index", defn.default_column))
            if col_i not in (1, 2, 3):
                raise HTTPException(status_code=422, detail="ستون override باید ۱، ۲ یا ۳ باشد.")
            ord_i = int(ov_data.get("sort_order", defn.default_order))
            if existing_ov is None:
                existing_ov = RoleDefaultWidgetConfig(
                    role_code=rc,
                    widget_key=widget_key,
                    is_enabled=bool(ov_data.get("is_enabled", True)),
                    is_pinned=bool(ov_data.get("is_pinned", False)),
                    column_index=col_i,
                    sort_order=ord_i,
                    updated_at=now,
                )
                session.add(existing_ov)
            else:
                existing_ov.is_enabled = bool(ov_data.get("is_enabled", existing_ov.is_enabled))
                existing_ov.is_pinned = bool(ov_data.get("is_pinned", existing_ov.is_pinned))
                existing_ov.column_index = col_i
                existing_ov.sort_order = ord_i
                existing_ov.updated_at = now
            changes["role_override"] = {
                "role_code": rc,
                "is_enabled": existing_ov.is_enabled,
                "is_pinned": existing_ov.is_pinned,
                "column_index": existing_ov.column_index,
                "sort_order": existing_ov.sort_order,
            }

    defn.updated_at = now
    session.add(
        AdminActionLog(
            actor=actor_label,
            action="widget.update",
            target=widget_key,
            payload_json=changes,
            created_at=now,
        )
    )
    await session.flush()

    role_overrides = list(
        (
            await session.scalars(
                select(RoleDefaultWidgetConfig).where(
                    RoleDefaultWidgetConfig.widget_key == widget_key
                )
            )
        ).all()
    )
    await session.commit()
    return {"widget": _serialize_admin_widget(defn, role_overrides, caps_by_key)}
