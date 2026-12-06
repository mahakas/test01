"""Phase 10 Final Acceptance — Study position consistency under concurrency.

Verifies the EXISTING contract of ``FlashcardStudySession.position`` (no new
contract invented): all six mandated concurrent/retry scenarios on SQLite AND
real PostgreSQL, asserting on every run:

1. every concurrent answer survives in ``results_json``;
2. exactly one ledger event per answered card (unique idempotency keys);
3. SM-2 runs exactly once per card (``FlashcardReview.review_count == 1``);
4. ``position`` is a valid index into ``card_order_json`` and equals the
   contract value: next unanswered card scanning forward (wrapping) from the
   just-answered card, or — when everything is answered — ``status="completed"``
   with ``position`` = the index of the just-answered card, clamped;
5. retries/duplicates never touch ``position``/``status`` nor re-run SM-2.

Contract source (extracted, not invented): app/services/flashcard_service.py
``answer_study_card`` lines 976-993, serialize_session, and the answer
endpoint payload in app/api/flashcards.py.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("aiosqlite")


async def _build_fixture(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from app.db.base import Base
    from app.db.seed import seed_curriculum_taxonomy, seed_grades, seed_majors
    from app.models.auth import User
    from app.models.curriculum import Book, Grade, Major

    # Default stays a per-test SQLite file; PHASE10_TEST_DB_URL targets a real
    # PostgreSQL QA database (persistent → wiped to the same clean slate).
    db_url = os.environ.get("PHASE10_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase10_pos.sqlite3'}"
    engine = create_async_engine(db_url, poolclass=NullPool)
    async with engine.begin() as conn:
        if db_url.startswith("postgresql"):
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as db:
        await seed_grades(db)
        await seed_majors(db)
        await seed_curriculum_taxonomy(db)
        await db.flush()
        grade = (await db.scalars(select := __import__("sqlalchemy").select(Grade).order_by(Grade.number))).first()
        major = (await db.scalars(__import__("sqlalchemy").select(Major))).first()
        db.add(Book(id=1, title="فیزیک موقعیت", grade_id=grade.id, major_id=major.id,
                    pdf_file_path="dummy.pdf", total_pdf_pages=2, status="ready",
                    catalog_status="approved"))
        await db.flush()
        db.add(User(id="user-pos-1", phone_number="09120000777",
                    full_name="دانش‌آموز موقعیت", role="student", grade_level=12))
        await db.commit()
    return engine, factory


@pytest.fixture()
def pos_env(tmp_path):
    engine, factory = asyncio.run(_build_fixture(tmp_path))
    yield SimpleNamespace(engine=engine, factory=factory)
    asyncio.run(engine.dispose())


async def _make_session(factory, *, order: list[int], session_id: int = 801,
                        pre_answer: list[int] | None = None) -> None:
    """Create deck + cards 1..max(order) + study session with the given order;
    optionally pre-answer some cards sequentially (committed)."""
    from sqlalchemy import select

    from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardStudySession

    async with factory() as db:
        db.add(FlashcardDeck(id=1, user_id="user-pos-1", title="کار position", source_type="manual"))
        await db.flush()
        db.add_all([
            Flashcard(id=i, deck_id=1, front_md=f"پرسش {i}", back_md=f"پاسخ {i}",
                      citations_json=[], tags_json=[])
            for i in range(1, max(order) + 1)
        ])
        await db.flush()
        db.add(FlashcardStudySession(
            id=session_id, user_id="user-pos-1", deck_id=1,
            card_order_json=order, position=0, status="active",
        ))
        await db.commit()

    if pre_answer:
        from app.services import flashcard_service as fs

        user = SimpleNamespace(id="user-pos-1")
        async with factory() as db:
            study = await db.get(FlashcardStudySession, session_id)
            for card_id in pre_answer:
                card = await db.get(Flashcard, card_id)
                await fs.answer_study_card(db, user, study, card, got=True)
            await db.commit()


async def _concurrent_answers(factory, session_id: int, answers: list[dict]) -> list[dict]:
    """Run the given answers CONCURRENTLY from separate connections, mirroring
    the endpoint (service call + commit). answers: [{card_id, got, hold_first}].

    The first answer's session stays uncommitted (holding SQLite's write lock /
    PG's row lock) until ``hold_first`` resolves; the rest park on their claim.
    """
    from app.models.flashcards import Flashcard, FlashcardStudySession
    from app.services import flashcard_service as fs

    user = SimpleNamespace(id="user-pos-1")
    first, rest = answers[0], answers[1:]

    async with factory() as db_first:
        study = await db_first.get(FlashcardStudySession, session_id)
        card = await db_first.get(Flashcard, first["card_id"])
        first_outcome = await fs.answer_study_card(db_first, user, study, card, got=first["got"])

        async def one(answer: dict):
            async with factory() as db_x:
                study_x = await db_x.get(FlashcardStudySession, session_id)
                card_x = await db_x.get(Flashcard, answer["card_id"])
                outcome = await fs.answer_study_card(db_x, user, study_x, card_x, got=answer["got"])
                await db_x.commit()  # the endpoint commits
                return outcome

        tasks = [asyncio.create_task(one(a)) for a in rest]
        if first.get("hold_first"):
            await asyncio.sleep(0.15)  # rest reach their parked claims
        if isinstance(first.get("hold_first"), asyncio.Event):
            first["hold_first"].set()
        await db_first.commit()
        outcomes = [first_outcome] + [await asyncio.wait_for(t, timeout=20) for t in tasks]
    return outcomes


async def _assert_state(factory, session_id: int, *, answered: dict[int, bool],
                        order: list[int], expect_completed: bool,
                        position_candidates: set[int]) -> dict:
    from sqlalchemy import select

    from app.models.flashcards import FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent

    async with factory() as db:
        study = await db.get(FlashcardStudySession, session_id)
        # 1) every answer survived
        assert study.results_json == {str(cid): ("got" if g else "missed")
                                      for cid, g in answered.items()}
        # 2) exactly one event per answered card, unique keys
        events = (await db.scalars(select(LearningEvent).where(
            LearningEvent.idempotency_key.like(f"study_answer:{session_id}:%")
        ))).all()
        assert sorted(e.idempotency_key for e in events) == sorted(
            f"study_answer:{session_id}:{cid}" for cid in answered
        )
        # 3) SM-2 exactly once per answered card
        reviews = (await db.scalars(select(FlashcardReview).order_by(FlashcardReview.card_id))).all()
        by_card = {r.card_id: r.review_count for r in reviews}
        assert all(by_card.get(cid) == 1 for cid in answered), by_card
        assert set(by_card) == set(answered), by_card
        # 4/5) position + status per the CURRENT contract
        if expect_completed:
            assert study.status == "completed"
            assert study.completed_at is not None
            assert study.position in position_candidates
            assert 0 <= study.position <= len(order) - 1
        else:
            assert study.status == "active"
            assert study.position in position_candidates  # exact expected index(es)
            assert study.card_order_json[study.position] not in answered  # unanswered card
        return {"position": study.position, "status": study.status,
                "results": dict(study.results_json)}


# ---------------------------------------------------------------------------
# S1 — concurrent answers to card 1 and card 2 (card 3 stays unanswered)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s1_concurrent_cards_1_and_2_position_next_unanswered(pos_env):
    from app.models.flashcards import Flashcard

    await _make_session(pos_env.factory, order=[1, 2, 3])
    outcomes = await _concurrent_answers(
        pos_env.factory, 801,
        [{"card_id": 1, "got": True}, {"card_id": 2, "got": False}],
    )
    assert [o["already_recorded"] for o in outcomes] == [False, False]
    assert [set(o) for o in outcomes] == [
        {"result", "already_recorded", "review"}] * 2  # API contract unchanged
    # both writers scan from their own card over the merged state {1,2}:
    # from idx0 → 2; from idx1 → 2 → deterministic contract value.
    await _assert_state(pos_env.factory, 801, answered={1: True, 2: False},
                        order=[1, 2, 3], expect_completed=False,
                        position_candidates={2})


# ---------------------------------------------------------------------------
# S2 — concurrent answers to card 1 and card 3 (card 2 stays unanswered)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s2_concurrent_cards_1_and_3_wraps_to_unanswered(pos_env):
    await _make_session(pos_env.factory, order=[1, 2, 3])
    outcomes = await _concurrent_answers(
        pos_env.factory, 801,
        [{"card_id": 1, "got": True}, {"card_id": 3, "got": True}],
    )
    assert [o["already_recorded"] for o in outcomes] == [False, False]
    # scan from idx0 → 1 (card 2 unanswered); scan from idx2 → wraps → 1. Both agree.
    await _assert_state(pos_env.factory, 801, answered={1: True, 3: True},
                        order=[1, 2, 3], expect_completed=False,
                        position_candidates={1})


# ---------------------------------------------------------------------------
# S3 — three concurrent answers (cards 1,2,3) → completed
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s3_three_concurrent_cards_all_answered_completed(pos_env):
    await _make_session(pos_env.factory, order=[1, 2, 3])
    outcomes = await _concurrent_answers(
        pos_env.factory, 801,
        [{"card_id": 1, "got": True}, {"card_id": 2, "got": False}, {"card_id": 3, "got": True}],
    )
    assert [o["already_recorded"] for o in outcomes] == [False, False, False]
    # completed: position = the index of the LAST writer's just-answered card,
    # clamped — every writer's value is contract-valid.
    await _assert_state(pos_env.factory, 801, answered={1: True, 2: False, 3: True},
                        order=[1, 2, 3], expect_completed=True,
                        position_candidates={0, 1, 2})


# ---------------------------------------------------------------------------
# S4 — concurrent answers to the LAST card and another card → completed
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s4_concurrent_last_card_and_first_card_completed(pos_env):
    from app.models.flashcards import Flashcard

    await _make_session(pos_env.factory, order=[1, 2, 3], pre_answer=[2])
    outcomes = await _concurrent_answers(
        pos_env.factory, 801,
        [{"card_id": 3, "got": False}, {"card_id": 1, "got": True}],
    )
    assert [o["already_recorded"] for o in outcomes] == [False, False]
    # after this every card is answered → completed; position = last writer's
    # card index (0 for card 1, 2 for card 3) — both contract-valid.
    state = await _assert_state(pos_env.factory, 801, answered={1: True, 2: True, 3: False},
                                order=[1, 2, 3], expect_completed=True,
                                position_candidates={0, 2})
    assert state["results"] == {"1": "got", "2": "got", "3": "missed"}


# ---------------------------------------------------------------------------
# S5 — retry AFTER successful completion
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s5_retry_after_completion_changes_nothing(pos_env):
    from app.models.flashcards import Flashcard, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from sqlalchemy import select

    from app.services import flashcard_service as fs

    await _make_session(pos_env.factory, order=[1, 2], pre_answer=[1, 2])
    async with pos_env.factory() as db:
        study = await db.get(FlashcardStudySession, 801)
        assert study.status == "completed" and study.position == 1
        before = (await db.scalars(select(LearningEvent))).all()
        reviews = (await db.scalars(select(FlashcardReview))).all()
        before_counts = {r.card_id: r.review_count for r in reviews}

        user = SimpleNamespace(id="user-pos-1")
        card = await db.get(Flashcard, 1)
        outcome = await fs.answer_study_card(db, user, study, card, got=True)
        await db.commit()

        assert outcome["already_recorded"] is True and outcome["result"] == "got"
        assert set(outcome) == {"result", "already_recorded", "review"}
        study = await db.get(FlashcardStudySession, 801)
        assert study.status == "completed" and study.position == 1  # unchanged
        after = (await db.scalars(select(LearningEvent))).all()
        assert len(after) == len(before) == 2
        reviews = (await db.scalars(select(FlashcardReview))).all()
        assert {r.card_id: r.review_count for r in reviews} == before_counts


# ---------------------------------------------------------------------------
# S6 — duplicate answer for an already-answered card (mid-session)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s6_duplicate_answer_mid_session_is_noop_on_position(pos_env):
    from app.models.flashcards import Flashcard, FlashcardReview, FlashcardStudySession
    from app.models.phase10 import LearningEvent
    from sqlalchemy import select

    from app.services import flashcard_service as fs

    await _make_session(pos_env.factory, order=[1, 2, 3], pre_answer=[1])
    async with pos_env.factory() as db:
        study = await db.get(FlashcardStudySession, 801)
        assert study.position == 1  # next unanswered after card 1
        before_events = (await db.scalars(select(LearningEvent))).all()

        user = SimpleNamespace(id="user-pos-1")
        card = await db.get(Flashcard, 1)
        outcome = await fs.answer_study_card(db, user, study, card, got=False)
        await db.commit()

        assert outcome["already_recorded"] is True and outcome["result"] == "got"
        study = await db.get(FlashcardStudySession, 801)
        assert study.position == 1 and study.status == "active"  # untouched
        assert study.results_json == {"1": "got"}
        assert len((await db.scalars(select(LearningEvent))).all()) == len(before_events) == 1
        reviews = (await db.scalars(select(FlashcardReview))).all()
        assert [r.review_count for r in reviews] == [1]  # SM-2 not re-run


# ---------------------------------------------------------------------------
# S1-reversed — same scenario, mirrored request order (regression for orders)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s1_reversed_order_same_contract_position(pos_env):
    await _make_session(pos_env.factory, order=[1, 2, 3])
    outcomes = await _concurrent_answers(
        pos_env.factory, 801,
        [{"card_id": 2, "got": False}, {"card_id": 1, "got": True}],
    )
    assert [o["already_recorded"] for o in outcomes] == [False, False]
    await _assert_state(pos_env.factory, 801, answered={1: True, 2: False},
                        order=[1, 2, 3], expect_completed=False,
                        position_candidates={2})
