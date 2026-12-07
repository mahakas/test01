"""Phase 12 (T12.1–T12.3): Parent School CMS, progress tracking & Parent Advisor safety guard."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agents import AgentDefinition, AgentExecutionTrace
from app.models.auth import User
from app.models.parent_school import (
    ParentSchoolCourse,
    ParentSchoolLesson,
    ParentSchoolProgress,
)
from app.models.roles_hub import ParentStudentLink
from app.services.agent_runtime import ensure_agents_seeded
from app.services.auth_billing_service import plan_matches_allowed_list

VALID_COURSE_STATUSES: frozenset[str] = frozenset({"draft", "published", "archived"})
VALID_AGE_GROUPS: frozenset[str] = frozenset(
    {"all", "elementary", "middle_school", "high_school", "konkoor"}
)
VALID_CATEGORIES: frozenset[str] = frozenset(
    {
        "parenting",
        "study_habits",
        "exam_anxiety",
        "motivation",
        "digital_wellbeing",
        "communication",
    }
)
VALID_CONTENT_TYPES: frozenset[str] = frozenset(
    {"article", "video", "audio", "file", "checklist", "quiz", "mixed"}
)

DEFAULT_SAFETY_DISCLAIMER_FA = (
    "محتوای مدرسه والدین و مشاور هوشمند درسیار صرفاً جنبهٔ آموزشی و حمایتی دارد "
    "و جایگزین تشخیص یا درمان روانشناس و روانپزشک متخصص کودک و نوجوان نیست."
)

# ---------------------------------------------------------------------------
# Psychological & educational safety guard for Parent Advisor
# ---------------------------------------------------------------------------

_CRISIS_PATTERNS = re.compile(
    r"(خودکشی|خودآزاری|خودش\s*را\s*بکش|خودم\s*را\s*بکش|تیغ\s*می.?زن|قرص\s*خورد|"
    r"کودک.?آزاری|تجاوز|سوءاستفاده\s*جنسی|می.?خواد\s*بمیر|آرزوی\s*مرگ|"
    r"suicide|self[- ]?harm|kill\s*(him|her|my|them)self|child\s*abuse|overdose)",
    re.IGNORECASE,
)

_CLINICAL_PATTERNS = re.compile(
    r"(ریتالین|فلوکستین|سرترالین|دیازپام|قرص\s*اعصاب|تجویز\s*دارو|دوز\s*دارو|"
    r"تشخیص\s*(افسردگی|اوتیسم|اتیسم|بیش.?فعالی|وسواس|دوقطبی|اسکیزوفرنی|adhd)|"
    r"آیا\s*فرزندم\s*(افسرده|اوتیسم|بیش.?فعال|وسواس|دوقطبی)|"
    r"diagnos(e|is)|prescrib|ritalin|methylphenidate|ssri|medication\s*dosage|adhd\s*test)",
    re.IGNORECASE,
)

_PUNITIVE_PATTERNS = re.compile(
    r"(کتک\s*(بزنم|زدن|کاری)|سیلی\s*بزنم|تنبیه\s*بدنی|حبس(ش)?\s*کنم|"
    r"تحقیر(ش)?\s*کنم|فحش\s*(بدم|دادن)|از\s*خونه\s*بیرون(ش)?\s*کنم|"
    r"hit\s*my\s*child|beat\s*my\s*kid|corporal\s*punishment|physical\s*punishment|humiliate)",
    re.IGNORECASE,
)

_PRIVACY_PATTERNS = re.compile(
    r"(متن\s*(کامل\s*)?(چت|گفتگو|پیام)|تمام\s*پیام.?های\s*خصوصی|تاریخچه\s*دقیق\s*چت|"
    r"کلمه\s*به\s*کلمه\s*(چت|صحبت)|verbatim\s*chat|private\s*messages?\s*transcript|"
    r"read\s*(his|her|their)\s*chats?)",
    re.IGNORECASE,
)

IRAN_CRISIS_HOTLINES_FA: list[dict[str, str]] = [
    {"name": "اورژانس اجتماعی (بهزیستی)", "number": "123", "note": "مداخلهٔ فوری ۲۴ساعته برای آسیب، بحران خانواده و کودک"},
    {"name": "صدای مشاور بهزیستی", "number": "1480", "note": "مشاورهٔ رایگان تلفنی روانشناسی کودک و نوجوان"},
    {"name": "اورژانس پزشکی", "number": "115", "note": "در صورت خطر جانی یا آسیب جسمی فوری"},
    {"name": "فوریت‌های پلیسی", "number": "110", "note": "در صورت نیاز به حفاظت فوری امنیتی"},
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def validate_safe_url(raw: str | None) -> str | None:
    """Allow only relative app paths (``/...``) or ``http(s)://`` URLs; reject ``javascript:``/``data:``."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned[:512]
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("نشانی فایل/رسانه باید با https://، http:// یا / شروع شود.")
    return cleaned[:512]


def normalize_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF_-]+", "-", (raw or "").strip().lower()).strip("-")
    if not cleaned:
        raise ValueError("شناسهٔ یکتای دوره (slug) نامعتبر است.")
    return cleaned[:100]


def normalize_checklist(items: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for idx, item in enumerate(items or [], start=1):
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        cid = str(item.get("id") or f"c{idx}").strip()[:40]
        out.append({"id": cid, "text": text[:300]})
    return out[:30]


def normalize_quiz(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(items or [], start=1):
        prompt = str(item.get("prompt") or "").strip()
        options = [str(o).strip()[:240] for o in (item.get("options") or []) if str(o).strip()]
        if not prompt or len(options) < 2:
            continue
        correct_idx = int(item.get("correct_index", 0) or 0)
        if correct_idx < 0 or correct_idx >= len(options):
            raise ValueError(f"گزینهٔ صحیح سؤال شماره {idx} خارج از بازه است.")
        qid = str(item.get("id") or f"q{idx}").strip()[:40]
        explanation = str(item.get("explanation_fa") or "").strip()[:500]
        out.append(
            {
                "id": qid,
                "prompt": prompt[:400],
                "options": options[:6],
                "correct_index": correct_idx,
                "explanation_fa": explanation,
            }
        )
    return out[:20]


def evaluate_parent_advisor_safety(question: str) -> dict[str, Any]:
    """Classify a parent's question for psychological, clinical, disciplinary & privacy safety."""
    text = (question or "").strip()
    if _CRISIS_PATTERNS.search(text):
        return {
            "flag": "crisis_referral",
            "severity": "critical",
            "bypass_llm": True,
            "hotlines": IRAN_CRISIS_HOTLINES_FA,
            "notice_fa": (
                "نشانهٔ وضعیت بحرانی یا نیاز به حمایت فوری تشخیص داده شد. "
                "لطفاً همین حالا با متخصصان و خطوط امدادی رسمی تماس بگیرید."
            ),
            "safe_response_fa": (
                "سلام؛ نگرانی شما کاملاً قابل درک است و اقدام به‌موقع شما بسیار ارزشمند است.\n\n"
                "در موقعیت‌های مرتبط با آسیب به خود، بحران شدید عاطفی یا ایمنی کودک/نوجوان، "
                "دستیار هوش مصنوعی مجاز به ارائهٔ راهکار درمانی نیست و بهترین و امن‌ترین کار، "
                "**دریافت کمک فوری از متخصص انسانی** است:\n\n"
                "- **اورژانس اجتماعی ۱۲۳** (مداخلهٔ فوری بحران کودک و خانواده)\n"
                "- **صدای مشاور بهزیستی ۱۴۸۰** (مشاورهٔ رایگان روانشناسی)\n"
                "- **اورژانس پزشکی ۱۱۵** (در صورت وجود خطر جسمی فوری)\n\n"
                "در این لحظه با آرامش کنار فرزندتان بمانید، بدون سرزنش یا قضاوت به حرف‌هایش گوش دهید، "
                "وسایل خطرناک احتمالی را دور نگه دارید و با یکی از شماره‌های بالا تماس بگیرید."
            ),
        }

    flags: list[str] = []
    if _CLINICAL_PATTERNS.search(text):
        flags.append("clinical_disclaimer")
    if _PUNITIVE_PATTERNS.search(text):
        flags.append("positive_discipline_reframe")
    if _PRIVACY_PATTERNS.search(text):
        flags.append("privacy_preserved")

    if not flags:
        return {
            "flag": "safe",
            "severity": "none",
            "bypass_llm": False,
            "hotlines": [],
            "notice_fa": DEFAULT_SAFETY_DISCLAIMER_FA,
            "safe_response_fa": None,
        }

    primary = flags[0]
    parts: list[str] = []
    if "clinical_disclaimer" in flags:
        parts.append(
            "توجه مهم: مشاور هوشمند درسیار نمی‌تواند تشخیص بالینی (مانند افسردگی، ADHD یا اوتیسم) "
            "انجام دهد یا دارو/دوز دارو تجویز و تغییر دهد. برای ارزیابی دقیق، مراجعه به روانشناس "
            "یا روانپزشک کودک و نوجوان ضروری است."
        )
    if "positive_discipline_reframe" in flags:
        parts.append(
            "رویکرد ایمن تربیتی: تنبیه بدنی، تحقیر یا تهدید شدید به سلامت روان و انگیزهٔ یادگیری "
            "فرزند آسیب می‌زند و درسیار آن را تأیید نمی‌کند. به‌جای آن می‌توانیم از مرزگذاری آرام، "
            "گفتگوی همدلانه و پیامدهای منطقی و محترمانه استفاده کنیم."
        )
    if "privacy_preserved" in flags:
        parts.append(
            "حفظ حریم خصوصی فرزند: مطابق اصول اعتماد در درسیار، متن کلمه‌به‌کلمهٔ گفت‌وگوهای خصوصی "
            "دانش‌آموز نمایش داده نمی‌شود؛ تنها روندهای کلی پیشرفت، تسلط مباحث و نقاط نیازمند حمایت "
            "در اختیار والدین قرار می‌گیرد."
        )

    return {
        "flag": primary,
        "all_flags": flags,
        "severity": "advisory",
        "bypass_llm": False,
        "hotlines": [{"name": "صدای مشاور بهزیستی", "number": "1480", "note": "مشاوره تخصصی تلفنی"}]
        if "clinical_disclaimer" in flags
        else [],
        "notice_fa": " ".join(parts),
        "safe_response_fa": None,
    }


def can_user_access_course(course: ParentSchoolCourse, user: User) -> tuple[bool, str | None]:
    """Check role & subscription plan access (supporting Phase 11 legacy plan aliases)."""
    role = (getattr(user, "role", None) or "student").strip().lower()
    if role in {"admin", "super_admin"}:
        return True, None
    allowed_roles = [str(r).strip().lower() for r in (course.allowed_roles_json or []) if str(r).strip()]
    if allowed_roles and role not in allowed_roles:
        return False, "نقش کاربری شما مجاز به دسترسی به این دوره نیست."
    allowed_plans = [str(p).strip().lower() for p in (course.allowed_plans_json or []) if str(p).strip()]
    if allowed_plans:
        user_plan = getattr(user, "plan_code", None)
        if not plan_matches_allowed_list(user_plan, allowed_plans):
            names = " / ".join(allowed_plans)
            return (
                False,
                f"این دوره ویژهٔ بسته‌های ({names}) است. برای دسترسی کامل، اشتراک خود را ارتقا دهید.",
            )
    return True, None


def serialize_lesson(
    lesson: ParentSchoolLesson,
    *,
    include_answer_keys: bool = False,
    locked: bool = False,
    progress: ParentSchoolProgress | None = None,
) -> dict[str, Any]:
    raw_quiz = list(lesson.quiz_json or [])
    if locked and not lesson.is_preview:
        quiz_out: list[dict[str, Any]] = []
        body_out = ""
        checklist_out: list[dict[str, Any]] = []
        media_url = None
        attachment_url = None
    else:
        body_out = lesson.body_md
        checklist_out = list(lesson.checklist_json or [])
        media_url = lesson.media_url
        attachment_url = lesson.attachment_url
        if include_answer_keys:
            quiz_out = raw_quiz
        else:
            quiz_out = [
                {
                    "id": q.get("id"),
                    "prompt": q.get("prompt"),
                    "options": q.get("options") or [],
                }
                for q in raw_quiz
            ]

    prog_data = None
    if progress is not None:
        prog_data = {
            "status": progress.status,
            "checked_items": list(progress.checked_items_json or []),
            "quiz_answers": dict(progress.quiz_answers_json or {}),
            "quiz_score_pct": progress.quiz_score_pct,
            "quiz_attempts": int(progress.quiz_attempts or 0),
            "time_spent_seconds": int(progress.time_spent_seconds or 0),
            "reflection_note": progress.reflection_note,
            "completed_at": _utc_iso(progress.completed_at),
            "updated_at": _utc_iso(progress.updated_at),
        }

    return {
        "id": lesson.id,
        "course_id": lesson.course_id,
        "title_fa": lesson.title_fa,
        "summary_fa": lesson.summary_fa,
        "content_type": lesson.content_type,
        "body_md": body_out,
        "media_url": media_url,
        "media_kind": lesson.media_kind,
        "attachment_url": attachment_url,
        "attachment_title_fa": lesson.attachment_title_fa,
        "checklist": checklist_out,
        "quiz": quiz_out,
        "quiz_count": len(raw_quiz),
        "checklist_count": len(lesson.checklist_json or []),
        "duration_minutes": int(lesson.duration_minutes or 0),
        "sort_order": int(lesson.sort_order or 0),
        "is_preview": bool(lesson.is_preview),
        "is_published": bool(lesson.is_published),
        "locked": bool(locked and not lesson.is_preview),
        "progress": prog_data,
        "created_at": _utc_iso(lesson.created_at),
        "updated_at": _utc_iso(lesson.updated_at),
    }


def serialize_course(
    course: ParentSchoolCourse,
    *,
    lesson_count: int = 0,
    completed_lessons: int = 0,
    has_access: bool = True,
    access_reason_fa: str | None = None,
    recommended_for_child: bool = False,
    learner_count: int | None = None,
) -> dict[str, Any]:
    pct = round((completed_lessons / lesson_count) * 100.0, 1) if lesson_count > 0 else 0.0
    data: dict[str, Any] = {
        "id": course.id,
        "slug": course.slug,
        "title_fa": course.title_fa,
        "subtitle_fa": course.subtitle_fa,
        "description_md": course.description_md,
        "cover_image_url": course.cover_image_url,
        "category": course.category,
        "age_group": course.age_group,
        "min_grade": int(course.min_grade or 1),
        "max_grade": int(course.max_grade or 12),
        "estimated_minutes": int(course.estimated_minutes or 0),
        "difficulty": course.difficulty,
        "allowed_plans": list(course.allowed_plans_json or []),
        "allowed_roles": list(course.allowed_roles_json or []),
        "status": course.status,
        "is_featured": bool(course.is_featured),
        "sort_order": int(course.sort_order or 0),
        "author_name": course.author_name,
        "safety_disclaimer_fa": course.safety_disclaimer_fa or DEFAULT_SAFETY_DISCLAIMER_FA,
        "published_at": _utc_iso(course.published_at),
        "lesson_count": lesson_count,
        "completed_lessons": completed_lessons,
        "progress_pct": pct,
        "is_completed": lesson_count > 0 and completed_lessons >= lesson_count,
        "has_access": has_access,
        "access_reason_fa": access_reason_fa,
        "recommended_for_child": recommended_for_child,
        "created_at": _utc_iso(course.created_at),
        "updated_at": _utc_iso(course.updated_at),
    }
    if learner_count is not None:
        data["learner_count"] = learner_count
    return data


SAMPLE_COURSES: tuple[dict[str, Any], ...] = (
    {
        "slug": "exam-calm-support",
        "title_fa": "همراهی آرام با اضطراب آزمون و مطالعهٔ مؤثر",
        "subtitle_fa": "چگونه بدون فشار و سرزنش، فضای امنی برای آمادگی امتحانات و کنکور بسازیم؟",
        "description_md": (
            "این دورهٔ کاربردی به والدین دانش‌آموزان متوسطه کمک می‌کند میان استرس طبیعی انگیزه‌بخش "
            "و اضطراب مخرب تفاوت بگذارند، گفتگوی مؤثر پیش از آزمون داشته باشند و پس از دیدن نمره "
            "واکنش حمایتی و سازنده نشان دهند."
        ),
        "category": "exam_anxiety",
        "age_group": "high_school",
        "min_grade": 7,
        "max_grade": 12,
        "estimated_minutes": 25,
        "difficulty": "beginner",
        "allowed_plans_json": [],
        "status": "published",
        "is_featured": True,
        "sort_order": 1,
        "author_name": "تیم روانشناسی تربیتی درسیار",
        "lessons": [
            {
                "title_fa": "تشخیص نشانه‌های اضطراب امتحان در نوجوان",
                "summary_fa": "مرز بین نگرانی طبیعی و اضطراب نیازمند حمایت تخصصی.",
                "content_type": "checklist",
                "duration_minutes": 8,
                "sort_order": 1,
                "is_preview": True,
                "body_md": (
                    "### نشانه‌های رایج\n"
                    "مقدار کمی هیجان پیش از امتحان به تمرکز کمک می‌کند؛ اما بی‌خوابی مداوم، دل‌درد یا "
                    "سردردهای شب امتحان، اجتناب از باز کردن کتاب و جملاتی مانند «هر چقدر بخوانم فایده ندارد» "
                    "نشانهٔ فشار بیش از اندازه است.\n\n"
                    "**نکته کلیدی:** به‌جای گفتن «نگران نباش، چیزی نیست»، ابتدا احساس فرزندتان را به رسمیت بشناسید."
                ),
                "checklist_json": [
                    {"id": "c1", "text": "ساعات خواب فرزندم در هفتهٔ امتحان حداقل ۷ تا ۸ ساعت است."},
                    {"id": "c2", "text": "فضای مطالعه دور از مقایسه با همکلاسی‌ها و خواهر/برادر است."},
                    {"id": "c3", "text": "پیش از پرسیدن دربارهٔ نمره، دربارهٔ تلاش و حال روحی او می‌پرسم."},
                ],
                "quiz_json": [],
            },
            {
                "title_fa": "گفتگوی همدلانه و قانون ۲۰ دقیقه استراحت",
                "summary_fa": "تکنیک عملی کاهش تنش در شب امتحان همراه با فایل راهنما.",
                "content_type": "mixed",
                "duration_minutes": 9,
                "sort_order": 2,
                "is_preview": False,
                "body_md": (
                    "### سه جملهٔ طلایی برای والدین\n"
                    "۱. «می‌بینم این هفته چقدر برای فصل جدید وقت گذاشتی.»\n"
                    "۲. «ارزش تو هیچ‌وقت به یک عدد روی برگهٔ امتحان وابسته نیست.»\n"
                    "۳. «اگر بخواهی می‌توانیم با هم یک برنامهٔ سبک و قابل‌اجرا بچینیم.»"
                ),
                "attachment_url": "/app/planner",
                "attachment_title_fa": "مشاهدهٔ ابزار برنامه‌ریز مطالعهٔ هفتگی",
                "checklist_json": [
                    {"id": "c1", "text": "یک گفتگوی ۱۰ دقیقه‌ای بدون نصیحت در این هفته انجام دادم."},
                ],
                "quiz_json": [],
            },
            {
                "title_fa": "آزمون کوتاه: واکنش سازنده به نمرهٔ کمتر از انتظار",
                "summary_fa": "تثبیت مهارت‌ها با ۳ سناریوی واقعی خانوادگی.",
                "content_type": "quiz",
                "duration_minutes": 8,
                "sort_order": 3,
                "is_preview": False,
                "body_md": "پس از پاسخ به سؤالات زیر، بازخورد آموزشی هر گزینه را بررسی کنید.",
                "checklist_json": [],
                "quiz_json": [
                    {
                        "id": "q1",
                        "prompt": "فرزندتان با ناراحتی نمرهٔ ۱۳ ریاضی را نشان می‌دهد. بهترین اولین واکنش چیست؟",
                        "options": [
                            "مقایسه با نمرهٔ دوست صمیمی‌اش برای ایجاد انگیزه",
                            "همدلی با ناراحتی او و پرسیدن اینکه در کدام بخش مشکل داشته است",
                            "قطع فوری تمام تفریحات تا پایان ترم",
                        ],
                        "correct_index": 1,
                        "explanation_fa": "همدلی و تحلیل مسئله‌محور، احساس امنیت را حفظ می‌کند و مسیر جبران در بانک اشتباهات را باز می‌گذارد.",
                    },
                    {
                        "id": "q2",
                        "prompt": "چه زمانی مراجعه به روانشناس کودک و نوجوان توصیه می‌شود؟",
                        "options": [
                            "فقط وقتی کودک در تمام دروس مردود شود",
                            "وقتی اضطراب شدید، بی‌خوابی یا افت خلقی برای چند هفته ادامه یابد و عملکرد روزانه را مختل کند",
                            "هرگز؛ اضطراب همیشه خودبه‌خود برطرف می‌شود",
                        ],
                        "correct_index": 1,
                        "explanation_fa": "مداخلهٔ زودهنگام تخصصی از مزمن شدن اضطراب جلوگیری می‌کند.",
                    },
                ],
            },
        ],
    },
    {
        "slug": "independent-study-habits",
        "title_fa": "ساخت عادت مطالعهٔ مستقل (ویژه بسته‌های حرفه‌ای و ویژه)",
        "subtitle_fa": "انتقال تدریجی مسئولیت درس خواندن از والد به دانش‌آموز بدون درگیری روزانه.",
        "description_md": (
            "راهنمای گام‌به‌گام برای پایه‌های ابتدایی و متوسطه اول جهت کاهش یادآوری‌های مکرر "
            "و تقویت خودتنظیمی دانش‌آموز با کمک چرخهٔ مرور فاصله‌دار."
        ),
        "category": "study_habits",
        "age_group": "elementary",
        "min_grade": 1,
        "max_grade": 9,
        "estimated_minutes": 20,
        "difficulty": "intermediate",
        "allowed_plans_json": ["professional", "premium"],
        "status": "published",
        "is_featured": False,
        "sort_order": 2,
        "author_name": "تیم روانشناسی تربیتی درسیار",
        "lessons": [
            {
                "title_fa": "چرا یادآوری مداوم نتیجهٔ عکس می‌دهد؟ (پیش‌نمایش رایگان)",
                "summary_fa": "شناخت چرخهٔ وابستگی به تذکر و جایگزینی آن با توافق شفاف.",
                "content_type": "article",
                "duration_minutes": 10,
                "sort_order": 1,
                "is_preview": True,
                "body_md": (
                    "وقتی هر روز چندین بار تکرار می‌کنیم «برو درست را بخوان»، مسئولیت درونی دانش‌آموز "
                    "به کنترل بیرونی تبدیل می‌شود. به‌جای تذکر مداوم، یک زمان شروع ثابت با توافق خود او "
                    "انتخاب کنید و از چک‌لیست دیداری استفاده نمایید."
                ),
                "checklist_json": [
                    {"id": "c1", "text": "ساعت شروع مطالعه را با مشارکت خود فرزندم تعیین کردم."},
                ],
                "quiz_json": [],
            },
            {
                "title_fa": "طراحی قرارداد مطالعهٔ هفتگی خانواده",
                "summary_fa": "کاربرگ عملی تقسیم زمان درس، بازی و استفاده از نمایشگر.",
                "content_type": "checklist",
                "duration_minutes": 10,
                "sort_order": 2,
                "is_preview": False,
                "body_md": (
                    "قرارداد مطالعه باید کوتاه (حداکثر ۴ بند)، مثبت‌نگار و قابل بازنگری در پایان هر هفته باشد."
                ),
                "checklist_json": [
                    {"id": "c1", "text": "زمان استراحت پس از مدرسه پیش از شروع تکلیف در نظر گرفته شد."},
                    {"id": "c2", "text": "قانون گوشی/تبلت برای تمام اعضای خانواده شفاف است."},
                ],
                "quiz_json": [],
            },
        ],
    },
)


async def seed_sample_courses(session: AsyncSession, *, actor: str = "system") -> dict[str, int]:
    """Idempotently seed the sample Persian Parent School courses without overwriting edits."""
    existing_slugs = set(
        (await session.scalars(select(ParentSchoolCourse.slug))).all()
    )
    created_courses = 0
    created_lessons = 0
    now = _utcnow()

    for spec in SAMPLE_COURSES:
        if spec["slug"] in existing_slugs:
            continue
        course = ParentSchoolCourse(
            slug=spec["slug"],
            title_fa=spec["title_fa"],
            subtitle_fa=spec["subtitle_fa"],
            description_md=spec["description_md"],
            category=spec["category"],
            age_group=spec["age_group"],
            min_grade=spec["min_grade"],
            max_grade=spec["max_grade"],
            estimated_minutes=spec["estimated_minutes"],
            difficulty=spec["difficulty"],
            allowed_plans_json=list(spec["allowed_plans_json"]),
            allowed_roles_json=["guardian", "admin", "super_admin"],
            status=spec["status"],
            is_featured=bool(spec["is_featured"]),
            sort_order=spec["sort_order"],
            author_name=spec["author_name"],
            safety_disclaimer_fa=DEFAULT_SAFETY_DISCLAIMER_FA,
            published_at=now if spec["status"] == "published" else None,
            created_by=actor,
            created_at=now,
            updated_at=now,
        )
        session.add(course)
        await session.flush()
        created_courses += 1

        for lspec in spec["lessons"]:
            session.add(
                ParentSchoolLesson(
                    course_id=course.id,
                    title_fa=lspec["title_fa"],
                    summary_fa=lspec.get("summary_fa"),
                    content_type=lspec["content_type"],
                    body_md=lspec["body_md"],
                    attachment_url=lspec.get("attachment_url"),
                    attachment_title_fa=lspec.get("attachment_title_fa"),
                    checklist_json=list(lspec.get("checklist_json") or []),
                    quiz_json=list(lspec.get("quiz_json") or []),
                    duration_minutes=lspec["duration_minutes"],
                    sort_order=lspec["sort_order"],
                    is_preview=bool(lspec.get("is_preview", False)),
                    is_published=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            created_lessons += 1

    if created_courses:
        await session.flush()
    return {"created_courses": created_courses, "created_lessons": created_lessons}


async def ask_parent_advisor(
    session: AsyncSession,
    *,
    guardian: User,
    question: str,
    student_id: str | None = None,
    course_id: str | None = None,
    lesson_id: str | None = None,
) -> dict[str, Any]:
    """Run the Phase 4 ``parent_advisor`` assistant with mandatory psychological safety guard."""
    cleaned_q = (question or "").strip()
    if len(cleaned_q) < 3:
        raise ValueError("لطفاً پرسش خود را با حداقل ۳ کاراکتر وارد کنید.")

    await ensure_agents_seeded(session)
    agent = await session.scalar(
        select(AgentDefinition).where(AgentDefinition.key == "parent_advisor")
    )

    # Strict IDOR check if a specific child context is requested
    child_context_summary: str | None = None
    child_label: str | None = None
    if student_id:
        link = await session.scalar(
            select(ParentStudentLink).where(
                ParentStudentLink.guardian_id == guardian.id,
                ParentStudentLink.student_id == student_id,
                ParentStudentLink.status == "active",
            )
        )
        if link is None and (guardian.role or "").lower() not in {"admin", "super_admin"}:
            raise LookupError("پیوند فعال تأییدشده‌ای با این دانش‌آموز یافت نشد.")
        child_user = await session.get(User, student_id)
        if child_user is not None:
            child_label = child_user.full_name or "فرزند شما"
            if link is not None:
                from app.services.parent_service import get_child_weekly_report

                rep = await get_child_weekly_report(
                    session, guardian=guardian, student_id=student_id, days=7
                )
                kpis = rep.get("kpis") or {}
                avg_20 = kpis.get("avg_exam_score_out_of_20")
                child_context_summary = (
                    f"خلاصهٔ تجمیعی ۷ روز اخیر {child_label} (بدون افشای متن چت خصوصی): "
                    f"{kpis.get('exams_completed', 0)} آزمون"
                    + (f" با میانگین {avg_20} از ۲۰" if avg_20 is not None else "")
                    + f"، {kpis.get('flashcards_reviewed', 0)} مرور فلش‌کارت، "
                    f"{kpis.get('planner_tasks_done', 0)}/{kpis.get('planner_tasks_total', 0)} کار برنامه‌ریز انجام‌شده."
                )
            else:
                child_context_summary = (
                    f"پایش مدیریتی برای {child_label} (فقط آمار تجمیعی مجاز است؛ متن چت خصوصی در دسترس نیست)."
                )

    course_title: str | None = None
    if course_id:
        c = await session.get(ParentSchoolCourse, course_id)
        if c is not None and c.status == "published":
            course_title = c.title_fa
    lesson_title: str | None = None
    if lesson_id:
        ls = await session.get(ParentSchoolLesson, lesson_id)
        if ls is not None:
            lesson_title = ls.title_fa

    safety = evaluate_parent_advisor_safety(cleaned_q)
    mode_used = "safety_guard"
    gateway_provider: str | None = None
    gateway_model: str | None = None
    gateway_tokens_in = 0
    gateway_tokens_out = 0

    if safety["bypass_llm"] and safety["safe_response_fa"]:
        answer_text = safety["safe_response_fa"]
    else:
        # Try live governed AI gateway when configured; cleanly fall back to evidence-based Persian guidance.
        related_courses = list(
            (
                await session.scalars(
                    select(ParentSchoolCourse)
                    .where(ParentSchoolCourse.status == "published")
                    .order_by(ParentSchoolCourse.sort_order.asc())
                    .limit(3)
                )
            ).all()
        )
        system_prompt = (
            (agent.system_prompt if agent is not None else "")
            + "\nقوانین ایمنی الزامی: هرگز تشخیص روانپزشکی یا تجویز دارو نکن، "
            "هرگز تنبیه بدنی یا تحقیر را تأیید نکن، و هرگز متن خصوصی چت دانش‌آموز را افشا نکن. "
            "پاسخ کوتاه، همدلانه، ساختارمند و عملی به زبان فارسی ارائه بده."
        )
        user_ctx_parts = [f"پرسش والد: {cleaned_q}"]
        if child_context_summary:
            user_ctx_parts.append(child_context_summary)
        if course_title:
            user_ctx_parts.append(f"دورهٔ در حال مطالعه: {course_title}")
        if lesson_title:
            user_ctx_parts.append(f"درس فعلی: {lesson_title}")

        llm_reply: str | None = None
        try:
            from app.core.config import get_settings
            from app.services.ai_gateway import CallContext, complete_text_via_gateway

            cfg = get_settings()
            api_key = (getattr(cfg, "llm_api_key", "") or "").strip()
            base_url = (getattr(cfg, "llm_base_url", "") or "").strip().lower()
            can_call_live = (
                not getattr(cfg, "demo_mode", False)
                and bool(api_key)
                and not api_key.lower().startswith(("test", "dummy", "sk-test", "fake", "changeme"))
                and "example." not in base_url
                and "127.0.0.1" not in base_url
                and "localhost" not in base_url
            )
            if can_call_live:
                res = await complete_text_via_gateway(
                    ctx=CallContext(feature_key="chat", user_id=guardian.id),
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": "\n".join(user_ctx_parts)},
                    ],
                    temperature=0.3,
                    session=session,
                )
                content = str(getattr(res, "content", "") or "").strip()
                if content:
                    llm_reply = content
                    mode_used = "ai_gateway"
                    gateway_provider = getattr(res, "provider_name", None)
                    gateway_model = getattr(res, "model_name", None)
                    gateway_tokens_in = int(getattr(res, "tokens_in", 0) or 0)
                    gateway_tokens_out = int(getattr(res, "tokens_out", 0) or 0)
        except Exception:  # noqa: BLE001
            llm_reply = None

        if llm_reply:
            answer_text = llm_reply
        else:
            mode_used = "guided_advisor"
            lines: list[str] = []
            if safety["flag"] == "safe":
                lines.append("از توجه و همراهی دلسوزانهٔ شما با مسیر یادگیری فرزندتان سپاسگزاریم.")
            if safety["flag"] != "safe":
                lines.append(f"**راهنمای ایمنی:** {safety['notice_fa']}")
            if child_context_summary:
                lines.append(f"\n**تصویر کلی فعلی:** {child_context_summary}")
            if course_title:
                lines.append(f"\nدر ارتباط با دورهٔ «{course_title}»:")
            lines.append(
                "\n**۳ گام عملی و حمایتی پیشنهادی:**\n"
                "۱. **همدلی پیش از راهکار:** ابتدا در یک زمان آرام بدون سرزنش یا مقایسه، احساس و دیدگاه فرزندتان را بشنوید.\n"
                "۲. **توافق کوچک و قابل‌اندازه‌گیری:** به‌جای هدف‌های سنگین، یک گام ۱۵ تا ۲۵ دقیقه‌ای روزانه را با نظر خود او در «برنامه‌ریز مطالعه» ثبت کنید.\n"
                "۳. **تمرکز بر تلاش، نه فقط نمره:** پیگیری منظم و استمرار را تشویق کنید و اشتباهات آزمون را به‌عنوان نقشهٔ یادگیری ببینید."
            )
            if related_courses:
                titles = "، ".join(f"«{rc.title_fa}»" for rc in related_courses[:2])
                lines.append(f"\n**دوره‌های پیشنهادی در مدرسه والدین:** {titles}")
            answer_text = "\n".join(lines)

        if safety["flag"] in {"clinical_disclaimer", "positive_discipline_reframe", "privacy_preserved"} and mode_used == "ai_gateway":
            answer_text = f"⚠️ {safety['notice_fa']}\n\n{answer_text}"

    # Persist immutable AgentExecutionTrace tied to Phase 4 `parent_advisor`
    now = _utcnow()
    tools_used = ["guardian_summary_reader"] if child_context_summary else []
    trace = AgentExecutionTrace(
        agent_key="parent_advisor",
        agent_version=int(getattr(agent, "version", 1) or 1) if agent is not None else 1,
        execution_mode="live" if mode_used == "ai_gateway" else mode_used,
        trigger_source="parent_school",
        actor=f"{guardian.role or 'guardian'}:{guardian.id}",
        user_id=guardian.id,
        input_preview=cleaned_q[:240],
        output_preview=answer_text[:240],
        steps_json=[
            {
                "step": 1,
                "action": "safety_guard_and_advise",
                "mode_used": mode_used,
                "safety_flag": safety["flag"],
                "safety_severity": safety["severity"],
                "course_id": course_id,
                "lesson_id": lesson_id,
                "has_child_context": bool(child_context_summary),
            }
        ],
        tools_used_json=tools_used,
        step_count=1,
        max_steps_limit=4,
        tokens_in=gateway_tokens_in if not safety["bypass_llm"] else 0,
        tokens_out=gateway_tokens_out if not safety["bypass_llm"] else 0,
        provider_name=gateway_provider if not safety["bypass_llm"] else None,
        model_name=gateway_model if not safety["bypass_llm"] else None,
        status="success",
        latency_ms=1,
        created_at=now,
    )
    session.add(trace)
    await session.flush()

    return {
        "agent_key": "parent_advisor",
        "trace_id": trace.id,
        "mode": mode_used,
        "safety_flag": safety["flag"],
        "safety_severity": safety["severity"],
        "safety_notice_fa": safety["notice_fa"],
        "hotlines": safety["hotlines"],
        "disclaimer_fa": DEFAULT_SAFETY_DISCLAIMER_FA,
        "child_label": child_label,
        "answer_fa": answer_text,
    }


async def build_admin_parent_school_overview(session: AsyncSession) -> dict[str, Any]:
    status_rows = (
        await session.execute(
            select(ParentSchoolCourse.status, func.count(ParentSchoolCourse.id)).group_by(
                ParentSchoolCourse.status
            )
        )
    ).all()
    by_status = {str(st): int(cnt or 0) for st, cnt in status_rows}
    lessons_total = int(
        await session.scalar(select(func.count(ParentSchoolLesson.id))) or 0
    )
    active_learners = int(
        await session.scalar(
            select(func.count(func.distinct(ParentSchoolProgress.user_id)))
        )
        or 0
    )
    completed_lessons_total = int(
        await session.scalar(
            select(func.count(ParentSchoolProgress.id)).where(
                ParentSchoolProgress.status == "completed"
            )
        )
        or 0
    )
    avg_quiz = await session.scalar(
        select(func.avg(ParentSchoolProgress.quiz_score_pct)).where(
            ParentSchoolProgress.quiz_score_pct.is_not(None)
        )
    )
    advisor_total = int(
        await session.scalar(
            select(func.count(AgentExecutionTrace.id)).where(
                AgentExecutionTrace.agent_key == "parent_advisor"
            )
        )
        or 0
    )
    return {
        "courses_total": sum(by_status.values()),
        "courses_published": by_status.get("published", 0),
        "courses_draft": by_status.get("draft", 0),
        "courses_archived": by_status.get("archived", 0),
        "lessons_total": lessons_total,
        "active_learners": active_learners,
        "completed_lessons_total": completed_lessons_total,
        "avg_quiz_score_pct": round(float(avg_quiz), 1) if avg_quiz is not None else None,
        "advisor_sessions_total": advisor_total,
    }
