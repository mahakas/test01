"""Phase 10 transaction-integrity tests (ADR §14, execution-prompt §9.1–9.3).

Every scenario runs against a real migrated SQLite database through the real
service layer — no mocks of the database, the transaction or the constraint.
The claim mechanism under test is a dialect-native
``INSERT … ON CONFLICT (idempotency_key) DO NOTHING`` executed inside the
caller's transaction; the SAVEPOINT path was removed after the pysqlite
driver was proven to commit at RELEASE.

Covered matrix (execution-prompt §9.1):
| SM-2 success + event          → both commit                          |
| SM-2 failure after claim      → both rollback                        |
| DB error while recording      → SM-2 never commits                   |
| rollback of the main action   → no surviving event                   |
| retry after full failure      → exactly one action and one event     |
| retry after full success      → SM-2 NOT re-run                      |
| same key twice (sequential)   → one action, one event                |
| key owned by another card/user→ HTTP 409, no data mixing             |
| study duplicate               → guard blocks SM-2 re-run, one event  |
| exam duplicate                → status guard, one event, same grade  |
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("aiosqlite")


async def _build_fixture(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from app.db.base import Base
    from app.db.seed import seed_curriculum_taxonomy, seed_grades, seed_majors
    from app.models.auth import User
    from app.models.curriculum import Book, Grade, Major

    # Default remains a per-test SQLite file; set PHASE10_TEST_DB_URL to run the
    # same suite against a real PostgreSQL QA database (Phase 10-B verification).
    db_url = os.environ.get("PHASE10_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase10_tx.sqlite3'}"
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
            id="user-tx-1",
            phone_number="09130000001",
            full_name="دانش‌آموز تراکنش",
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
    return engine, factory


@pytest.fixture()
def tx_env(tmp_path):
    engine, factory = asyncio.run(_build_fixture(tmp_path))
    yield SimpleNamespace(engine=engine, factory=factory)
    asyncio.run(engine.dispose())


async def _make_deck_and_card(factory, *, card_id: int = 1) -> None:
    from app.models.flashcards import Flashcard, FlashcardDeck

    async with factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="کارت‌های تراکنش", source_type="manual"))
        await db.flush()
        db.add(Flashcard(
            id=card_id, deck_id=1, front_md="پرسش", back_md="پاسخ",
            citations_json=[], tags_json=[],
        ))
        await db.commit()


async def _review_state(factory) -> tuple[int | None, int]:
    from sqlalchemy import func, select

    from app.models.flashcards import FlashcardReview
    from app.models.phase10 import LearningEvent

    async with factory() as db:
        review = await db.scalar(
            select(FlashcardReview).where(
                FlashcardReview.card_id == 1, FlashcardReview.user_id == "user-tx-1"
            )
        )
        events = await db.scalar(select(func.count()).select_from(LearningEvent))
        return (
            review.review_count if review is not None else None,
            int(events or 0),
        )


# ---------------------------------------------------------------------------
# §9.1 — transaction integrity matrix
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_claim_commit_and_rollback_follow_caller(tx_env):
    """The ledger claim is plain DML in the caller's transaction: commit keeps
    it, rollback discards it (the pysqlite savepoint trap is avoided)."""
    from sqlalchemy import func, select

    from app.models.phase10 import LearningEvent
    from app.services.learning_events import claim_learning_event

    async with tx_env.factory() as db:
        _, won = await claim_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:x1",
            idempotency_key="exam_submitted:x1",
        )
        assert won is True
        await db.commit()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1

    async with tx_env.factory() as db:
        _, won = await claim_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:x2",
            idempotency_key="exam_submitted:x2",
        )
        assert won is True
        await db.rollback()
        # THE guarantee: rollback of the caller discards the event too.
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1


@pytest.mark.asyncio
async def test_duplicate_claim_returns_won_false_without_error(tx_env):
    """A committed duplicate (or an in-flight one on PostgreSQL) is decided by
    the unique constraint: no exception, transaction stays usable."""
    from sqlalchemy import func, select

    from app.models.phase10 import LearningEvent
    from app.services.learning_events import claim_learning_event

    async with tx_env.factory() as db:
        _, won = await claim_learning_event(
            db, user_id="user-tx-1", event_type="flashcard_reviewed",
            source="flashcard_service", source_reference="card:1",
            idempotency_key="study_answer:s1:1",
        )
        assert won is True
        _, won_again = await claim_learning_event(
            db, user_id="user-tx-1", event_type="flashcard_reviewed",
            source="flashcard_service", source_reference="card:1",
            idempotency_key="study_answer:s1:1",
        )
        assert won_again is False
        # The transaction is still usable and commits the first row only.
        await db.commit()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1


@pytest.mark.asyncio
async def test_sm2_success_and_event_commit_together(tx_env):
    """Successful review: SM-2 state, outcomes and the event commit together."""
    from sqlalchemy import select

    from app.models.flashcards import FlashcardReview
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        from app.models.flashcards import Flashcard

        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")
        payload = await fs.review_with_idempotency(
            db, user, card, 3, operation_id="op-1"
        )
        await db.commit()
        # Response keeps all legacy SM-2 contract keys plus additive Phase 9 FSRS fields,
        # matching serialize_review without leaking idempotency wrapper keys.
        legacy_keys = {"ease_factor", "interval_days", "repetitions",
                       "next_review_at", "last_rating", "review_count"}
        assert legacy_keys.issubset(set(payload))
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review is not None and set(payload) == set(fs.serialize_review(review))
        event = await db.scalar(select(LearningEvent))
        assert review is not None and review.review_count == 1
        assert event is not None
        assert event.idempotency_key == "review:user-tx-1:op-1"
        assert event.user_id == "user-tx-1"
        assert event.provenance["rating"] == 3
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (1, 1)


@pytest.mark.asyncio
async def test_sm2_failure_after_claim_rolls_back_everything(tx_env):
    """If SM-2 raises after the claim, the whole transaction (claim included)
    rolls back — no event, no scheduling change."""
    from app.models.flashcards import Flashcard
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")

        async def broken_apply(*args, **kwargs):
            raise RuntimeError("simulated scheduler failure")

        original = fs.apply_review
        fs.apply_review = broken_apply
        try:
            with pytest.raises(RuntimeError):
                await fs.review_with_idempotency(db, user, card, 3, operation_id="op-2")
        finally:
            fs.apply_review = original
        await db.rollback()
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (None, 0)


@pytest.mark.asyncio
async def test_db_error_in_outcomes_prevents_commit(tx_env):
    """A database error while recording the outcome/event propagates so the
    review can never commit partially (ADR §14.1)."""
    from app.models.flashcards import Flashcard
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")

        async def broken_outcomes(*args, **kwargs):
            raise RuntimeError("simulated ledger failure")

        original = fs.record_review_outcomes
        fs.record_review_outcomes = broken_outcomes
        try:
            with pytest.raises(RuntimeError):
                await fs.review_with_idempotency(db, user, card, 3, operation_id="op-3")
        finally:
            fs.record_review_outcomes = original
        await db.rollback()
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (None, 0)


@pytest.mark.asyncio
async def test_retry_after_full_failure_runs_action_exactly_once(tx_env):
    """Failure → rollback (claim gone) → real retry executes SM-2 once and
    records exactly one event."""
    from app.models.flashcards import Flashcard
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")

        async def broken_apply(*args, **kwargs):
            raise RuntimeError("transient failure")

        original = fs.apply_review
        fs.apply_review = broken_apply
        try:
            with pytest.raises(RuntimeError):
                await fs.review_with_idempotency(db, user, card, 3, operation_id="op-4")
        finally:
            fs.apply_review = original
        await db.rollback()
        card = await db.get(Flashcard, 1)  # rollback expired the ORM instance

        await fs.review_with_idempotency(db, user, card, 3, operation_id="op-4")
        await db.commit()
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (1, 1)


@pytest.mark.asyncio
async def test_retry_after_success_does_not_rerun_sm2(tx_env):
    """Retry with the same key after a successful commit: SM-2 is NOT re-run
    (review_count unchanged), no second event, response equivalent."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardReview
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")

        first = await fs.review_with_idempotency(db, user, card, 3, operation_id="op-5")
        await db.commit()
        state_after_first = await db.scalar(
            select(FlashcardReview).where(FlashcardReview.card_id == 1)
        )
        snapshot = dict(
            ease=state_after_first.ease_factor,
            interval=state_after_first.interval_days,
            repetitions=state_after_first.repetitions,
            count=state_after_first.review_count,
        )

        second = await fs.review_with_idempotency(db, user, card, 3, operation_id="op-5")
        await db.commit()
        state_after_retry = await db.scalar(
            select(FlashcardReview).where(FlashcardReview.card_id == 1)
        )
        assert state_after_retry.review_count == snapshot["count"]  # SM-2 not re-run
        assert state_after_retry.ease_factor == snapshot["ease"]
        assert state_after_retry.repetitions == snapshot["repetitions"]
        assert second["review_count"] == first["review_count"]
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (1, 1)


@pytest.mark.asyncio
async def test_uncommitted_claim_in_same_tx_replays_without_sm2(tx_env):
    """The atomic claim also guards against an in-flight owner visible inside
    the same transaction/identity scope: the loser replays, SM-2 stays idle."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardReview
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")
        first = await fs.review_with_idempotency(db, user, card, 3, operation_id="op-6")
        # Same key again BEFORE commit, inside the same transaction: the
        # uncommitted claim is already visible to this session.
        second = await fs.review_with_idempotency(db, user, card, 3, operation_id="op-6")
        await db.commit()
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review.review_count == 1
        assert second["review_count"] == first["review_count"]


@pytest.mark.asyncio
async def test_key_owned_by_other_card_is_rejected(tx_env):
    """A key belonging to a different operation (card) must never mix data."""
    from fastapi import HTTPException

    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory, card_id=1)
    async with tx_env.factory() as db:
        from app.models.flashcards import Flashcard, FlashcardDeck

        db.add(Flashcard(id=2, deck_id=1, front_md="پرسش ۲", back_md="پاسخ ۲",
                         citations_json=[], tags_json=[]))
        await db.commit()
        card1 = await db.get(Flashcard, 1)
        card2 = await db.get(Flashcard, 2)
        user = SimpleNamespace(id="user-tx-1")
        await fs.review_with_idempotency(db, user, card1, 3, operation_id="op-7")
        await db.commit()
        with pytest.raises(HTTPException) as exc:
            await fs.review_with_idempotency(db, user, card2, 3, operation_id="op-7")
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_same_header_across_users_is_isolated_not_mixed(tx_env):
    """The stored key embeds the owner's user id (review:{user}:{op}), so the
    same header value from another user is a DIFFERENT operation: two distinct
    events, each bound to its own user — no data mixing, no cross-user 409."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        from app.models.auth import User

        db.add(User(id="user-tx-2", phone_number="09130000002", role="student"))
        await db.commit()
        card = await db.get(Flashcard, 1)
        owner = SimpleNamespace(id="user-tx-1")
        stranger = SimpleNamespace(id="user-tx-2")
        await fs.review_with_idempotency(db, owner, card, 3, operation_id="op-shared")
        await fs.review_with_idempotency(db, stranger, card, 3, operation_id="op-shared")
        await db.commit()
        events = (await db.scalars(select(LearningEvent).order_by(LearningEvent.idempotency_key))).all()
        assert {e.idempotency_key for e in events} == {
            "review:user-tx-1:op-shared",
            "review:user-tx-2:op-shared",
        }
        assert {e.user_id for e in events} == {"user-tx-1", "user-tx-2"}
        assert all(e.source_reference == "card:1" for e in events)


@pytest.mark.asyncio
async def test_legacy_request_without_header_keeps_current_behaviour(tx_env):
    """No Idempotency-Key → exact legacy flow: SM-2 runs, one event per actual
    request (documented retry limitation for header-less clients)."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")
        await fs.apply_review(db, user, card, 3)
        await fs.record_review_outcomes(db, user, card, 3)
        await fs.apply_review(db, user, card, 3)
        await fs.record_review_outcomes(db, user, card, 3)
        await db.commit()
        keys = (await db.scalars(select(LearningEvent.idempotency_key))).all()
        assert len(keys) == 2  # one event per real request, distinct uuid keys
        assert all(k.startswith("review:user-tx-1:1:") for k in keys)
        assert len(set(keys)) == 2
        count, events = await _review_state(tx_env.factory)
        assert (count, events) == (2, 2)


# ---------------------------------------------------------------------------
# §9.2 — study path: single event, no SM-2 re-run
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_study_duplicate_answer_blocks_sm2_and_keeps_single_event(tx_env):
    """Re-answering a card inside one study session: the duplicate guard
    returns BEFORE apply_review, so SM-2 never runs twice and the ledger
    keeps exactly one flashcard_reviewed event."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        db.add(FlashcardStudySession(
            id=501, user_id="user-tx-1", deck_id=1,
            card_order_json=[1], position=0, status="active",
        ))
        await db.commit()
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")
        study = await db.get(FlashcardStudySession, 501)

        first = await fs.answer_study_card(db, user, study, card, got=True)
        await db.commit()
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review.review_count == 1

        second = await fs.answer_study_card(db, user, study, card, got=True)
        await db.commit()
        assert second["already_recorded"] is True
        assert first["already_recorded"] is False
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review.review_count == 1  # SM-2 was NOT re-run
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1
        assert events[0].idempotency_key == "study_answer:501:1"


@pytest.mark.asyncio
async def test_study_call_graph_apply_review_creates_no_second_event(tx_env):
    """The indirect path (answer_study_card → apply_review) must produce exactly
    ONE event: apply_review itself never writes to the ledger."""
    from sqlalchemy import func, select

    from app.models.flashcards import Flashcard, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    await _make_deck_and_card(tx_env.factory)
    async with tx_env.factory() as db:
        db.add(FlashcardStudySession(
            id=502, user_id="user-tx-1", deck_id=1,
            card_order_json=[1], position=0, status="active",
        ))
        await db.commit()
        card = await db.get(Flashcard, 1)
        user = SimpleNamespace(id="user-tx-1")
        study = await db.get(FlashcardStudySession, 502)

        # Simulate the full internal chain manually to prove no double event:
        await fs.apply_review(db, user, card, fs.GOT_RATING)  # SM-2, no event
        await fs.record_review_outcomes(db, user, card, fs.GOT_RATING,
                                        study_session_id=study.id)
        await db.commit()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1
        event = await db.scalar(select(LearningEvent))
        assert event.idempotency_key == "study_answer:502:1"


# ---------------------------------------------------------------------------
# §9.3 — exam path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_exam_duplicate_submission_single_event_and_same_grade(tx_env):
    """Duplicate submission hits the status guard: no re-grading, no second
    event, and the report stays identical."""
    from sqlalchemy import func, select

    from app.models.exam import ExamSession, ExamStatus
    from app.models.phase10 import LearningEvent
    from app.services.exam_service import submit_exam

    questions = [{
        "id": "q1", "prompt": "سؤال",
        "choices": {"A": "1", "B": "2", "C": "3", "D": "4"},
        "correct_option": "A", "explanation": "کلید", "points": 1.0, "source": None,
    }]
    async with tx_env.factory() as db:
        db.add(ExamSession(
            id="exam-tx-1", book_id=1, user_id="user-tx-1", grade_number=12,
            major_code="math_physics", title="آزمون تراکنش", exam_type="timed",
            time_limit_seconds=600, status=ExamStatus.active, questions=questions,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ))
        await db.commit()
        exam = await db.get(ExamSession, "exam-tx-1")
        report = submit_exam(exam, {"q1": "A"})
        from app.services.learning_events import record_learning_event

        await record_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:exam-tx-1",
            occurred_at=exam.submitted_at, entity_type="exam_session",
            entity_id=exam.id,
            provenance={"score": report.get("score"),
                        "total_questions": report.get("total_questions")},
            idempotency_key="exam_submitted:exam-tx-1",
        )
        await db.commit()

        # Duplicate submission: refused by the real contract (status guard).
        exam2 = await db.get(ExamSession, "exam-tx-1")
        with pytest.raises(ValueError):
            submit_exam(exam2, {"q1": "A"})
        await record_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:exam-tx-1",
            occurred_at=exam2.submitted_at, entity_type="exam_session",
            entity_id=exam2.id,
            provenance={"score": report.get("score"),
                        "total_questions": report.get("total_questions")},
            idempotency_key="exam_submitted:exam-tx-1",
        )
        await db.commit()

        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1
        exam3 = await db.get(ExamSession, "exam-tx-1")
        assert exam3.submitted_answers == {"q1": "A"}
        events = (await db.scalars(select(LearningEvent))).all()
        assert events[0].provenance["score"] == report.get("score")
        # No answer key / full answers stored in the event.
        assert "correct_option" not in (events[0].provenance or {})
        assert "answers" not in (events[0].provenance or {})


@pytest.mark.asyncio
async def test_exam_rollback_discards_grade_and_event_together(tx_env):
    """Rollback of the submission transaction removes BOTH the grading state
    and the event; a retry then grades once and records one event."""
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
    async with tx_env.factory() as db:
        db.add(ExamSession(
            id="exam-tx-2", book_id=1, user_id="user-tx-1", grade_number=12,
            major_code="math_physics", title="آزمون بازچرخش", exam_type="timed",
            time_limit_seconds=600, status=ExamStatus.active, questions=questions,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ))
        await db.commit()

        exam = await db.get(ExamSession, "exam-tx-2")
        report = submit_exam(exam, {"q1": "A"})
        await record_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:exam-tx-2",
            occurred_at=exam.submitted_at, entity_type="exam_session",
            entity_id=exam.id, provenance={"score": report.get("score"),
                                           "total_questions": 1},
            idempotency_key="exam_submitted:exam-tx-2",
        )
        await db.rollback()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 0
        exam = await db.get(ExamSession, "exam-tx-2")
        assert exam.status == ExamStatus.active  # grade rolled back too

        # Retry: one grading, one event.
        report = submit_exam(exam, {"q1": "A"})
        await record_learning_event(
            db, user_id="user-tx-1", event_type="exam_submitted",
            source="exam_service", source_reference="exam_session:exam-tx-2",
            occurred_at=exam.submitted_at, entity_type="exam_session",
            entity_id=exam.id, provenance={"score": report.get("score"),
                                           "total_questions": 1},
            idempotency_key="exam_submitted:exam-tx-2",
        )
        await db.commit()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1
        assert (await db.get(ExamSession, "exam-tx-2")).submitted_answers == {"q1": "A"}


# ---------------------------------------------------------------------------
# §9.4 — API-level idempotency + shadow-read resilience
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_api_review_with_header_replays_without_rerun(tx_env, monkeypatch):
    """POST /reviews with Idempotency-Key: first call runs SM-2, retry with the
    same key returns the contract response without re-running it."""
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import func, select

    await _make_deck_and_card(tx_env.factory)

    from app.api.flashcards import require_flashcards_enabled, router
    from app.db.session import get_session
    from app.models.flashcards import FlashcardReview
    from app.models.phase10 import LearningEvent

    api = FastAPI()
    api.include_router(router)  # router already carries prefix /api/v1/flashcards

    async def override_session():
        async with tx_env.factory() as db:
            yield db

    api.dependency_overrides[get_session] = override_session
    api.dependency_overrides[require_flashcards_enabled] = lambda: SimpleNamespace(
        id="user-tx-1", grade_level=12, is_active=True
    )
    try:
        headers = {"Idempotency-Key": f"api-{uuid.uuid4()}"}
        async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client:
            first = await client.post("/api/v1/flashcards/1/review", json={"rating": 3}, headers=headers)
            assert first.status_code == 200, first.text
            assert set(first.json()) == {"card_id", "review"}
            second = await client.post("/api/v1/flashcards/1/review", json={"rating": 3}, headers=headers)
            assert second.status_code == 200
            assert second.json()["review"]["review_count"] == first.json()["review"]["review_count"]
        async with tx_env.factory() as db:
            review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
            assert review.review_count == 1  # exactly one SM-2 execution
            assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 1
    finally:
        api.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_shadow_read_failure_never_breaks_chat_api(tx_env, monkeypatch):
    """A shadow-read crash is logged and swallowed: the chat API still serves
    the JSON messages (ADR §5.6 resilience)."""
    from app.api.tutor import _chat_messages_response
    from app.services import chat_normalization

    from app.models.chat import ChatSession

    messages = [
        {"id": "m1", "role": "user", "content": "سلام", "sources": None, "attachment": None},
    ]
    chat = ChatSession(
        id="sess-shadow", book_id=1, user_id="user-tx-1", grade_number=12,
        major_code="math_physics", mode="tutor", title="سایه", messages=messages,
    )

    async def broken_read(db, chat_obj, *, read_mode):
        raise RuntimeError("simulated shadow failure")

    monkeypatch.setattr(chat_normalization, "read_session_messages", broken_read)
    # The tutor module imported the function by name; patch there too.
    import app.api.tutor as tutor_module

    monkeypatch.setattr(tutor_module, "read_session_messages", broken_read)
    from app.core.config import get_settings

    monkeypatch.setattr(tutor_module, "get_settings",
                        lambda: SimpleNamespace(chat_message_read_mode="dual"))
    get_settings.cache_clear()
    try:
        async with tx_env.factory() as db:
            db.add(chat)
            await db.commit()
            result = await _chat_messages_response(db, chat)
            assert result == messages  # JSON served despite the shadow failure
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Final Amendment §2 — real study concurrency (two connections, SQLite)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concurrent_study_answers_single_sm2_and_event(tx_env):
    """REAL concurrency, no mocks: request A runs the full answer flow on its
    own connection WITHOUT committing (its event claim holds SQLite's write
    lock); request B, on a second connection, passes the stale guard read and
    then PARKS on its claim insert. A commits while B is parked; B's claim
    resolves to a conflict, B re-reads the committed winner state and returns
    the duplicate contract response. Exactly one SM-2 change and one event.
    """
    import asyncio

    from sqlalchemy import func, select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    async with tx_env.factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="هم‌زمانی", source_type="manual"))
        await db.flush()
        db.add(Flashcard(id=1, deck_id=1, front_md="پرسش", back_md="پاسخ",
                         citations_json=[], tags_json=[]))
        await db.flush()
        db.add(FlashcardStudySession(
            id=601, user_id="user-tx-1", deck_id=1, card_order_json=[1],
            position=0, status="active",
        ))
        await db.commit()

    user = SimpleNamespace(id="user-tx-1")

    # A: full flow, deliberately NOT committed.
    async with tx_env.factory() as db_a:
        study_a = await db_a.get(FlashcardStudySession, 601)
        card_a = await db_a.get(Flashcard, 1)
        await fs.answer_study_card(db_a, user, study_a, card_a, got=True)
        # A now holds the write lock (claim insert + SM-2 + results flushed).

        async def request_b():
            async with tx_env.factory() as db_b:
                study_b = await db_b.get(FlashcardStudySession, 601)
                card_b = await db_b.get(Flashcard, 1)
                return await fs.answer_study_card(db_b, user, study_b, card_b, got=True)

        task_b = asyncio.create_task(request_b())
        await asyncio.sleep(0.15)  # let B reach the parked claim insert
        await db_a.commit()        # release the lock: B's claim resolves now

        outcome_b = await asyncio.wait_for(task_b, timeout=10)
        assert outcome_b["already_recorded"] is True
        assert outcome_b["result"] == "got"

    async with tx_env.factory() as db:
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review.review_count == 1          # SM-2 executed exactly once
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1                  # exactly one ledger event
        assert events[0].idempotency_key == "study_answer:601:1"
        study = await db.get(FlashcardStudySession, 601)
        assert study.results_json == {"1": "got"}  # answer recorded once
        assert (await db.scalar(select(func.count()).select_from(FlashcardReview))) == 1


@pytest.mark.asyncio
async def test_study_failure_after_claim_rolls_back_and_retry_succeeds(tx_env):
    """A failure AFTER the claim discards claim + SM-2 + results together
    (nothing persists); the retry then performs the action once — one event."""
    from sqlalchemy import func, select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    async with tx_env.factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="شکست", source_type="manual"))
        await db.flush()
        db.add(Flashcard(id=1, deck_id=1, front_md="پرسش", back_md="پاسخ",
                         citations_json=[], tags_json=[]))
        await db.flush()
        db.add(FlashcardStudySession(
            id=602, user_id="user-tx-1", deck_id=1, card_order_json=[1],
            position=0, status="active",
        ))
        await db.commit()

    user = SimpleNamespace(id="user-tx-1")
    async with tx_env.factory() as db:
        study = await db.get(FlashcardStudySession, 602)
        card = await db.get(Flashcard, 1)

        async def broken_apply(*args, **kwargs):
            raise RuntimeError("simulated SM-2 failure")

        original = fs.apply_review
        fs.apply_review = broken_apply
        try:
            with pytest.raises(RuntimeError):
                await fs.answer_study_card(db, user, study, card, got=True)
        finally:
            fs.apply_review = original
        await db.rollback()
        assert (await db.scalar(select(func.count()).select_from(LearningEvent))) == 0
        assert (await db.scalar(select(func.count()).select_from(FlashcardReview))) == 0

        # Retry: reload (rollback expired the objects), then succeed once.
        study = await db.get(FlashcardStudySession, 602)
        card = await db.get(Flashcard, 1)
        outcome = await fs.answer_study_card(db, user, study, card, got=True)
        await db.commit()
        assert outcome["already_recorded"] is False
        review = await db.scalar(select(FlashcardReview).where(FlashcardReview.card_id == 1))
        assert review.review_count == 1
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 1
        assert events[0].idempotency_key == "study_answer:602:1"
        assert (await db.get(FlashcardStudySession, 602)).results_json == {"1": "got"}


# ---------------------------------------------------------------------------
# Phase 10-B — concurrent DIFFERENT-card answers must not clobber results_json
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concurrent_different_cards_both_results_survive(tx_env):
    """REAL concurrency, two connections: A answers card 1 uncommitted (holds
    SQLite's write lock from its claim insert); B answers card 2 — its claim
    PARKS until A commits. B's claim then SUCCEEDS (different key), and the
    post-claim re-read must merge B's entry with A's committed one. Both
    results survive, each card runs SM-2 exactly once, two distinct events.
    """
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    async with tx_env.factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="کارت‌های متفاوت", source_type="manual"))
        await db.flush()
        db.add_all([
            Flashcard(id=1, deck_id=1, front_md="پرسش ۱", back_md="پاسخ ۱", citations_json=[], tags_json=[]),
            Flashcard(id=2, deck_id=1, front_md="پرسش ۲", back_md="پاسخ ۲", citations_json=[], tags_json=[]),
        ])
        await db.flush()
        db.add(FlashcardStudySession(
            id=701, user_id="user-tx-1", deck_id=1, card_order_json=[1, 2],
            position=0, status="active",
        ))
        await db.commit()

    user = SimpleNamespace(id="user-tx-1")

    async with tx_env.factory() as db_a:
        study_a = await db_a.get(FlashcardStudySession, 701)
        card_a = await db_a.get(Flashcard, 1)
        await fs.answer_study_card(db_a, user, study_a, card_a, got=True)
        # A holds the write lock (claim insert + SM-2 + results flushed).

        async def request_b():
            async with tx_env.factory() as db_b:
                study_b = await db_b.get(FlashcardStudySession, 701)
                card_b = await db_b.get(Flashcard, 2)
                outcome = await fs.answer_study_card(db_b, user, study_b, card_b, got=False)
                await db_b.commit()  # the real endpoint commits; mirror that
                return outcome

        task_b = asyncio.create_task(request_b())
        await asyncio.sleep(0.15)  # B reaches the parked claim insert
        await db_a.commit()        # A commits; B's claim resolves afterwards

        outcome_b = await asyncio.wait_for(task_b, timeout=10)
        assert outcome_b["already_recorded"] is False
        assert outcome_b["result"] == "missed"

    async with tx_env.factory() as db:
        study = await db.get(FlashcardStudySession, 701)
        # BOTH entries survive — no Last-Writer-Wins clobber.
        assert study.results_json == {"1": "got", "2": "missed"}
        reviews = (await db.scalars(
            select(FlashcardReview).order_by(FlashcardReview.card_id)
        )).all()
        assert [r.review_count for r in reviews] == [1, 1]  # SM-2 once per card
        events = (await db.scalars(
            select(LearningEvent).order_by(LearningEvent.idempotency_key)
        )).all()
        assert sorted(e.idempotency_key for e in events) == [
            "study_answer:701:1", "study_answer:701:2"
        ]
        assert study.status == "completed"  # all cards answered → run completes


@pytest.mark.asyncio
async def test_three_concurrent_different_cards_all_results_survive(tx_env):
    """Three concurrent requests on three different cards of one session: all
    three results persist, three distinct events, SM-2 once per card."""
    import asyncio

    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    async with tx_env.factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="سه کارت", source_type="manual"))
        await db.flush()
        db.add_all([
            Flashcard(id=i, deck_id=1, front_md=f"پرسش {i}", back_md=f"پاسخ {i}",
                      citations_json=[], tags_json=[])
            for i in (1, 2, 3)
        ])
        await db.flush()
        db.add(FlashcardStudySession(
            id=702, user_id="user-tx-1", deck_id=1, card_order_json=[1, 2, 3],
            position=0, status="active",
        ))
        await db.commit()

    user = SimpleNamespace(id="user-tx-1")
    got_flags = {1: True, 2: False, 3: True}

    async with tx_env.factory() as db_a:
        study_a = await db_a.get(FlashcardStudySession, 702)
        card_a = await db_a.get(Flashcard, 1)
        await fs.answer_study_card(db_a, user, study_a, card_a, got=True)

        async def answer(card_id: int):
            async with tx_env.factory() as db_x:
                study_x = await db_x.get(FlashcardStudySession, 702)
                card_x = await db_x.get(Flashcard, card_id)
                outcome = await fs.answer_study_card(
                    db_x, user, study_x, card_x, got=got_flags[card_id]
                )
                await db_x.commit()  # the real endpoint commits; mirror that
                return outcome

        tasks = [asyncio.create_task(answer(i)) for i in (2, 3)]
        await asyncio.sleep(0.15)
        await db_a.commit()
        for t in tasks:
            outcome = await asyncio.wait_for(t, timeout=15)
            assert outcome["already_recorded"] is False

    async with tx_env.factory() as db:
        study = await db.get(FlashcardStudySession, 702)
        assert study.results_json == {"1": "got", "2": "missed", "3": "got"}
        reviews = (await db.scalars(
            select(FlashcardReview).order_by(FlashcardReview.card_id)
        )).all()
        assert [r.review_count for r in reviews] == [1, 1, 1]
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 3
        assert sorted(e.idempotency_key for e in events) == [
            "study_answer:702:1", "study_answer:702:2", "study_answer:702:3"
        ]


@pytest.mark.asyncio
async def test_study_position_and_retry_contract_after_merge(tx_env):
    """Sequential contract after the merge change: answering the SECOND card
    first advances position to the first unanswered card, a repeated answer is
    a duplicate (no SM-2 re-run, no second event), and the API response shape
    is unchanged."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from app.services import flashcard_service as fs

    async with tx_env.factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-tx-1", title="قرارداد", source_type="manual"))
        await db.flush()
        db.add_all([
            Flashcard(id=1, deck_id=1, front_md="پرسش ۱", back_md="پاسخ ۱", citations_json=[], tags_json=[]),
            Flashcard(id=2, deck_id=1, front_md="پرسش ۲", back_md="پاسخ ۲", citations_json=[], tags_json=[]),
        ])
        await db.flush()
        db.add(FlashcardStudySession(
            id=703, user_id="user-tx-1", deck_id=1, card_order_json=[1, 2],
            position=0, status="active",
        ))
        await db.commit()

        user = SimpleNamespace(id="user-tx-1")
        study = await db.get(FlashcardStudySession, 703)
        card2 = await db.get(Flashcard, 2)
        first = await fs.answer_study_card(db, user, study, card2, got=False)
        assert set(first) == {"result", "already_recorded", "review"}
        assert first["result"] == "missed" and first["already_recorded"] is False
        # next unanswered card is card 1 (index 0)
        assert (await db.get(FlashcardStudySession, 703)).position == 0
        await db.commit()

        card1 = await db.get(Flashcard, 1)
        second = await fs.answer_study_card(db, user, study, card1, got=True)
        assert second["result"] == "got"
        await db.commit()

        # Retry after success: duplicate contract, SM-2 and event untouched.
        again = await fs.answer_study_card(db, user, study, card1, got=True)
        assert again["already_recorded"] is True and again["result"] == "got"
        await db.commit()

        study = await db.get(FlashcardStudySession, 703)
        assert study.results_json == {"1": "got", "2": "missed"}
        assert study.status == "completed"
        assert (await db.scalar(select(LearningEvent.idempotency_key))) is not None
        events = (await db.scalars(select(LearningEvent))).all()
        assert len(events) == 2
        reviews = (await db.scalars(
            select(FlashcardReview).order_by(FlashcardReview.card_id)
        )).all()
        assert [r.review_count for r in reviews] == [1, 1]
