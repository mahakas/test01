"""Phase 10 mandatory tests: normalization, dual-write/read, backfill, events, migration.

Covers the test matrix of ``docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md`` and
the phase spec §16 for the implemented vertical slices (chat normalization +
learning-events ledger). Legacy suites stay untouched.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

BACKEND_DIR = Path(__file__).resolve().parents[1]

from app.api.dependencies import require_student  # noqa: E402
from app.db.session import get_session  # noqa: E402
from app.main import app  # noqa: E402


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

async def _build_fixture(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from app.db.base import Base
    from app.db.seed import seed_curriculum_taxonomy, seed_grades, seed_majors
    from app.models.auth import User
    from app.models.curriculum import Book, Grade, Major

    # Default remains a per-test SQLite file; set PHASE10_TEST_DB_URL to run the
    # same suite against a real PostgreSQL QA database (Phase 10-B verification).
    db_url = os.environ.get("PHASE10_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase10.sqlite3'}"
    engine = create_async_engine(db_url, poolclass=NullPool)
    async with engine.begin() as conn:
        if db_url.startswith("postgresql"):
            # A persistent PG database is shared across tests; give every test
            # the same clean slate a fresh tmp_path SQLite file provides.
            from sqlalchemy import text

            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        await seed_grades(db)
        await seed_majors(db)
        await seed_curriculum_taxonomy(db)
        await db.flush()
        grade = await db.get(Grade, 12)
        major = await db.get(Major, 1)
        db.add(User(
            id="user-p10-1",
            phone_number="09120000001",
            full_name="دانش‌آموز آزمون",
            role="student",
            grade_level=12,
        ))
        await db.flush()
        db.add(Book(
            id=1,
            title="فیزیک ۳",
            grade_id=grade.id,
            major_id=major.id,
            pdf_file_path="dummy.pdf",
            total_pdf_pages=2,
            status="ready",
            catalog_status="approved",
        ))
        await db.commit()
    return engine, factory, tmp_path / "phase10.sqlite3"


@pytest.fixture()
def qa_env(tmp_path):
    engine, factory, db_path = asyncio.run(_build_fixture(tmp_path))
    yield SimpleNamespace(engine=engine, factory=factory, db_path=db_path)
    asyncio.run(engine.dispose())


def _citation(page: int) -> dict:
    return {
        "book_id": 1,
        "book_title": "فیزیک ۳",
        "grade_number": 12,
        "chapter_number": 2,
        "chapter_title": "میدان مغناطیسی",
        "pdf_page_index": page,
        "printed_page_number": page + 30,
        "citation": f"فیزیک ۳، صفحهٔ {page + 30}",
    }


def _messages() -> list[dict]:
    return [
        {"id": "m1", "role": "user", "content": "شار مغناطیسی چیست؟", "sources": None, "attachment": None},
        {"id": "m2", "role": "assistant", "content": "شار = B·A بر حسب وبر.", "sources": [_citation(15)], "attachment": None},
        {"id": "m3", "role": "user", "content": "مثال بزن.", "sources": None, "attachment": None, "attachment_extra": None},
        {"id": "m4", "role": "assistant", "content": "یک حلقه در میدان یکنواخت…", "sources": [], "attachment": None},
    ]


# ---------------------------------------------------------------------------
# Dual-write / integrity
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_dual_write_on_api_create_and_update(qa_env):
    """API create/update mirror messages relationally in the same transaction."""
    from app.models.chat import ChatMessage, ChatMessageCitation, ChatSession

    async def override_session():
        async with qa_env.factory() as db:
            yield db

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_student] = lambda: SimpleNamespace(
        id="user-p10-1", grade_level=12, is_active=True
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/tutor/sessions", json={
                "book_id": 1, "grade_number": 12, "major_code": "math_physics",
                "mode": "tutor", "title": "آزمون فاز ۱۰", "messages": _messages(),
            })
            assert resp.status_code == 200, resp.text
            session_id = resp.json()["id"]

            async with qa_env.factory() as db:
                from sqlalchemy import select
                chat = (await db.scalars(select(ChatSession))).one()
                rows = (await db.scalars(select(ChatMessage).order_by(ChatMessage.seq))).all()
                # JSON column untouched and equal to what the client sent.
                assert [m["id"] for m in chat.messages] == ["m1", "m2", "m3", "m4"]
                assert [r.message_id for r in rows] == ["m1", "m2", "m3", "m4"]
                assert [r.seq for r in rows] == [0, 1, 2, 3]
                assert all(r.provenance == "live" and r.created_at is not None for r in rows)
                assert all(r.schema_version == 3 for r in rows)
                # Citation rows carry provenance fields + full payload.
                citations = (await db.scalars(select(ChatMessageCitation))).all()
                assert len(citations) == 1
                assert citations[0].printed_page_number == 45
                assert citations[0].payload_json["pdf_page_index"] == 15
                # Message with empty sources list keeps its exact shape.
                m4_row = next(r for r in rows if r.message_id == "m4")
                assert m4_row.metadata_json.get("sources") == []
                # The stored JSON remains unchanged; response blocks are safely derived.
                response_messages = resp.json()["messages"]
                assert [
                    {key: value for key, value in message.items() if key != "blocks"}
                    for message in response_messages
                ] == chat.messages
                assert all(
                    isinstance(message.get("blocks"), list)
                    for message in response_messages
                    if message["role"] == "assistant"
                )

            upd = await client.put(f"/api/v1/tutor/sessions/{session_id}", json={
                "messages": [
                    {"id": "m1", "role": "user", "content": "شار مغناطیسی چیست؟", "sources": None, "attachment": None},
                    {"id": "m2", "role": "assistant", "content": "ویرایش‌شده: شار = B·A (وبر).", "sources": [_citation(15)], "attachment": None},
                    {"id": "m5", "role": "user", "content": "پیام تازه", "sources": None, "attachment": "photo.jpg"},
                ],
            })
            assert upd.status_code == 200, upd.text

            async with qa_env.factory() as db:
                from sqlalchemy import select
                from app.models.chat import ChatMessageAttachment
                rows = (await db.scalars(select(ChatMessage).order_by(ChatMessage.seq))).all()
                assert [r.message_id for r in rows] == ["m1", "m2", "m5"]  # m3/m4 removed
                m2 = next(r for r in rows if r.message_id == "m2")
                assert m2.content == "ویرایش‌شده: شار = B·A (وبر)."
                # Old id kept its live timestamp; new message got a fresh one.
                m1 = next(r for r in rows if r.message_id == "m1")
                assert m1.created_at is not None
                attachments = (await db.scalars(select(ChatMessageAttachment))).all()
                assert [a.filename for a in attachments] == ["photo.jpg"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_dual_write_is_transactional(qa_env):
    """Mirror rows without commit vanish on rollback — no partial dual-write."""
    from sqlalchemy import select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as db:
        chat = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="تراکنش", messages=_messages(),
        )
        db.add(chat)
        await db.flush()
        report = await sync_session_messages(db, chat, provenance="live")
        assert report.inserted == 4
        await db.rollback()
        remaining = (await db.scalars(select(ChatMessage))).all()
        assert remaining == []


def test_checksum_stability():
    from app.services.chat_normalization import canonical_message_checksum

    a = {"id": "m1", "role": "user", "content": "سلام", "sources": None}
    b = {"sources": None, "content": "سلام", "role": "user", "id": "m1"}
    assert canonical_message_checksum(a) == canonical_message_checksum(b)
    assert canonical_message_checksum(a) != canonical_message_checksum({**a, "content": "خداحافظ"})


# ---------------------------------------------------------------------------
# Dual-read policy
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_dual_read_modes_and_conflict_fallback(qa_env, monkeypatch):
    """Shadow-Read: dual mode verifies parity but ALWAYS serves the JSON."""
    from sqlalchemy import select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import read_session_messages

    async with qa_env.factory() as db:
        chat = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="dual read", messages=_messages(),
        )
        db.add(chat)
        await db.flush()
        from app.services.chat_normalization import sync_session_messages
        await sync_session_messages(db, chat, provenance="backfill")
        await db.commit()

        # json mode: untouched legacy behaviour.
        result = await read_session_messages(db, chat, read_mode="json")
        assert result.read_mode == "json"
        assert result.messages == chat.messages
        assert result.conflicts == []

        # dual (shadow) mode with parity: JSON is served, no conflicts found.
        result = await read_session_messages(db, chat, read_mode="dual")
        assert result.read_mode == "dual"
        assert result.messages == chat.messages  # JSON, never the rebuilt rows
        assert result.conflicts == []

        # Conflict: tampered relational row is detected; JSON still wins.
        row = (await db.scalars(
            select(ChatMessage).where(ChatMessage.message_id == "m2")
        )).one()
        row.content = "دستکاری‌شده"
        await db.commit()
        result = await read_session_messages(db, chat, read_mode="dual")
        assert result.read_mode == "dual"
        assert result.messages == chat.messages  # relational data NOT delivered
        assert result.conflicts and result.conflicts[0]["message_id"] == "m2"
        assert result.conflicts[0]["reason"] == "checksum_mismatch"

        # Empty mirror (fresh session, no sync yet): reported as a conflict.
        fresh = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="بدون آینه", messages=_messages()[:1],
        )
        db.add(fresh)
        await db.flush()
        result = await read_session_messages(db, fresh, read_mode="dual")
        assert result.read_mode == "dual"
        assert result.messages == fresh.messages
        assert result.conflicts and result.conflicts[0]["reason"] == "empty_mirror"

        # Extra relational rows beyond the JSON array are conflicts too.
        extra = ChatMessage(
            session_id=chat.id, message_id="ghost", seq=99, role="user",
            content="روید اضافه", provenance="backfill",
            source_checksum="0" * 64, metadata_json={},
        )
        db.add(extra)
        await db.commit()
        result = await read_session_messages(db, chat, read_mode="dual")
        assert any(c["reason"] == "extra_in_relational" and c["message_id"] == "ghost"
                   for c in result.conflicts)


@pytest.mark.asyncio
async def test_dual_read_api_honours_mode_and_owner_scope(qa_env, monkeypatch):
    """API-level dual read for the owner; cross-user access stays blocked."""
    from app.models.auth import User
    from app.models.chat import ChatSession

    async with qa_env.factory() as db:
        db.add(ChatSession(
            id="sess-owner-1", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="مالک", messages=_messages(),
        ))
        db.add(User(id="user-p10-2", phone_number="09120000002", role="student"))
        await db.commit()

    async def override_session():
        async with qa_env.factory() as db:
            yield db

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_student] = lambda: SimpleNamespace(
        id="user-p10-1", grade_level=12, is_active=True
    )
    monkeypatch.setattr("app.api.tutor.get_settings",
                        lambda: SimpleNamespace(chat_message_read_mode="dual"))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/tutor/sessions/sess-owner-1")
            assert resp.status_code == 200, resp.text
            response_messages = resp.json()["messages"]
            assert [
                {key: value for key, value in message.items() if key != "blocks"}
                for message in response_messages
            ] == _messages()
            assert all(
                isinstance(message.get("blocks"), list)
                for message in response_messages
                if message["role"] == "assistant"
            )

        # A different student must not read the session (ownership preserved).
        app.dependency_overrides[require_student] = lambda: SimpleNamespace(
            id="user-p10-2", grade_level=12, is_active=True
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/tutor/sessions/sess-owner-1")
            assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Backfill: restart, idempotency, partial failure, checkpoint
# ---------------------------------------------------------------------------

async def _seed_sessions(factory, count: int) -> None:
    from app.models.chat import ChatSession

    async with factory() as db:
        for i in range(count):
            db.add(ChatSession(
                book_id=1, user_id="user-p10-1", grade_number=12,
                major_code="math_physics", mode="tutor",
                title=f"بک‌فیل {i}", messages=_messages(),
            ))
        await db.commit()


@pytest.mark.asyncio
async def test_backfill_restart_and_idempotency(qa_env):
    from sqlalchemy import func, select
    from app.models.chat import ChatMessage
    from app.services.chat_backfill import run_chat_backfill

    await _seed_sessions(qa_env.factory, 5)

    async with qa_env.factory() as db:
        # Interrupt after the first batch — resumable state must be kept.
        report = await run_chat_backfill(db, batch_size=2, max_batches=1)
        assert report["status"] == "interrupted"
        assert report["batches"] == 1
        rows = (await db.scalar(select(func.count()).select_from(ChatMessage)))
        assert rows == 2 * 4

        # Restart from the checkpoint completes the job.
        report = await run_chat_backfill(db, batch_size=2)
        assert report["status"] == "completed"
        rows = (await db.scalar(select(func.count()).select_from(ChatMessage)))
        assert rows == 5 * 4
        assert report["checkpoint"]["processed_count"] == 5 * 4

        # Re-run from scratch (reset): everything unchanged, no duplicates.
        report = await run_chat_backfill(db, batch_size=3, reset=True)
        assert report["status"] == "completed"
        assert report["unchanged_rows"] == 5 * 4
        assert report["processed_rows"] == 0
        rows = (await db.scalar(select(func.count()).select_from(ChatMessage)))
        assert rows == 5 * 4

        # Backfilled rows carry no invented timestamps.
        from app.models.chat import ChatMessage as M
        backfilled = (await db.scalars(select(M).where(M.provenance == "backfill"))).all()
        assert backfilled and all(r.created_at is None for r in backfilled)


@pytest.mark.asyncio
async def test_backfill_partial_failure_reported_and_resumable(qa_env, monkeypatch):
    """A failing session is reported (never hidden) and the job resumes at it."""
    from sqlalchemy import select
    from app.models.chat import ChatSession
    from app.services import chat_backfill as backfill_module

    await _seed_sessions(qa_env.factory, 4)

    async with qa_env.factory() as db:
        sessions = (await db.scalars(select(ChatSession).order_by(ChatSession.id))).all()
        doomed = sessions[2].id
        original = backfill_module.sync_session_messages

        async def flaky(db, chat, **kwargs):
            if chat.id == doomed:
                raise RuntimeError("simulated backfill failure")
            return await original(db, chat, **kwargs)

        monkeypatch.setattr(backfill_module, "sync_session_messages", flaky)
        report = await backfill_module.run_chat_backfill(db, batch_size=2)
        assert report["status"] == "failed"
        assert report["failed_sessions"][0]["session_id"] == doomed
        assert report["checkpoint"]["processed_count"] == 2 * 4  # last good batch only
        await db.commit()

    # Restart without the fault: the same job finishes and covers the rest.
    monkeypatch.undo()
    async with qa_env.factory() as db:
        from app.services.chat_backfill import run_chat_backfill
        report = await run_chat_backfill(db, batch_size=2)
        assert report["status"] == "completed"
        assert report["checkpoint"]["processed_count"] == 4 * 4
        assert report["checkpoint"]["error_count"] == 1  # the failure was recorded


@pytest.mark.asyncio
async def test_backfill_preserves_live_rows_and_reports_unchanged(qa_env):
    """Dual-write rows are not corrupted or re-consumed by a backfill re-run."""
    from sqlalchemy import select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_backfill import run_chat_backfill
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as db:
        chat = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="زنده", messages=_messages(),
        )
        db.add(chat)
        await db.flush()
        await sync_session_messages(db, chat, provenance="live")
        await db.commit()
        live_rows = (await db.scalars(select(ChatMessage))).all()
        live_created = {r.message_id: r.created_at for r in live_rows}
        assert all(ts is not None for ts in live_created.values())

        report = await run_chat_backfill(db, batch_size=5, reset=True)
        assert report["status"] == "completed"
        assert report["unchanged_rows"] == 4 and report["processed_rows"] == 0
        rows = (await db.scalars(select(ChatMessage))).all()
        assert {r.message_id: r.created_at for r in rows} == live_created  # untouched
        assert all(r.provenance == "live" for r in rows)


# ---------------------------------------------------------------------------
# Learning events ledger
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_learning_event_idempotency_duplicate_key(qa_env):
    from sqlalchemy import func, select
    from app.models.phase10 import LearningEvent
    from app.services.learning_events import record_learning_event

    async with qa_env.factory() as db:
        first = await record_learning_event(
            db, user_id="user-p10-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:e1",
            entity_type="exam_session", entity_id="e1",
            idempotency_key="exam_submitted:e1",
        )
        assert first is not None
        duplicate = await record_learning_event(
            db, user_id="user-p10-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:e1",
            entity_type="exam_session", entity_id="e1",
            idempotency_key="exam_submitted:e1",
        )
        assert duplicate is None  # re-delivery is not double-counted
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1
        await db.commit()


@pytest.mark.asyncio
async def test_flashcard_study_session_event_dedup_and_sm2_once(qa_env):
    """Study-session answers dedupe events; SM-2 is fed exactly once."""
    from sqlalchemy import select
    from app.models.flashcards import (
        Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession,
    )
    from app.models.phase10 import LearningEvent
    from app.services.flashcard_service import answer_study_card

    user = SimpleNamespace(id="user-p10-1")
    async with qa_env.factory() as db:
        deck = FlashcardDeck(id=9, user_id="user-p10-1", title="آزمون", source_type="manual")
        db.add(deck)
        await db.flush()
        card = Flashcard(deck_id=9, front_md="پرسش", back_md="پاسخ", citations_json=[], tags_json=[])
        db.add(card)
        await db.flush()
        study = FlashcardStudySession(
            user_id="user-p10-1", deck_id=9, mode="full", total_cards=1,
            card_order_json=[card.id], results_json={}, position=0,
        )
        db.add(study)
        await db.commit()

        first = await answer_study_card(db, user, study, card, got=True)
        assert first["already_recorded"] is False
        again = await answer_study_card(db, user, study, card, got=True)
        assert again["already_recorded"] is True

        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1  # duplicate answer did not create a second event
        assert events[0].event_type == "flashcard_reviewed"
        assert events[0].idempotency_key.startswith("study_answer:")
        assert events[0].user_id == "user-p10-1"

        review = (await db.scalars(select(FlashcardReview))).one()
        assert review.review_count == 1  # SM-2 fed exactly once (algorithm untouched)
        await db.commit()


@pytest.mark.asyncio
async def test_exam_submit_event_and_duplicate_submission(qa_env):
    from sqlalchemy import func, select
    from app.models.exam import ExamSession, ExamStatus
    from app.models.phase10 import LearningEvent
    from app.services.exam_service import submit_exam

    questions = [{
        "id": "q1", "prompt": "واحد شار؟",
        "choices": {"A": "وبر", "B": "تسلا", "C": "ژول", "D": "هانری"},
        "correct_option": "A", "explanation": "شار بر حسب وبر.", "points": 1.0,
        "source": None,
    }]
    async with qa_env.factory() as db:
        exam = ExamSession(
            id="exam-p10-1", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", title="آزمون", exam_type="timed",
            time_limit_seconds=600, status=ExamStatus.active, questions=questions,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        db.add(exam)
        await db.commit()

        report = submit_exam(exam, {"q1": "A"})
        assert report["correct"] == 1
        from app.services.learning_events import record_learning_event
        event = await record_learning_event(
            db, user_id="user-p10-1", event_type="exam_submitted",
            source="exam_service", source_reference=f"exam_session:{exam.id}",
            occurred_at=exam.submitted_at, entity_type="exam_session",
            entity_id=exam.id, idempotency_key=f"exam_submitted:{exam.id}",
        )
        assert event is not None
        await db.commit()

        # Duplicate submission is refused by the domain rule (not active anymore).
        with pytest.raises(ValueError):
            submit_exam(exam, {"q1": "B"})
        count = (await db.scalar(select(func.count()).select_from(LearningEvent)))
        assert count == 1
        # No invented answer counting: only the submitted answers are graded.
        assert exam.submitted_answers == {"q1": "A"}


# ---------------------------------------------------------------------------
# Exam answer-key security (regression guard, serializer contract unchanged)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_exam_public_serializer_hides_key_before_submission(qa_env):
    from app.models.exam import ExamSession, ExamStatus
    from app.services.exam_service import public_exam

    questions = [{
        "id": "q1", "prompt": "سؤال", "choices": {"A": "1", "B": "2", "C": "3", "D": "4"},
        "correct_option": "C", "explanation": "کلید محرمانه", "points": 1.0, "source": None,
    }]
    exam = ExamSession(
        id="exam-p10-2", book_id=1, user_id="user-p10-1", grade_number=12,
        major_code="math_physics", title="آزمون", exam_type="timed",
        time_limit_seconds=600, status=ExamStatus.active, questions=questions,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    public = public_exam(exam)
    text = repr(public)
    assert "correct_option" not in text and "کلید محرمانه" not in text
    # After submission the graded result is released through report_card only;
    # the question-level key is never serialized, before or after submission.
    exam.status = ExamStatus.submitted
    exam.report_card = {
        "score": 1.0, "total_questions": 1,
        "by_question": [{"id": "q1", "answer": "C", "correct": True,
                         "correct_option": "C", "explanation": "کلید محرمانه"}],
    }
    exam.submitted_answers = {"q1": "C"}
    public = public_exam(exam, include_report=True)
    assert "correct_option" not in repr(public["questions"])
    assert public["report_card"]["by_question"][0]["correct_option"] == "C"


# ---------------------------------------------------------------------------
# Migration chain on SQLite: upgrade → downgrade → upgrade with data
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sqlite_migration_chain_up_down_up_with_data(tmp_path, monkeypatch):
    """Full alembic chain on SQLite; phase-10 downgrade keeps the JSON source."""
    import sqlite3
    from alembic import command
    from alembic.config import Config

    from app.core.config import get_settings

    mig_db = tmp_path / "migration_chain.sqlite3"
    url = f"sqlite+aiosqlite:///{mig_db}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    import concurrent.futures

    # Alembic's async env runs its own asyncio.run(), so the commands must run
    # outside this test's event loop.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        # Upgrade the whole chain (base → head, includes phase 10).
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.upgrade(cfg, "head")
        )

    # Insert realistic data through the ORM on the migrated schema.
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from app.models.chat import ChatSession

    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        db.add(ChatSession(
            id="mig-session-1", book_id=1, user_id="u", grade_number=12,
            major_code="general", mode="tutor", title="پس از مهاجرت",
            messages=_messages(),
        ))
        await db.commit()
    await engine.dispose()

    # Downgrade through the legacy-token and handoff-index revisions to Phase 10's parent;
    # phase-10 structures are dropped while the JSON source remains intact.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.downgrade(cfg, "d9e0f1a2b3c4")
        )
    raw = sqlite3.connect(mig_db)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "chat_messages" not in tables and "learning_events" not in tables
    assert "chat_sessions" in tables
    json_len = raw.execute(
        "SELECT length(messages) FROM chat_sessions WHERE id='mig-session-1'"
    ).fetchone()[0]
    assert json_len and json_len > 50  # the JSON blob survived the downgrade
    raw.close()

    # Upgrade again and re-run the backfill — the JSON mirrors fully.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.upgrade(cfg, "head")
        )
    from app.services.chat_backfill import run_chat_backfill

    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        report = await run_chat_backfill(db, batch_size=10)
        assert report["status"] == "completed"
        assert report["processed_rows"] == 4
    await engine.dispose()

    # Reconciliation after upgrade+backfill must be a full match.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "phase10_reconcile_chat", str(BACKEND_DIR / "scripts" / "phase10_reconcile_chat.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from app.services.chat_backfill import run_chat_backfill as _r  # noqa: F401

    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        report = await module.reconcile(db)
    await engine.dispose()
    assert report["verdict"] == "MATCH"
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Refined-spec requirements: canonical checksum, fallback ids, metadata,
# attachments, purge, concurrency, guarded downgrade, events privacy
# ---------------------------------------------------------------------------

def test_checksum_canonical_stability():
    from app.services.chat_normalization import canonical_message_checksum

    a = {"id": "m1", "role": "user", "content": "سلام", "sources": None, "attachment": None}
    b = {"attachment": None, "sources": None, "content": "سلام", "role": "user", "id": "m1"}
    # Canonical JSON: sorted keys, fixed separators, UTF-8, ensure_ascii=False.
    assert canonical_message_checksum(a) == canonical_message_checksum(b)
    assert len(canonical_message_checksum(a)) == 64
    assert canonical_message_checksum(a) != canonical_message_checksum({**a, "content": "خداحافظ"})


@pytest.mark.asyncio
async def test_missing_duplicate_legacy_ids_get_deterministic_fallback(qa_env):
    """Messages without a usable legacy id are never dropped; the fallback id
    is deterministic across re-runs and the original stays in metadata."""
    from sqlalchemy import select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_backfill import run_chat_backfill
    from app.services.chat_normalization import (
        deterministic_fallback_message_id,
        sync_session_messages,
    )

    legacy = [
        {"role": "user", "content": "بدون شناسه", "sources": None, "attachment": None},
        {"id": "", "role": "assistant", "content": "شناسهٔ خالی", "sources": None, "attachment": None},
        {"id": "dup", "role": "user", "content": "اول", "sources": None, "attachment": None},
        {"id": "dup", "role": "assistant", "content": "دوم", "sources": None, "attachment": None},
    ]
    async with qa_env.factory() as db:
        chat = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="شناسه‌های ناقص", messages=legacy,
        )
        db.add(chat)
        await db.flush()
        report = await sync_session_messages(db, chat, provenance="backfill")
        assert report.inserted == 4 and report.invalid == 0
        assert report.replaced_ids == 3  # missing + empty + second duplicate
        await db.commit()

        rows = (await db.scalars(select(ChatMessage).order_by(ChatMessage.seq))).all()
        assert [r.seq for r in rows] == [0, 1, 2, 3]
        assert rows[0].message_id == deterministic_fallback_message_id(chat.id, 0, legacy[0])
        assert rows[1].message_id == deterministic_fallback_message_id(chat.id, 1, legacy[1])
        assert rows[2].message_id == "dup"
        assert rows[3].message_id != "dup" and rows[3].message_id.startswith("auto-")
        # Originals preserved in metadata with the replacement marker.
        assert rows[0].metadata_json.get("legacy_id") is None
        assert rows[0].metadata_json.get("id_replaced") is True
        assert rows[1].metadata_json.get("legacy_id") == ""
        assert rows[2].metadata_json.get("id_replaced", False) is False
        assert rows[3].metadata_json.get("legacy_id") == "dup"

        first_ids = [r.message_id for r in rows]

    # Determinism: a full re-backfill derives the same ids and changes nothing.
    async with qa_env.factory() as db:
        report = await run_chat_backfill(db, batch_size=5, reset=True)
        assert report["status"] == "completed"
        assert report["unchanged_rows"] == 4 and report["processed_rows"] == 0
        rows = (await db.scalars(select(ChatMessage).order_by(ChatMessage.seq))).all()
        assert [r.message_id for r in rows] == first_ids


@pytest.mark.asyncio
async def test_unknown_metadata_preserved_verbatim(qa_env):
    """Unknown message keys are stored verbatim and never dropped."""
    from sqlalchemy import select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import sync_session_messages

    message = {
        "id": "meta-1", "role": "assistant", "content": "با متادیتای ناشناخته",
        "sources": None, "attachment": None,
        "blocks": [{"type": "formula", "latex": "B=dI/2\\pi r"}],
        "routedMode": "problem_solver",
        "custom": {"nested": {"a": 1}},
    }
    async with qa_env.factory() as db:
        chat = ChatSession(
            book_id=1, user_id="user-p10-1", grade_number=12, major_code="math_physics",
            mode="tutor", title="متادیتا", messages=[message],
        )
        db.add(chat)
        await db.flush()
        await sync_session_messages(db, chat, provenance="live")
        await db.commit()
        row = (await db.scalars(select(ChatMessage))).one()
        assert row.metadata_json["blocks"] == message["blocks"]
        assert row.metadata_json["routedMode"] == "problem_solver"
        assert row.metadata_json["custom"] == {"nested": {"a": 1}}


@pytest.mark.asyncio
async def test_attachment_strict_resolution(qa_env):
    """A UserFile link is made only for a unique owner+session match."""
    from sqlalchemy import select
    from app.models.auth import User, UserFile
    from app.models.chat import ChatMessageAttachment, ChatSession
    from app.services.chat_normalization import sync_session_messages

    messages = [
        {"id": "a1", "role": "user", "content": "پیوست مجاز", "sources": None, "attachment": "unique.jpg"},
        {"id": "a2", "role": "user", "content": "پیوست جلسهٔ دیگر", "sources": None, "attachment": "other-session.jpg"},
        {"id": "a3", "role": "user", "content": "پیوست مبهم", "sources": None, "attachment": "ambiguous.jpg"},
        {"id": "a4", "role": "user", "content": "پیوست کاربر دیگر", "sources": None, "attachment": "foreign.jpg"},
    ]
    async with qa_env.factory() as db:
        db.add(ChatSession(
            id="sess-att", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="پیوست‌ها", messages=messages,
        ))
        db.add(User(id="user-p10-2", phone_number="09120000002", role="student"))
        await db.flush()
        db.add_all([
            UserFile(id="uf-ok", user_id="user-p10-1", original_filename="unique.jpg",
                     storage_path="u/unique.jpg", mime_type="image/jpeg", category="image",
                     size_bytes=10, chat_session_id="sess-att"),
            # Same owner but bound to a different chat session → must not link.
            UserFile(id="uf-other-session", user_id="user-p10-1", original_filename="other-session.jpg",
                     storage_path="u/other-session.jpg", mime_type="image/jpeg", category="image",
                     size_bytes=10, chat_session_id="sess-att-OTHER"),
            # Ambiguous: two active files with the same name in this session.
            UserFile(id="uf-amb-1", user_id="user-p10-1", original_filename="ambiguous.jpg",
                     storage_path="u/a1.jpg", mime_type="image/jpeg", category="image",
                     size_bytes=10, chat_session_id="sess-att"),
            UserFile(id="uf-amb-2", user_id="user-p10-1", original_filename="ambiguous.jpg",
                     storage_path="u/a2.jpg", mime_type="image/jpeg", category="image",
                     size_bytes=10, chat_session_id="sess-att"),
            # Another user's file with the same name → never linked.
            UserFile(id="uf-foreign", user_id="user-p10-2", original_filename="foreign.jpg",
                     storage_path="u2/foreign.jpg", mime_type="image/jpeg", category="image",
                     size_bytes=10, chat_session_id="sess-att"),
        ])
        await db.commit()

        chat = await db.get(ChatSession, "sess-att")
        await sync_session_messages(db, chat, provenance="live")
        await db.commit()
        links = {
            a.filename: a.user_file_id
            for a in (await db.scalars(select(ChatMessageAttachment))).all()
        }
        assert links["unique.jpg"] == "uf-ok"           # unique owner+session match
        assert links["other-session.jpg"] is None        # different session
        assert links["ambiguous.jpg"] is None            # ambiguous
        assert links["foreign.jpg"] is None              # another user's file


@pytest.mark.asyncio
async def test_session_purge_removes_mirror_rows(qa_env):
    """Hard delete removes the relational mirror in the same transaction."""
    from sqlalchemy import func, select
    from app.models.chat import ChatMessage, ChatSession

    async with qa_env.factory() as db:
        db.add(ChatSession(
            id="sess-purge", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="حذف", messages=_messages(),
        ))
        await db.commit()

    async def override_session():
        async with qa_env.factory() as db:
            yield db

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_student] = lambda: SimpleNamespace(
        id="user-p10-1", grade_level=12, is_active=True
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            trash = await client.delete("/api/v1/tutor/sessions/sess-purge")
            assert trash.status_code == 200
            purge = await client.delete("/api/v1/tutor/sessions/sess-purge/permanent")
            assert purge.status_code == 200
            async with qa_env.factory() as db:
                assert (await db.scalar(select(func.count()).select_from(ChatMessage))) == 0
                assert await db.get(ChatSession, "sess-purge") is None
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_sync_verifies_session_ownership_from_database(qa_env):
    """sync refuses a caller object whose owner differs from the DB row."""
    from app.models.chat import ChatSession
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as db:
        db.add(ChatSession(
            id="sess-own", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="مالکیت", messages=_messages(),
        ))
        await db.commit()
        # A stale/forged caller object claiming another owner.
        forged = SimpleNamespace(id="sess-own", user_id="user-p10-2", messages=_messages())
        with pytest.raises(PermissionError):
            await sync_session_messages(db, forged, provenance="live")
        # A session that does not exist in the database is refused too.
        ghost = SimpleNamespace(id="sess-ghost", user_id="user-p10-1", messages=_messages())
        with pytest.raises(ValueError):
            await sync_session_messages(db, ghost, provenance="live")


@pytest.mark.asyncio
async def test_overlapping_dual_writes_converge_without_duplicates(qa_env):
    """Two overlapping dual-writes on one session converge to the last
    committed JSON with no duplicate rows. Writer concurrency serializes at
    the database layer: SQLite via its single-writer lock, PostgreSQL via the
    ``SELECT ... FOR UPDATE`` session-row lock taken by sync_session_messages.
    """
    from sqlalchemy import func, select
    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as db:
        db.add(ChatSession(
            id="sess-conc", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="همزمان", messages=_messages(),
        ))
        await db.commit()

    writer_a = [_messages()[:-1]]          # drops m4
    writer_b = [_messages() + [{"id": "m5", "role": "user", "content": "جدید",
                                "sources": None, "attachment": None}]]
    async with qa_env.factory() as db_a, qa_env.factory() as db_b:
        chat = await db_a.get(ChatSession, "sess-conc")
        # The API contract: mutate the JSON column, then sync (which locks and
        # re-reads the current DB state before mirroring).
        chat.messages = writer_a[0]
        await sync_session_messages(db_a, chat, provenance="live")
        await db_a.commit()
        # The second writer re-reads the authoritative row (fresh object) and
        # mirrors the newer array on top of A's committed state.
        chat_b = await db_b.get(ChatSession, "sess-conc")
        chat_b.messages = writer_b[0]
        await sync_session_messages(db_b, chat_b, provenance="live")
        await db_b.commit()

    async with qa_env.factory() as db:
        count = (await db.scalar(select(func.count()).select_from(ChatMessage)))
        assert count == len(writer_b[0])  # last committed JSON wins
        assert {r.message_id for r in (await db.scalars(select(ChatMessage))).all()} \
            == {"m1", "m2", "m3", "m4", "m5"}
        dupes = (await db.scalar(
            select(func.count()).select_from(
                select(ChatMessage.session_id, ChatMessage.message_id)
                .group_by(ChatMessage.session_id, ChatMessage.message_id)
                .having(func.count() > 1)
                .subquery()
            )
        ))
        assert dupes == 0


@pytest.mark.asyncio
async def test_event_and_source_rollback_never_double_counts(qa_env):
    """A rolled-back source action followed by a successful retry produces
    exactly ONE event. (On PostgreSQL the event rolls back with the caller's
    transaction; on SQLite the pysqlite driver commits at savepoint RELEASE —
    the idempotency key dedupes the retry, so the delivered guarantee is
    identical on both dialects: no double counting, no lost counting.)"""
    from sqlalchemy import func, select
    from app.models.exam import ExamSession, ExamStatus
    from app.models.phase10 import LearningEvent
    from app.services.exam_service import submit_exam
    from app.services.learning_events import record_learning_event

    questions = [{
        "id": "q1", "prompt": "سؤال",
        "choices": {"A": "1", "B": "2", "C": "3", "D": "4"},
        "correct_option": "A", "explanation": "کلید", "points": 1.0, "source": None,
    }]
    async with qa_env.factory() as db:
        exam = ExamSession(
            id="exam-rollback-1", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", title="بازچرخش", exam_type="timed",
            time_limit_seconds=600, status=ExamStatus.active, questions=questions,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        db.add(exam)
        await db.commit()

        async def submit_once():
            report = submit_exam(exam, {"q1": "A"})
            await record_learning_event(
                db, user_id="user-p10-1", event_type="exam_submitted",
                source="exam_service", source_reference=f"exam_session:{exam.id}",
                occurred_at=exam.submitted_at, entity_type="exam_session",
                entity_id=exam.id, idempotency_key=f"exam_submitted:{exam.id}",
            )
            return report

        # First attempt: source action + event, then the whole thing rolls back
        # (simulating a failure elsewhere in the same transaction).
        await submit_once()
        await db.rollback()

        # Retry: the action re-executes (rollback expired the ORM instance, so
        # reload it first); the event must not double count.
        exam = await db.get(ExamSession, "exam-rollback-1")
        await submit_once()
        await db.commit()

        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1  # exactly one exam_submitted event overall
        assert events[0].idempotency_key == "exam_submitted:exam-rollback-1"
        assert exam.submitted_answers == {"q1": "A"}


def test_learning_event_ledger_is_append_only():
    """No update/delete helpers exist at application level for the ledger."""
    import inspect

    from app.services import learning_events

    public = {name for name, obj in inspect.getmembers(learning_events, inspect.isfunction)}
    assert "record_learning_event" in public
    assert not any(name.startswith(("update", "delete", "edit", "remove")) for name in public)
    # The model exposes no mutating service API and no API route file mounts it.


@pytest.mark.asyncio
async def test_events_respect_account_deletion_policy(qa_env):
    """Soft delete keeps events owned by the same account; a hard delete is
    refused while the ledger holds history for the account."""
    from sqlalchemy import select
    from app.models.auth import User
    from app.models.phase10 import LearningEvent
    from app.services.admin_user_service import delete_user
    from app.services.learning_events import record_learning_event
    from app.services.permissions import AdminActor

    async with qa_env.factory() as db:
        db.add(User(id="user-p10-gone", phone_number="09120000009", role="student"))
        await db.commit()
        await record_learning_event(
            db, user_id="user-p10-gone", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:e-gone",
            idempotency_key="exam_submitted:e-gone",
        )
        await db.commit()

        actor = AdminActor(role="super_admin", user_id=None, legacy=True)
        # Hard delete is refused: the ledger is per-account audit history.
        result = await delete_user(db, actor=actor, user_id="user-p10-gone", hard_delete=True)
        assert result["mode"] == "soft" and result["hard_delete_denied"] is True

        user = await db.get(User, "user-p10-gone")
        assert user.deleted_at is not None
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1 and events[0].user_id == "user-p10-gone"  # never reassigned
        await db.commit()


@pytest.mark.asyncio
async def test_review_idempotency_key_header_creates_stable_event(qa_env):
    """Idempotency-Key header → stable event key review:{user}:{op}; retries
    with the same key create exactly one event; a new key creates a new one."""
    from sqlalchemy import func, select
    from app.models.flashcards import Flashcard, FlashcardDeck
    from app.models.phase10 import LearningEvent
    from app.services.flashcard_service import record_review_outcomes

    async with qa_env.factory() as db:
        deck = FlashcardDeck(id=21, user_id="user-p10-1", title="هدر", source_type="manual")
        db.add(deck)
        await db.flush()
        card = Flashcard(deck_id=21, front_md="پرسش", back_md="پاسخ", citations_json=[], tags_json=[])
        db.add(card)
        await db.commit()
        user = SimpleNamespace(id="user-p10-1")

        await record_review_outcomes(db, user, card, 3, operation_id="op-abc-123")
        await record_review_outcomes(db, user, card, 3, operation_id="op-abc-123")  # retry
        keys = (await db.scalars(select(LearningEvent.idempotency_key))).all()
        assert keys == [f"review:user-p10-1:op-abc-123"]  # retry did not recount
        await record_review_outcomes(db, user, card, 2, operation_id="op-new-click")
        keys = (await db.scalars(select(LearningEvent.idempotency_key))).all()
        assert keys[-1] == "review:user-p10-1:op-new-click"  # new click → new event
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 2
        await db.commit()


@pytest.mark.asyncio
async def test_migration_single_head_and_guarded_downgrade(tmp_path, monkeypatch):
    """Exactly one Alembic head; downgrade refuses non-empty history."""
    import concurrent.futures
    import sqlite3

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from alembic.runtime.migration import MigrationContext
    from app.core.config import get_settings

    mig_db = tmp_path / "guarded.sqlite3"
    url = f"sqlite+aiosqlite:///{mig_db}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    # The chain must expose exactly one head (no branches). Compare against the
    # chain itself rather than a pinned id, so a later additive migration does
    # not have to edit this test; a branch/merge would still fail here.
    sd = ScriptDirectory.from_config(cfg)
    heads = sd.get_heads()
    assert len(heads) == 1, heads
    # Walk back through the additive tail: the migration that touched the
    # legacy-token/handoff milestone must still sit on the chain (d2e3f4a5b6c7),
    # but later additive revisions are allowed to follow it.
    seen: list[str] = []
    pending = [heads[0]]
    while pending:
        revision = pending.pop()
        if revision in seen:
            continue
        seen.append(revision)
        parents = sd.get_revision(revision).down_revision
        if parents is None:
            continue
        if isinstance(parents, str):
            pending.append(parents)
        else:
            # A merge revision is a legitimate history rewrite (two branches that
            # were later joined); follow every parent and let the milestone check
            # below decide.
            pending.extend(parents)
    assert "d2e3f4a5b6c7" in seen

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.upgrade(cfg, "head")
        )

    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        from app.models.phase10 import LearningEvent, Phase10BackfillCheckpoint
        from app.services.learning_events import record_learning_event

        await record_learning_event(
            db, user_id="u", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:x",
            idempotency_key="exam_submitted:x",
        )
        await db.commit()
    await engine.dispose()

    # Downgrade past the milestone-7 legacy-token and milestone-6 handoff revisions
    # so the following -1 requests exercise Phase 10's guarded downgrade.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.downgrade(cfg, "a7b6c5d4e3f2")
        )

    # Downgrade with events must refuse (append-only history would be lost).
    with pytest.raises(RuntimeError, match="learning_events"):
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            await asyncio.get_running_loop().run_in_executor(
                executor, lambda: command.downgrade(cfg, "-1")
            )

    # Clear the ledger → downgrade still refuses because a LIVE mirror row
    # holds a real created_at the JSON cannot rebuild.
    raw = sqlite3.connect(mig_db)
    raw.execute("DELETE FROM learning_events")
    raw.execute(
        "INSERT INTO chat_sessions (id, book_id, grade_number, major_code, mode, title, "
        "messages, created_at, updated_at) VALUES ('s1', 1, 12, 'general', 'tutor', 't', '[]', "
        "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
    )
    raw.execute(
        "INSERT INTO chat_messages (session_id, message_id, seq, role, content, created_at, "
        "provenance, source_checksum, metadata_json, schema_version) VALUES "
        "('s1', 'm1', 0, 'user', 'زنده', CURRENT_TIMESTAMP, 'live', 'x', '{}', 3)"
    )
    raw.commit()
    raw.close()
    with pytest.raises(RuntimeError, match="live"):
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            await asyncio.get_running_loop().run_in_executor(
                executor, lambda: command.downgrade(cfg, "-1")
            )

    # A running checkpoint also blocks the downgrade.
    raw = sqlite3.connect(mig_db)
    raw.execute("DELETE FROM chat_messages")
    raw.execute(
        "INSERT INTO phase10_backfill_checkpoints (job_name, batch_size, status) "
        "VALUES ('chat_messages_backfill', 25, 'running')"
    )
    raw.commit()
    raw.close()
    with pytest.raises(RuntimeError, match="checkpoint"):
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            await asyncio.get_running_loop().run_in_executor(
                executor, lambda: command.downgrade(cfg, "-1")
            )

    # Everything clean (or backfill-only) → downgrade succeeds and re-upgrades.
    raw = sqlite3.connect(mig_db)
    raw.execute("DELETE FROM phase10_backfill_checkpoints")
    raw.commit()
    raw.close()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.downgrade(cfg, "-1")
        )
        await asyncio.get_running_loop().run_in_executor(
            executor, lambda: command.upgrade(cfg, "head")
        )
    raw = sqlite3.connect(mig_db)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    raw.close()
    assert {"chat_messages", "learning_events", "phase10_backfill_checkpoints"} <= tables
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Final Amendment §3 — real ORM refresh of the chat session before mirroring
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_sync_refreshes_stale_identity_map_object(qa_env):
    """A ChatSession already in the identity map must not shadow the current
    database row: a plain re-select keeps the stale object (proven
    empirically), so sync forces populate_existing=True and mirrors the
    CURRENT committed data, never the stale snapshot."""
    from sqlalchemy import select

    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as seeder:
        seeder.add(ChatSession(
            id="sess-stale", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="کهنه",
            messages=[{"id": "m1", "role": "user", "content": "نسخهٔ قدیمی",
                       "sources": None, "attachment": None}],
        ))
        await seeder.commit()

    async with qa_env.factory() as db1:
        chat = await db1.get(ChatSession, "sess-stale")  # identity map: OLD value
        assert chat.messages[0]["content"] == "نسخهٔ قدیمی"
        # Another writer advances the row and commits.
        async with qa_env.factory() as db2:
            row = await db2.get(ChatSession, "sess-stale")
            row.messages = [{"id": "m1", "role": "assistant", "content": "نسخهٔ جدید",
                             "sources": [], "attachment": None}]
            await db2.commit()

        # sync on the STALE session object: the refresh must win, not the snapshot.
        report = await sync_session_messages(db1, chat, provenance="live")
        await db1.commit()
        assert chat.messages[0]["content"] == "نسخهٔ جدید"  # object was refreshed
        assert report.inserted == 1 and report.unchanged == 0

    async with qa_env.factory() as db3:
        rows = (await db3.scalars(
            select(ChatMessage).where(ChatMessage.session_id == "sess-stale")
        )).all()
        assert [r.content for r in rows] == ["نسخهٔ جدید"]  # mirror = current data


@pytest.mark.asyncio
async def test_chat_sync_preserves_unflushed_json_mutation(qa_env):
    """The caller's not-yet-flushed JSON mutation must survive the locked
    refresh: sync flushes FIRST, then refreshes with populate_existing, so the
    mirror is built from the intended state (never clobbered back)."""
    from sqlalchemy import select

    from app.models.chat import ChatMessage, ChatSession
    from app.services.chat_normalization import sync_session_messages

    async with qa_env.factory() as seeder:
        seeder.add(ChatSession(
            id="sess-unflushed", book_id=1, user_id="user-p10-1", grade_number=12,
            major_code="math_physics", mode="tutor", title="در جریان",
            messages=[{"id": "m1", "role": "user", "content": "قبلی",
                       "sources": None, "attachment": None}],
        ))
        await seeder.commit()

    async with qa_env.factory() as db1:
        chat = await db1.get(ChatSession, "sess-unflushed")
        new_messages = [
            {"id": "m1", "role": "user", "content": "قبلی", "sources": None, "attachment": None},
            {"id": "m2", "role": "assistant", "content": "پاسخ تازه", "sources": [], "attachment": None},
        ]
        chat.messages = new_messages  # mutation, deliberately NOT flushed here
        report = await sync_session_messages(db1, chat, provenance="live")
        await db1.commit()
        assert chat.messages[-1]["content"] == "پاسخ تازه"  # mutation not lost
        assert report.inserted == 2  # both messages mirrored (first sync)

    async with qa_env.factory() as db3:
        rows = (await db3.scalars(
            select(ChatMessage).where(ChatMessage.session_id == "sess-unflushed").order_by(ChatMessage.seq)
        )).all()
        assert [r.content for r in rows] == ["قبلی", "پاسخ تازه"]
        assert [r.seq for r in rows] == [0, 1]  # order preserved
