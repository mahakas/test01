"""Phase 9 (T9.4): Admin Exams, Question Bank, Rubrics & Learning Sciences API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.db.session import get_session
from app.models.curriculum import Book
from app.models.exam import ExamSession, ExamStatus
from app.models.flashcards import FlashcardReview
from app.models.learning_sciences import (
    BLOOM_LEVELS,
    BKT_MASTERY_MODES,
    BktSkillState,
    DIFFICULTY_LEVELS,
    ExamRubric,
    QUESTION_BANK_STATUSES,
    QUESTION_TYPES,
    QuestionBankItem,
    RUBRIC_STRICTNESS_LEVELS,
    SCHEDULER_ALGOS,
)
from app.services import bkt as bkt_service
from app.services import flashcard_service
from app.services.admin_action_log import log_admin_action
from app.services.admin_user_service import actor_for_request
from app.services.exam_grader import (
    ensure_default_rubrics_seeded,
    grade_free_response_async,
    serialize_rubric,
)
from app.services.exam_service import (
    exam_summary,
    serialize_bank_item,
    validate_and_normalize_bank_question,
)
from app.services.learning_config_service import (
    get_learning_science_config,
    update_learning_science_config,
)

router = APIRouter(
    prefix="/api/v1/admin/exams",
    tags=["admin-exams"],
    dependencies=[Depends(_admin.require_admin)],
)


class RubricCriterionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion: str = Field(min_length=1, max_length=200)
    max_points: float = Field(gt=0.0, le=20.0)
    weight: float | None = Field(default=None, ge=0.0, le=1.0)
    expected_keywords: list[str] = Field(default_factory=list, max_length=30)
    description_fa: str = Field(default="", max_length=500)


class RubricUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    question_type: Literal["mcq", "short_answer", "essay", "fill_blank", "matching"] = "essay"
    book_id: int | None = Field(default=None, gt=0)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    subject_key: str | None = Field(default=None, max_length=120)
    max_points: float = Field(default=2.0, gt=0.0, le=20.0)
    criteria: list[RubricCriterionBody] = Field(min_length=1, max_length=12)
    grading_notes_fa: str = Field(default="", max_length=1500)
    strictness: Literal["lenient", "standard", "strict"] = "standard"
    is_default: bool = False


class QuestionBankCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    book_id: int = Field(gt=0)
    chapter_number: int | None = Field(default=None, ge=1, le=100)
    chapter_title: str | None = Field(default=None, max_length=255)
    printed_page_number: int | None = Field(default=None, ge=1, le=2000)
    pdf_page_index: int | None = Field(default=None, ge=1, le=2000)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    question_type: Literal["mcq", "short_answer", "essay", "fill_blank", "matching"] = "mcq"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    bloom_level: Literal["remember", "understand", "apply", "analyze", "evaluate", "create"] = "understand"
    points: float = Field(default=1.0, gt=0.0, le=20.0)
    prompt_md: str = Field(min_length=1, max_length=4000)
    payload: dict[str, Any] = Field(default_factory=dict)
    answer_key: dict[str, Any] = Field(default_factory=dict)
    explanation_md: str = Field(default="", max_length=4000)
    rubric_id: str | None = Field(default=None, max_length=36)
    tags: list[str] = Field(default_factory=list, max_length=20)
    source: dict[str, Any] = Field(default_factory=dict)
    status: Literal["draft", "approved", "archived"] = "approved"


class QuestionBankUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter_number: int | None = Field(default=None, ge=1, le=100)
    chapter_title: str | None = Field(default=None, max_length=255)
    printed_page_number: int | None = Field(default=None, ge=1, le=2000)
    pdf_page_index: int | None = Field(default=None, ge=1, le=2000)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    question_type: Literal["mcq", "short_answer", "essay", "fill_blank", "matching"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    bloom_level: Literal["remember", "understand", "apply", "analyze", "evaluate", "create"] | None = None
    points: float | None = Field(default=None, gt=0.0, le=20.0)
    prompt_md: str | None = Field(default=None, min_length=1, max_length=4000)
    payload: dict[str, Any] | None = None
    answer_key: dict[str, Any] | None = None
    explanation_md: str | None = Field(default=None, max_length=4000)
    rubric_id: str | None = Field(default=None, max_length=36)
    tags: list[str] | None = Field(default=None, max_length=20)
    source: dict[str, Any] | None = None
    status: Literal["draft", "approved", "archived"] | None = None


class GradePreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_type: Literal["mcq", "short_answer", "essay", "fill_blank", "matching"] = "essay"
    prompt: str = Field(min_length=1, max_length=3000)
    points: float = Field(default=2.0, gt=0.0, le=20.0)
    model_answer: str = Field(default="", max_length=3000)
    accepted_answers: list[str] = Field(default_factory=list, max_length=20)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    blanks: list[list[str]] = Field(default_factory=list, max_length=20)
    pairs: dict[str, str] = Field(default_factory=dict)
    correct_option: str | None = None
    rubric_id: str | None = None
    strictness: Literal["lenient", "standard", "strict"] = "standard"
    student_answer: Any = None
    use_llm: bool = False


class LearningConfigUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flashcard_scheduler: Literal["sm2", "fsrs"] | None = None
    fsrs_desired_retention: float | None = Field(default=None, ge=0.51, le=0.98)
    fsrs_maximum_interval_days: int | None = Field(default=None, ge=30, le=36500)
    bkt_mastery_mode: Literal["off", "shadow", "blend", "bkt_only"] | None = None
    bkt_blend_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    exam_enable_llm_grader: bool | None = None


class MigrationRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dry_run: bool = False
    book_id: int | None = Field(default=None, gt=0)
    switch_algo_label: bool = True


@router.get("/overview")
async def admin_exams_overview(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await ensure_default_rubrics_seeded(session)

    total_exams = int(await session.scalar(select(func.count(ExamSession.id))) or 0)
    status_rows = (
        await session.execute(select(ExamSession.status, func.count(ExamSession.id)).group_by(ExamSession.status))
    ).all()
    exam_by_status = {
        (s.value if hasattr(s, "value") else str(s)): int(c)
        for s, c in status_rows
    }
    type_rows = (
        await session.execute(
            select(ExamSession.exam_type, func.count(ExamSession.id)).group_by(ExamSession.exam_type)
        )
    ).all()
    exam_by_type = {str(t): int(c) for t, c in type_rows}

    bank_total = int(await session.scalar(select(func.count(QuestionBankItem.id))) or 0)
    bank_by_type_rows = (
        await session.execute(
            select(QuestionBankItem.question_type, func.count(QuestionBankItem.id)).group_by(
                QuestionBankItem.question_type
            )
        )
    ).all()
    bank_by_type = {t: 0 for t in QUESTION_TYPES}
    for qt, cnt in bank_by_type_rows:
        bank_by_type[str(qt)] = int(cnt)

    bank_by_status_rows = (
        await session.execute(
            select(QuestionBankItem.status, func.count(QuestionBankItem.id)).group_by(
                QuestionBankItem.status
            )
        )
    ).all()
    bank_by_status = {s: 0 for s in QUESTION_BANK_STATUSES}
    for st, cnt in bank_by_status_rows:
        bank_by_status[str(st)] = int(cnt)

    rubrics_count = int(await session.scalar(select(func.count(ExamRubric.id))) or 0)

    # FSRS & BKT coverage stats
    total_reviews = int(await session.scalar(select(func.count(FlashcardReview.id))) or 0)
    fsrs_initialized = int(
        await session.scalar(
            select(func.count(FlashcardReview.id)).where(FlashcardReview.fsrs_stability.is_not(None))
        )
        or 0
    )
    bkt_states_count = int(await session.scalar(select(func.count(BktSkillState.id))) or 0)
    bkt_avg_p_know = await session.scalar(select(func.avg(BktSkillState.p_know)))

    cfg = await get_learning_science_config(session)
    await session.commit()

    return {
        "exams": {
            "total": total_exams,
            "by_status": exam_by_status,
            "by_type": exam_by_type,
            "submitted": exam_by_status.get(ExamStatus.submitted.value, 0),
            "active": exam_by_status.get(ExamStatus.active.value, 0),
        },
        "question_bank": {
            "total": bank_total,
            "by_type": bank_by_type,
            "by_status": bank_by_status,
        },
        "rubrics_count": rubrics_count,
        "learning_sciences": {
            "config": cfg.to_dict(),
            "flashcard_reviews_total": total_reviews,
            "flashcard_reviews_fsrs_ready": fsrs_initialized,
            "bkt_skill_states_total": bkt_states_count,
            "bkt_avg_p_know": round(float(bkt_avg_p_know), 4) if bkt_avg_p_know is not None else None,
        },
        "constants": {
            "question_types": list(QUESTION_TYPES),
            "difficulty_levels": list(DIFFICULTY_LEVELS),
            "bloom_levels": list(BLOOM_LEVELS),
            "statuses": list(QUESTION_BANK_STATUSES),
            "rubric_strictness": list(RUBRIC_STRICTNESS_LEVELS),
            "scheduler_algos": list(SCHEDULER_ALGOS),
            "bkt_modes": list(BKT_MASTERY_MODES),
        },
    }


@router.get("/sessions")
async def admin_list_exam_sessions(
    book_id: int | None = Query(default=None, gt=0),
    status: str | None = Query(default=None, max_length=24),
    exam_type: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = (
        select(ExamSession, Book.title)
        .outerjoin(Book, ExamSession.book_id == Book.id)
        .order_by(desc(ExamSession.created_at))
        .limit(limit)
    )
    if book_id is not None:
        stmt = stmt.where(ExamSession.book_id == book_id)
    if status:
        stmt = stmt.where(ExamSession.status == status)
    if exam_type:
        stmt = stmt.where(ExamSession.exam_type == exam_type)
    rows = (await session.execute(stmt)).all()
    items = [
        {**exam_summary(exam, book_title=book_title), "user_id": exam.user_id}
        for exam, book_title in rows
    ]
    return {"total": len(items), "items": items}


@router.get("/questions")
async def admin_list_question_bank(
    book_id: int | None = Query(default=None, gt=0),
    question_type: str | None = Query(default=None, max_length=24),
    difficulty: str | None = Query(default=None, max_length=16),
    status: str | None = Query(default=None, max_length=16),
    chapter_number: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=300),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = select(QuestionBankItem).order_by(desc(QuestionBankItem.created_at)).limit(limit)
    if book_id is not None:
        stmt = stmt.where(QuestionBankItem.book_id == book_id)
    if question_type:
        stmt = stmt.where(QuestionBankItem.question_type == question_type)
    if difficulty:
        stmt = stmt.where(QuestionBankItem.difficulty == difficulty)
    if status:
        stmt = stmt.where(QuestionBankItem.status == status)
    if chapter_number is not None:
        stmt = stmt.where(QuestionBankItem.chapter_number == chapter_number)
    if search and search.strip():
        stmt = stmt.where(QuestionBankItem.prompt_md.ilike(f"%{search.strip()}%"))

    rows = list((await session.scalars(stmt)).all())
    rubric_ids = {r.rubric_id for r in rows if r.rubric_id}
    rubrics: dict[str, ExamRubric] = {}
    if rubric_ids:
        r_rows = list(
            (await session.scalars(select(ExamRubric).where(ExamRubric.id.in_(rubric_ids)))).all()
        )
        rubrics = {r.id: r for r in r_rows}
    return {
        "total": len(rows),
        "items": [
            serialize_bank_item(r, include_answer_key=True, rubric=rubrics.get(r.rubric_id or ""))
            for r in rows
        ],
    }


@router.post("/questions", status_code=201)
async def admin_create_question_bank_item(
    request: Request,
    body: QuestionBankCreateBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    book = await session.get(Book, body.book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب یافت نشد.")
    rubric: ExamRubric | None = None
    if body.rubric_id:
        rubric = await session.get(ExamRubric, body.rubric_id)
        if rubric is None:
            raise HTTPException(status_code=404, detail="روبریک انتخاب‌شده یافت نشد.")
    try:
        clean_payload, clean_key = validate_and_normalize_bank_question(
            question_type=body.question_type,
            prompt_md=body.prompt_md,
            payload=body.payload,
            answer_key=body.answer_key,
            points=body.points,
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    actor = await actor_for_request(request, session)
    src = dict(body.source or {})
    src.setdefault("book_id", book.id)
    src.setdefault("book_title", book.title)
    if body.chapter_number is not None:
        src.setdefault("chapter_number", body.chapter_number)
    if body.chapter_title:
        src.setdefault("chapter_title", body.chapter_title)
    if body.printed_page_number is not None:
        src.setdefault("printed_page_number", body.printed_page_number)
    if body.pdf_page_index is not None:
        src.setdefault("pdf_page_index", body.pdf_page_index)

    item = QuestionBankItem(
        book_id=book.id,
        chapter_number=body.chapter_number,
        chapter_title=body.chapter_title,
        printed_page_number=body.printed_page_number,
        pdf_page_index=body.pdf_page_index,
        grade_number=body.grade_number,
        question_type=body.question_type,
        difficulty=body.difficulty,
        bloom_level=body.bloom_level,
        points=round(float(body.points), 2),
        prompt_md=body.prompt_md.strip(),
        payload_json=clean_payload,
        answer_key_json=clean_key,
        explanation_md=body.explanation_md.strip(),
        rubric_id=body.rubric_id,
        tags_json=[t.strip() for t in body.tags if t.strip()],
        source_json=src,
        status=body.status,
        created_by=actor.label,
    )
    session.add(item)
    await session.flush()
    await log_admin_action(
        session,
        request,
        action="exam.question_bank.create",
        target=f"question_bank:{item.id}",
        payload={"book_id": book.id, "question_type": item.question_type, "status": item.status},
    )
    await session.commit()
    await session.refresh(item)
    return serialize_bank_item(item, include_answer_key=True, rubric=rubric)


@router.put("/questions/{item_id}")
async def admin_update_question_bank_item(
    item_id: str,
    request: Request,
    body: QuestionBankUpdateBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    item = await session.get(QuestionBankItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="سؤال در بانک یافت نشد.")

    next_type = body.question_type or item.question_type
    next_prompt = body.prompt_md if body.prompt_md is not None else item.prompt_md
    next_payload = body.payload if body.payload is not None else dict(item.payload_json or {})
    next_key = body.answer_key if body.answer_key is not None else dict(item.answer_key_json or {})
    next_points = body.points if body.points is not None else float(item.points)

    if any(x is not None for x in (body.question_type, body.prompt_md, body.payload, body.answer_key, body.points)):
        try:
            clean_payload, clean_key = validate_and_normalize_bank_question(
                question_type=next_type,
                prompt_md=next_prompt,
                payload=next_payload,
                answer_key=next_key,
                points=next_points,
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from err
        item.question_type = next_type
        item.prompt_md = next_prompt.strip()
        item.payload_json = clean_payload
        item.answer_key_json = clean_key
        item.points = round(float(next_points), 2)

    if body.chapter_number is not None:
        item.chapter_number = body.chapter_number
    if body.chapter_title is not None:
        item.chapter_title = body.chapter_title
    if body.printed_page_number is not None:
        item.printed_page_number = body.printed_page_number
    if body.pdf_page_index is not None:
        item.pdf_page_index = body.pdf_page_index
    if body.grade_number is not None:
        item.grade_number = body.grade_number
    if body.difficulty is not None:
        item.difficulty = body.difficulty
    if body.bloom_level is not None:
        item.bloom_level = body.bloom_level
    if body.explanation_md is not None:
        item.explanation_md = body.explanation_md.strip()
    if body.rubric_id is not None:
        if body.rubric_id == "":
            item.rubric_id = None
        else:
            if await session.get(ExamRubric, body.rubric_id) is None:
                raise HTTPException(status_code=404, detail="روبریک انتخاب‌شده یافت نشد.")
            item.rubric_id = body.rubric_id
    if body.tags is not None:
        item.tags_json = [t.strip() for t in body.tags if t.strip()]
    if body.source is not None:
        item.source_json = dict(body.source)
    if body.status is not None:
        item.status = body.status

    item.updated_at = datetime.now(timezone.utc)
    await log_admin_action(
        session,
        request,
        action="exam.question_bank.update",
        target=f"question_bank:{item.id}",
        payload=body.model_dump(exclude_none=True),
    )
    await session.commit()
    await session.refresh(item)
    rubric = await session.get(ExamRubric, item.rubric_id) if item.rubric_id else None
    return serialize_bank_item(item, include_answer_key=True, rubric=rubric)


@router.delete("/questions/{item_id}")
async def admin_delete_question_bank_item(
    item_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    item = await session.get(QuestionBankItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="سؤال در بانک یافت نشد.")
    await session.delete(item)
    await log_admin_action(
        session,
        request,
        action="exam.question_bank.delete",
        target=f"question_bank:{item_id}",
        payload={"book_id": item.book_id, "question_type": item.question_type},
    )
    await session.commit()
    return {"deleted": True, "id": item_id}


@router.get("/rubrics")
async def admin_list_rubrics(
    question_type: str | None = Query(default=None, max_length=24),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    await ensure_default_rubrics_seeded(session)
    stmt = select(ExamRubric).order_by(desc(ExamRubric.is_default), desc(ExamRubric.created_at))
    if question_type:
        stmt = stmt.where(ExamRubric.question_type == question_type)
    rows = list((await session.scalars(stmt)).all())
    await session.commit()
    return {"total": len(rows), "items": [serialize_rubric(r) for r in rows]}


@router.post("/rubrics", status_code=201)
async def admin_create_rubric(
    request: Request,
    body: RubricUpsertBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if body.book_id is not None and await session.get(Book, body.book_id) is None:
        raise HTTPException(status_code=404, detail="کتاب یافت نشد.")
    actor = await actor_for_request(request, session)
    criteria_dicts = [c.model_dump() for c in body.criteria]
    row = ExamRubric(
        title=body.title.strip(),
        question_type=body.question_type,
        book_id=body.book_id,
        grade_number=body.grade_number,
        subject_key=body.subject_key,
        max_points=round(float(body.max_points), 2),
        criteria_json=criteria_dicts,
        grading_notes_fa=body.grading_notes_fa.strip(),
        strictness=body.strictness,
        is_default=bool(body.is_default),
        created_by=actor.label,
    )
    session.add(row)
    await session.flush()
    await log_admin_action(
        session,
        request,
        action="exam.rubric.create",
        target=f"exam_rubric:{row.id}",
        payload={"title": row.title, "question_type": row.question_type, "max_points": row.max_points},
    )
    await session.commit()
    await session.refresh(row)
    return serialize_rubric(row)


@router.put("/rubrics/{rubric_id}")
async def admin_update_rubric(
    rubric_id: str,
    request: Request,
    body: RubricUpsertBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(ExamRubric, rubric_id)
    if row is None:
        raise HTTPException(status_code=404, detail="روبریک یافت نشد.")
    row.title = body.title.strip()
    row.question_type = body.question_type
    row.book_id = body.book_id
    row.grade_number = body.grade_number
    row.subject_key = body.subject_key
    row.max_points = round(float(body.max_points), 2)
    row.criteria_json = [c.model_dump() for c in body.criteria]
    row.grading_notes_fa = body.grading_notes_fa.strip()
    row.strictness = body.strictness
    row.is_default = bool(body.is_default)
    row.updated_at = datetime.now(timezone.utc)
    await log_admin_action(
        session,
        request,
        action="exam.rubric.update",
        target=f"exam_rubric:{row.id}",
        payload={"title": row.title, "strictness": row.strictness},
    )
    await session.commit()
    await session.refresh(row)
    return serialize_rubric(row)


@router.delete("/rubrics/{rubric_id}")
async def admin_delete_rubric(
    rubric_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(ExamRubric, rubric_id)
    if row is None:
        raise HTTPException(status_code=404, detail="روبریک یافت نشد.")
    await session.delete(row)
    await log_admin_action(
        session,
        request,
        action="exam.rubric.delete",
        target=f"exam_rubric:{rubric_id}",
        payload={"title": row.title},
    )
    await session.commit()
    return {"deleted": True, "id": rubric_id}


@router.post("/grade-preview")
async def admin_grade_preview(
    body: GradePreviewBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Live sandbox to test rubric grading and the prompt-injection guard."""
    rubric_criteria: list[dict[str, Any]] | None = None
    strictness = body.strictness
    if body.rubric_id:
        rub = await session.get(ExamRubric, body.rubric_id)
        if rub is None:
            raise HTTPException(status_code=404, detail="روبریک انتخاب‌شده یافت نشد.")
        rubric_criteria = list(rub.criteria_json or [])
        strictness = rub.strictness or strictness

    question = {
        "id": "preview",
        "question_type": body.question_type,
        "prompt": body.prompt,
        "points": body.points,
        "model_answer": body.model_answer,
        "accepted_answers": body.accepted_answers,
        "keywords": body.keywords,
        "blanks": body.blanks,
        "pairs": body.pairs,
        "correct_option": body.correct_option or "A",
        "rubric_criteria": rubric_criteria or [],
        "explanation": body.model_answer,
        "source": {},
    }
    result = await grade_free_response_async(
        session,
        question=question,
        raw_answer=body.student_answer,
        use_llm=body.use_llm,
        strictness=strictness,
    )
    return {"result": result}


@router.get("/learning-config")
async def admin_get_learning_config(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    cfg = await get_learning_science_config(session)
    total_reviews = int(await session.scalar(select(func.count(FlashcardReview.id))) or 0)
    fsrs_ready = int(
        await session.scalar(
            select(func.count(FlashcardReview.id)).where(FlashcardReview.fsrs_stability.is_not(None))
        )
        or 0
    )
    bkt_total = int(await session.scalar(select(func.count(BktSkillState.id))) or 0)
    return {
        "config": cfg.to_dict(),
        "stats": {
            "flashcard_reviews_total": total_reviews,
            "flashcard_reviews_fsrs_ready": fsrs_ready,
            "bkt_skill_states_total": bkt_total,
        },
    }


@router.put("/learning-config")
async def admin_update_learning_config(
    request: Request,
    body: LearningConfigUpdateBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        cfg = await update_learning_science_config(
            session,
            flashcard_scheduler=body.flashcard_scheduler,
            fsrs_desired_retention=body.fsrs_desired_retention,
            fsrs_maximum_interval_days=body.fsrs_maximum_interval_days,
            bkt_mastery_mode=body.bkt_mastery_mode,
            bkt_blend_weight=body.bkt_blend_weight,
            exam_enable_llm_grader=body.exam_enable_llm_grader,
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    await log_admin_action(
        session,
        request,
        action="learning_sciences.config_update",
        target="learning_sciences",
        payload=body.model_dump(exclude_none=True),
    )
    await session.commit()
    return {"config": cfg.to_dict()}


@router.post("/learning-config/migrate-fsrs")
async def admin_migrate_fsrs(
    request: Request,
    body: MigrationRequestBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Soft-migrate legacy SM-2 flashcard_reviews rows to FSRS memory parameters."""
    summary = await flashcard_service.migrate_sm2_reviews_to_fsrs(
        session,
        dry_run=body.dry_run,
        switch_algo_label=body.switch_algo_label,
    )
    if not body.dry_run:
        await log_admin_action(
            session,
            request,
            action="learning_sciences.migrate_fsrs",
            target="flashcard_reviews",
            payload=summary,
        )
        await session.commit()
    return summary


@router.post("/learning-config/backfill-bkt")
async def admin_backfill_bkt(
    request: Request,
    body: MigrationRequestBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Populate missing bkt_skill_states rows from mastery_chapter_progress."""
    summary = await bkt_service.backfill_bkt_from_mastery(
        session,
        book_id=body.book_id,
        dry_run=body.dry_run,
    )
    if not body.dry_run:
        await log_admin_action(
            session,
            request,
            action="learning_sciences.backfill_bkt",
            target="bkt_skill_states",
            payload=summary,
        )
        await session.commit()
    return summary
