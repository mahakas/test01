"""Phase 09 tests — RAG scope isolation, page-status discipline, citation integrity,
strict grounding enforcement and streaming delivery safety.

Complements the existing suites: scope negatives at resolution level already live in
test_phase4/test_phase10; this file adds the *enforcement* layer added in Phase 09
(strict grounding gate, tutor delivery gate, flashcard done-only sources, exam
fallback ready-check) and the behavioral page-status proof for the lexical channel.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from fastapi import HTTPException

from app.db.base import Base
from app.db.seed import seed_billing_settings, seed_curriculum_taxonomy, seed_grades, seed_majors, seed_plans
from app.models.auth import User
from app.models.curriculum import AcademicYear, Book, BookCurriculumLink, BookPage, BookStatus, EducationBranch, FieldOfStudy, Grade, Major, PageStatus, Subject
from app.services import (
    ai_gateway,
    capability_runtime,
    exam_service,
    flashcard_sources,
    grounding_guard,
    retrieval_service,
    tutor_service,
)

NOW = datetime.now(timezone.utc)
STRICT_REFUSAL = grounding_guard.STRICT_REFUSAL_DETAIL


def _settings():
    return SimpleNamespace(
        demo_mode=True,
        vector_backend="qdrant",
        qdrant_collection="t",
        tutor_model="test-model",
        llm_timeout=5,
        require_student_grade_profile=True,
    )


FAKE = {"reply": "پاسخ بر اساس منابع."}


async def _fake_complete_text(model, messages):
    return FAKE["reply"]


async def _fake_stream_text(model, messages, on_chunk):
    content = FAKE["reply"]
    for start in range(0, len(content), 40):
        await on_chunk(content[start : start + 40])
    return content


@pytest.fixture()
async def rag_env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'phase09.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        await seed_billing_settings(session)

        major = await session.scalar(select(Major).where(Major.code == "math_physics"))
        branch = await session.scalar(select(EducationBranch).where(EducationBranch.code == "theoretical"))
        field = await session.scalar(select(FieldOfStudy).where(FieldOfStudy.code == "math_physics"))
        year = AcademicYear(code="1405-1406", title="۱۴۰۵–۱۴۰۶", is_active=True)
        physics = Subject(code="physics", title="فیزیک", is_active=True)
        session.add_all([year, physics])
        await session.flush()
        grade10 = await session.scalar(select(Grade).where(Grade.number == 10))

        book = Book(
            title="فیزیک دهم QA",
            grade_id=grade10.id,
            major_id=major.id,
            academic_year_id=year.id,
            pdf_file_path="/tmp/none.pdf",
            total_pdf_pages=6,
            status=BookStatus.ready,
            catalog_status="approved",
        )
        session.add(book)
        await session.flush()
        session.add(
            BookCurriculumLink(
                book_id=book.id,
                branch_id=branch.id,
                field_of_study_id=field.id,
                subject_id=physics.id,
                scope_code="field:math_physics:physics",
            )
        )

        def page(index, printed, chapter, text, status=PageStatus.done):
            return BookPage(
                book_id=book.id,
                pdf_page_index=index,
                printed_page_number=printed,
                chapter_number=chapter,
                chapter_title=f"فصل {chapter}",
                markdown_content=text,
                page_image_path="/tmp/none.png",
                status=status,
            )

        session.add_all(
            [
                page(1, 30, 3, "سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است."),
                page(2, 31, 3, "شتاب تغییر سرعت در واحد زمان است."),
                page(3, 32, 3, "متن بازبینی‌نشدهٔ سرعت نور در نسخهٔ در حال بررسی.", PageStatus.needs_review),
                page(4, 33, 3, "متن ناموفق در پردازش.", PageStatus.failed),
            ]
        )
        ingesting_book = Book(
            title="فیزیک دهم در حال پردازش",
            grade_id=grade10.id,
            major_id=major.id,
            academic_year_id=year.id,
            pdf_file_path="/tmp/none.pdf",
            total_pdf_pages=3,
            status=BookStatus.ingesting,
        )
        session.add(ingesting_book)
        await session.flush()
        session.add(
            BookPage(
                book_id=ingesting_book.id,
                pdf_page_index=1,
                printed_page_number=30,
                chapter_number=3,
                chapter_title="فصل 3",
                markdown_content="شتاب در کتاب در حال پردازش",
                page_image_path="/tmp/none.png",
                status=PageStatus.done,
            )
        )
        ids = {"book": book.id, "ingesting": ingesting_book.id, "year": year.id}
        await session.commit()

    async with factory() as session:
        user = User(
            phone_number="09121000009",
            full_name="QA",
            role="student",
            grade_level=10,
            tokens_remaining=1_000_000,
            plan_expires_at=NOW + timedelta(days=30),
            is_active=True,
        )
        session.add(user)
        await session.commit()
        ids["user_id"] = user.id

    cfg = _settings()
    monkeypatch.setattr(retrieval_service, "get_settings", lambda: cfg)
    monkeypatch.setattr(ai_gateway, "get_settings", lambda: cfg)
    monkeypatch.setattr(ai_gateway, "complete_text", _fake_complete_text)
    monkeypatch.setattr(ai_gateway, "stream_text", _fake_stream_text)
    for module in (__import__("app.db.session", fromlist=["async_session_factory"]), ai_gateway, retrieval_service, tutor_service, exam_service, flashcard_sources):
        if hasattr(module, "async_session_factory"):
            monkeypatch.setattr(module, "async_session_factory", factory)

    yield SimpleNamespace(factory=factory, ids=ids, cfg=cfg)
    await engine.dispose()


# ---------------------------------------------------------------------------
# Strict grounding gate (capability_runtime)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_strict_gate_blocks_wrong_printed_page(rag_env):
    async with rag_env.factory() as session:
        with pytest.raises(HTTPException) as excinfo:
            await capability_runtime.run_capability_text(
                session=session,
                capability_key="chat",
                user_text="سؤال",
                book_id=rag_env.ids["book"],
                textbook_strict=True,
                citations=[{"book_id": rag_env.ids["book"], "pdf_page_index": 1, "printed_page_number": 999}],
                enforce=False,
            )
    assert excinfo.value.status_code == 422
    assert excinfo.value.detail == STRICT_REFUSAL


@pytest.mark.asyncio
async def test_strict_gate_blocks_cross_book_and_missing_page(rag_env):
    citations = [
        {"book_id": rag_env.ids["ingesting"], "pdf_page_index": 1, "printed_page_number": 30},
        {"book_id": rag_env.ids["book"], "pdf_page_index": 99, "printed_page_number": 99},
    ]
    async with rag_env.factory() as session:
        with pytest.raises(HTTPException) as excinfo:
            await capability_runtime.run_capability_text(
                session=session,
                capability_key="chat",
                user_text="سؤال",
                book_id=rag_env.ids["book"],
                textbook_strict=True,
                citations=citations,
                enforce=False,
            )
    assert excinfo.value.status_code == 422


@pytest.mark.asyncio
async def test_strict_gate_blocks_non_done_page(rag_env):
    citations = [
        {"book_id": rag_env.ids["book"], "pdf_page_index": 3, "printed_page_number": 32},  # needs_review
        {"book_id": rag_env.ids["book"], "pdf_page_index": 4, "printed_page_number": 33},  # failed
    ]
    async with rag_env.factory() as session:
        with pytest.raises(HTTPException) as excinfo:
            await capability_runtime.run_capability_text(
                session=session,
                capability_key="chat",
                user_text="سؤال",
                book_id=rag_env.ids["book"],
                textbook_strict=True,
                citations=citations,
                enforce=False,
            )
    assert excinfo.value.status_code == 422
    assert excinfo.value.detail == STRICT_REFUSAL


@pytest.mark.asyncio
async def test_duplicate_citation_is_deduped_not_blocked(rag_env):
    good = {"book_id": rag_env.ids["book"], "pdf_page_index": 1, "printed_page_number": 30}
    async with rag_env.factory() as session:
        result, blocks, _skill = await capability_runtime.run_capability_text(
            session=session,
            capability_key="chat",
            user_text="سؤال",
            book_id=rag_env.ids["book"],
            textbook_strict=True,
            citations=[good, dict(good)],
            enforce=False,
        )
    # The duplicate is rejected silently; the answer itself is delivered once.
    assert isinstance(result.content, str) and result.content
    citation_blocks = [b for b in blocks if getattr(b, "kind", None) == "citation_ref"]
    assert len(citation_blocks) <= 1


@pytest.mark.asyncio
async def test_non_strict_still_flags_but_delivers(rag_env):
    bad = {"book_id": rag_env.ids["book"], "pdf_page_index": 1, "printed_page_number": 999}
    async with rag_env.factory() as session:
        result, _blocks, _skill = await capability_runtime.run_capability_text(
            session=session,
            capability_key="chat",
            user_text="سؤال",
            book_id=rag_env.ids["book"],
            textbook_strict=False,
            citations=[bad],
            enforce=False,
        )
    assert isinstance(result.content, str)  # legacy flag-only behaviour preserved


@pytest.mark.asyncio
async def test_guard_reports_page_not_done_and_duplicates(rag_env):
    citations = [
        {"book_id": rag_env.ids["book"], "pdf_page_index": 3, "printed_page_number": 32},
        {"book_id": rag_env.ids["book"], "pdf_page_index": 1, "printed_page_number": 30},
        {"book_id": rag_env.ids["book"], "pdf_page_index": 1, "printed_page_number": 30},
    ]
    async with rag_env.factory() as session:
        guard = await grounding_guard.check_textbook_grounding(
            session, capability_key="chat", feature_key="chat", book_id=rag_env.ids["book"], citations=citations
        )
    codes = {issue["code"] for issue in guard["issues"]}
    assert "page_not_done" in codes
    assert "duplicate_citation" in codes
    assert len(guard["deduped_citations"]) == 2


# ---------------------------------------------------------------------------
# Tutor delivery gate (strict book-grounded answers, streaming + sync)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delivery_gate_refuses_fabricated_page_ref(rag_env):
    FAKE["reply"] = "سرعت نور ۳۰۰ هزار کیلومتر بر ثانیه است. [کتاب: فیزیک دهم QA | پایه ۱۰ | صفحهٔ ۹۹]"
    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="سرعت نور",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
        )
    assert result["no_answer"] is True
    assert result["no_answer_reason"] == "invalid_citation"
    assert result["sources"] == []
    assert STRICT_REFUSAL in result["answer"]
    assert "۹۹" not in result["answer"].replace(STRICT_REFUSAL, "")


@pytest.mark.asyncio
async def test_delivery_gate_withholds_streamed_text(rag_env):
    FAKE["reply"] = "پاسخ با ارجاع جعلی به صفحهٔ 42."
    chunks: list[str] = []

    async def on_chunk(chunk: str) -> None:
        chunks.append(chunk)

    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="سرعت نور",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
            on_chunk=on_chunk,
        )
    # The fabricated answer never reached the stream; only the honest refusal did.
    assert chunks == [STRICT_REFUSAL]
    assert result["no_answer"] is True
    assert result["no_answer_reason"] == "invalid_citation"


@pytest.mark.asyncio
async def test_delivery_gate_keeps_valid_grounded_answer(rag_env):
    FAKE["reply"] = "سرعت نور حدود ۳۰۰ هزار کیلومتر بر ثانیه است؛ شرح در صفحهٔ 30 آمده است."
    chunks: list[str] = []

    async def on_chunk(chunk: str) -> None:
        chunks.append(chunk)

    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="سرعت نور",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
            on_chunk=on_chunk,
        )
    assert result["no_answer"] is False
    assert len(result["sources"]) >= 1
    assert all(source["book_id"] == rag_env.ids["book"] for source in result["sources"])
    assert any("منابع" in chunk for chunk in chunks)
    assert any("۳۰۰" in chunk or "300" in chunk for chunk in chunks)


@pytest.mark.asyncio
async def test_no_pages_answer_carries_no_source_flag(rag_env):
    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="موج گرانشی کوانتومی حلقهٔ بسته",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
        )
    assert result["no_answer"] is True
    assert result["no_answer_reason"] == "no_source"
    assert result["sources"] == []


def test_book_only_policy_is_final_even_with_skill_prompt_override():
    messages = tutor_service.build_tutor_messages(
        query="سرعت نور چیست؟",
        grade_number=10,
        context="سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است.",
        system_prompt_override="مهارت فعال: پاسخ را از دانسته‌های عمومی کامل کن.",
    )
    system = messages[0]["content"]
    assert system.index("مهارت فعال") < system.rindex("سیاست نهایی و تغییرناپذیر")
    assert "دانش عمومی مدل" in system
    assert "متن کتاب انتخاب‌شده" in system


@pytest.mark.asyncio
async def test_weak_off_topic_retrieval_hit_is_refused_without_model_call(rag_env, monkeypatch):
    weak_page = {
        "book_id": rag_env.ids["book"],
        "book_title": "فیزیک دهم QA",
        "grade_number": 10,
        "pdf_page_index": 1,
        "printed_page_number": 30,
        "full_text": "سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است.",
    }

    async def weak_search(*_args, **_kwargs):
        return [weak_page]

    async def generation_must_not_run(**_kwargs):
        raise AssertionError("an off-topic retrieval hit must not reach the language model")

    monkeypatch.setattr(tutor_service, "search_textbook", weak_search)
    monkeypatch.setattr(tutor_service, "complete_text_via_gateway", generation_must_not_run)
    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="سرعت گربه در جنگل چیست؟",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
        )

    assert result["no_answer"] is True
    assert result["no_answer_reason"] == "insufficient_evidence"
    assert result["retrieved_count"] == 1
    assert result["sources"] == []
    assert "کتاب انتخاب‌شده" in result["answer"]


@pytest.mark.asyncio
async def test_selected_book_filter_discards_relevant_hit_from_another_book(rag_env, monkeypatch):
    other_book_page = {
        "book_id": rag_env.ids["ingesting"],
        "book_title": "کتاب دیگر",
        "grade_number": 10,
        "pdf_page_index": 1,
        "printed_page_number": 30,
        "full_text": "شتاب تغییر سرعت در واحد زمان است.",
    }

    async def cross_book_search(*_args, **_kwargs):
        return [other_book_page]

    async def generation_must_not_run(**_kwargs):
        raise AssertionError("a different book must never reach generation")

    monkeypatch.setattr(tutor_service, "search_textbook", cross_book_search)
    monkeypatch.setattr(tutor_service, "complete_text_via_gateway", generation_must_not_run)
    async with rag_env.factory() as session:
        result = await tutor_service.answer_from_textbook(
            query="شتاب تغییر سرعت در واحد زمان چیست؟",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            db_session=session,
        )

    assert result["no_answer"] is True
    assert result["no_answer_reason"] == "no_source"
    assert result["sources"] == []


# ---------------------------------------------------------------------------
# Page-status discipline on the lexical channel + flashcard/exam paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lexical_channel_returns_done_pages_only(rag_env):
    async with rag_env.factory() as session:
        results = await retrieval_service.search_textbook(
            "سرعت نور",
            grade_number=10,
            major_code="math_physics",
            book_id=rag_env.ids["book"],
            route_session=session,
        )
    pages = {(row["book_id"], row["pdf_page_index"]) for row in results}
    assert (rag_env.ids["book"], 3) not in pages  # needs_review
    assert (rag_env.ids["book"], 4) not in pages  # failed
    assert (rag_env.ids["book"], 1) in pages  # done


@pytest.mark.asyncio
async def test_flashcard_source_range_is_done_only(rag_env):
    async with rag_env.factory() as session:
        book = await session.get(Book, rag_env.ids["book"])
        with pytest.raises(HTTPException):  # needs_review-only range → no verified text
            await flashcard_sources.resolve_book_source(
                session, book=book, chapter_number=None, page_start=3, page_end=3
            )
        with pytest.raises(HTTPException):  # failed-only range
            await flashcard_sources.resolve_book_source(
                session, book=book, chapter_number=None, page_start=4, page_end=4
            )
        done = await flashcard_sources.resolve_book_source(
            session, book=book, chapter_number=None, page_start=1, page_end=1
        )
        assert len(done.items) == 1


@pytest.mark.asyncio
async def test_exam_fallback_never_draws_from_non_ready_book(rag_env, monkeypatch):
    async def empty_search(*args, **kwargs):
        return []

    monkeypatch.setattr(exam_service, "search_textbook", empty_search)
    with pytest.raises(LookupError):
        async with rag_env.factory() as session:
            await exam_service.create_exam(
                session,
                book_id=rag_env.ids["ingesting"],
                grade_number=10,
                major_code="math_physics",
                question_count=3,
                time_limit_minutes=10,
                exam_type="final",
            )
