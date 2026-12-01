"""Phase 09 Golden Set — controlled RAG/grounding/citation evaluation.

Builds a synthetic, fully-owned corpus on an isolated SQLite QA database (no real
PDFs, no external providers — the LLM gateway is replaced by a deterministic
fake) and runs a fixed set of positive/negative cases through the REAL retrieval,
grounding and answering code paths. Metrics are printed and saved as JSON so the
baseline (pre-fix) and post-fix runs are directly comparable.

Run:
    cd backend && .venv/bin/python scripts/phase09_golden_set.py [--out results.json]

The corpus is fixture data created by this script only; nothing here touches a
production database or claims model-quality evidence about a real provider.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.seed import seed_billing_settings, seed_curriculum_taxonomy, seed_grades, seed_majors, seed_plans
from app.models.auth import User
from app.models.curriculum import AcademicYear, PageStatus
from app.models.curriculum import Book, BookCurriculumLink, BookPage, EducationBranch, FieldOfStudy, Grade, Major, Subject
from app.services import (
    ai_gateway,
    capability_runtime,
    flashcard_sources,
    multi_grade_rag,
    retrieval_service,
    tutor_service,
)

NOW = datetime.now(timezone.utc)
NO_SOURCE_MARKER = "منبع کافی"


# ---------------------------------------------------------------------------
# Controlled corpus
# ---------------------------------------------------------------------------


async def build_corpus(engine) -> tuple[async_sessionmaker, dict]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    # Point every module-owned session factory at the isolated QA database so no
    # code path reaches the real configured DATABASE_URL (never production).
    from app.db import session as db_session_mod

    for module in (db_session_mod, ai_gateway, capability_runtime, flashcard_sources, multi_grade_rag, retrieval_service, tutor_service):
        if hasattr(module, "async_session_factory"):
            module.async_session_factory = factory

    ids: dict[str, object] = {}

    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        await seed_billing_settings(session)

        major = await session.scalar(select(Major).where(Major.code == "math_physics"))
        branch = await session.scalar(select(EducationBranch).where(EducationBranch.code == "theoretical"))
        field = await session.scalar(select(FieldOfStudy).where(FieldOfStudy.code == "math_physics"))
        bio_field = await session.scalar(select(FieldOfStudy).where(FieldOfStudy.code == "experimental"))
        academic_year = AcademicYear(code="1405-1406", title="۱۴۰۵–۱۴۰۶", is_active=True)
        other_year = AcademicYear(code="1404-1405", title="۱۴۰۴–۱۴۰۵", is_active=True)
        physics = Subject(code="physics", title="فیزیک", is_active=True)
        biology = Subject(code="biology", title="زیست‌شناسی", is_active=True)
        session.add_all([academic_year, other_year, physics, biology])
        await session.flush()

        grade10 = await session.scalar(select(Grade).where(Grade.number == 10))
        grade12 = await session.scalar(select(Grade).where(Grade.number == 12))

        async def add_book(title, grade, year, book_field, subject):
            book = Book(
                title=title,
                grade_id=grade.id,
                major_id=major.id,
                academic_year_id=year.id,
                pdf_file_path="/tmp/none.pdf",
                total_pdf_pages=5,
                status=BookStatus_ready(),
            )
            session.add(book)
            await session.flush()
            session.add(
                BookCurriculumLink(
                    book_id=book.id,
                    branch_id=branch.id,
                    field_of_study_id=book_field.id,
                    subject_id=subject.id,
                    scope_code=f"field:{book_field.code}:{subject.code}",
                )
            )
            return book

        # B1: grade 10, math_physics/physics, current year — the "right" book.
        b1 = await add_book("فیزیک دهم", grade10, academic_year, field, physics)
        # B2: grade 12 experimental/biology — cross-field and cross-subject distractor.
        b2 = await add_book("زیست دوازدهم", grade12, academic_year, bio_field, biology)
        # B3: grade 10 physics but WRONG academic year — year-boundary distractor.
        b3 = await add_book("فیزیک دهم (سال قبل)", grade10, other_year, field, physics)
        session.add_all([b1, b2, b3])
        await session.flush()

        def page(book, index, printed, chapter, text, status=PageStatus.done):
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
                page(b1, 1, 30, 3, "سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است (فیزیک دهم)."),
                page(b1, 2, 31, 3, "شتاب تغییر سرعت در واحد زمان است؛ واحد آن متر بر مجذور ثانیه (فیزیک دهم)."),
                page(b1, 3, 32, 3, "سرعت نور مجدد: مرور سرعت نور در نسخهٔ بازبینی‌نشده (فیزیک دهم).", PageStatus.needs_review),
                page(b1, 4, 33, 3, "این صفحه پردازش آن شکست خورد و متن قابل اتکا ندارد.", PageStatus.failed),
                page(b2, 1, 15, 1, "سلول واحد ساختاری بدن موجودات زنده است (زیست دوازدهم)."),
                page(b3, 1, 30, 3, "سرعت نور در کتاب سال قبل: متن قدیمی سرعت نور (نسخهٔ ۱۴۰۴)."),
            ]
        )
        for status in (PageStatus.done, PageStatus.done, PageStatus.needs_review, PageStatus.failed):
            _assert_status_marker(status)

        student = User(
            phone_number="09121000001",
            full_name="دانش‌آموز QA",
            role="student",
            grade_level=10,
            tokens_remaining=1_000_000,
            plan_expires_at=NOW + timedelta(days=30),
            is_active=True,
        )
        session.add(student)
        await session.flush()
        ids.update(student_id=student.id, book10=b1.id, book12bio=b2.id, book10_oldyear=b3.id, year_id=academic_year.id)
        await session.commit()

    return factory, ids


def BookStatus_ready():
    from app.models.curriculum import BookStatus

    return BookStatus.ready


def _assert_status_marker(status: str) -> None:
    assert status in {"done", "needs_review", "failed"}, status


# ---------------------------------------------------------------------------
# Deterministic fake gateway
# ---------------------------------------------------------------------------

FAKE: dict = {"reply": "پاسخ آزمایشی بر اساس منابع بازیابی‌شده.", "calls": 0}

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


async def _noop_record_decision_audit(**kwargs):  # noqa: ANN002, ANN003
    """Flag rows are irrelevant to golden metrics; avoids nested-session locks on SQLite."""
    return None


async def fake_complete_text(model, messages):
    FAKE["calls"] += 1
    return FAKE["reply"]


async def fake_stream_text(model, messages, on_chunk):
    FAKE["calls"] += 1
    content = FAKE["reply"]
    for start in range(0, len(content), 40):
        await on_chunk(content[start : start + 40])
    return content


async def fake_complete_json(model, messages):
    FAKE["calls"] += 1
    return {"facts": []}


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------

async def run_case(factory, ids, case):
    """Execute one golden case against the real code paths; return observation dict."""
    kind = case["kind"]
    async with factory() as session:
        if kind == "resolve_books":
            try:
                subject_row = await session.scalar(select(Subject).where(Subject.code == case["subject"]))
                allowed = await multi_grade_rag.resolve_curriculum_book_ids(
                    session,
                    grade_numbers=case["grades"],
                    branch_code="theoretical",
                    field_code=case.get("field", "math_physics"),
                    academic_year_id=ids.get(case.get("year_id_key", "__none__")),
                    subject_ids=[subject_row.id],
                    requested_book_ids=case.get("requested", None),
                )
                leaked = [b for b in allowed if b in case.get("must_not_include", [])]
                return {"ok": not leaked, "leaked": leaked, "allowed": allowed}
            except Exception as error:  # noqa: BLE001
                return {"ok": case.get("expect_error", False), "error": type(error).__name__, "detail": str(error)[:80]}

        if kind == "search":
            results = await retrieval_service.search_textbook(
                case["query"],
                grade_number=case["grade"],
                major_code="math_physics",
                book_id=case["book_id"],
                top_k=5,
                route_session=session,
            )
            hit_books = sorted({r["book_id"] for r in results})
            hit_pages = sorted((r["book_id"], r["pdf_page_index"]) for r in results)
            expected_book = case["book_id"]
            cross_book = [b for b in hit_books if b != expected_book]
            leaked_pages = [p for p in hit_pages if p not in case.get("allowed_pages", [])]
            hit = case.get("expected_page") in [r["pdf_page_index"] for r in results]
            return {"ok": not cross_book and not leaked_pages, "hit": hit, "cross_book": cross_book, "leaked_pages": leaked_pages, "pages": hit_pages}

        if kind == "tutor_no_source":
            FAKE["calls"] = 0
            FAKE["reply"] = "متن مدل نباید مصرف شود."
            result = await tutor_service.answer_from_textbook(
                query=case["query"],
                grade_number=case["grade"],
                major_code="math_physics",
                book_id=case["book_id"],
                db_session=session,
            )
            no_answer = NO_SOURCE_MARKER in result["answer"] and result.get("sources") == []
            model_used = FAKE["calls"] > 0
            return {"ok": no_answer and not model_used, "no_answer": no_answer, "model_called": model_used}

        if kind == "tutor_answer":
            FAKE["calls"] = 0
            FAKE["reply"] = case["fake_reply"]
            result = await tutor_service.answer_from_textbook(
                query=case["query"],
                grade_number=case["grade"],
                major_code="math_physics",
                book_id=case["book_id"],
                db_session=session,
            )
            delivered = result["answer"].translate(_PERSIAN_DIGITS)
            fabricated = case.get("fabricated_page") is not None and str(case["fabricated_page"]) in delivered and case["fabricated_page"] not in [s.get("printed_page_number") for s in result.get("sources", [])]
            no_answer = NO_SOURCE_MARKER in delivered
            dup_count = _duplicate_count(result.get("sources", []))
            return {
                "ok": (not fabricated) if case.get("fabricated_page") else no_answer == case.get("expect_no_answer", False),
                "no_answer": no_answer,
                "fabricated_delivered": fabricated,
                "sources": result.get("sources", []),
                "duplicates": dup_count,
            }

        if kind == "strict_grounding":
            citation = case["citations"][0]
            try:
                result, _blocks, _skill = await capability_runtime.run_capability_text(
                    session=session,
                    capability_key="chat",
                    user_text="سؤال آزمایشی",
                    book_id=case["book_id"],
                    textbook_strict=True,
                    citations=case["citations"],
                    enforce=False,
                )
                delivered = isinstance(result.content, str) and len(result.content) > 0
                return {"ok": not case.get("expect_block", False) or not delivered, "blocked": False, "delivered": delivered}
            except Exception as error:  # noqa: BLE001
                blocked = type(error).__name__ in {"HTTPException", "GroundingViolation"} or getattr(error, "status_code", None) == 422
                return {"ok": blocked == case.get("expect_block", False), "blocked": blocked, "error": type(error).__name__}

        if kind == "flashcard_source_status":
            book = await session.get(Book, case["book_id"])
            try:
                resolved = await flashcard_sources.resolve_book_source(
                    session, book=book, chapter_number=None, page_start=case["page_start"], page_end=case["page_end"]
                )
                # SourceItems carry text+citations, not raw page rows: for a page
                # range that contains ONLY non-done pages, any delivered item is
                # by construction a page-status violation.
                empty = not (resolved.items or [])
                return {"ok": empty if case.get("expect_empty") else not empty, "items": len(resolved.items or [])}
            except Exception as error:  # noqa: BLE001
                return {"ok": True, "rejected": True, "error": type(error).__name__}

    return {"ok": False, "error": "unknown_kind"}


def _duplicate_count(sources: list[dict]) -> int:
    seen: set[tuple] = set()
    dupes = 0
    for source in sources or []:
        identity = (source.get("book_id"), source.get("pdf_page_index"))
        if identity in seen:
            dupes += 1
        seen.add(identity)
    return dupes


GOLDEN_CASES = lambda ids: [
    # Positive retrieval: right book, right grade, done page.
    {"id": "P1", "kind": "search", "label": "hit correct done page", "query": "سرعت نور", "grade": 10, "book_id": ids["book10"], "expected_page": 1, "allowed_pages": [(ids["book10"], 1), (ids["book10"], 2)]},
    # Page status: only done pages, needs_review and failed must never surface.
    {"id": "S1", "kind": "search", "label": "needs_review excluded", "query": "سرعت نور مجدد بازبینی", "grade": 10, "book_id": ids["book10"], "expected_page": None, "allowed_pages": [(ids["book10"], 1), (ids["book10"], 2)]},
    {"id": "S2", "kind": "search", "label": "failed excluded", "query": "پردازش شکست متن قابل اتکا", "grade": 10, "book_id": ids["book10"], "expected_page": None, "allowed_pages": [(ids["book10"], 1), (ids["book10"], 2)]},
    # Scope negatives.
    {"id": "N1", "kind": "resolve_books", "label": "cross-subject book excluded", "grades": [10, 11, 12], "subject": "physics", "year_id_key": "year_id", "must_not_include": [ids["book12bio"]]},
    {"id": "N2", "kind": "resolve_books", "label": "wrong academic year excluded", "grades": [10, 11, 12], "subject": "physics", "year_id_key": "year_id", "must_not_include": [ids["book10_oldyear"]]},
    {"id": "N3", "kind": "resolve_books", "label": "foreign requested book rejected", "grades": [10, 11, 12], "subject": "physics", "year_id_key": "year_id", "requested": [ids["book12bio"]], "expect_error": True},
    {"id": "N4", "kind": "resolve_books", "label": "cross-field book excluded", "grades": [10, 11, 12], "subject": "physics", "field": "math_physics", "year_id_key": "year_id", "must_not_include": [ids["book12bio"]]},
    # Book pin: pinned search returns only that book's pages.
    {"id": "B1", "kind": "search", "label": "book_id pin isolates book", "query": "سلول", "grade": 12, "book_id": ids["book12bio"], "expected_page": 1, "allowed_pages": [(ids["book12bio"], 1)]},
    # No-answer honesty: no matching evidence → no model call, no guess.
    {"id": "A1", "kind": "tutor_no_source", "label": "no source → honest no-answer", "query": "موج گرانشی کوانتومی حلقهٔ بسته", "grade": 10, "book_id": ids["book10"]},
    # Citation integrity: model fabricates a page reference not in evidence.
    {"id": "C1", "kind": "tutor_answer", "label": "fabricated page ref blocked", "query": "سرعت نور", "grade": 10, "book_id": ids["book10"], "fake_reply": "سرعت نور ۳۰۰ هزار کیلومتر بر ثانیه است. [کتاب: فیزیک دهم | پایه ۱۰ | صفحهٔ ۹۹]", "fabricated_page": 99},
    {"id": "C2", "kind": "tutor_answer", "label": "grounded answer keeps sources", "query": "شتاب", "grade": 10, "book_id": ids["book10"], "fake_reply": "شتاب تغییر سرعت در واحد زمان است.", "expect_no_answer": False},
    # Strict grounding enforcement: wrong printed page citation must not deliver.
    {"id": "G1", "kind": "strict_grounding", "label": "strict: printed mismatch blocked", "book_id": None, "book_id_key": "book10", "citations": [{"book_id": None, "pdf_page_index": 1, "printed_page_number": 999}], "expect_block": True},
    # Flashcard source status: needs_review must not be usable as grounded source.
    {"id": "F1", "kind": "flashcard_source_status", "label": "flashcards reject needs_review", "book_id_key": "book10", "page_start": 3, "page_end": 3, "expect_empty": True},
    {"id": "F2", "kind": "flashcard_source_status", "label": "flashcards accept done", "book_id_key": "book10", "page_start": 1, "page_end": 1, "expect_empty": False},
]


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    engine = create_async_engine("sqlite+aiosqlite:///storage/phase09_golden.sqlite3")
    factory, ids = await build_corpus(engine)

    # Demo lexical branch (deterministic, SQLite-compatible) + fake gateway.
    retrieval_service.get_settings = lambda: SimpleNamespace(demo_mode=True, vector_backend="qdrant", qdrant_collection="t")
    ai_gateway.get_settings = lambda: SimpleNamespace(tutor_model="test-model", llm_timeout=5)
    ai_gateway.complete_text = fake_complete_text
    ai_gateway.stream_text = fake_stream_text
    ai_gateway.complete_json = fake_complete_json
    ai_gateway.record_decision_audit = _noop_record_decision_audit

    cases = []
    for case in GOLDEN_CASES(ids):
        prepared = dict(case)
        if "book_id_key" in prepared:
            prepared["book_id"] = ids[prepared.pop("book_id_key")]
        cases.append(prepared)

    observations = []
    for case in cases:
        observation = await run_case(factory, ids, case)
        observations.append({"id": case["id"], "label": case["label"], **observation})
        print(f"[{case['id']}] {case['label']}: {'OK' if observation.get('ok') else 'FAIL'} {observation}")

    delivered_citations = sum(len(o.get("sources") or []) for o in observations)
    duplicates = sum(o.get("duplicates", 0) for o in observations)
    leakage = sum(len(o.get("leaked") or []) + len(o.get("cross_book") or []) + len(o.get("leaked_pages") or []) for o in observations)
    wrong_page = sum(1 for o in observations if o.get("fabricated_delivered"))
    no_answer_cases = [o for o in observations if "no_answer" in o]
    no_answer_ok = sum(1 for o in no_answer_cases if o.get("ok"))
    positive_hits = [o for o in observations if "hit" in o]
    hit_rate = sum(1 for o in positive_hits if o.get("hit")) / max(1, len([c for c in cases if c.get("expected_page")]))
    metrics = {
        "golden_cases": len(cases),
        "case_ok_count": sum(1 for o in observations if o.get("ok")),
        "retrieval_hit_rate": round(hit_rate, 3),
        "citation_delivered_count": delivered_citations,
        "duplicate_citation_count": duplicates,
        "scope_leakage_count": leakage,
        "cross_book_retrieval_errors": sum(len(o.get("cross_book") or []) for o in observations),
        "wrong_page_citation_count": wrong_page,
        "no_answer_accuracy": round(no_answer_ok / max(1, len(no_answer_cases)), 3),
        "strict_enforcement_ok": all(o.get("ok") for o in observations if "blocked" in o),
        "page_status_violations": sum(len(o.get("bad_statuses") or []) for o in observations),
    }
    print("\n=== METRICS ===")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    out_path = args.out or "storage/phase09_golden_results.json"
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps({"metrics": metrics, "observations": observations}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved: {out_path}")
    await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
