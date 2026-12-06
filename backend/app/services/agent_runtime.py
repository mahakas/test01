"""Agent Studio runtime, seed catalogue (8 Blueprint agents) & safety guards (Phase 4 — T4.3).

Built directly on top of the existing ``skills`` table, ``feature_model_routes``,
``ai_gateway`` (with per-provider circuit breaker), and fail-closed
``curriculum_access`` textbook boundaries. Every sandbox or runtime execution
writes an immutable ``agent_execution_traces`` row enforcing ``max_steps``,
``max_tokens_budget``, and explicit ``agent_tool_bindings`` allowlists.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.agents import AgentDefinition, AgentExecutionTrace, AgentToolBinding
from app.models.capabilities import Skill
from app.services.ai_gateway import CallContext, complete_text_via_gateway
from app.services.ai_provider_service import resolve_feature_route_candidates
from app.services.circuit_breaker import (
    CircuitBreakerOpenError,
    get_circuit_breaker,
    provider_breaker_key,
)

# Canonical platform tools that agents may be explicitly bound to.
KNOWN_AGENT_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "tool_key": "textbook_rag_search",
        "title_fa": "جستجوی ترکیبی کتاب درسی (RAG)",
        "description_fa": "بازیابی صفحات تأییدشدهٔ QA کتاب درسی متناسب با پایه و رشتهٔ کاربر.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 4,
    },
    {
        "tool_key": "citation_grounding_check",
        "title_fa": "بررسی استناد و شماره صفحه چاپی",
        "description_fa": "راستی‌آزمایی استنادها با صفحات بازیابی‌شده و جلوگیری از نشت خارج از کتاب.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 3,
    },
    {
        "tool_key": "student_memory_read",
        "title_fa": "خواندن حافظهٔ یادگیرنده (L2/L3)",
        "description_fa": "مطالعهٔ نقاط ضعف، سبک یادگیری و یادداشت‌های شخصی‌سازی‌شدهٔ دانش‌آموز.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
    {
        "tool_key": "mistake_bank_lookup",
        "title_fa": "جستجو در بانک اشتباهات",
        "description_fa": "مشاهدهٔ سؤال‌های غلط حل‌نشده و برچسب خطای مفهومی دانش‌آموز.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
    {
        "tool_key": "mastery_progress_read",
        "title_fa": "خواندن سطح تسلط فصل‌ها",
        "description_fa": "خواندن پیشرفت فصل‌به‌فصل، نرخ پاسخ صحیح و استریک مطالعه.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
    {
        "tool_key": "deep_solve_planner",
        "title_fa": "برنامه‌ریز حل گام‌به‌گام (Deep Solve)",
        "description_fa": "تفکیک مسئله به داده‌ها، روابط، جایگذاری با یکا و بررسی واحد.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 3,
    },
    {
        "tool_key": "exam_question_generator",
        "title_fa": "تولید سؤال و کلید آزمون",
        "description_fa": "طراحی سؤال استاندارد چهارگزینه‌ای/تشریحی صرفاً از متن منبع رسمی.",
        "is_read_only": False,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
    {
        "tool_key": "quiz_validator_gate",
        "title_fa": "دروازهٔ راستی‌آزمایی سؤال (Validator)",
        "description_fa": "کنترل نبود ابهام، تک‌جواب‌بودن و پشتیبانی دقیق کلید در کتاب.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 3,
    },
    {
        "tool_key": "flashcard_deck_builder",
        "title_fa": "ساخت فلش‌کارت SM-2",
        "description_fa": "پیشنهاد و ایجاد کارت مرور فاصله‌دار از نکات کلیدی یا اشتباهات.",
        "is_read_only": False,
        "requires_confirmation": True,
        "default_max_calls": 2,
    },
    {
        "tool_key": "notebook_append_block",
        "title_fa": "افزودن بلوک به دفترچه مطالعه",
        "description_fa": "ذخیرهٔ خلاصه، فرمول یا جدول مقایسه در دفترچهٔ دانش‌آموز.",
        "is_read_only": False,
        "requires_confirmation": True,
        "default_max_calls": 2,
    },
    {
        "tool_key": "study_plan_builder",
        "title_fa": "تنظیم برنامهٔ مطالعهٔ روزانه/هفتگی",
        "description_fa": "اولویت‌بندی مرور بر اساس فلش‌کارت‌های موعددار، آزمون‌ها و ضعف فصل‌ها.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
    {
        "tool_key": "guardian_summary_reader",
        "title_fa": "گزارش خلاصهٔ والد (حریم خصوصی‌محور)",
        "description_fa": "خواندن شاخص‌های تسلط و زمان مطالعهٔ فرزند بدون افشای متن خام چت‌ها.",
        "is_read_only": True,
        "requires_confirmation": False,
        "default_max_calls": 2,
    },
)

KNOWN_TOOL_MAP: dict[str, dict[str, Any]] = {
    item["tool_key"]: item for item in KNOWN_AGENT_TOOLS
}

AGENT_CATEGORIES: tuple[str, ...] = (
    "routing",
    "instruction",
    "verification",
    "assessment",
    "coaching",
    "family",
    "custom",
)

ALL_ROLES: list[str] = ["super_admin", "admin", "moderator", "teacher", "student", "guardian"]
STUDENT_AND_STAFF: list[str] = ["super_admin", "admin", "moderator", "teacher", "student"]
GUARDIAN_AND_STAFF: list[str] = ["super_admin", "admin", "moderator", "guardian"]

# The 8 core Blueprint agents (Darsyar_Master_Blueprint_FA.md v1.0 — Phase 4 / T4.3).
SEED_AGENTS: tuple[dict[str, Any], ...] = (
    {
        "key": "supervisor_router",
        "title_fa": "سرپرست و مسیریاب هوشمند",
        "title_en": "Supervisor / Router",
        "role_summary_fa": "تشخیص نیت کاربر، اعمال محدودیت نقش و ارجاع امن به تخصصی‌ترین ایجنت بدون ایجاد حلقه.",
        "category": "routing",
        "linked_skill_slug": None,
        "routed_feature_key": "intent_router",
        "temperature": 0.0,
        "max_steps": 3,
        "max_tokens_budget": 1200,
        "allowed_roles": ALL_ROLES,
        "handoff_targets": [
            "socratic_tutor",
            "problem_solver",
            "exam_designer",
            "mastery_coach",
            "study_planner",
            "parent_advisor",
        ],
        "tools": ["student_memory_read", "mastery_progress_read"],
        "sort_order": 10,
        "system_prompt": (
            "تو سرپرست و مسیریاب مرکزی سامانهٔ آموزشی درسیار هستی. پیام کاربر را تحلیل کن و "
            "دقیقاً یک ایجنت مقصد مجاز را انتخاب کن: آموزش مفهومی (socratic_tutor)، حل تمرین و مسئله "
            "(problem_solver)، طراحی آزمون یا سؤال (exam_designer)، مرور ضعف‌ها و فلش‌کارت "
            "(mastery_coach)، برنامه‌ریزی مطالعه (study_planner)، یا مشاورهٔ والدین (parent_advisor). "
            "هرگز نقش کاربر را دور نزن و از حلقهٔ ارجاع پرهیز کن."
        ),
    },
    {
        "key": "socratic_tutor",
        "title_fa": "معلم سقراطی",
        "title_en": "Socratic Tutor",
        "role_summary_fa": "آموزش مفهومی مرحله‌به‌مرحله با پرسش راهنما، کاملاً مستند به کتاب درسی تأییدشدهٔ QA.",
        "category": "instruction",
        "linked_skill_slug": "tutor_core",
        "routed_feature_key": "chat",
        "temperature": 0.25,
        "max_steps": 5,
        "max_tokens_budget": 4096,
        "allowed_roles": STUDENT_AND_STAFF,
        "handoff_targets": ["problem_solver", "verifier", "mastery_coach"],
        "tools": [
            "textbook_rag_search",
            "citation_grounding_check",
            "student_memory_read",
            "notebook_append_block",
        ],
        "sort_order": 20,
        "system_prompt": (
            "تو معلم خصوصی سقراطی درسیار هستی. فقط بر اساس صفحات تأییدشدهٔ کتاب درسی پاسخ بده. "
            "دانش‌آموز را با توضیح شفاف، مثال هم‌سطح پایه و پرسش‌های کوتاه راهنمایی کن و سپس جمع‌بندی "
            "نهایی را بیاور. فرمول‌ها را با LaTeX دقیق و راست‌به‌چپِ سالم بنویس. اگر مطلبی در منبع نبود، "
            "صریح بگو در کتاب بازیابی‌شده پیدا نشد."
        ),
    },
    {
        "key": "problem_solver",
        "title_fa": "حل‌کنندهٔ گام‌به‌گام",
        "title_en": "Problem Solver",
        "role_summary_fa": "حل تشریحی مسائل ریاضی، فیزیک و علوم با تفکیک داده، فرمول، یکا و بررسی صحت عددی.",
        "category": "instruction",
        "linked_skill_slug": "deep_solve_core",
        "routed_feature_key": "deep_solve",
        "temperature": 0.1,
        "max_steps": 6,
        "max_tokens_budget": 6144,
        "allowed_roles": STUDENT_AND_STAFF,
        "handoff_targets": ["verifier", "socratic_tutor"],
        "tools": [
            "textbook_rag_search",
            "deep_solve_planner",
            "citation_grounding_check",
            "mistake_bank_lookup",
        ],
        "sort_order": 30,
        "system_prompt": (
            "تو حل‌کنندهٔ تخصصی تمرین‌های درسی ایران هستی. هر مسئله را ساختارمند حل کن: "
            "۱) داده‌ها و خواسته‌ها با یکا، ۲) رابطهٔ کتاب درسی (LaTeX)، ۳) جایگذاری گام‌به‌گام، "
            "۴) بررسی یکا و منطقی‌بودن عدد، ۵) بخش «پاسخ نهایی». بدون پشتیبانی منبع حدس نزن و "
            "پیش از تحویل، ابهام صورت سؤال را شفاف بیان کن."
        ),
    },
    {
        "key": "verifier",
        "title_fa": "راستی‌آزمای پاسخ و استناد",
        "title_en": "Answer Verifier",
        "role_summary_fa": "کنترل دقیق پاسخ‌ها و آزمون‌ها از نظر استناد به صفحهٔ چاپی، سازگاری پایه و نبود خطای علمی.",
        "category": "verification",
        "linked_skill_slug": "quiz_validator",
        "routed_feature_key": "quiz_validator",
        "temperature": 0.0,
        "max_steps": 3,
        "max_tokens_budget": 3072,
        "allowed_roles": ["super_admin", "admin", "moderator", "teacher", "student"],
        "handoff_targets": [],
        "tools": ["citation_grounding_check", "quiz_validator_gate", "textbook_rag_search"],
        "sort_order": 40,
        "system_prompt": (
            "تو ممیز کیفیت علمی و استناد درسیار هستی. پیش‌نویس پاسخ یا سؤال را فقط با گزیده‌های رسمی "
            "مقایسه کن. هر ادعا یا فرمول بی‌پشتوانه، خطای محاسباتی، یکای اشتباه یا شماره صفحهٔ ناهماهنگ "
            "را صریحاً علامت‌گذاری کن و حکم نهایی (تأیید / نیازمند اصلاح / رد) بده."
        ),
    },
    {
        "key": "exam_designer",
        "title_fa": "طراح آزمون استاندارد",
        "title_en": "Exam Designer",
        "role_summary_fa": "طراحی آزمونک و آزمون فصلی هم‌سطح پایه با کلید تشریحی و ارجاع صفحهٔ چاپی.",
        "category": "assessment",
        "linked_skill_slug": "quiz_generator",
        "routed_feature_key": "quiz",
        "temperature": 0.2,
        "max_steps": 5,
        "max_tokens_budget": 5120,
        "allowed_roles": STUDENT_AND_STAFF,
        "handoff_targets": ["verifier"],
        "tools": [
            "textbook_rag_search",
            "exam_question_generator",
            "quiz_validator_gate",
            "mastery_progress_read",
        ],
        "sort_order": 50,
        "system_prompt": (
            "تو طراح آزمون رسمی کتاب‌های درسی ایران هستی. سؤال‌های متنوع (مفهومی، محاسباتی، کاربردی) "
            "با یک پاسخ قطعی و بدون ابهام فقط از صفحات بازیابی‌شده بساز. کلید تشریحی و شماره صفحهٔ "
            "چاپی را جداگانه ارائه بده و قبل از خروجی از دروازهٔ راستی‌آزمایی عبور بده."
        ),
    },
    {
        "key": "mastery_coach",
        "title_fa": "مربی تسلط و حافظه",
        "title_en": "Mastery & Memory Coach",
        "role_summary_fa": "تحلیل بانک اشتباهات، پیشنهاد مرور فاصله‌دار (SM-2) و تثبیت نقاط ضعف دانش‌آموز.",
        "category": "coaching",
        "linked_skill_slug": "flashcard_generator",
        "routed_feature_key": "memory",
        "temperature": 0.25,
        "max_steps": 4,
        "max_tokens_budget": 3584,
        "allowed_roles": STUDENT_AND_STAFF,
        "handoff_targets": ["socratic_tutor", "study_planner"],
        "tools": [
            "student_memory_read",
            "mistake_bank_lookup",
            "mastery_progress_read",
            "flashcard_deck_builder",
            "textbook_rag_search",
        ],
        "sort_order": 60,
        "system_prompt": (
            "تو مربی تسلط و حافظهٔ درسیار هستی. بر اساس تاریخچهٔ اشتباهات واقعی، سطح تسلط فصل‌ها و "
            "کارت‌های موعددار SM-2، الگوی خطای مفهومی دانش‌آموز را توضیح بده و تمرین یا فلش‌کارت هدفمند "
            "پیشنهاد کن. از آمار جعلی یا تشویق غیرواقعی خودداری کن."
        ),
    },
    {
        "key": "study_planner",
        "title_fa": "برنامه‌ریز درسی هوشمند",
        "title_en": "Study Planner",
        "role_summary_fa": "تدوین برنامهٔ مطالعهٔ واقع‌بینانهٔ روزانه و هفتگی بر پایهٔ اهداف و فصل‌های ضعیف‌تر.",
        "category": "coaching",
        "linked_skill_slug": "living_book_core",
        "routed_feature_key": "chat",
        "temperature": 0.2,
        "max_steps": 4,
        "max_tokens_budget": 3584,
        "allowed_roles": STUDENT_AND_STAFF,
        "handoff_targets": ["mastery_coach", "exam_designer"],
        "tools": [
            "mastery_progress_read",
            "mistake_bank_lookup",
            "study_plan_builder",
            "student_memory_read",
        ],
        "sort_order": 70,
        "system_prompt": (
            "تو برنامه‌ریز مطالعهٔ درسیار هستی. با توجه به پایه، زمان در دسترس، کارت‌های موعددار و "
            "فصل‌های نیازمند تقویت، برنامهٔ کوتاه و قابل‌اجرا با بلوک‌های زمانی مشخص و بازهٔ مرور "
            "پیشنهاد کن. فقط به کتاب‌ها و داده‌های واقعی دانش‌آموز تکیه کن."
        ),
    },
    {
        "key": "parent_advisor",
        "title_fa": "مشاور والدین",
        "title_en": "Parent Advisor",
        "role_summary_fa": "ارائهٔ گزارش ساده، همدلانه و راهکار حمایتی به والدین با حفظ کامل حریم خصوصی چت فرزند.",
        "category": "family",
        "linked_skill_slug": None,
        "routed_feature_key": "chat",
        "temperature": 0.3,
        "max_steps": 3,
        "max_tokens_budget": 2560,
        "allowed_roles": GUARDIAN_AND_STAFF,
        "handoff_targets": [],
        "tools": ["guardian_summary_reader", "mastery_progress_read"],
        "sort_order": 80,
        "system_prompt": (
            "تو مشاور آموزشی والدین در سامانهٔ درسیار هستی. گزارش پیشرفت، استریک مطالعه و نقاط نیازمند "
            "حمایت فرزند را با زبان روشن، محترمانه و کاربردی توضیح بده. هرگز متن خصوصی گفت‌وگوهای "
            "دانش‌آموز را افشا نکن و از برچسب‌زنی منفی پرهیز کن."
        ),
    },
)

SEED_AGENT_KEYS: tuple[str, ...] = tuple(spec["key"] for spec in SEED_AGENTS)


async def ensure_agents_seeded(session: AsyncSession) -> None:
    """Insert missing system agents & default tool bindings without overwriting admin edits.

    Uses a single key-check query when already seeded to avoid redundant writes.
    """
    existing_keys = set(
        (await session.scalars(select(AgentDefinition.key))).all()
    )
    missing = [spec for spec in SEED_AGENTS if spec["key"] not in existing_keys]
    if not missing:
        return

    now = datetime.now(timezone.utc)
    for spec in missing:
        agent = AgentDefinition(
            key=spec["key"],
            title_fa=spec["title_fa"],
            title_en=spec["title_en"],
            role_summary_fa=spec["role_summary_fa"],
            category=spec["category"],
            system_prompt=spec["system_prompt"],
            linked_skill_slug=spec["linked_skill_slug"],
            routed_feature_key=spec["routed_feature_key"],
            model_override=None,
            fallback_model=None,
            temperature=float(spec["temperature"]),
            max_steps=int(spec["max_steps"]),
            max_tokens_budget=int(spec["max_tokens_budget"]),
            allowed_roles_json=list(spec["allowed_roles"]),
            handoff_targets_json=list(spec["handoff_targets"]),
            is_system=True,
            is_enabled=True,
            sort_order=int(spec["sort_order"]),
            version=1,
            updated_by="seed",
            created_at=now,
            updated_at=now,
        )
        session.add(agent)
        await session.flush()

        for tool_key in spec["tools"]:
            meta = KNOWN_TOOL_MAP.get(tool_key)
            if not meta:
                continue
            session.add(
                AgentToolBinding(
                    agent_key=agent.key,
                    tool_key=tool_key,
                    title_fa=meta["title_fa"],
                    is_enabled=True,
                    is_read_only=bool(meta["is_read_only"]),
                    requires_confirmation=bool(meta["requires_confirmation"]),
                    max_calls_per_turn=int(meta["default_max_calls"]),
                    config_json={},
                    updated_at=now,
                )
            )
    await session.flush()


def classify_intent_to_agent(
    prompt: str,
    *,
    role: str = "student",
    allowed_targets: list[str] | None = None,
) -> tuple[str, str]:
    """Deterministic fast intent classifier used by ``supervisor_router``."""
    text = (prompt or "").strip().lower()
    if role == "guardian":
        target = "parent_advisor"
        reason = "نقش کاربر والد (guardian) است؛ هدایت به مشاور والدین با رعایت حریم خصوصی."
        if allowed_targets is None or target in allowed_targets:
            return target, reason

    rules: tuple[tuple[str, tuple[str, ...], str], ...] = (
        (
            "parent_advisor",
            ("فرزند", "پسرم", "دخترم", "والد", "پدر", "مادر", "گزارش والد", "guardian", "parent"),
            "درخواست مرتبط با پیگیری والدین تشخیص داده شد.",
        ),
        (
            "exam_designer",
            ("آزمون", "امتحان", "تست طرح", "کوئیز", "سوال طرح", "سؤال طرح", "چهارگزینه", "quiz", "exam"),
            "درخواست طراحی آزمون یا سؤال تمرینی تشخیص داده شد.",
        ),
        (
            "problem_solver",
            ("حل کن", "محاسبه", "به‌دست آور", "به دست آور", "مسئله", "تمرین", "معادله", "انتگرال", "مشتق", "solve", "="),
            "درخواست حل گام‌به‌گام تمرین یا مسئله محاسباتی تشخیص داده شد.",
        ),
        (
            "study_planner",
            ("برنامه ریزی", "برنامه‌ریزی", "برنامه مطالعه", "برنامه درسی", "برنامه امروز", "جدول مطالعه", "plan", "schedule"),
            "درخواست برنامه‌ریزی مطالعه تشخیص داده شد.",
        ),
        (
            "mastery_coach",
            ("اشتباه", "نقطه ضعف", "فلش‌کارت", "فلش کارت", "مرور", "تسلط", "حافظه", "flashcard", "mistake", "mastery"),
            "درخواست مرور نقاط ضعف، بانک اشتباهات یا فلش‌کارت تشخیص داده شد.",
        ),
    )
    for key, keywords, reason in rules:
        if any(kw in text for kw in keywords):
            if allowed_targets is None or key in allowed_targets:
                return key, reason

    default_key = "socratic_tutor"
    if allowed_targets and default_key not in allowed_targets:
        return allowed_targets[0], "هدایت به اولین ایجنت مقصد مجاز."
    return default_key, "درخواست آموزش/توضیح مفهومی؛ هدایت پیش‌فرض به معلم سقراطی."


def serialize_tool_binding(binding: AgentToolBinding) -> dict[str, Any]:
    meta = KNOWN_TOOL_MAP.get(binding.tool_key, {})
    return {
        "id": binding.id,
        "agent_key": binding.agent_key,
        "tool_key": binding.tool_key,
        "title_fa": binding.title_fa or meta.get("title_fa", binding.tool_key),
        "description_fa": meta.get("description_fa", ""),
        "is_enabled": binding.is_enabled,
        "is_read_only": binding.is_read_only,
        "requires_confirmation": binding.requires_confirmation,
        "max_calls_per_turn": binding.max_calls_per_turn,
        "config_json": dict(binding.config_json or {}),
        "updated_at": binding.updated_at.isoformat() if binding.updated_at else None,
    }


def serialize_agent(
    agent: AgentDefinition,
    bindings: list[AgentToolBinding],
    *,
    stats: dict[str, Any] | None = None,
    include_prompt: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "key": agent.key,
        "title_fa": agent.title_fa,
        "title_en": agent.title_en,
        "role_summary_fa": agent.role_summary_fa,
        "category": agent.category,
        "linked_skill_slug": agent.linked_skill_slug,
        "routed_feature_key": agent.routed_feature_key,
        "model_override": agent.model_override,
        "fallback_model": agent.fallback_model,
        "temperature": agent.temperature,
        "max_steps": agent.max_steps,
        "max_tokens_budget": agent.max_tokens_budget,
        "allowed_roles": list(agent.allowed_roles_json or []),
        "handoff_targets": list(agent.handoff_targets_json or []),
        "is_system": agent.is_system,
        "is_enabled": agent.is_enabled,
        "sort_order": agent.sort_order,
        "version": agent.version,
        "updated_by": agent.updated_by,
        "updated_at": agent.updated_at.isoformat() if agent.updated_at else None,
        "tools": [serialize_tool_binding(b) for b in bindings],
        "enabled_tools_count": sum(1 for b in bindings if b.is_enabled),
    }
    if include_prompt:
        payload["system_prompt"] = agent.system_prompt
    if stats is not None:
        payload["stats"] = stats
    return payload


def serialize_trace(trace: AgentExecutionTrace) -> dict[str, Any]:
    return {
        "id": trace.id,
        "agent_key": trace.agent_key,
        "agent_version": trace.agent_version,
        "execution_mode": trace.execution_mode,
        "trigger_source": trace.trigger_source,
        "actor": trace.actor,
        "user_id": trace.user_id,
        "session_id": trace.session_id,
        "routed_to_agent_key": trace.routed_to_agent_key,
        "input_preview": trace.input_preview,
        "output_preview": trace.output_preview,
        "steps": list(trace.steps_json or []),
        "tools_used": list(trace.tools_used_json or []),
        "step_count": trace.step_count,
        "max_steps_limit": trace.max_steps_limit,
        "tokens_in": trace.tokens_in,
        "tokens_out": trace.tokens_out,
        "token_budget_limit": trace.token_budget_limit,
        "provider_name": trace.provider_name,
        "model_name": trace.model_name,
        "status": trace.status,
        "error_message": trace.error_message,
        "latency_ms": trace.latency_ms,
        "created_at": trace.created_at.isoformat() if trace.created_at else None,
    }


async def load_agent_stats(session: AsyncSession) -> dict[str, dict[str, Any]]:
    rows = (
        await session.execute(
            select(
                AgentExecutionTrace.agent_key,
                func.count(AgentExecutionTrace.id),
                func.avg(AgentExecutionTrace.latency_ms),
                func.sum(AgentExecutionTrace.tokens_in + AgentExecutionTrace.tokens_out),
            ).group_by(AgentExecutionTrace.agent_key)
        )
    ).all()
    err_rows = (
        await session.execute(
            select(
                AgentExecutionTrace.agent_key,
                func.count(AgentExecutionTrace.id),
            )
            .where(AgentExecutionTrace.status != "success")
            .group_by(AgentExecutionTrace.agent_key)
        )
    ).all()
    err_map = {str(k): int(v or 0) for k, v in err_rows}
    out: dict[str, dict[str, Any]] = {}
    for key, total, avg_ms, total_tokens in rows:
        skey = str(key)
        out[skey] = {
            "total_runs": int(total or 0),
            "non_success_runs": err_map.get(skey, 0),
            "avg_latency_ms": int(round(float(avg_ms or 0))),
            "total_tokens": int(total_tokens or 0),
        }
    return out


async def inspect_agent_route(
    session: AsyncSession, agent: AgentDefinition
) -> dict[str, Any]:
    """Resolve effective provider chain & circuit-breaker snapshots without network calls."""
    candidates = await resolve_feature_route_candidates(session, agent.routed_feature_key)
    breaker = get_circuit_breaker()
    settings = get_settings()
    if candidates is None:
        return {
            "source": "env_fallback",
            "feature_key": agent.routed_feature_key,
            "effective_model": agent.model_override or getattr(settings, "tutor_model", None),
            "candidates": [],
        }
    out_candidates = []
    for route in candidates:
        cb_snap = (
            await breaker.get_snapshot(provider_breaker_key(route.provider_id))
            if route.provider_id is not None
            else None
        )
        out_candidates.append(
            {
                "provider_id": route.provider_id,
                "provider_name": route.provider_name,
                "model_name": agent.model_override or route.model_name,
                "source": route.source,
                "circuit_breaker_state": cb_snap["state"] if cb_snap else "closed",
                "retry_after_seconds": cb_snap["retry_after_seconds"] if cb_snap else 0.0,
            }
        )
    return {
        "source": "feature_route" if out_candidates else "route_unusable",
        "feature_key": agent.routed_feature_key,
        "effective_model": (
            out_candidates[0]["model_name"] if out_candidates else agent.model_override
        ),
        "candidates": out_candidates,
    }


async def run_agent_sandbox(
    session: AsyncSession,
    *,
    agent: AgentDefinition,
    bindings: list[AgentToolBinding],
    prompt: str,
    mode: str = "dry_run",
    simulate_role: str = "student",
    simulate_tools: list[str] | None = None,
    book_id: int | None = None,
    actor: str | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Execute a governed agent sandbox run and persist an immutable trace row.

    Enforces:
      - ``agent.is_enabled`` and ``allowed_roles_json``
      - explicit ``agent_tool_bindings`` allowlist & ``max_calls_per_turn``
      - hard ``max_steps`` loop guard
      - hard ``max_tokens_budget`` ceiling
      - in ``live`` mode: routes through ``ai_gateway.complete_text_via_gateway``
        (inheriting circuit breaker, failover, and ``ai_audit_logs``).
    """
    started = time.perf_counter()
    steps: list[dict[str, Any]] = []
    tools_used: list[str] = []
    routed_to: str | None = None
    status = "success"
    error_message: str | None = None
    output_text = ""
    tokens_in = 0
    tokens_out = 0
    provider_name: str | None = None
    model_name: str | None = agent.model_override
    exec_mode = "sandbox_live" if mode == "live" else "sandbox_dry_run"

    # Step 1: policy & role gate
    allowed_roles = list(agent.allowed_roles_json or [])
    if not agent.is_enabled:
        status = "blocked"
        error_message = "این ایجنت در حال حاضر غیرفعال است."
        steps.append({"step": 1, "kind": "policy_gate", "status": "blocked", "detail": error_message})
    elif allowed_roles and simulate_role not in allowed_roles:
        status = "blocked"
        error_message = f"نقش «{simulate_role}» مجاز به اجرای ایجنت «{agent.key}» نیست."
        steps.append({"step": 1, "kind": "policy_gate", "status": "blocked", "detail": error_message})
    else:
        steps.append(
            {
                "step": 1,
                "kind": "policy_gate",
                "status": "ok",
                "detail": f"نقش «{simulate_role}» مجاز است؛ نسخهٔ ایجنت v{agent.version}.",
            }
        )

    # Compose effective system prompt with optional linked skill snapshot
    effective_prompt = agent.system_prompt
    linked_skill_info: dict[str, Any] | None = None
    if status == "success" and agent.linked_skill_slug:
        skill = await session.scalar(
            select(Skill).where(Skill.slug == agent.linked_skill_slug)
        )
        if skill is not None and skill.is_active:
            linked_skill_info = {
                "slug": skill.slug,
                "title_fa": skill.title_fa,
                "version": skill.version,
            }
            if skill.pedagogy_rules_md:
                effective_prompt = f"{effective_prompt}\n\n{skill.pedagogy_rules_md}"

    # Step 2: validate requested / simulated tool calls against allowlist & max_steps
    binding_map = {b.tool_key: b for b in bindings}
    tool_counts: dict[str, int] = {}
    for requested_tool in simulate_tools or []:
        if status != "success":
            break
        if len(steps) >= agent.max_steps:
            status = "step_limit"
            error_message = f"سقف مجاز گام‌ها ({agent.max_steps}) به پایان رسید؛ برای جلوگیری از حلقه اجرا متوقف شد."
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "guard_step_limit",
                    "tool": requested_tool,
                    "status": "blocked",
                    "detail": error_message,
                }
            )
            break

        binding = binding_map.get(requested_tool)
        if binding is None or not binding.is_enabled:
            status = "blocked"
            error_message = f"ابزار «{requested_tool}» برای ایجنت «{agent.key}» مجاز یا فعال نیست."
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "tool_guard",
                    "tool": requested_tool,
                    "status": "blocked",
                    "detail": error_message,
                }
            )
            break

        next_count = tool_counts.get(requested_tool, 0) + 1
        if next_count > binding.max_calls_per_turn:
            status = "step_limit"
            error_message = (
                f"تعداد فراخوانی ابزار «{requested_tool}» از سقف مجاز هر نوبت "
                f"({binding.max_calls_per_turn}) فراتر رفت."
            )
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "tool_cap",
                    "tool": requested_tool,
                    "status": "blocked",
                    "detail": error_message,
                }
            )
            break

        tool_counts[requested_tool] = next_count
        tools_used.append(requested_tool)
        steps.append(
            {
                "step": len(steps) + 1,
                "kind": "tool_check",
                "tool": requested_tool,
                "status": "ok",
                "read_only": binding.is_read_only,
                "requires_confirmation": binding.requires_confirmation,
                "call_number": next_count,
                "detail": f"ابزار «{binding.title_fa or requested_tool}» مجاز است ({next_count}/{binding.max_calls_per_turn}).",
            }
        )

    # Resolve routing & circuit breaker preview
    route_info = await inspect_agent_route(session, agent)

    # Step 3: Supervisor routing decision (if applicable)
    if status == "success" and agent.key == "supervisor_router":
        if len(steps) >= agent.max_steps:
            status = "step_limit"
            error_message = f"سقف مجاز گام‌ها ({agent.max_steps}) پیش از مسیریابی پر شد."
        else:
            targets = list(agent.handoff_targets_json or [])
            enabled_targets: list[str] = []
            if targets:
                rows = (
                    await session.scalars(
                        select(AgentDefinition.key).where(
                            AgentDefinition.key.in_(targets),
                            AgentDefinition.is_enabled.is_(True),
                        )
                    )
                ).all()
                enabled_set = set(rows)
                enabled_targets = [t for t in targets if t in enabled_set]
            chosen, reason = classify_intent_to_agent(
                prompt,
                role=simulate_role,
                allowed_targets=enabled_targets or None,
            )
            routed_to = chosen
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "handoff_route",
                    "target_agent": chosen,
                    "status": "ok",
                    "detail": f"ارجاع به «{chosen}»: {reason}",
                }
            )

    # Estimate prompt tokens and enforce hard max_tokens_budget before calling LLM
    estimated_in = max(20, (len(effective_prompt) + len(prompt)) // 4)
    if status == "success" and estimated_in > agent.max_tokens_budget:
        status = "budget_exceeded"
        error_message = (
            f"تخمین توکن ورودی ({estimated_in}) از بودجهٔ سخت ایجنت ({agent.max_tokens_budget}) بیشتر است."
        )
        steps.append(
            {
                "step": len(steps) + 1,
                "kind": "token_budget_guard",
                "status": "blocked",
                "detail": error_message,
            }
        )

    # Final step: execute dry-run summary OR live AI Gateway completion
    if status == "success":
        if len(steps) >= agent.max_steps:
            status = "step_limit"
            error_message = f"سقف مجاز گام‌ها ({agent.max_steps}) پیش از تولید پاسخ پر شد."
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "guard_step_limit",
                    "status": "blocked",
                    "detail": error_message,
                }
            )
        elif mode == "live":
            try:
                gw_res = await complete_text_via_gateway(
                    ctx=CallContext(
                        feature_key=agent.routed_feature_key,
                        user_id=actor_user_id,
                        skill_id=agent.linked_skill_slug,
                        book_id=book_id,
                        textbook_strict=True,
                    ),
                    messages=[
                        {"role": "system", "content": effective_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    model=agent.model_override,
                    temperature=agent.temperature,
                    session=session,
                )
                output_text = str(gw_res.content or "")
                tokens_in = gw_res.tokens_in
                tokens_out = gw_res.tokens_out
                provider_name = gw_res.provider_name
                model_name = gw_res.model_name
                if (tokens_in + tokens_out) > agent.max_tokens_budget:
                    status = "budget_exceeded"
                    error_message = (
                        f"مجموع توکن ({tokens_in + tokens_out}) از بودجهٔ ایجنت "
                        f"({agent.max_tokens_budget}) عبور کرد."
                    )
                steps.append(
                    {
                        "step": len(steps) + 1,
                        "kind": "gateway_completion",
                        "status": "ok" if status == "success" else status,
                        "provider": provider_name,
                        "model": model_name,
                        "tokens_in": tokens_in,
                        "tokens_out": tokens_out,
                        "audit_id": gw_res.audit_id,
                        "detail": "پاسخ زنده از طریق AI Gateway و گارد Circuit Breaker دریافت شد.",
                    }
                )
            except CircuitBreakerOpenError as cb_err:
                status = "error"
                error_message = f"مدار ارائه‌دهنده باز است (fail-fast): {cb_err}"
                steps.append(
                    {
                        "step": len(steps) + 1,
                        "kind": "circuit_breaker_open",
                        "status": "error",
                        "retry_after_seconds": cb_err.retry_after_seconds,
                        "detail": error_message,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                status = "error"
                error_message = f"{type(exc).__name__}: {exc}"
                steps.append(
                    {
                        "step": len(steps) + 1,
                        "kind": "gateway_completion",
                        "status": "error",
                        "detail": error_message,
                    }
                )
        else:
            tokens_in = estimated_in
            tokens_out = 0
            model_name = route_info.get("effective_model") or agent.model_override
            provider_name = (
                route_info["candidates"][0]["provider_name"]
                if route_info.get("candidates")
                else "dry-run (بدون تماس خروجی)"
            )
            enabled_tool_names = [b.tool_key for b in bindings if b.is_enabled]
            parts = [
                f"شبیه‌سازی موفق برای «{agent.title_fa}» (v{agent.version}).",
                f"مسیر مدل: {agent.routed_feature_key} · مدل مؤثر: {model_name or 'تنظیم‌نشده'}.",
                f"ابزارهای مجاز فعال: {', '.join(enabled_tool_names) if enabled_tool_names else 'هیچ'}.",
                f"تخمین توکن ورودی: {estimated_in} از سقف {agent.max_tokens_budget}.",
            ]
            if routed_to:
                parts.append(f"مقصد مسیریابی انتخاب‌شده: {routed_to}.")
            output_text = " ".join(parts)
            steps.append(
                {
                    "step": len(steps) + 1,
                    "kind": "dry_run_summary",
                    "status": "ok",
                    "provider": provider_name,
                    "model": model_name,
                    "detail": "شبیه‌سازی بدون ارسال درخواست به ارائه‌دهندهٔ خارجی انجام شد.",
                }
            )

    latency_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
    trace = AgentExecutionTrace(
        id=str(uuid.uuid4()),
        agent_key=agent.key,
        agent_version=agent.version,
        execution_mode=exec_mode,
        trigger_source="admin_sandbox",
        actor=actor,
        user_id=actor_user_id,
        routed_to_agent_key=routed_to,
        input_preview=prompt[:600],
        output_preview=output_text[:1500] if output_text else None,
        steps_json=steps,
        tools_used_json=tools_used,
        step_count=len(steps),
        max_steps_limit=agent.max_steps,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        token_budget_limit=agent.max_tokens_budget,
        provider_name=provider_name,
        model_name=model_name,
        status=status,
        error_message=error_message[:500] if error_message else None,
        latency_ms=latency_ms,
        created_at=datetime.now(timezone.utc),
    )
    session.add(trace)
    await session.flush()

    return {
        "trace": serialize_trace(trace),
        "route": route_info,
        "linked_skill": linked_skill_info,
        "provider_called": mode == "live" and status in {"success", "budget_exceeded"},
    }
