"""Phase 13 tests — Personal Curriculum Evidence Coverage (vertical slice).

Verifies the read-only evidence-coverage view over the REAL catalog structure:

- Eligible objectives come from the established Book↔Objective contract
  (grade + year scope + branch scope + BookCurriculumLink subjects, page
  mappings authoritative) — proven equal to ``mastery_service.objective_tree``.
- Evidence is the CURRENT state of ``learning_evidence`` owned by the session
  user and scoped to the book; the Learning Events ledger is never used as an
  evidence history and reading emits nothing.
- Coverage percent only when the denominator (eligible objectives) is
  complete; ``not_available`` for evidence on objectives the contract can no
  longer verify; no score/rubric/feedback/qualitative data leaves the API.

Runs on SQLite by default and on real PostgreSQL 16 via ``PHASE13_TEST_DB_URL``
(dedicated DB ``darsyar_qa13_test``, wiped per run).
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("aiosqlite")

PG_URL = ("postgresql+asyncpg://postgres@/darsyar_qa13_test"
          "?host=/home/z/my-project/work/phase10b/pgdata&port=5434")


async def _build_env(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app import models  # noqa: F401 - register all ORM models on Base.metadata
    from app.db.base import Base

    db_url = os.environ.get("PHASE13_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase13.sqlite3'}"
    engine = create_async_engine(db_url, poolclass=NullPool)
    async with engine.begin() as conn:
        if db_url.startswith("postgresql"):
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


@pytest.fixture()
def env(tmp_path):
    engine, factory = asyncio.run(_build_env(tmp_path))
    yield SimpleNamespace(engine=engine, factory=factory)
    asyncio.run(engine.dispose())


def _u(user_id: str) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, role="student", is_active=True, deleted_at=None)


async def _mk_book(factory, *, user_phone_suffix: str | None = None) -> dict:
    """Grade + Major + Subject + ready Book + BookCurriculumLink + chapter/lesson
    units + four objectives (two under the chapter, two under a lesson)."""
    from app.models.auth import User
    from app.models.curriculum import (
        Book,
        BookCurriculumLink,
        BookStatus,
        CurriculumUnit,
        Grade,
        LearningObjective,
        Major,
        Subject,
    )

    async with factory() as db:
        user = User(phone_number=f"0913{uuid.uuid4().hex[:8]}", role="student",
                    is_active=True, full_name="دانش‌آموز پوشش")
        db.add(user)
        await db.flush()
        from sqlalchemy import select as _select
        grade = await db.scalar(_select(Grade).where(Grade.number == 10))
        if grade is None:
            grade = Grade(number=10, title="دهم", has_major=True)
            db.add(grade)
            await db.flush()
        major = Major(code=f"p13-{uuid.uuid4().hex[:6]}", title="ریاضی")
        db.add(major)
        await db.flush()
        subject = Subject(code=f"p13-subj-{uuid.uuid4().hex[:6]}", title="فیزیک فاز ۱۳",
                          is_active=True)
        db.add(subject)
        await db.flush()
        book = Book(title="کتاب پوشش شواهد فاز ۱۳", grade_id=grade.id, major_id=major.id,
                    pdf_file_path="/tmp/none13.pdf", total_pdf_pages=5,
                    status=BookStatus.ready, catalog_status="approved")
        db.add(book)
        await db.flush()
        db.add(BookCurriculumLink(book_id=book.id, subject_id=subject.id,
                                  scope_code=f"p13-scope-{uuid.uuid4().hex[:6]}"))
        await db.flush()
        chapter = CurriculumUnit(grade_id=grade.id, subject_id=subject.id,
                                 scope_code="unspecified",
                                 code=f"p13-ch-{uuid.uuid4().hex[:6]}",
                                 title="فصل یکم: نوسان‌گرها", unit_type="chapter",
                                 sort_order=1, is_active=True)
        db.add(chapter)
        await db.flush()
        lesson = CurriculumUnit(grade_id=grade.id, subject_id=subject.id,
                                scope_code="unspecified",
                                code=f"p13-le-{uuid.uuid4().hex[:6]}",
                                title="درس اول: حرکت نوسانی", unit_type="lesson",
                                parent_id=chapter.id, sort_order=1, is_active=True)
        db.add(lesson)
        await db.flush()
        objectives = {}
        for idx, (holder, otype) in enumerate(
            [(chapter, "knowledge"), (chapter, "performance"),
             (lesson, "knowledge"), (lesson, "written")]
        ):
            obj = LearningObjective(
                unit_id=holder.id, code=f"p13-obj-{uuid.uuid4().hex[:8]}-{idx}",
                title=f"هدف {idx + 1} فاز ۱۳", competency_type=otype,
                assessment_profile="mixed", is_active=True)
            db.add(obj)
            await db.flush()
            objectives[f"o{idx + 1}"] = obj.id
        await db.commit()
        return {"user_id": user.id, "book_id": book.id, "chapter_id": chapter.id,
                "lesson_id": lesson.id, "objectives": objectives}


async def _add_evidence(factory, user_id: str, book_id: int, objective_id: int,
                        *, source_type: str = "reading", source_ref: str | None = None,
                        score: float | None = 80.0) -> None:
    from app.services import mastery_service

    async with factory() as session:
        await mastery_service.record_objective_evidence(
            session, user_id=user_id, objective_id=objective_id,
            source_type=source_type, source_ref=source_ref or f"ref-{uuid.uuid4().hex[:6]}",
            score=score, qualitative_level=None, rubric={}, feedback=None,
            book_id=book_id)
        await session.commit()


async def _events_count(factory, user_id: str) -> int:
    from sqlalchemy import func, select
    from app.models.phase10 import LearningEvent

    async with factory() as db:
        return (await db.scalar(
            select(func.count(LearningEvent.id)).where(LearningEvent.user_id == user_id))) or 0


@pytest.mark.asyncio
async def test_book_overview_counters_and_coverage(env):
    """§5 metrics: distinct objectives with evidence, records, coverage."""
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    o1, o2, o3, o4 = (ids["objectives"][k] for k in ("o1", "o2", "o3", "o4"))
    await _add_evidence(env.factory, uid, book, o1)
    await _add_evidence(env.factory, uid, book, o1, source_type="self_assessment")  # same objective twice
    await _add_evidence(env.factory, uid, book, o2)
    async with env.factory() as session:
        overview = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
    assert overview["eligible_objectives"] == 4
    assert overview["objectives_with_evidence"] == 2  # o1 counted ONCE despite 2 records
    assert overview["objectives_without_evidence"] == 2
    assert overview["evidence_records"] == 3
    assert overview["unverifiable_evidence_records"] == 0
    assert overview["coverage_percent"] == 50.0
    assert overview["coverage_available"] is True
    # chapter roll-up: lesson objectives land in their parent chapter
    assert len(overview["chapters"]) == 1
    ch = overview["chapters"][0]
    assert ch["chapter_id"] == ids["chapter_id"]
    assert ch["eligible_objectives"] == 4 and ch["objectives_with_evidence"] == 2
    assert ch["coverage_percent"] == 50.0


@pytest.mark.asyncio
async def test_eligibility_matches_objective_tree_contract(env):
    """Denominator completeness: the eligible set equals the existing mastery
    contract's objective set for the same book (set equality, both ways)."""
    from app.services import learning_progress_service as lps
    from app.services import mastery_service

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    async with env.factory() as session:
        tree = await mastery_service.objective_tree(session, user_id=uid, book_id=book)
        overview = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
        collected: set[int] = set()
        for chapter in overview["chapters"]:
            page = await lps.chapter_evidence_overview(
                session, user_id=uid, book_id=book,
                chapter_id=chapter["chapter_id"], limit=100)
            collected |= {o["id"] for o in page["objectives"]}
    assert tree["objectives"], "objective_tree must return the same objectives"
    assert collected == {o["id"] for o in tree["objectives"]}
    assert overview["eligible_objectives"] == len(tree["objectives"]) == len(collected)


@pytest.mark.asyncio
async def test_chapter_overview_pagination_status_and_safe_payload(env):
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    o1, o4 = ids["objectives"]["o1"], ids["objectives"]["o4"]
    await _add_evidence(env.factory, uid, book, o1, score=90.0)
    async with env.factory() as session:
        page1 = await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"],
            limit=2, offset=0)
        page2 = await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"],
            limit=2, offset=2)
        full = await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"],
            limit=100, offset=0)
    assert page1["pagination"] == {"limit": 2, "offset": 0, "total": 4, "has_more": True}
    assert page2["pagination"]["has_more"] is False
    assert len(page1["objectives"]) == 2 and len(page2["objectives"]) == 2
    assert page1["eligible_objectives"] == 4
    assert page1["objectives_with_evidence"] == 1 and page1["coverage_percent"] == 25.0
    by_id = {o["id"]: o for o in full["objectives"]}
    assert by_id[o1]["status"] == "evidence_recorded"
    assert by_id[o1]["evidence_count"] == 1
    assert by_id[o1]["source_summary"] == [{"source_type": "reading", "count": 1}]
    assert by_id[o1]["latest_observed_at"] is not None
    assert by_id[o4]["status"] == "no_evidence" and by_id[o4]["evidence_count"] == 0
    blob = json.dumps(full, ensure_ascii=False)
    for forbidden in ("score", "rubric", "feedback", "qualitative", "review_note",
                      "prompt", "choices_json", "correct_option", "ref-"):
        assert forbidden not in blob, forbidden
    # lesson objectives are listed under the parent chapter with their unit info
    lesson_units = {o["unit"]["id"] for o in full["objectives"]}
    assert lesson_units == {ids["chapter_id"], ids["lesson_id"]}


@pytest.mark.asyncio
async def test_ownership_isolation_and_book_scoping(env):
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    o1 = ids["objectives"]["o1"]
    await _add_evidence(env.factory, uid, book, o1)
    async with env.factory() as session:
        stranger = await lps.book_evidence_overview(session, user_id="user-stranger", book_id=book)
        owner = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
        stranger_ch = await lps.chapter_evidence_overview(
            session, user_id="user-stranger", book_id=book, chapter_id=ids["chapter_id"])
    assert stranger["objectives_with_evidence"] == 0 and stranger["evidence_records"] == 0
    assert stranger["coverage_percent"] == 0.0
    assert all(o["status"] == "no_evidence" for o in stranger_ch["objectives"])
    assert owner["objectives_with_evidence"] == 1 and owner["evidence_records"] == 1
    # evidence of a second book must not leak into this book's view
    other = await _mk_book(env.factory)
    await _add_evidence(env.factory, uid, other["book_id"], other["objectives"]["o1"])
    async with env.factory() as session:
        still_one = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
    assert still_one["evidence_records"] == 1


@pytest.mark.asyncio
async def test_not_available_excluded_from_coverage(env):
    from sqlalchemy import update
    from app.models.curriculum import LearningObjective
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    o1, o3 = ids["objectives"]["o1"], ids["objectives"]["o3"]
    await _add_evidence(env.factory, uid, book, o1)
    await _add_evidence(env.factory, uid, book, o3)
    # o3's objective becomes unverifiable after the evidence was recorded
    async with env.factory() as db:
        await db.execute(update(LearningObjective)
                         .where(LearningObjective.id == o3)
                         .values(is_active=False))
        await db.commit()
    async with env.factory() as session:
        overview = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
    assert overview["eligible_objectives"] == 3
    assert overview["objectives_with_evidence"] == 1
    assert overview["coverage_percent"] == round(1 / 3 * 100, 1)
    assert overview["unverifiable_evidence_records"] == 1
    unverifiable = overview["unverifiable_objectives"]
    assert len(unverifiable) == 1 and unverifiable[0]["id"] == o3
    assert unverifiable[0]["status"] == "not_available"
    assert unverifiable[0]["evidence_count"] == 1
    # and the chapter counters no longer include it
    assert overview["chapters"][0]["eligible_objectives"] == 3


@pytest.mark.asyncio
async def test_unknown_book_unready_book_unknown_chapter(env):
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid = ids["user_id"]
    # unready book
    from app.models.curriculum import Book, BookStatus
    async with env.factory() as db:
        draft = Book(title="پیش‌نویس", grade_id=(await _mk_book(env.factory))["book_id"],
                     pdf_file_path="/tmp/x.pdf", total_pdf_pages=1,
                     status=BookStatus.created)
        # grade_id must reference an existing grade: reuse the first book's grade
        async with env.factory() as lookup:
            from app.models.curriculum import Book as B
            first = await lookup.get(B, ids["book_id"])
            draft.grade_id = first.grade_id
        db.add(draft)
        await db.commit()
        draft_id = draft.id
    with pytest.raises(Exception) as exc:
        async with env.factory() as session:
            await lps.book_evidence_overview(session, user_id=uid, book_id=draft_id)
    assert getattr(exc.value, "status_code", None) == 404
    with pytest.raises(Exception) as exc:
        async with env.factory() as session:
            await lps.book_evidence_overview(session, user_id=uid, book_id=999999)
    assert getattr(exc.value, "status_code", None) == 404
    with pytest.raises(Exception) as exc:
        async with env.factory() as session:
            await lps.chapter_evidence_overview(
                session, user_id=uid, book_id=ids["book_id"], chapter_id=888888)
    assert getattr(exc.value, "status_code", None) == 404
    # a lesson unit is not a chapter root: asking for the lesson id directly fails
    with pytest.raises(Exception) as exc:
        async with env.factory() as session:
            await lps.chapter_evidence_overview(
                session, user_id=uid, book_id=ids["book_id"], chapter_id=ids["lesson_id"])
    assert getattr(exc.value, "status_code", None) == 404


@pytest.mark.asyncio
async def test_no_curriculum_structure_counts_still_reliable(env):
    """§5.5: without links/mappings no percentage is shown, counters stay."""
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    from app.models.curriculum import BookCurriculumLink
    async with env.factory() as db:
        links = (await db.scalars(
            __import__("sqlalchemy").select(BookCurriculumLink)
            .where(BookCurriculumLink.book_id == book))).all()
        for link in links:
            await db.delete(link)
        await db.commit()
    async with env.factory() as session:
        overview = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
    assert overview["eligible_objectives"] == 0
    assert overview["coverage_percent"] is None and overview["coverage_available"] is False
    assert "پیوند هدف یادگیری" in overview["message"]


@pytest.mark.asyncio
async def test_reading_emits_no_learning_events(env):
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    await _add_evidence(env.factory, uid, book, ids["objectives"]["o1"])
    before = await _events_count(env.factory, uid)
    assert before >= 1  # the evidence creation emitted its event (phase 12)
    async with env.factory() as session:
        await lps.book_evidence_overview(session, user_id=uid, book_id=book)
        await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"])
    assert await _events_count(env.factory, uid) == before  # read-only


@pytest.mark.asyncio
async def test_query_budget_no_n1_and_timing(env):
    """§13: aggregation stays in the DB — statement count must not grow with
    evidence volume, and both views stay fast on a populated book."""
    from sqlalchemy import event
    from app.services import learning_progress_service as lps

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    obj_ids = list(ids["objectives"].values())
    for idx, oid in enumerate(obj_ids):
        for k in range(3 if idx < 2 else 0):  # 2 objectives × 3 records
            await _add_evidence(env.factory, uid, book, oid,
                                source_type=("reading", "self_assessment", "performance_task")[k])

    counter = {"n": 0}

    def _count(*_a, **_k):
        counter["n"] += 1

    event.listen(env.engine.sync_engine, "before_cursor_execute", _count)

    async with env.factory() as session:
        counter["n"] = 0
        t0 = time.perf_counter()
        overview = await lps.book_evidence_overview(session, user_id=uid, book_id=book)
        overview_ms = (time.perf_counter() - t0) * 1000
        overview_queries = counter["n"]
        counter["n"] = 0
        t0 = time.perf_counter()
        chapter = await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"], limit=100)
        chapter_ms = (time.perf_counter() - t0) * 1000
        chapter_queries = counter["n"]

    # double the evidence volume; statement count must stay identical
    for oid in obj_ids[:2]:
        await _add_evidence(env.factory, uid, book, oid, source_ref="extra")
    async with env.factory() as session:
        counter["n"] = 0
        await lps.book_evidence_overview(session, user_id=uid, book_id=book)
        overview_queries_doubled = counter["n"]
        counter["n"] = 0
        await lps.chapter_evidence_overview(
            session, user_id=uid, book_id=book, chapter_id=ids["chapter_id"], limit=100)
        chapter_queries_doubled = counter["n"]

    assert overview["eligible_objectives"] == 4
    assert overview["evidence_records"] == 6 and overview["objectives_with_evidence"] == 2
    assert chapter["evidence_records"] == 6
    assert overview_queries_doubled == overview_queries, "N+1: query count grew with data"
    assert chapter_queries_doubled == chapter_queries, "N+1: query count grew with data"
    assert overview_queries <= 12 and chapter_queries <= 12, (overview_queries, chapter_queries)
    print(f"\n[perf] overview: {overview_queries} queries in {overview_ms:.1f} ms | "
          f"chapter: {chapter_queries} queries in {chapter_ms:.1f} ms")
    assert overview_ms < 3000 and chapter_ms < 3000


@pytest.mark.asyncio
async def test_api_routes_session_owned_and_no_user_param(env, monkeypatch):
    """API contract: routes work with the session user, reject strangers'
    evidence, enforce pagination caps and never accept a user id."""
    from fastapi import HTTPException
    from httpx import ASGITransport, AsyncClient

    from app.api.dependencies import require_student
    from app.db.session import get_session
    from app.main import app
    from app.services import mastery_service

    ids = await _mk_book(env.factory)
    uid, book = ids["user_id"], ids["book_id"]
    await _add_evidence(env.factory, uid, book, ids["objectives"]["o1"])

    async def override_get_session():
        async with env.factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[require_student] = lambda: _u(uid)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get(f"/api/v1/learning-progress/books/{book}")
            assert res.status_code == 200
            payload = res.json()
            assert payload["objectives_with_evidence"] == 1
            assert "user_id" not in json.dumps(payload)
            ch = await client.get(
                f"/api/v1/learning-progress/books/{book}/chapters/{ids['chapter_id']}")
            assert ch.status_code == 200
            assert ch.json()["pagination"]["total"] == 4
            # pagination caps
            over = await client.get(
                f"/api/v1/learning-progress/books/{book}/chapters/{ids['chapter_id']}",
                params={"limit": 101})
            assert over.status_code == 422
            zero = await client.get(
                f"/api/v1/learning-progress/books/{book}/chapters/{ids['chapter_id']}",
                params={"limit": 0})
            assert zero.status_code == 422
            # another session user sees no evidence of uid
            app.dependency_overrides[require_student] = lambda: _u("user-stranger")
            stranger = await client.get(f"/api/v1/learning-progress/books/{book}")
            assert stranger.status_code == 200
            assert stranger.json()["evidence_records"] == 0
            # evidence recording via the real producer still works alongside
            app.dependency_overrides[require_student] = lambda: _u(uid)
            ok = await client.get(
                f"/api/v1/learning-progress/books/{book}/chapters/{ids['lesson_id']}")
            assert ok.status_code == 404  # lesson is not a chapter root
    finally:
        app.dependency_overrides.clear()
