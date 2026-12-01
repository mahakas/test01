"""Phase 12 tests — learning event coverage expansion (spec §11).

Exercises the REAL producer call paths end-to-end on SQLite (default) and the
real PostgreSQL 16 QA instance (``PHASE12_TEST_DB_URL``, dedicated DB
``darsyar_qa12_test``, wiped per run):

- ``mistake_created``      ← exam submission memory pass (record_exam_mistakes)
- ``exercise_answered``    ← mistake-bank practice answer (answer_item)
- ``mistake_resolved``     ← genuine →mastered transition (answer_item)
- ``learning_evidence_recorded`` ← evidence creation branch (record_objective_evidence)

Every producer follows the Phase 10 transaction contract: plain
``INSERT … ON CONFLICT (idempotency_key) DO NOTHING`` inside the caller's
transaction, no SAVEPOINT, no independent commit.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("aiosqlite")

UTC = timezone.utc
PG_URL = ("postgresql+asyncpg://postgres@/darsyar_qa12_test"
          "?host=/home/z/my-project/work/phase10b/pgdata&port=5434")


async def _build_env(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app import models  # noqa: F401 - register all ORM models on Base.metadata
    from app.db.base import Base

    db_url = os.environ.get("PHASE12_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase12.sqlite3'}"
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


async def _mk_curriculum(factory) -> dict:
    """Grade + Major + ready Book + CurriculumUnit + one 'mixed' objective."""
    from app.models.auth import User
    from app.models.curriculum import (
        Book,
        BookStatus,
        CurriculumUnit,
        Grade,
        LearningObjective,
        Major,
        Subject,
    )

    async with factory() as db:
        user = User(phone_number=f"0912{uuid.uuid4().hex[:8]}", role="student",
                    is_active=True, full_name="دانش‌آموز آزمون")
        db.add(user)
        await db.flush()
        grade = Grade(number=10, title="دهم", has_major=True)
        db.add(grade)
        await db.flush()
        major = Major(code=f"p12-{uuid.uuid4().hex[:6]}", title="ریاضی")
        db.add(major)
        await db.flush()
        subject = Subject(code=f"p12-subj-{uuid.uuid4().hex[:6]}", title="درس فاز ۱۲",
                          is_active=True)
        db.add(subject)
        await db.flush()
        book = Book(title="کتاب فاز ۱۲", grade_id=grade.id, major_id=major.id,
                    pdf_file_path="/tmp/none.pdf", total_pdf_pages=5,
                    status=BookStatus.ready, catalog_status="approved")
        db.add(book)
        await db.flush()
        unit = CurriculumUnit(grade_id=grade.id, subject_id=subject.id, scope_code="unspecified",
                              code=f"p12-unit-{uuid.uuid4().hex[:6]}", title="واحد فاز ۱۲",
                              unit_type="chapter", is_active=True)
        db.add(unit)
        await db.flush()
        objective = LearningObjective(unit_id=unit.id, code=f"p12-obj-{uuid.uuid4().hex[:6]}",
                                      title="هدف فاز ۱۲", assessment_profile="mixed",
                                      is_active=True)
        db.add(objective)
        await db.commit()
        return {"user_id": user.id, "book_id": book.id, "objective_id": objective.id}


def _exam_question(qid: str, chapter: int = 2) -> dict:
    return {"id": qid, "prompt": f"متن سؤال {qid}", "choices": {"A": "الف", "B": "ب", "C": "ج", "D": "د"},
            "correct_option": "A", "source": {"chapter_number": chapter, "chapter_title": f"فصل {chapter}"}}


async def _mk_exam(factory, book_id: int, user_id: str, questions: list[dict]) -> object:
    from app.models.exam import ExamSession

    async with factory() as db:
        exam = ExamSession(
            book_id=book_id, user_id=user_id, grade_number=10, major_code="riazi",
            title="آزمون فاز ۱۲", exam_type="chapter", time_limit_seconds=600,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            questions=questions,
        )
        db.add(exam)
        await db.commit()
        await db.refresh(exam)
        return exam


def _report(questions: list[dict], correct_ids: set[str] | None = None) -> dict:
    correct_ids = correct_ids or set()
    return {"by_question": [
        {"id": q["id"], "correct": q["id"] in correct_ids,
         "answer": "A" if q["id"] in correct_ids else "C"}
        for q in questions
    ]}


async def _mk_mistake(factory, user_id: str, book_id: int, *, status: str = "unresolved",
                      streak: int = 0, attempts: int = 0, exam_id: str | None = None) -> int:
    from app.models.phase5 import MistakeBankItem

    async with factory() as db:
        item = MistakeBankItem(
            user_id=user_id, exam_id=exam_id or f"exam-{uuid.uuid4().hex[:8]}",
            question_id=f"q-{uuid.uuid4().hex[:6]}", book_id=book_id, chapter_number=2,
            chapter_title="فصل ۲", printed_page_number=10, topic_tag="فصل ۲",
            error_tag="wrong", prompt="متن سؤال تمرینی",
            choices_json={"A": "الف", "B": "ب", "C": "ج", "D": "د"}, correct_option="A",
            student_answer=None, explanation="توضیح", source_json={}, status=status,
            correct_streak=streak, attempts=attempts,
        )
        db.add(item)
        await db.commit()
        await db.refresh(item)
        return item.id


async def _events(factory, user_id: str, event_type: str | None = None) -> list:
    from sqlalchemy import select
    from app.models.phase10 import LearningEvent

    stmt = select(LearningEvent).where(LearningEvent.user_id == user_id).order_by(
        LearningEvent.occurred_at, LearningEvent.id)
    if event_type:
        stmt = stmt.where(LearningEvent.event_type == event_type)
    async with factory() as db:
        return list((await db.scalars(stmt)).all())


def _u(user_id: str) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, role="student", is_active=True, deleted_at=None)


# ---------------------------------------------------------------------------
# mistake_created (exam memory pass)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_exam_mistake_creation_emits_one_event_per_new_row(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2", chapter=3), _exam_question("q3")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    report = _report(questions, correct_ids={"q3"})

    async with env.factory() as session:
        created = await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=report)
        await session.commit()
    assert created == 2  # q1, q2 wrong/skipped

    events = await _events(env.factory, ids["user_id"], "mistake_created")
    assert len(events) == 2
    assert {e.idempotency_key for e in events} == {
        f"mistake_created:{ids['user_id']}:{e.entity_id}" for e in events}
    prov = events[0].provenance
    assert set(prov) == {"exam_id", "question_id", "book_id", "chapter_number", "error_tag"}
    assert prov["exam_id"] == exam.id and prov["book_id"] == ids["book_id"]
    # §6 privacy: no question content or answer key in the event payload
    blob = " ".join(str(e.provenance) for e in events)
    assert "متن سؤال" not in blob and '"correct_option"' not in blob
    assert events[0].entity_type == "mistake" and events[0].schema_version == 1


@pytest.mark.asyncio
async def test_exam_mistake_regrade_does_not_reemit(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    report = _report(questions)
    async with env.factory() as session:
        await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=report)
        await session.commit()
        again = await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=report)
        await session.commit()
    assert again == 0  # duplicate import/upsert path
    assert len(await _events(env.factory, ids["user_id"], "mistake_created")) == 2


# §7 — failure injection on the exam-memory mistake creation path
@pytest.mark.asyncio
async def test_exam_event_failure_rolls_back_mistake_rows(env, monkeypatch):
    """Event insert failure inside record_exam_mistakes must roll back the
    mistake rows of the same transaction — never commit without its Event."""
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)

    def boom(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(mistake_bank_service, "record_learning_event", boom)
    with pytest.raises(RuntimeError):
        async with env.factory() as session:
            await mistake_bank_service.record_exam_mistakes(
                session, user_id=ids["user_id"], exam=exam, report=_report(questions))
            await session.rollback()
    monkeypatch.undo()
    from sqlalchemy import select
    from app.models.phase5 import MistakeBankItem

    async with env.factory() as db:
        assert (await db.scalars(select(MistakeBankItem))).all() == []
    assert await _events(env.factory, ids["user_id"]) == []
    # successful retry after the full rollback
    async with env.factory() as session:
        created = await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=_report(questions))
        await session.commit()
    assert created == 2
    assert len(await _events(env.factory, ids["user_id"], "mistake_created")) == 2


@pytest.mark.asyncio
async def test_exam_memory_best_effort_contract_preserved(env, monkeypatch):
    """The established best-effort memory pass still never breaks exam grading,
    while a Learning-Event failure rolls the Mistake rows back WITH the event.
    (The best-effort swallow is proven by behavior: no exception propagates and
    nothing from the memory transaction survives; _record_exam_memory logs
    "exam memory update failed" — a source-level guarantee, not asserted here.)"""
    from app.api.exams import _record_exam_memory
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    report = _report(questions)

    def boom(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(mistake_bank_service, "record_learning_event", boom)
    async with env.factory() as session:
        # must NOT raise — grading is a separate, already-committed transaction
        await _record_exam_memory(
            session, user_id=ids["user_id"], book_id=ids["book_id"],
            report=report, exam=exam)
    monkeypatch.undo()
    from sqlalchemy import select
    from app.models.phase5 import MistakeBankItem

    async with env.factory() as db:
        assert (await db.scalars(select(MistakeBankItem))).all() == []  # rolled back WITH the event
    assert await _events(env.factory, ids["user_id"]) == []
    # retry through the same memory pass commits rows and events together
    async with env.factory() as session:
        await _record_exam_memory(
            session, user_id=ids["user_id"], book_id=ids["book_id"],
            report=report, exam=exam)
    async with env.factory() as db:
        assert len((await db.scalars(select(MistakeBankItem))).all()) == 2
    assert len(await _events(env.factory, ids["user_id"], "mistake_created")) == 2


# ---------------------------------------------------------------------------
# exercise_answered + mistake_resolved (practice answer flow)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_practice_answer_emits_exercise_answered_once(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])

    async with env.factory() as session:
        result = await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    assert result["correct"] is True and result["status"] == "practiced"
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 1
    ev = events[0]
    assert ev.idempotency_key == f"exercise_answered:{ids['user_id']}:mistake_item:{item_id}:1"
    assert ev.provenance["is_correct"] is True and ev.provenance["attempts"] == 1
    assert set(ev.provenance) == {"mistake_item_id", "book_id", "chapter_number",
                                  "error_tag", "is_correct", "attempts"}
    # §6: the answer text and answer key never enter the payload
    blob = str(ev.provenance) + ev.source_reference
    assert "الف" not in blob and "correct_option" not in blob


@pytest.mark.asyncio
async def test_mistake_resolved_on_mastered_transition_only(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # practiced
        result = await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # mastered
    assert result["status"] == "mastered"
    resolved = await _events(env.factory, ids["user_id"], "mistake_resolved")
    assert len(resolved) == 1
    assert resolved[0].idempotency_key == f"mistake_resolved:{ids['user_id']}:{item_id}:2"
    assert resolved[0].provenance["previous_status"] == "practiced"
    # a third (still-mastered) answer is NOT a new resolution
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    assert len(await _events(env.factory, ids["user_id"], "mistake_resolved")) == 1
    # the practice answer event keeps counting genuine attempts
    assert len(await _events(env.factory, ids["user_id"], "exercise_answered")) == 3


@pytest.mark.asyncio
async def test_reopen_and_resolve_again_distinct_transition(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # mastered:1
        wrong = await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "B")  # reopen
    assert wrong["status"] == "unresolved"
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
        result = await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    assert result["status"] == "mastered"
    resolved = await _events(env.factory, ids["user_id"], "mistake_resolved")
    assert len(resolved) == 2  # two genuine resolution cycles
    assert {e.idempotency_key for e in resolved} == {
        f"mistake_resolved:{ids['user_id']}:{item_id}:2",
        f"mistake_resolved:{ids['user_id']}:{item_id}:5",
    }
    assert all(e.provenance["attempts"] == int(e.idempotency_key.rsplit(":", 1)[1]) for e in resolved)


@pytest.mark.asyncio
async def test_wrong_answers_never_resolve(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "B")
    assert len(await _events(env.factory, ids["user_id"], "mistake_resolved")) == 0
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert events[0].provenance["is_correct"] is False


@pytest.mark.asyncio
async def test_invalid_choice_rejected_no_event(env):
    from app.services import mistake_bank_service
    from fastapi import HTTPException

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    with pytest.raises(HTTPException) as exc:
        async with env.factory() as session:
            await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "Z")
    assert exc.value.status_code == 422
    assert await _events(env.factory, ids["user_id"]) == []


@pytest.mark.asyncio
async def test_cross_user_practice_rejected_no_event(env):
    from app.services import mistake_bank_service
    from fastapi import HTTPException

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    other = f"user-other-{uuid.uuid4().hex[:6]}"
    with pytest.raises(HTTPException) as exc:
        async with env.factory() as session:
            await mistake_bank_service.answer_item(session, _u(other), item_id, "A")
    assert exc.value.status_code == 404
    assert await _events(env.factory, ids["user_id"]) == []
    assert await _events(env.factory, other) == []


# ---------------------------------------------------------------------------
# Transaction integrity (§5 / §11 items 3-4)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_event_failure_blocks_source_commit_then_retry_succeeds(env, monkeypatch):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])

    def boom(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(mistake_bank_service, "record_learning_event", boom)
    with pytest.raises(RuntimeError):
        async with env.factory() as session:
            await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
            await session.rollback()
    # the practice answer did NOT survive: attempts unchanged, no event
    from sqlalchemy import select
    from app.models.phase5 import MistakeBankItem

    async with env.factory() as db:
        item = (await db.scalars(select(MistakeBankItem).where(MistakeBankItem.id == item_id))).one()
        assert item.attempts == 0 and item.status == "unresolved"
    assert await _events(env.factory, ids["user_id"]) == []

    monkeypatch.undo()
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 1 and events[0].provenance["attempts"] == 1


@pytest.mark.asyncio
async def test_evidence_event_failure_blocks_evidence_commit(env, monkeypatch):
    from app.services import learning_events as ledger
    from app.services import mastery_service

    ids = await _mk_curriculum(env.factory)

    def boom(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    # the producer imports record_learning_event at call time from the module
    monkeypatch.setattr(ledger, "record_learning_event", boom)
    with pytest.raises(RuntimeError):
        async with env.factory() as session:
            await mastery_service.record_objective_evidence(
                session, user_id=ids["user_id"], objective_id=ids["objective_id"],
                source_type="reading", source_ref="ev-fail", score=80,
                qualitative_level=None, rubric={}, feedback=None,
                book_id=ids["book_id"], pdf_page_index=None)
            await session.rollback()
    from sqlalchemy import select
    from app.models.curriculum import LearningEvidence

    async with env.factory() as db:
        assert (await db.scalars(select(LearningEvidence))).all() == []
    assert await _events(env.factory, ids["user_id"]) == []

    monkeypatch.undo()
    async with env.factory() as session:
        row = await mastery_service.record_objective_evidence(
            session, user_id=ids["user_id"], objective_id=ids["objective_id"],
            source_type="reading", source_ref="ev-fail", score=80,
            qualitative_level=None, rubric={}, feedback=None,
            book_id=ids["book_id"], pdf_page_index=None)
    events = await _events(env.factory, ids["user_id"], "learning_evidence_recorded")
    assert len(events) == 1
    assert events[0].idempotency_key == f"learning_evidence_recorded:{ids['user_id']}:{row.id}"


async def _concurrent_answers(env, item_id: int, user_id: str, n: int, choice: str = "A") -> list:
    """Real concurrent integration: n independent POSTs on separate connections."""
    from app.services import mistake_bank_service

    async def answer():
        async with env.factory() as session:
            return await mistake_bank_service.answer_item(session, _u(user_id), item_id, choice)

    return list(await asyncio.gather(*[answer() for _ in range(n)]))


async def _item_state(factory, item_id: int):
    from sqlalchemy import select
    from app.models.phase5 import MistakeBankItem

    async with factory() as db:
        item = (await db.scalars(select(MistakeBankItem).where(MistakeBankItem.id == item_id))).one()
        return item.attempts, item.status, item.correct_streak


# §5.1 — two independent concurrent POSTs: two attempts, two distinct events
@pytest.mark.asyncio
async def test_two_independent_concurrent_posts_allocate_two_attempts(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    results = await _concurrent_answers(env, item_id, ids["user_id"], 2)
    assert all(r["correct"] is True for r in results)
    attempts, status, streak = await _item_state(env.factory, item_id)
    assert attempts == 2  # no lost increment
    assert streak == 2 and status == "mastered"  # serialized state used for both
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 2
    keys = {e.idempotency_key for e in events}
    assert keys == {f"exercise_answered:{ids['user_id']}:mistake_item:{item_id}:{n}" for n in (1, 2)}
    assert {e.provenance["attempts"] for e in events} == {1, 2}


# §5.2 — three independent concurrent POSTs: three attempts, three events
@pytest.mark.asyncio
async def test_three_independent_concurrent_posts_allocate_three_attempts(env):
    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    results = await _concurrent_answers(env, item_id, ids["user_id"], 3)
    assert len(results) == 3
    attempts, _, _ = await _item_state(env.factory, item_id)
    assert attempts == 3
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 3
    assert len({e.idempotency_key for e in events}) == 3
    assert {e.provenance["attempts"] for e in events} == {1, 2, 3}
    # serialized streak progression: 1 practiced, 2 mastered (+1 resolution), 3 mastered
    assert len(await _events(env.factory, ids["user_id"], "mistake_resolved")) == 1
    _, status, streak = await _item_state(env.factory, item_id)
    assert status == "mastered" and streak == 3


# §5.3 — concurrent POSTs on DIFFERENT items stay independent
@pytest.mark.asyncio
async def test_concurrent_posts_on_different_items_independent(env):
    ids = await _mk_curriculum(env.factory)
    a = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    b = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    results = list(await asyncio.gather(*[
        _concurrent_answers(env, a, ids["user_id"], 1),
        _concurrent_answers(env, b, ids["user_id"], 1),
    ]))
    assert all(r[0]["correct"] is True for r in results)
    assert (await _item_state(env.factory, a))[0] == 1
    assert (await _item_state(env.factory, b))[0] == 1
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 2
    assert len({e.provenance["mistake_item_id"] for e in events}) == 2


# §5.4 — concurrent transition to mastered: exactly ONE resolution event
@pytest.mark.asyncio
async def test_concurrent_transition_to_mastered_single_resolution(env):
    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"],
                                status="practiced", streak=1)
    results = await _concurrent_answers(env, item_id, ids["user_id"], 2)
    assert all(r["status"] == "mastered" for r in results)
    attempts, _, _ = await _item_state(env.factory, item_id)
    assert attempts == 2
    resolved = await _events(env.factory, ids["user_id"], "mistake_resolved")
    assert len(resolved) == 1  # one genuine not-mastered → mastered transition
    transition_attempt = int(resolved[0].idempotency_key.rsplit(":", 1)[1])
    assert transition_attempt == 1  # the actual persisted transition's attempt
    assert resolved[0].provenance["previous_status"] == "practiced"


# §5.5 — already-mastered item: no duplicate resolution event
@pytest.mark.asyncio
async def test_already_mastered_concurrent_no_resolution(env):
    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"],
                                status="mastered", streak=2)
    results = await _concurrent_answers(env, item_id, ids["user_id"], 2)
    assert all(r["status"] == "mastered" for r in results)
    attempts, _, streak = await _item_state(env.factory, item_id)
    assert attempts == 2 and streak == 4
    assert await _events(env.factory, ids["user_id"], "mistake_resolved") == []
    assert len(await _events(env.factory, ids["user_id"], "exercise_answered")) == 2


# §5.8 — history integrity after concurrent activity: unique keys, no lost increments
@pytest.mark.asyncio
async def test_event_history_integrity_after_concurrent_activity(env):
    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    await _concurrent_answers(env, item_id, ids["user_id"], 3)
    all_events = await _events(env.factory, ids["user_id"])
    keys = [e.idempotency_key for e in all_events]
    assert len(keys) == len(set(keys))  # no duplicate event keys
    exercises = [e for e in all_events if e.event_type == "exercise_answered"]
    assert {e.provenance["attempts"] for e in exercises} == {1, 2, 3}  # no lost increments
    attempts, _, _ = await _item_state(env.factory, item_id)
    assert len(exercises) == attempts == 3


@pytest.mark.asyncio
async def test_distinct_genuine_operations_distinct_events(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    a = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    b = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), a, "A")
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), b, "A")
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 2
    assert len({e.idempotency_key for e in events}) == 2


# ---------------------------------------------------------------------------
# learning_evidence_recorded (creation vs upsert)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_evidence_new_row_emits_upsert_does_not(env):
    from app.services import mastery_service

    ids = await _mk_curriculum(env.factory)
    kwargs = dict(user_id=ids["user_id"], objective_id=ids["objective_id"],
                  source_type="reading", source_ref="ev-1", score=90,
                  qualitative_level=None, rubric={}, feedback=None,
                  book_id=ids["book_id"], pdf_page_index=None)
    async with env.factory() as session:
        row = await mastery_service.record_objective_evidence(session, **kwargs)
    events = await _events(env.factory, ids["user_id"], "learning_evidence_recorded")
    assert len(events) == 1
    assert events[0].idempotency_key == f"learning_evidence_recorded:{ids['user_id']}:{row.id}"
    assert events[0].provenance == {"objective_id": ids["objective_id"],
                                    "book_id": ids["book_id"], "source_type": "reading"}
    # update of the SAME evidence row: no new event
    async with env.factory() as session:
        await mastery_service.record_objective_evidence(session, **{**kwargs, "score": 95})
    assert len(await _events(env.factory, ids["user_id"], "learning_evidence_recorded")) == 1
    # a genuinely new row (different source_ref): a new event
    async with env.factory() as session:
        await mastery_service.record_objective_evidence(
            session, **{**kwargs, "source_ref": "ev-2"})
    events = await _events(env.factory, ids["user_id"], "learning_evidence_recorded")
    assert len(events) == 2 and len({e.idempotency_key for e in events}) == 2


@pytest.mark.asyncio
async def test_evidence_without_source_ref_is_always_new(env):
    from app.services import mastery_service

    ids = await _mk_curriculum(env.factory)
    kwargs = dict(user_id=ids["user_id"], objective_id=ids["objective_id"],
                  source_type="observation", source_ref=None, score=None,
                  qualitative_level="خوب", rubric={}, feedback=None,
                  book_id=ids["book_id"], pdf_page_index=None)
    async with env.factory() as session:
        await mastery_service.record_objective_evidence(session, **kwargs)
    async with env.factory() as session:
        await mastery_service.record_objective_evidence(session, **kwargs)
    events = await _events(env.factory, ids["user_id"], "learning_evidence_recorded")
    assert len(events) == 2  # two authoritative rows → two creation events


# ---------------------------------------------------------------------------
# Analytics integration (§11) — additive, backward-compatible
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_analytics_counts_new_types_and_keeps_old_ones(env):
    from app.services import learning_analytics_service as las
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    async with env.factory() as session:
        await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=_report(questions))
        await session.commit()
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # resolved

    window = las.compute_window(7)
    async with env.factory() as db:
        summary = await las.activity_summary(db, ids["user_id"], window)
        series = await las.daily_series(db, ids["user_id"], window)
        timeline = await las.recent_events(db, ids["user_id"], limit=50)
    assert summary["exercise_answers"] == 2
    assert summary["total_events"] == 5  # 2 mistake_created + 2 exercise_answered + 1 mistake_resolved
    # resolution + creations are the clearly labeled "other" category
    today = max(series, key=lambda d: d["total"])
    assert today["exercise_answers"] == 2
    assert today["other_activities"] == 3
    labels = [i["event_label"] for i in timeline["items"]]
    assert "پاسخ تمرین" in labels and "ایجاد اشتباه" in labels and "رفع اشتباه" in labels


@pytest.mark.asyncio
async def test_analytics_unknown_type_still_not_misclassified(env):
    from app.services import learning_analytics_service as las

    ids = await _mk_curriculum(env.factory)
    await _raw_event(env.factory, ids["user_id"], "ai_report_v99")
    window = las.compute_window(7)
    async with env.factory() as db:
        summary = await las.activity_summary(db, ids["user_id"], window)
        series = await las.daily_series(db, ids["user_id"], window)
        timeline = await las.recent_events(db, ids["user_id"])
    assert summary["total_events"] == 1
    assert all(d["total"] == 0 for d in series)  # unknown stays out of every series
    assert timeline["items"][0]["event_label"] == "فعالیت یادگیری"


async def _raw_event(factory, user_id: str, event_type: str) -> None:
    from app.models.phase10 import LearningEvent

    async with factory() as db:
        db.add(LearningEvent(
            event_id=f"evt-{uuid.uuid4().hex[:24]}", user_id=user_id, event_type=event_type,
            occurred_at=datetime.now(UTC), source="test", source_reference="test",
            entity_type=None, entity_id=None, provenance=None, schema_version=1,
            idempotency_key=f"p12:{uuid.uuid4().hex[:10]}",
        ))
        await db.commit()


@pytest.mark.asyncio
async def test_timeline_keyset_walk_with_mixed_types_no_gaps(env):
    from app.services import learning_analytics_service as las
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    async with env.factory() as session:
        await mistake_bank_service.record_exam_mistakes(
            session, user_id=ids["user_id"], exam=exam, report=_report(questions))
        await session.commit()
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        for _ in range(3):
            await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    await _raw_event(env.factory, ids["user_id"], "ai_report_v99")

    seen: list[str] = []
    cursor = None
    async with env.factory() as db:
        while True:
            page = await las.recent_events(
                db, ids["user_id"], limit=2,
                **({"before": datetime.fromisoformat(cursor[0]), "before_id": cursor[1]} if cursor else {}))
            seen.extend(i["event_id"] for i in page["items"])
            if not page["has_more"]:
                break
            cursor = (page["next_before"], page["next_before_id"])
    total = len(await _events(env.factory, ids["user_id"]))
    assert len(seen) == len(set(seen)) == total  # no duplicates, no omissions


# §6.8 — unique event key + provenance contract validation
@pytest.mark.asyncio
async def test_exercise_event_key_and_provenance_contract(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "B")
    events = await _events(env.factory, ids["user_id"], "exercise_answered")
    assert len(events) == 1
    ev = events[0]
    assert ev.idempotency_key == f"exercise_answered:{ids['user_id']}:mistake_item:{item_id}:1"
    assert ev.provenance["attempts"] == 1 and ev.provenance["is_correct"] is False
    assert set(ev.provenance) == {"mistake_item_id", "book_id", "chapter_number",
                                  "error_tag", "is_correct", "attempts"}
    # §5: no answers, choices, correct_option, explanation or question text
    blob = json.dumps(ev.provenance, ensure_ascii=False)
    for forbidden in ("correct_option", "student_answer", "explanation", "متن سؤال", "الف", "ب"):
        assert forbidden not in blob


# §6.8 — resolution provenance + distinct reopen transition identities
@pytest.mark.asyncio
async def test_resolved_event_provenance_and_reopen_transition_identities(env):
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # practiced
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # mastered → resolved
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "B")  # reopen
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # practiced again
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")  # mastered → resolved again
    resolved = await _events(env.factory, ids["user_id"], "mistake_resolved")
    assert len(resolved) == 2
    assert resolved[0].provenance["previous_status"] == "practiced"
    assert resolved[1].provenance["previous_status"] == "practiced"  # reopen → practiced → mastered
    assert resolved[0].idempotency_key != resolved[1].idempotency_key  # distinct transition identity
    assert {int(k.rsplit(":", 1)[1]) for k in (resolved[0].idempotency_key,
                                               resolved[1].idempotency_key)} == {2, 5}
    blob = json.dumps([e.provenance for e in resolved], ensure_ascii=False)
    assert "explanation" not in blob and "متن سؤال" not in blob


# §6.9 — cross-user access rejection: no allocation, no events
@pytest.mark.asyncio
async def test_cross_user_answer_rejected(env):
    from fastapi import HTTPException

    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    with pytest.raises(HTTPException) as exc:
        async with env.factory() as session:
            await mistake_bank_service.answer_item(session, _u("user-intruder"), item_id, "A")
    assert exc.value.status_code == 404
    attempts, _, _ = await _item_state(env.factory, item_id)
    assert attempts == 0  # nothing allocated for the rejected request
    assert await _events(env.factory, ids["user_id"]) == []
    assert await _events(env.factory, "user-intruder") == []


# §6.10 — account-deletion policy regression with Phase 12 practice history
@pytest.mark.asyncio
async def test_account_deletion_policy_with_practice_events(env):
    from sqlalchemy import select
    from app.models.auth import User
    from app.models.phase10 import LearningEvent
    from app.services.admin_user_service import delete_user
    from app.services import mistake_bank_service
    from app.services.permissions import AdminActor

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")
    async with env.factory() as db:
        actor = AdminActor(role="super_admin", user_id=None, legacy=True)
        # hard delete is refused while the ledger holds the account's history
        result = await delete_user(db, actor=actor, user_id=ids["user_id"], hard_delete=True)
        assert result["mode"] == "soft" and result["hard_delete_denied"] is True
        user = await db.get(User, ids["user_id"])
        assert user.deleted_at is not None
    async with env.factory() as db:
        kept = len((await db.scalars(select(LearningEvent).where(
            LearningEvent.user_id == ids["user_id"]))).all())
    assert kept == 3  # 2 practice answers + 1 resolution preserved under the policy


# §7.3 — previously committed exam grade remains present after a failed memory pass
@pytest.mark.asyncio
async def test_exam_grade_survives_memory_pass_failure(env, monkeypatch):
    from sqlalchemy import select
    from app.api.exams import _record_exam_memory
    from app.models.exam import ExamSession
    from app.models.phase5 import MistakeBankItem
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    questions = [_exam_question("q1"), _exam_question("q2")]
    exam = await _mk_exam(env.factory, ids["book_id"], ids["user_id"], questions)
    report = _report(questions)

    def boom(*args, **kwargs):
        raise RuntimeError("ledger write failed")

    monkeypatch.setattr(mistake_bank_service, "record_learning_event", boom)
    async with env.factory() as session:
        await _record_exam_memory(
            session, user_id=ids["user_id"], book_id=ids["book_id"],
            report=report, exam=exam)  # best-effort: must not raise
    monkeypatch.undo()
    async with env.factory() as db:
        surviving = await db.get(ExamSession, exam.id)
        assert surviving is not None and len(surviving.questions) == 2  # grade intact
        assert (await db.scalars(select(MistakeBankItem))).all() == []
    assert await _events(env.factory, ids["user_id"]) == []
    async with env.factory() as session:
        await _record_exam_memory(
            session, user_id=ids["user_id"], book_id=ids["book_id"],
            report=report, exam=exam)
    assert len(await _events(env.factory, ids["user_id"], "mistake_created")) == 2


@pytest.mark.asyncio
async def test_user_isolation_with_new_events(env):
    from app.models.auth import User
    from app.services import learning_analytics_service as las
    from app.services import mistake_bank_service

    ids = await _mk_curriculum(env.factory)
    async with env.factory() as db:
        other_user = User(phone_number=f"0912{uuid.uuid4().hex[:8]}", role="student",
                          is_active=True, full_name="کاربر دوم")
        db.add(other_user)
        await db.commit()
        other = other_user.id
    item_a = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    item_b = await _mk_mistake(env.factory, other, ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_a, "A")
        await mistake_bank_service.answer_item(session, _u(other), item_b, "A")
    window = las.compute_window(7)
    async with env.factory() as db:
        summary = await las.activity_summary(db, ids["user_id"], window)
        timeline = await las.recent_events(db, ids["user_id"], limit=50)
    assert summary["exercise_answers"] == 1 and summary["total_events"] == 1
    assert [i["entity_id"] for i in timeline["items"]] == [str(item_a)]


# ---------------------------------------------------------------------------
# Account deletion guard (§10 / §11.10)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_account_deletion_guard_with_event_history(env):
    from app.models.auth import User
    from app.services import mistake_bank_service
    from app.services.admin_user_service import delete_user
    from app.services.permissions import AdminActor

    ids = await _mk_curriculum(env.factory)
    item_id = await _mk_mistake(env.factory, ids["user_id"], ids["book_id"])
    async with env.factory() as session:
        await mistake_bank_service.answer_item(session, _u(ids["user_id"]), item_id, "A")

    actor = AdminActor(role="super_admin", user_id="admin-root")
    async with env.factory() as session:
        result = await delete_user(session, actor=actor, user_id=ids["user_id"], hard_delete=True)
    assert result["deleted"] is True and result["mode"] == "soft"  # history blocks hard delete
    async with env.factory() as db:
        from sqlalchemy import select
        user = (await db.scalars(select(User).where(User.id == ids["user_id"]))).one()
        assert user.deleted_at is not None and user.is_active is False
    assert len(await _events(env.factory, ids["user_id"])) == 1  # events retained, never transferred
