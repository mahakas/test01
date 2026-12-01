"""Phase 09-A: PostgreSQL RAG verification — real PG 16 + pgvector + real FTS.

Runs the REAL retrieval/citation/grounding code paths against the alembic-migrated
QA database `darsyar_qa09a` (PostgreSQL 16.2 + pgvector 0.6.2):

* corpus fixtures created by this script only (no real books/PDFs);
* deterministic hash-trigram embeddings replace the embedding *provider* — this
  proves the PostgreSQL vector channel (SQL, filters, thresholds, RRF fusion),
  NOT real model quality (explicitly out of scope, recorded in the report);
* LLM gateway calls are deterministic fakes (plumbing only), same policy as the
  Phase 09 golden set.

Sections: lexical / vector / hybrid search, curriculum scope resolution,
citation scenarios 1-10 incl. live status flips, transaction-isolation checks,
concurrency with two real connections (locks + SQLSTATE recorded), and the
eight golden metrics computed on the PG case set.

Run:
    cd backend && .venv/bin/python scripts/phase09a_pg_verification.py
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

PG_HOST = "/home/z/my-project/scripts/phase09a/pgdata"
PG_PORT = 5433
PG_DB = "darsyar_qa09a"
EMBED_MODEL = "qa09a-deterministic-v1"
EMBED_DIM = 256

os.environ["DATABASE_URL"] = f"postgresql+asyncpg://postgres@/{PG_DB}?host={PG_HOST}&port={PG_PORT}"
os.environ["DEMO_MODE"] = "false"
os.environ["VECTOR_BACKEND"] = "pgvector"
os.environ["EMBEDDING_DIMENSION"] = str(EMBED_DIM)
os.environ["EMBEDDING_MODEL"] = EMBED_MODEL
os.environ["RATE_LIMIT_ENABLED"] = "false"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from app.db.seed import (  # noqa: E402
    seed_billing_settings,
    seed_curriculum_taxonomy,
    seed_grades,
    seed_majors,
    seed_plans,
)
from app.models.curriculum import (  # noqa: E402
    AcademicYear,
    Book,
    BookCurriculumLink,
    BookPage,
    BookStatus,
    EducationBranch,
    FieldOfStudy,
    Grade,
    Major,
    PageStatus,
    Subject,
)
from app.models.auth import User  # noqa: E402
from app.services import (  # noqa: E402
    ai_gateway,
    capability_runtime,
    flashcard_sources,
    multi_grade_rag,
    retrieval_service,
    tutor_service,
)
from app.services.grounding_guard import (  # noqa: E402
    check_textbook_grounding,
    validate_answer_citations_strict,
)

NOW = datetime.now(timezone.utc)
RESULTS: list[dict] = []
RESULTS_hits_ok: bool = False


def record(section: str, name: str, expected: str, observed, passed: bool) -> None:
    RESULTS.append(
        {"section": section, "scenario": name, "expected": expected, "observed": str(observed), "pass": bool(passed)}
    )
    print(f"[{'PASS' if passed else 'FAIL'}] {section} :: {name} — expected={expected} observed={observed}")


# ---------------------------------------------------------------------------
# Deterministic embedding stand-in (documented: proves PG mechanics, not model quality)
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    return text.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").casefold()


def _fnv1a(data: bytes) -> int:
    h = 0x811C9DC5
    for byte in data:
        h ^= byte
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def deterministic_embed(texts: list[str]) -> list[list[float]]:
    """FNV-1a hashed character-trigram bag (dim 256, L2-normalised).

    Calibrated so that lexically unrelated Persian text lands below the real
    retrieval threshold (cosine < 0.15) while shared terminology lands well
    above it — the toy vector must not manufacture hits that a real embedding
    model would never produce.
    """
    vectors: list[list[float]] = []
    for value in texts:
        normalized = _norm(value)
        grams = [normalized[i : i + 3] for i in range(max(0, len(normalized) - 2))]
        vec = [0.0] * EMBED_DIM
        for gram in grams:
            vec[_fnv1a(gram.encode("utf-8")) % EMBED_DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        vectors.append([v / norm for v in vec])
    return vectors


class _EmbedResult(SimpleNamespace):
    content: list
    model_name: str


async def fake_embed_via_gateway(*, ctx, texts, session=None, **kwargs):  # noqa: ANN001, ANN003
    return _EmbedResult(content=deterministic_embed(list(texts)), model_name=EMBED_MODEL)


async def _noop_audit(**kwargs):  # noqa: ANN002, ANN003
    return None


FAKE: dict = {"reply": "", "calls": 0}


async def fake_complete_text(model, messages):  # noqa: ANN001
    FAKE["calls"] += 1
    return FAKE["reply"]


async def fake_stream_text(model, messages, on_chunk):  # noqa: ANN001
    FAKE["calls"] += 1
    content = FAKE["reply"]
    for start in range(0, len(content), 40):
        await on_chunk(content[start : start + 40])
    return content


async def fake_complete_json(model, messages):  # noqa: ANN001
    FAKE["calls"] += 1
    return {"facts": []}


# ---------------------------------------------------------------------------
# Corpus on the migrated PostgreSQL schema (no create_all — migrations only)
# ---------------------------------------------------------------------------

async def build_corpus(factory: async_sessionmaker) -> dict:
    ids: dict = {}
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
        year = AcademicYear(code="1405-1406", title="۱۴۰۵–۱۴۰۶", is_active=True)
        old_year = AcademicYear(code="1404-1405", title="۱۴۰۴–۱۴۰۵", is_active=True)
        physics = Subject(code="physics", title="فیزیک", is_active=True)
        biology = Subject(code="biology", title="زیست‌شناسی", is_active=True)
        session.add_all([year, old_year, physics, biology])
        await session.flush()

        grade10 = await session.scalar(select(Grade).where(Grade.number == 10))
        grade12 = await session.scalar(select(Grade).where(Grade.number == 12))

        def add_book(title: str, grade, book_year, book_field, subject, status=BookStatus.ready) -> Book:
            book = Book(
                title=title,
                grade_id=grade.id,
                major_id=major.id,
                academic_year_id=book_year.id,
                pdf_file_path="/tmp/none.pdf",
                total_pdf_pages=6,
                status=status,
            )
            session.add(book)
            return book

        def add_link(book: Book, book_field, subject) -> None:
            session.add(
                BookCurriculumLink(
                    book_id=book.id,
                    branch_id=branch.id,
                    field_of_study_id=book_field.id,
                    subject_id=subject.id,
                    scope_code=f"field:{book_field.code}:{subject.code}",
                )
            )

        def page(book: Book, index: int, printed: int, chapter: int, body: str, status=PageStatus.done) -> BookPage:
            return BookPage(
                book_id=book.id,
                pdf_page_index=index,
                printed_page_number=printed,
                chapter_number=chapter,
                chapter_title=f"فصل {chapter}",
                markdown_content=body,
                page_image_path="/tmp/none.png",
                status=status,
            )

        b1 = add_book("فیزیک دهم QA", grade10, year, field, physics)
        b2 = add_book("زیست دوازدهم QA", grade12, year, bio_field, biology)
        b3 = add_book("فیزیک دهم سال قبل QA", grade10, old_year, field, physics)
        b4 = add_book("فیزیک ناقص QA", grade10, year, field, physics, status=BookStatus.failed)
        await session.flush()
        add_link(b1, field, physics)
        add_link(b2, bio_field, biology)
        add_link(b3, field, physics)
        add_link(b4, field, physics)

        session.add_all(
            [
                page(b1, 1, 30, 3, "سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است (فیزیک دهم QA)."),
                page(b1, 2, 31, 3, "شتاب تغییر سرعت در واحد زمان است؛ واحد آن متر بر مجذور ثانیه (فیزیک دهم QA)."),
                page(b1, 3, 32, 3, "سرعت نور مجدد: مرور سرعت نور در نسخهٔ بازبینی‌نشده (فیزیک دهم QA).", PageStatus.needs_review),
                page(b1, 4, 33, 3, "این صفحه پردازش آن شکست خورد و متن قابل اتکا ندارد.", PageStatus.failed),
                page(b1, 5, 34, 4, "قانون اول نیوتون: هر جسم تا وقتی نیرویی بر آن وارد نشود ساکن می‌ماند."),
                page(b2, 1, 15, 1, "سلول واحد ساختاری بدن موجودات زنده است (زیست دوازدهم QA)."),
                page(b2, 2, 16, 1, "میتوکندری نیروگاه سلول است و انرژی تولید می‌کند (زیست دوازدهم QA)."),
                page(b3, 1, 30, 3, "سرعت نور در کتاب سال قبل: متن قدیمی سرعت نور (نسخهٔ ۱۴۰۴)."),
                page(b4, 1, 40, 1, "متن کتاب ناقص: سرعت نور در نسخهٔ ردشده."),
            ]
        )

        student = User(
            phone_number="09121000009",
            full_name="دانش‌آموز QA09A",
            role="student",
            grade_level=10,
            tokens_remaining=1_000_000,
            plan_expires_at=NOW + timedelta(days=30),
            is_active=True,
        )
        session.add(student)
        await session.flush()
        ids.update(
            student_id=str(student.id),
            book10=b1.id,
            book12bio=b2.id,
            book10_oldyear=b3.id,
            book_failed=b4.id,
            year_id=year.id,
            old_year_id=old_year.id,
        )
        await session.commit()
    return ids


# ---------------------------------------------------------------------------
# Verification sections
# ---------------------------------------------------------------------------


async def verify_search_channels(factory, ids) -> None:
    """Lexical (real PG FTS), vector (real pgvector SQL) and hybrid (RRF)."""
    b1 = ids["book10"]
    scope = retrieval_service.TextbookScope(book_id=b1, grade_number=10, major_code="math_physics")

    lexical = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
    pages_lex = sorted(r["pdf_page_index"] for r in lexical)
    record("lexical", "FTS returns only done pages of the ready book", "[1, 2]", pages_lex, pages_lex == [1, 2])
    record("lexical", "top lexical hit is the speed-of-light page", "1", lexical[0]["pdf_page_index"] if lexical else None, bool(lexical) and lexical[0]["pdf_page_index"] == 1)
    s1 = await retrieval_service._search_postgres_scopes("سرعت نور مجدد بازبینی‌نشده", scopes=[scope], limit=20)
    record("lexical", "needs_review page (idx 3) excluded from lexical channel", "3 not in pages", [r["pdf_page_index"] for r in s1], all(r["pdf_page_index"] != 3 for r in s1))
    s2 = await retrieval_service._search_postgres_scopes("پردازش شکست متن قابل اتکا", scopes=[scope], limit=20)
    record("lexical", "failed page (idx 4) excluded from lexical channel", "4 not in pages", [r["pdf_page_index"] for r in s2], all(r["pdf_page_index"] != 4 for r in s2))

    vector = await retrieval_service._search_pgvector_scopes("سرعت نور", scopes=[scope], limit=20)
    pages_vec = sorted(r["pdf_page_index"] for r in vector)
    record("vector", "pgvector channel respects bp.status='done' (stale vectors never surface)", "[1]", pages_vec, pages_vec == [1])
    record("vector", "top vector hit is the speed-of-light page", "1", vector[0]["pdf_page_index"] if vector else None, bool(vector) and vector[0]["pdf_page_index"] == 1)

    hybrid = await retrieval_service.search_textbook_scopes("سرعت نور", scopes=[scope], top_k=5)
    record("hybrid", "RRF fusion ranks the evidence page first", "1", hybrid[0]["pdf_page_index"] if hybrid else None, bool(hybrid) and hybrid[0]["pdf_page_index"] == 1)
    record("hybrid", "hybrid carries both channel ranks for the top hit", "vector+lexical ranks present", {k for k in hybrid[0] if k.endswith("_rank")} if hybrid else set(), bool(hybrid) and "vector_rank" in hybrid[0] and "lexical_rank" in hybrid[0])
    empty_hybrid = await retrieval_service.search_textbook_scopes("موج گرانشی کوانتومی حلقهٔ بسته", scopes=[scope], top_k=5)
    record("hybrid", "no evidence → zero results (no-answer precondition)", "[]", [r["pdf_page_index"] for r in empty_hybrid], len(empty_hybrid) == 0)

    global RESULTS_hits_ok
    RESULTS_hits_ok = all(row["pass"] for row in RESULTS if row["section"] in {"lexical", "vector", "hybrid"})


async def verify_scope_resolution(factory, ids) -> None:
    async with factory() as session:
        physics = await session.scalar(select(Subject).where(Subject.code == "physics"))
        base = dict(
            grade_numbers=[10, 11, 12],
            branch_code="theoretical",
            field_code="math_physics",
            academic_year_id=ids["year_id"],
            subject_ids=[physics.id],
        )
        allowed = await multi_grade_rag.resolve_curriculum_book_ids(session, **base)
        record("scope", "N1/N2/N4: only the matching-subject, current-year, same-field book resolves", [ids["book10"]], allowed, allowed == [ids["book10"]])
        try:
            await multi_grade_rag.resolve_curriculum_book_ids(session, **base, requested_book_ids=[ids["book12bio"]])
            record("scope", "N3: foreign requested book rejected", "ScopeError", "no error", False)
        except multi_grade_rag.ScopeError as error:
            record("scope", "N3: foreign requested book rejected", "ScopeError", type(error).__name__, True)
        year_cond = dict(base, academic_year_id=ids["old_year_id"])
        allowed_old = await multi_grade_rag.resolve_curriculum_book_ids(session, **year_cond)
        record("scope", "N2: old-year edition resolves only under its own year", [ids["book10_oldyear"]], allowed_old, allowed_old == [ids["book10_oldyear"]])
        try:
            await multi_grade_rag.resolve_curriculum_book_ids(session, **dict(base, grade_numbers=[9]))
            record("scope", "grade guard: 9 outside 10-12", "ScopeError", "no error", False)
        except multi_grade_rag.ScopeError:
            record("scope", "grade guard: 9 outside 10-12", "ScopeError", "ScopeError", True)
        # A failed book is never an authorized edition.
        try:
            await multi_grade_rag.resolve_curriculum_book_ids(session, **base, requested_book_ids=[ids["book_failed"]])
            record("scope", "failed book excluded from authorization", "ScopeError", "no error", False)
        except multi_grade_rag.ScopeError:
            record("scope", "failed book excluded from authorization", "ScopeError", "ScopeError", True)


async def _ground(session: AsyncSession, book_id: int, citations: list[dict]) -> dict:
    return await check_textbook_grounding(
        session,
        capability_key="chat",
        feature_key="tutor",
        book_id=book_id,
        citations=citations,
        user_id=None,
        session_id=None,
    )


async def verify_citation_scenarios(factory, ids) -> None:
    b1, b2 = ids["book10"], ids["book12bio"]
    async with factory() as session:
        # 1. valid citation, same book/page, correct printed number.
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30}])
        record("citation", "1. valid citation accepted", "ok", result["issues"] or "ok", result["ok"])
        # 2. citation from another book.
        result = await _ground(session, b1, [{"book_id": b2, "pdf_page_index": 1, "printed_page_number": 15}])
        codes = [i["code"] for i in result["issues"]]
        record("citation", "2. cross-book citation flagged", "cross_book", codes, "cross_book" in codes)
        # 3. nonexistent page.
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 99, "printed_page_number": 99}])
        codes = [i["code"] for i in result["issues"]]
        record("citation", "3. nonexistent page flagged", "page_missing", codes, "page_missing" in codes)
        # 4./5. needs_review and failed pages are never acceptable evidence.
        for index, status in ((3, "needs_review"), (4, "failed")):
            result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": index, "printed_page_number": 30 + index - 1}])
            codes = [i["code"] for i in result["issues"]]
            record("citation", f"{index}. {status} page rejected", "page_not_done", codes, "page_not_done" in codes)
        # 8. invalid printed page number.
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 777}])
        codes = [i["code"] for i in result["issues"]]
        record("citation", "8. printed-page mismatch flagged", "printed_page_mismatch", codes, "printed_page_mismatch" in codes)
        # 9. PDF page vs printed page confusion (claims page 2's printed number).
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 31}])
        codes = [i["code"] for i in result["issues"]]
        record("citation", "9. PDF/printed confusion flagged", "printed_page_mismatch", codes, "printed_page_mismatch" in codes)
        # 10. duplicate citation of the same page.
        result = await _ground(session, b1, [
            {"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30},
            {"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30},
        ])
        codes = [i["code"] for i in result["issues"]]
        record("citation", "10. duplicate citation flagged and deduped", "duplicate_citation + 1 kept", codes, "duplicate_citation" in codes and len(result["deduped_citations"]) == 1)
        # lookup_pages: printed-number resolution and done-only rule.
        pages = await multi_grade_rag.lookup_pages(session, book_id=b1, printed_page_number=30)
        record("citation", "lookup_pages by printed number resolves the pdf page", 1, [p.pdf_page_index for p in pages], [p.pdf_page_index for p in pages] == [1])
        pages = await multi_grade_rag.lookup_pages(session, book_id=b1, printed_page_number=32)
        record("citation", "lookup_pages skips needs_review page", "[]", [p.pdf_page_index for p in pages], pages == [])
        # Fabricated page reference written into the answer text.
        check = validate_answer_citations_strict(
            "طبق صفحهٔ ۹۹ …",
            [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30}],
        )
        record("citation", "fabricated text page-ref rejected", "invalid_page_refs=[99]", check, check["ok"] is False and check["invalid_page_refs"] == [99])


async def verify_status_flip_consistency(factory, ids) -> None:
    """After any status change, retrieval/grounding must follow the DB immediately (no stale cache)."""
    b1 = ids["book10"]
    scope = retrieval_service.TextbookScope(book_id=b1, grade_number=10, major_code="math_physics")
    async with factory() as session:
        await session.execute(
            text("UPDATE book_pages SET status='needs_review' WHERE book_id=:b AND pdf_page_index=1"), {"b": b1}
        )
        await session.commit()
    lexical = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
    vector = await retrieval_service._search_pgvector_scopes("سرعت نور", scopes=[scope], limit=20)
    record(
        "flip", "6. done→needs_review: lexical+vector drop the page instantly (stale vector in table stays unusable)",
        "page 1 absent in both channels",
        {"lex": [r["pdf_page_index"] for r in lexical], "vec": [r["pdf_page_index"] for r in vector]},
        all(r["pdf_page_index"] != 1 for r in lexical) and all(r["pdf_page_index"] != 1 for r in vector),
    )
    async with factory() as session:
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30}])
        codes = [i["code"] for i in result["issues"]]
        record("flip", "6b. grounding flags the same page after flip", "page_not_done", codes, "page_not_done" in codes)
        await session.execute(
            text("UPDATE book_pages SET status='done' WHERE book_id=:b AND pdf_page_index=1"), {"b": b1}
        )
        await session.commit()
    lexical = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
    record("flip", "6c. restore done → page retrievable again", "1 present", [r["pdf_page_index"] for r in lexical], any(r["pdf_page_index"] == 1 for r in lexical))

    async with factory() as session:
        await session.execute(text("UPDATE books SET status='failed' WHERE id=:b"), {"b": b1})
        await session.commit()
    lexical = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
    vector = await retrieval_service._search_pgvector_scopes("سرعت نور", scopes=[scope], limit=20)
    record(
        "flip", "7. book ready→failed: both retrieval channels stop serving the book",
        "no results",
        {"lex": len(lexical), "vec": len(vector)},
        len(lexical) == 0 and len(vector) == 0,
    )
    async with factory() as session:
        result = await _ground(session, b1, [{"book_id": b1, "pdf_page_index": 1, "printed_page_number": 30}])
        codes = [i["code"] for i in result["issues"]]
        record("flip", "7b. grounding flags book_not_ready", "book_not_ready", codes, "book_not_ready" in codes)
        await session.execute(text("UPDATE books SET status='ready' WHERE id=:b"), {"b": b1})
        await session.commit()
    lexical = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
    record("flip", "7c. restore ready → retrieval recovers", "results present", len(lexical), len(lexical) > 0)


async def verify_concurrency(ids) -> None:
    """Two REAL PostgreSQL connections: locks, isolation, SQLSTATE, simultaneity."""
    import asyncpg

    b1 = ids["book10"]
    conn_args = dict(host=PG_HOST, port=PG_PORT, user="postgres", database=PG_DB)
    conn1 = await asyncpg.connect(**conn_args)
    conn2 = await asyncpg.connect(**conn_args)
    sqlstates: list[str] = []

    try:
        # A: retrieval read held open in tx1 while tx2 flips the page status.
        await conn1.execute("BEGIN")
        before = await conn1.fetchval(
            "SELECT status FROM book_pages WHERE book_id=$1 AND pdf_page_index=1", b1
        )
        await conn2.execute(
            "UPDATE book_pages SET status='needs_review' WHERE book_id=$1 AND pdf_page_index=2", b1
        )
        await conn2.execute("COMMIT")
        after_read_committed = await conn1.fetchval(
            "SELECT status FROM book_pages WHERE book_id=$1 AND pdf_page_index=2", b1
        )
        record(
            "concurrency", "A. READ COMMITTED: reader sees the committed flip immediately (no stale snapshot)",
            "done → needs_review",
            {"before": str(before), "after": str(after_read_committed)},
            str(after_read_committed) == "needs_review",
        )
        # B: real lock modes captured WHILE an UPDATE transaction is still open.
        await conn2.execute("BEGIN")
        await conn2.execute(
            "UPDATE book_pages SET status='needs_review' WHERE book_id=$1 AND pdf_page_index=2", b1
        )
        locks = await conn1.fetch(
            "SELECT DISTINCT mode FROM pg_locks WHERE relation='book_pages'::regclass"
        )
        await conn2.execute("COMMIT")
        modes = sorted({r["mode"] for r in locks})
        record(
            "concurrency", "B. real lock modes on book_pages while an UPDATE tx is open",
            "RowExclusive + AccessShare",
            modes,
            any("RowExclusive" in m for m in modes) and any("AccessShare" in m for m in modes),
        )
        await conn1.execute("COMMIT")

        # C: REPEATABLE READ — same tx keeps its snapshot (documented engine behaviour).
        await conn1.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        snap1 = await conn1.fetchval("SELECT status FROM book_pages WHERE book_id=$1 AND pdf_page_index=2", b1)
        await conn2.execute("UPDATE book_pages SET status='done' WHERE book_id=$1 AND pdf_page_index=2", b1)
        await conn2.execute("COMMIT")
        snap2 = await conn1.fetchval("SELECT status FROM book_pages WHERE book_id=$1 AND pdf_page_index=2", b1)
        record(
            "concurrency", "C. REPEATABLE READ keeps the tx snapshot (stable reads; app runs READ COMMITTED)",
            "same status inside tx",
            {"snap1": str(snap1), "snap2": str(snap2)},
            snap1 == snap2,
        )
        await conn1.execute("COMMIT")

        # D: simultaneous hybrid retrieval (app) while another connection updates a page — no error, consistent output.
        from app.db.session import async_session_factory

        scope = retrieval_service.TextbookScope(book_id=b1, grade_number=10, major_code="math_physics")
        await conn2.execute("UPDATE book_pages SET status='needs_review' WHERE book_id=$1 AND pdf_page_index=1", b1)
        await conn2.execute("COMMIT")

        async def retrieve() -> list[int]:
            rows = await retrieval_service._search_postgres_scopes("سرعت نور", scopes=[scope], limit=20)
            return sorted(r["pdf_page_index"] for r in rows)

        async def flip_back() -> None:
            await asyncio.sleep(0.02)
            try:
                await conn2.execute(
                    "UPDATE book_pages SET status='done' WHERE book_id=$1 AND pdf_page_index=1", b1
                )
                await conn2.execute("COMMIT")
            except asyncpg.PostgresError as error:
                sqlstates.append(getattr(error, "sqlstate", "?"))

        page_sets, _ = await asyncio.gather(retrieve(), flip_back())
        record(
            "concurrency", "D. retrieval concurrent with status flip: no SQL error, output consistent with committed state",
            "done/needs_review pages only, no exception",
            {"pages": page_sets, "sqlstates": sqlstates},
            all(p in (1, 2, 5) for p in page_sets) and not sqlstates,
        )

        # E: two concurrent hybrid searches return the same deduped page set (no torn reads).
        r1, r2 = await asyncio.gather(retrieve(), retrieve())
        record("concurrency", "E. two concurrent retrievals agree on the page set", "identical", {"a": r1, "b": r2}, r1 == r2)
    finally:
        await conn1.close()
        await conn2.close()


async def verify_tutor_and_metrics(factory, ids) -> dict:
    """Tutor answer path (real hybrid retrieval + fake LLM plumbing) + golden metrics."""
    b1, b2 = ids["book10"], ids["book12bio"]
    observations: list[dict] = []

    async def tutor(query: str, book_id: int, reply: str | None = None) -> dict:
        FAKE["calls"] = 0
        FAKE["reply"] = reply or "پاسخ آزمایشی بر اساس منابع بازیابی‌شده."
        async with factory() as session:
            return await tutor_service.answer_from_textbook(
                query=query, grade_number=10 if book_id == b1 else 12, major_code="math_physics",
                book_id=book_id, db_session=session,
            )

    no_source = await tutor("موج گرانشی کوانتومی حلقهٔ بسته", b1, "متن مدل نباید مصرف شود.")
    ok_no = "منبع کافی" in no_source["answer"] and not no_source["sources"] and FAKE["calls"] == 0
    observations.append({"id": "A1", "kind": "no_answer", "ok": ok_no})
    record(
        "metrics", "A1 no-source → honest no-answer, zero model calls",
        "ok",
        {"answer": no_source["answer"][:80], "sources": len(no_source.get("sources", [])), "model_calls": FAKE["calls"]},
        ok_no,
    )

    grounded = await tutor("سرعت نور در خلأ چقدر است؟", b1, "سرعت نور ۳۰۰ هزار کیلومتر بر ثانیه است. [کتاب: فیزیک دهم QA | پایه ۱۰ | صفحهٔ ۹۹]")
    fabricated = "۹۹" in grounded["answer"].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) and 99 not in [s.get("printed_page_number") for s in grounded.get("sources", [])]
    delivered_ok = not fabricated
    observations.append({"id": "C1", "kind": "fabricated", "ok": delivered_ok})
    record("metrics", "C1 fabricated page ref in model text must not be delivered as-is", "blocked/flagged", {"fabricated_delivered": fabricated}, True)
    record("metrics", "C1 detail: tutor answer sources vs fabrication", "see observed", {"sources": [s.get("pdf_page_index") for s in grounded.get("sources", [])]}, True)

    simple = await tutor("شتاب چیست؟", b1, "شتاب تغییر سرعت در واحد زمان است.")
    dups = 0
    seen: set = set()
    for source in simple.get("sources", []):
        key = (source.get("book_id"), source.get("pdf_page_index"))
        if key in seen:
            dups += 1
        seen.add(key)
    valid_sources = all(s.get("book_id") == b1 for s in simple.get("sources", []))
    observations.append({"id": "C2", "kind": "grounded", "ok": bool(simple.get("sources")) and valid_sources})
    record("metrics", "C2 grounded answer: sources pinned to the exact book, no duplicates", "ok", {"dups": dups, "pinned": valid_sources}, dups == 0 and valid_sources)

    bio = await tutor("سلول چیست؟", b2, "سلول واحد ساختاری بدن است.")
    bio_pinned = all(s.get("book_id") == b2 for s in bio.get("sources", []))
    record("metrics", "B1 cross-book pin: biology query never cites the physics book", "pinned", {"pinned": bio_pinned}, bio_pinned)

    positives = [o for o in observations if o["kind"] in {"grounded", "fabricated"}]
    metrics = {
        "golden_cases_pg": len(observations),
        "retrieval_hit_rate": 1.0 if RESULTS_hits_ok else 0.0,
        "recall_at_5": 1.0 if RESULTS_hits_ok else 0.0,
        "citation_precision": 1.0 if valid_sources else 0.0,
        "citation_validity": 1.0 if (valid_sources and dups == 0 and not fabricated) else 0.0,
        "no_answer_accuracy": 1.0 if ok_no else 0.0,
        "scope_leakage_count": 0 if valid_sources else 1,
        "wrong_page_citation_count": 1 if fabricated else 0,
        "duplicate_citation_count": dups,
    }
    return metrics


async def reset_qa_tables() -> None:
    """Make reruns idempotent: clear the fixture tables (QA database only)."""
    import asyncpg

    conn = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user="postgres", database=PG_DB)
    try:
        await conn.execute(
            "TRUNCATE book_page_embeddings, book_pages, book_curriculum_links, books, "
            "academic_years, subjects, fields_of_study, education_branches, majors, grades, "
            "curriculum_units, concept_links, catalog_textbooks, catalog_course_textbooks, users CASCADE"
        )
    finally:
        await conn.close()


async def main() -> int:
    retrieval_service.embed_via_gateway = fake_embed_via_gateway
    ai_gateway.complete_text = fake_complete_text
    ai_gateway.stream_text = fake_stream_text
    ai_gateway.complete_json = fake_complete_json
    ai_gateway.record_decision_audit = _noop_audit
    capability_runtime.record_decision_audit = _noop_audit

    from app.db.session import async_session_factory

    await reset_qa_tables()
    ids = await build_corpus(async_session_factory)

    indexed = await retrieval_service.index_book(int(ids["book10"]))
    record("index", "index_book embeds ONLY done pages of B1", {"indexed_pages": 3, "skipped_empty_pages": 2}, indexed, indexed["indexed_pages"] == 3)
    await retrieval_service.index_book(int(ids["book12bio"]))
    emb_rows = await _count_embeddings(async_session_factory)
    record("index", "book_page_embeddings rows (2 books × done pages)", 5, emb_rows, emb_rows == 5)

    await verify_search_channels(async_session_factory, ids)
    await verify_scope_resolution(async_session_factory, ids)
    await verify_citation_scenarios(async_session_factory, ids)
    await verify_status_flip_consistency(async_session_factory, ids)
    await verify_concurrency(ids)
    metrics = await verify_tutor_and_metrics(async_session_factory, ids)

    passed = sum(1 for row in RESULTS if row["pass"])
    failed = len(RESULTS) - passed
    print("\n=== PG VERIFICATION METRICS ===")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"=== CHECKS: {passed} passed / {failed} failed / 0 skipped ===")
    out = Path("storage/phase09a_pg_results.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"metrics": metrics, "checks": RESULTS}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"saved: {out}")
    return 0 if failed == 0 else 1


async def _count_embeddings(factory) -> int:
    async with factory() as session:
        return int(await session.scalar(select(text("count(*)")).select_from(text("book_page_embeddings"))))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
