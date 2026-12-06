"""Phase 5 mistake bank: automatic capture of wrong/skipped exam questions.

Lifecycle: `unresolved` -> (one correct practice answer) `practiced` -> (two
consecutive correct answers) `mastered`. A wrong practice answer resets to
`unresolved`. Practice never reveals the answer key before the student answers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.exam import ExamSession
from app.models.flashcards import FlashcardDeck
from app.models.phase5 import MISTAKE_STATUSES, MistakeBankItem
from app.services import flashcard_service as fs
from app.services import mastery_service
from app.services.learning_events import record_learning_event

MISTAKE_DECK_TITLE = "اشتباهات من"
CHOICE_KEYS = ("A", "B", "C", "D")
ERROR_TAGS = ("wrong", "skipped")


def _apply_scope_filters(
    stmt,
    *,
    book_id: int | None,
    chapter_number: int | None,
    error_tag: str | None,
):
    """Shared optional scope filters for list and practice-set (backward compatible: all optional)."""
    if book_id is not None:
        stmt = stmt.where(MistakeBankItem.book_id == book_id)
    if chapter_number is not None:
        stmt = stmt.where(MistakeBankItem.chapter_number == chapter_number)
    if error_tag:
        stmt = stmt.where(MistakeBankItem.error_tag == error_tag)
    return stmt


def build_mistake_rows(
    *, user_id: str, exam: ExamSession, report: dict[str, Any], skip_question_ids: set[str]
) -> list[MistakeBankItem]:
    """Build (unsaved) rows for each wrong or skipped answer, skipping known questions."""
    questions = {q["id"]: q for q in (exam.questions or [])}
    created: list[MistakeBankItem] = []
    for item in report.get("by_question", []) or []:
        if item.get("correct"):
            continue
        question = questions.get(item.get("id"))
        if question is None or str(question["id"]) in skip_question_ids:
            continue
        source = dict(question.get("source") or {})
        q_type = str(question.get("question_type") or "mcq")
        answer = item.get("answer")
        is_mcq = q_type == "mcq"
        if is_mcq:
            error_tag = "skipped" if answer not in CHOICE_KEYS else "wrong"
            raw_correct = str(question.get("correct_option") or "A")
            correct_char = raw_correct if raw_correct in CHOICE_KEYS else "A"
            student_char = answer if answer in CHOICE_KEYS else None
            choices_payload = dict(question.get("choices") or {})
        else:
            is_unanswered = bool(item.get("unanswered")) or answer is None or answer == "" or answer == [] or answer == {}
            error_tag = "skipped" if is_unanswered else "wrong"
            correct_char = "-"
            student_char = None
            choices_payload = dict(question.get("choices") or {})
            source = {
                **source,
                "question_type": q_type,
                "expected_summary": str(item.get("correct_option") or "")[:300],
            }
        row = MistakeBankItem(
            user_id=user_id,
            exam_id=exam.id,
            question_id=str(question["id"])[:32],
            book_id=exam.book_id,
            chapter_number=source.get("chapter_number"),
            chapter_title=source.get("chapter_title"),
            printed_page_number=source.get("printed_page_number"),
            topic_tag=str(source.get("chapter_title") or "عمومی")[:255],
            error_tag=error_tag,
            prompt=str(question.get("prompt") or ""),
            choices_json=choices_payload,
            correct_option=correct_char,
            student_answer=student_char,
            explanation=str(question.get("explanation") or item.get("feedback_fa") or ""),
            source_json=source,
            status="unresolved",
            correct_streak=0,
            attempts=0,
        )
        created.append(row)
    return created


async def record_exam_mistakes(
    session: AsyncSession, *, user_id: str, exam: ExamSession, report: dict[str, Any]
) -> int:
    """Insert missing mistake rows for this exam; existing rows are left untouched.

    Phase 12 (ADR §4.2): each newly created row also claims one idempotent
    ``mistake_created`` ledger event in the SAME transaction (plain DML via
    ``record_learning_event`` — the caller's commit/rollback covers both). The
    key is the persisted mistake PK (``mistake_created:{user}:{id}``), so a
    regraded exam (rows already exist ⇒ skipped) can never emit a second
    creation event, and a rolled-back attempt leaves no event behind.
    """
    existing = set(
        (
            await session.scalars(
                select(MistakeBankItem.question_id).where(
                    MistakeBankItem.user_id == user_id, MistakeBankItem.exam_id == exam.id
                )
            )
        ).all()
    )
    rows = build_mistake_rows(user_id=user_id, exam=exam, report=report, skip_question_ids=existing)
    for row in rows:
        session.add(row)
    await session.flush()
    for row in rows:
        await record_learning_event(
            session,
            user_id=row.user_id,
            event_type="mistake_created",
            source="mistake_bank_service",
            source_reference=f"mistake:{row.id}",
            occurred_at=datetime.now(timezone.utc),
            entity_type="mistake",
            entity_id=str(row.id),
            # Minimal, event-specific: stable references only — never the prompt,
            # choices, answer key or explanation (Phase 12 §6).
            provenance={
                "exam_id": row.exam_id,
                "question_id": row.question_id,
                "book_id": row.book_id,
                "chapter_number": row.chapter_number,
                "error_tag": row.error_tag,
            },
            idempotency_key=f"mistake_created:{row.user_id}:{row.id}",
        )
    return len(rows)


def serialize_item(item: MistakeBankItem, *, reveal_answer: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": item.id,
        "exam_id": item.exam_id,
        "question_id": item.question_id,
        "book_id": item.book_id,
        "chapter_number": item.chapter_number,
        "chapter_title": item.chapter_title,
        "printed_page_number": item.printed_page_number,
        "topic_tag": item.topic_tag,
        "error_tag": item.error_tag,
        "prompt": item.prompt,
        "choices": dict(item.choices_json or {}),
        "status": item.status,
        "correct_streak": item.correct_streak,
        "attempts": item.attempts,
        "flashcard_card_id": item.flashcard_card_id,
        "citation": _citation_text(item),
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }
    if reveal_answer:
        payload["correct_option"] = item.correct_option
        payload["student_answer"] = item.student_answer
        payload["explanation"] = item.explanation
    return payload


def _citation_text(item: MistakeBankItem) -> str:
    chapter = item.chapter_title or (f"فصل {item.chapter_number}" if item.chapter_number else "فصل نامشخص")
    page = f"صفحه چاپی {item.printed_page_number}" if item.printed_page_number is not None else "صفحه نامشخص"
    return f"{chapter}، {page}"


async def _owned(session: AsyncSession, user: User, item_id: int) -> MistakeBankItem:
    item = await session.get(MistakeBankItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="مورد بانک اشتباهات یافت نشد.")
    return item


async def list_items(
    session: AsyncSession,
    user: User,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    book_id: int | None = None,
    chapter_number: int | None = None,
    error_tag: str | None = None,
) -> dict[str, Any]:
    if status is not None and status not in MISTAKE_STATUSES:
        raise HTTPException(status_code=422, detail="وضعیت نامعتبر است.")
    if error_tag is not None and error_tag not in ERROR_TAGS:
        raise HTTPException(status_code=422, detail="نوع خطا نامعتبر است.")
    scope = dict(book_id=book_id, chapter_number=chapter_number, error_tag=error_tag)
    stmt = _apply_scope_filters(
        select(MistakeBankItem).where(MistakeBankItem.user_id == user.id), **scope
    )
    count_stmt = _apply_scope_filters(
        select(func.count()).select_from(MistakeBankItem).where(MistakeBankItem.user_id == user.id),
        **scope,
    )
    if status:
        stmt = stmt.where(MistakeBankItem.status == status)
        count_stmt = count_stmt.where(MistakeBankItem.status == status)
    rows = (
        await session.scalars(
            stmt.order_by(MistakeBankItem.created_at.desc(), MistakeBankItem.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    # Per-status counts stay scoped to the same book/chapter/error-tag filter, so the
    # status chips stay meaningful inside a filtered view.
    counts = {
        key: int(
            await session.scalar(
                _apply_scope_filters(
                    select(func.count()).select_from(MistakeBankItem).where(
                        MistakeBankItem.user_id == user.id, MistakeBankItem.status == key
                    ),
                    **scope,
                )
            )
            or 0
        )
        for key in MISTAKE_STATUSES
    }
    return {
        "total": int(await session.scalar(count_stmt) or 0),
        "counts": counts,
        "items": [serialize_item(row) for row in rows],
    }


async def practice_set(
    session: AsyncSession,
    user: User,
    *,
    limit: int = 5,
    book_id: int | None = None,
    chapter_number: int | None = None,
    error_tag: str | None = None,
) -> dict[str, Any]:
    """Unresolved items first, then practiced ones. Answer keys are not included."""
    if error_tag is not None and error_tag not in ERROR_TAGS:
        raise HTTPException(status_code=422, detail="نوع خطا نامعتبر است.")
    stmt = _apply_scope_filters(
        select(MistakeBankItem)
        .where(MistakeBankItem.user_id == user.id, MistakeBankItem.status != "mastered"),
        book_id=book_id,
        chapter_number=chapter_number,
        error_tag=error_tag,
    )
    rows = (
        await session.scalars(
            stmt.order_by(
                (MistakeBankItem.status == "practiced").asc(),
                MistakeBankItem.created_at.asc(),
                MistakeBankItem.id.asc(),
            )
            .limit(limit)
        )
    ).all()
    return {"items": [serialize_item(row) for row in rows]}


async def _begin_practice_attempt(
    session: AsyncSession, user: User, item: MistakeBankItem
) -> MistakeBankItem:
    """Serialize on the authoritative row and ALLOCATE the next attempt number.

    Phase 12-A: two independent POSTs must never read the same stale
    ``attempts`` counter and collapse into one attempt. Ownership and choice
    validation are done by the caller BEFORE the lock (§3 order 1-2); this
    helper performs steps 3-5: lock → read latest committed attempts, status
    and streak → allocate.

    - PostgreSQL: the authoritative row is locked with ``SELECT ... FOR
      UPDATE`` (the project's existing serialization convention, mirroring
      ``flashcard_service``) + ``populate_existing`` so the identity-map
      object reflects the LATEST committed version; concurrent writers block
      until this transaction commits or rolls back, then read the fresh state.
    - SQLite: ``FOR UPDATE`` has no row-lock semantics, so allocation is a
      single atomic ``UPDATE ... SET attempts = attempts + 1 ... RETURNING``
      (supported by SQLite >= 3.35 / SQLAlchemy 2.0 — the bundled 3.53 driver)
      which serializes concurrent answers via the engine's write lock and
      returns the newly allocated attempt together with the current persisted
      status/streak; the identity-map object is re-synced from the returned
      row so the later flush cannot write back stale attributes. ``database
      is locked`` contention retries from scratch (bounded, rollback between
      tries) per the project's SQLite conventions.

    No nested transaction, no helper-level commit: the caller's transaction
    boundary is preserved and a rollback removes the allocated attempt and
    its events together.
    """
    from sqlalchemy.exc import OperationalError

    if session.bind.dialect.name == "postgresql":
        locked = (
            await session.execute(
                select(MistakeBankItem)
                .where(MistakeBankItem.id == item.id)
                .with_for_update()
                .execution_options(populate_existing=True)  # overwrite stale identity-map attrs
            )
        ).scalar_one()
        locked.attempts = int(locked.attempts or 0) + 1
        return locked
    for _retry in range(3):
        try:
            allocated, status, streak = (
                await session.execute(
                    update(MistakeBankItem)
                    .where(MistakeBankItem.id == item.id)
                    .values(attempts=MistakeBankItem.attempts + 1)
                    .returning(
                        MistakeBankItem.attempts,
                        MistakeBankItem.status,
                        MistakeBankItem.correct_streak,
                    )
                )
            ).one()
            item.attempts = allocated
            item.status = status
            item.correct_streak = streak
            return item
        except OperationalError as exc:  # SQLite busy contention (WAL snapshot)
            if "locked" not in str(exc).lower():
                raise
            await session.rollback()
            item = await session.get(MistakeBankItem, item.id)
    raise HTTPException(status_code=503, detail="تراکم هم‌زمانی روی این مورد؛ اندکی بعد دوباره تلاش کنید.")


async def answer_item(session: AsyncSession, user: User, item_id: int, choice: str) -> dict[str, Any]:
    # §3 order: 1. ownership → 2. choice validation → 3-5. lock + allocate.
    item = await _owned(session, user, item_id)
    choice = (choice or "").upper()
    if choice not in CHOICE_KEYS:
        raise HTTPException(status_code=422, detail="گزینه باید A، B، C یا D باشد.")
    item = await _begin_practice_attempt(session, user, item)  # serialized allocation
    # `item` now holds the serialized, freshly-read state and the ALLOCATED
    # attempt number; previous_status is the latest committed status, not a
    # stale snapshot. 6. grading and state transitions:
    previous_status = item.status
    correct = choice == item.correct_option
    item.student_answer = choice
    if correct:
        item.correct_streak = int(item.correct_streak or 0) + 1
        item.status = "mastered" if item.correct_streak >= 2 else "practiced"
    else:
        item.correct_streak = 0
        item.status = "unresolved"
    item.updated_at = datetime.now(timezone.utc)
    # Phase 12 (ADR §4.1/§4.3): idempotent ledger events for the practice answer
    # and — only on the genuine not-mastered → mastered transition — the mistake
    # resolution. Both are plain DML in THIS transaction: a database error while
    # recording prevents the practice answer from committing, and a rollback
    # removes the allocated attempt and the events together. The operation
    # identity is the serialized (item_id, attempts) pair; every independent
    # POST without an Idempotency-Key is a genuine new attempt with a unique,
    # monotonically allocated identity (no retry dedup is claimed).
    await record_learning_event(
        session,
        user_id=user.id,
        event_type="exercise_answered",
        source="mistake_bank_service",
        source_reference=f"mistake:{item.id}",
        occurred_at=item.updated_at,
        entity_type="mistake",
        entity_id=str(item.id),
        # Server-derived deterministic grading result only; never the answer
        # text, the choices, the correct option or the explanation (Phase 12 §6).
        provenance={
            "mistake_item_id": item.id,
            "book_id": item.book_id,
            "chapter_number": item.chapter_number,
            "error_tag": item.error_tag,
            "is_correct": correct,
            "attempts": item.attempts,
        },
        idempotency_key=f"exercise_answered:{user.id}:mistake_item:{item.id}:{item.attempts}",
    )
    if item.status == "mastered" and previous_status != "mastered":
        await record_learning_event(
            session,
            user_id=user.id,
            event_type="mistake_resolved",
            source="mistake_bank_service",
            source_reference=f"mistake:{item.id}",
            occurred_at=item.updated_at,
            entity_type="mistake",
            entity_id=str(item.id),
            provenance={
                "mistake_item_id": item.id,
                "book_id": item.book_id,
                "chapter_number": item.chapter_number,
                "error_tag": item.error_tag,
                "previous_status": previous_status,
                "attempts": item.attempts,
            },
            idempotency_key=f"mistake_resolved:{user.id}:{item.id}:{item.attempts}",
        )
    if item.chapter_number is not None and item.book_id is not None:
        await mastery_service.record_component(
            session,
            user_id=user.id,
            book_id=item.book_id,
            chapter_number=item.chapter_number,
            component="exam",
            correct=1 if correct else 0,
            total=1,
        )
    await session.commit()
    return {
        "correct": correct,
        "correct_option": item.correct_option,
        "explanation": item.explanation,
        "status": item.status,
        "correct_streak": item.correct_streak,
        "item": serialize_item(item),
    }


async def send_to_flashcards(session: AsyncSession, user: User, item_id: int) -> dict[str, Any]:
    """Create one flashcard for the item (idempotent) in the student's mistake deck."""
    item = await _owned(session, user, item_id)
    if item.flashcard_card_id is not None:
        return {"card_id": item.flashcard_card_id, "created": False, "item": serialize_item(item)}
    deck = await session.scalar(
        select(FlashcardDeck).where(
            FlashcardDeck.user_id == user.id,
            FlashcardDeck.title == MISTAKE_DECK_TITLE,
            FlashcardDeck.source_type == "mistake_bank",
        )
    )
    if deck is None:
        deck = await fs.create_deck(session, user, title=MISTAKE_DECK_TITLE, source_type="mistake_bank")
    answer_text = dict(item.choices_json or {}).get(item.correct_option, "")
    citation = dict(item.source_json or {})
    card = await fs.add_manual_card(
        session,
        deck,
        front_md=item.prompt,
        back_md=f"پاسخ درست: {item.correct_option}) {answer_text}\n\n{item.explanation}".strip(),
        hint_md=_citation_text(item),
        tags=[item.topic_tag] if item.topic_tag else [],
        citations=[citation] if citation else [],
    )
    item.flashcard_card_id = card.id
    item.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return {"card_id": card.id, "created": True, "item": serialize_item(item)}
