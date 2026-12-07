"""Multi-type exam creation, timed persistence, answer-key privacy & grading (Phase 9 — T9.3).

Supports 5 question types while remaining 100% backward-compatible with legacy MCQ exams:
- ``mcq``          — 4-option multiple choice (A/B/C/D)
- ``short_answer`` — concise Persian text / numeric answer
- ``essay``        — descriptive rubric-graded free-response answer
- ``fill_blank``   — one or more blanks with per-blank partial credit
- ``matching``     — left-to-right item pairing with deterministic shuffle & partial credit
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import random
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.curriculum import Book, BookPage, Grade, Major, PageStatus
from app.models.exam import ExamSession, ExamStatus
from app.models.learning_sciences import (
    BLOOM_LEVELS,
    DIFFICULTY_LEVELS,
    ExamRubric,
    QUESTION_TYPES,
    QuestionBankItem,
)
from app.services.curriculum_access import student_visible_book_clause
from app.services.exam_grader import (
    grade_free_response_async,
    grade_question_deterministic,
    sanitize_student_text,
)
from app.services.learning_config_service import get_learning_science_config
from app.services.retrieval_service import page_embedding_text, search_textbook

ExamType = Literal["konkoor", "final", "mixed", "descriptive"]
QuestionType = Literal["mcq", "short_answer", "essay", "fill_blank", "matching"]

_PRIVATE_QUESTION_KEYS: frozenset[str] = frozenset(
    {
        "correct_option",
        "explanation",
        "accepted_answers",
        "model_answer",
        "blanks",
        "pairs",
        "answer_key",
        "keywords",
        "expected_keywords",
    }
)


class GeneratedQuestion(BaseModel):
    """Legacy MCQ question schema (preserved for backward compatibility)."""

    prompt: str = Field(min_length=1, max_length=2000)
    choices: dict[str, str]
    correct_option: Literal["A", "B", "C", "D"]
    explanation: str = Field(min_length=1, max_length=3000)
    source_index: int = Field(ge=0)

    @field_validator("choices")
    @classmethod
    def require_four_options(cls, choices: dict[str, str]) -> dict[str, str]:
        if set(choices) != {"A", "B", "C", "D"} or any(not value.strip() for value in choices.values()):
            raise ValueError("each question must have exactly four non-empty options A-D")
        return choices


class GeneratedQuestionSet(BaseModel):
    questions: list[GeneratedQuestion]


class GeneratedMultiQuestion(BaseModel):
    """Flexible generator schema covering all 5 question types."""

    question_type: QuestionType = "mcq"
    prompt: str = Field(min_length=1, max_length=2500)
    points: float = Field(default=1.0, gt=0.0, le=20.0)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    bloom_level: Literal["remember", "understand", "apply", "analyze", "evaluate", "create"] = "understand"
    # MCQ
    choices: dict[str, str] | None = None
    correct_option: Literal["A", "B", "C", "D"] | None = None
    # Short answer / Essay
    accepted_answers: list[str] | None = None
    model_answer: str | None = None
    keywords: list[str] | None = None
    rubric_criteria: list[dict[str, Any]] | None = None
    # Fill blank
    blanks: list[list[str]] | None = None
    # Matching
    left_items: list[dict[str, str]] | None = None
    right_items: list[dict[str, str]] | None = None
    pairs: dict[str, str] | None = None
    # Shared
    explanation: str = Field(default="", max_length=3000)
    source_index: int = Field(ge=0)


class GeneratedMultiQuestionSet(BaseModel):
    questions: list[GeneratedMultiQuestion]


def _source_payload(page: dict[str, Any]) -> dict[str, Any]:
    return {
        "book_id": page.get("book_id"),
        "book_title": page.get("book_title"),
        "chapter_number": page.get("chapter_number"),
        "chapter_title": page.get("chapter_title"),
        "pdf_page_index": page.get("pdf_page_index"),
        "printed_page_number": page.get("printed_page_number"),
    }


def validate_questions(
    generated: dict[str, Any], *, expected_count: int, source_count: int
) -> list[GeneratedQuestion]:
    """Validate legacy MCQ model output and prevent fabricated source indexes."""
    try:
        question_set = GeneratedQuestionSet.model_validate(generated)
    except ValidationError as error:
        raise ValueError("question generator returned invalid structured data") from error
    if len(question_set.questions) != expected_count:
        raise ValueError(
            f"question generator returned {len(question_set.questions)} items; expected {expected_count}"
        )
    if source_count == 0 or any(question.source_index >= source_count for question in question_set.questions):
        raise ValueError("question generator referenced a source that was not provided")
    return question_set.questions


def validate_and_normalize_bank_question(
    *,
    question_type: str,
    prompt_md: str,
    payload: dict[str, Any],
    answer_key: dict[str, Any],
    points: float = 1.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate type-specific public payload and private answer key strictly."""
    if question_type not in QUESTION_TYPES:
        raise ValueError(f"نوع سؤال نامعتبر است: {question_type}")
    if not prompt_md or not prompt_md.strip():
        raise ValueError("متن سؤال نمی‌تواند خالی باشد.")
    if points <= 0 or points > 20:
        raise ValueError("بارم سؤال باید بین ۰ و ۲۰ باشد.")

    pub = dict(payload or {})
    key = dict(answer_key or {})

    if question_type == "mcq":
        choices = pub.get("choices")
        if (
            not isinstance(choices, dict)
            or set(choices.keys()) != {"A", "B", "C", "D"}
            or any(not str(v or "").strip() for v in choices.values())
        ):
            raise ValueError("سؤال چهارگزینه‌ای باید دقیقاً چهار گزینهٔ غیرخالی A, B, C, D داشته باشد.")
        correct_opt = str(key.get("correct_option") or "").strip().upper()
        if correct_opt not in {"A", "B", "C", "D"}:
            raise ValueError("گزینهٔ صحیح باید یکی از A, B, C, D باشد.")
        clean_choices = {k: str(choices[k]).strip() for k in ("A", "B", "C", "D")}
        return {"choices": clean_choices}, {"correct_option": correct_opt}

    if question_type == "short_answer":
        accepted = [str(x).strip() for x in (key.get("accepted_answers") or []) if str(x).strip()]
        model_ans = str(key.get("model_answer") or "").strip()
        if not accepted and not model_ans:
            raise ValueError("سؤال کوتاه‌پاسخ باید حداقل یک پاسخ قابل‌قبول یا پاسخ معیار داشته باشد.")
        if model_ans and model_ans not in accepted:
            accepted.insert(0, model_ans)
        keywords = [str(x).strip() for x in (key.get("keywords") or []) if str(x).strip()]
        hint = str(pub.get("input_hint_fa") or "").strip()
        return (
            {"input_hint_fa": hint} if hint else {},
            {
                "accepted_answers": accepted,
                "model_answer": model_ans or accepted[0],
                "keywords": keywords,
            },
        )

    if question_type == "essay":
        model_ans = str(key.get("model_answer") or "").strip()
        keywords = [str(x).strip() for x in (key.get("keywords") or []) if str(x).strip()]
        if not model_ans and not keywords:
            raise ValueError("سؤال تشریحی باید پاسخ معیار (model_answer) یا کلیدواژه داشته باشد.")
        raw_criteria = key.get("rubric_criteria") or pub.get("rubric_criteria") or []
        norm_criteria: list[dict[str, Any]] = []
        if isinstance(raw_criteria, list):
            for idx, c in enumerate(raw_criteria, start=1):
                if not isinstance(c, dict):
                    continue
                title = str(c.get("criterion") or f"معیار {idx}").strip()
                c_pts = float(c.get("max_points") or 0.0)
                if c_pts <= 0:
                    c_pts = round(points / max(1, len(raw_criteria)), 2)
                norm_criteria.append(
                    {
                        "criterion": title,
                        "max_points": round(c_pts, 2),
                        "expected_keywords": [
                            str(k).strip()
                            for k in (c.get("expected_keywords") or [])
                            if str(k).strip()
                        ],
                        "description_fa": str(c.get("description_fa") or "").strip(),
                    }
                )
        public_criteria = [
            {
                "criterion": c["criterion"],
                "max_points": c["max_points"],
                "description_fa": c["description_fa"],
            }
            for c in norm_criteria
        ]
        min_words = int(pub.get("min_words") or 0)
        return (
            {
                "min_words": max(0, min_words),
                **({"rubric_criteria": public_criteria} if public_criteria else {}),
            },
            {
                "model_answer": model_ans,
                "keywords": keywords,
                **({"rubric_criteria": norm_criteria} if norm_criteria else {}),
            },
        )

    if question_type == "fill_blank":
        raw_blanks = key.get("blanks") or []
        norm_blanks: list[list[str]] = []
        if isinstance(raw_blanks, list):
            for entry in raw_blanks:
                if isinstance(entry, list):
                    variants = [str(v).strip() for v in entry if str(v).strip()]
                    if variants:
                        norm_blanks.append(variants)
                elif isinstance(entry, str) and entry.strip():
                    norm_blanks.append([entry.strip()])
        if not norm_blanks:
            raise ValueError("سؤال جای‌خالی باید حداقل یک پاسخ جای‌خالی (blanks) داشته باشد.")
        return {"blanks_count": len(norm_blanks)}, {"blanks": norm_blanks}

    # matching
    left_raw = pub.get("left_items") or []
    right_raw = pub.get("right_items") or []
    pairs_raw = key.get("pairs") or {}
    if not isinstance(left_raw, list) or not isinstance(right_raw, list) or len(left_raw) < 2 or len(right_raw) < 2:
        raise ValueError("سؤال تطبیقی باید حداقل ۲ مورد در هر ستون داشته باشد.")
    left_items = [
        {"id": str(item.get("id") or f"L{i + 1}").strip(), "text": str(item.get("text") or "").strip()}
        for i, item in enumerate(left_raw)
        if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]
    right_items = [
        {"id": str(item.get("id") or f"R{i + 1}").strip(), "text": str(item.get("text") or "").strip()}
        for i, item in enumerate(right_raw)
        if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]
    if len(left_items) < 2 or len(right_items) < 2:
        raise ValueError("همهٔ موارد ستون‌های سؤال تطبیقی باید متن غیرخالی داشته باشند.")
    left_ids = {item["id"] for item in left_items}
    right_ids = {item["id"] for item in right_items}
    if not isinstance(pairs_raw, dict):
        raise ValueError("کلید تطبیق (pairs) نامعتبر است.")
    pairs = {str(k).strip(): str(v).strip() for k, v in pairs_raw.items()}
    if set(pairs.keys()) != left_ids or any(v not in right_ids for v in pairs.values()):
        raise ValueError("کلید تطبیق باید هر مورد ستون اول را به یک شناسهٔ معتبر ستون دوم وصل کند.")
    return {"left_items": left_items, "right_items": right_items}, {"pairs": pairs}


def validate_multi_questions(
    generated: dict[str, Any], *, expected_count: int, source_count: int
) -> list[dict[str, Any]]:
    """Validate structured multi-type model output into normalized question dicts."""
    try:
        qset = GeneratedMultiQuestionSet.model_validate(generated)
    except ValidationError as error:
        raise ValueError("question generator returned invalid structured data") from error
    if len(qset.questions) != expected_count:
        raise ValueError(
            f"question generator returned {len(qset.questions)} items; expected {expected_count}"
        )
    if source_count == 0 or any(q.source_index >= source_count for q in qset.questions):
        raise ValueError("question generator referenced a source that was not provided")

    normalized: list[dict[str, Any]] = []
    for q in qset.questions:
        pub, key = validate_and_normalize_bank_question(
            question_type=q.question_type,
            prompt_md=q.prompt,
            payload={
                "choices": q.choices,
                "left_items": q.left_items,
                "right_items": q.right_items,
                "rubric_criteria": q.rubric_criteria,
            },
            answer_key={
                "correct_option": q.correct_option,
                "accepted_answers": q.accepted_answers,
                "model_answer": q.model_answer,
                "keywords": q.keywords,
                "rubric_criteria": q.rubric_criteria,
                "blanks": q.blanks,
                "pairs": q.pairs,
            },
            points=q.points,
        )
        entry: dict[str, Any] = {
            "question_type": q.question_type,
            "prompt": q.prompt.strip(),
            "points": round(float(q.points), 2),
            "difficulty": q.difficulty,
            "bloom_level": q.bloom_level,
            "explanation": (q.explanation or key.get("model_answer") or "بر اساس متن کتاب درسی.").strip(),
            "source_index": q.source_index,
            **pub,
            **key,
        }
        normalized.append(entry)
    return normalized


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def effective_exam_status(session: ExamSession, *, now: datetime | None = None) -> str:
    status = session.status.value if hasattr(session.status, "value") else str(session.status)
    if status == ExamStatus.active.value:
        expires_at = session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current > expires_at:
            return ExamStatus.expired.value
    return status


def _deterministic_shuffle(items: list[dict[str, str]], seed_key: str) -> list[dict[str, str]]:
    copied = [dict(item) for item in items]
    if len(copied) <= 1:
        return copied
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(copied)
    return copied


def _sanitize_public_question(exam_id: str, question: dict[str, Any]) -> dict[str, Any]:
    """Strip EVERY answer key, explanation, and keyword before exam submission."""
    q_type = str(question.get("question_type") or "mcq")
    base: dict[str, Any] = {
        "id": question["id"],
        "question_type": q_type,
        "prompt": question["prompt"],
        "points": float(question.get("points") or 1.0),
        "source": question.get("source") or {},
    }
    if question.get("difficulty"):
        base["difficulty"] = question["difficulty"]
    if question.get("bloom_level"):
        base["bloom_level"] = question["bloom_level"]

    if q_type == "mcq":
        base["choices"] = dict(question.get("choices") or {})
    elif q_type == "fill_blank":
        blanks_count = question.get("blanks_count")
        if not isinstance(blanks_count, int) or blanks_count <= 0:
            blanks_count = len(question.get("blanks") or []) or 1
        base["blanks_count"] = blanks_count
        base["choices"] = {}
    elif q_type == "matching":
        left_items = [
            {"id": str(i["id"]), "text": str(i["text"])}
            for i in (question.get("left_items") or [])
            if isinstance(i, dict)
        ]
        right_items = [
            {"id": str(i["id"]), "text": str(i["text"])}
            for i in (question.get("right_items") or [])
            if isinstance(i, dict)
        ]
        base["left_items"] = left_items
        base["right_items"] = _deterministic_shuffle(right_items, f"{exam_id}:{question['id']}")
        base["choices"] = {}
    else:
        # short_answer / essay: expose only public rubric criterion titles & weights (NEVER keywords!)
        base["choices"] = {}
        if question.get("input_hint_fa"):
            base["input_hint_fa"] = str(question["input_hint_fa"])
        if question.get("min_words"):
            base["min_words"] = int(question["min_words"])
        raw_crit = question.get("rubric_criteria") or []
        if isinstance(raw_crit, list) and raw_crit:
            base["rubric_criteria"] = [
                {
                    "criterion": str(c.get("criterion") or ""),
                    "max_points": float(c.get("max_points") or 0.0),
                    "description_fa": str(c.get("description_fa") or ""),
                }
                for c in raw_crit
                if isinstance(c, dict)
            ]

    # Defense in depth: ensure no private key ever leaks.
    for secret_key in _PRIVATE_QUESTION_KEYS:
        base.pop(secret_key, None)
    return base


def public_exam(session: ExamSession, *, include_report: bool = False) -> dict[str, Any]:
    """Return questions without answer keys or explanations before submission."""
    status = effective_exam_status(session)
    q_list = list(session.questions or [])
    q_types = list(dict.fromkeys(str(q.get("question_type") or "mcq") for q in q_list))
    payload: dict[str, Any] = {
        "id": session.id,
        "book_id": session.book_id,
        "grade_number": session.grade_number,
        "major_code": session.major_code,
        "branch_code": getattr(session, "branch_code", None),
        "title": session.title,
        "exam_type": session.exam_type,
        "question_types": q_types,
        "time_limit_seconds": session.time_limit_seconds,
        "expires_at": _utc_iso(session.expires_at),
        "status": status,
        "questions": [_sanitize_public_question(str(session.id), q) for q in q_list],
    }
    if include_report and status == ExamStatus.submitted.value:
        report_card = getattr(session, "report_card", None)
        if report_card is not None:
            payload["report_card"] = report_card
            payload["submitted_answers"] = getattr(session, "submitted_answers", None) or {}
    return payload


def exam_summary(session: ExamSession, *, book_title: str | None = None) -> dict[str, Any]:
    """Return compact metadata and score summary for the student's exam history list."""
    status = effective_exam_status(session)
    report_card = getattr(session, "report_card", None)
    summary: dict[str, Any] | None = None
    if status == ExamStatus.submitted.value and isinstance(report_card, dict):
        summary = {
            "score": report_card.get("score"),
            "scale": report_card.get("scale"),
            "correct": report_card.get("correct"),
            "wrong": report_card.get("wrong"),
            "unanswered": report_card.get("unanswered"),
            "partial_count": report_card.get("partial_count", 0),
            "earned_points": report_card.get("earned_points"),
            "total_points": report_card.get("total_points"),
            "total_questions": report_card.get("total_questions"),
        }
    q_list = list(session.questions or [])
    q_types = list(dict.fromkeys(str(q.get("question_type") or "mcq") for q in q_list))
    return {
        "id": session.id,
        "title": session.title,
        "book_id": session.book_id,
        "book_title": book_title,
        "grade_number": session.grade_number,
        "major_code": session.major_code,
        "branch_code": getattr(session, "branch_code", None),
        "exam_type": session.exam_type,
        "question_types": q_types,
        "status": status,
        "question_count": len(q_list),
        "time_limit_seconds": session.time_limit_seconds,
        "expires_at": _utc_iso(session.expires_at),
        "created_at": _utc_iso(getattr(session, "created_at", None)),
        "submitted_at": _utc_iso(getattr(session, "submitted_at", None)),
        "report_summary": summary,
    }


def _aggregate_report(
    per_question: list[dict[str, Any]],
    *,
    exam_type: str,
) -> dict[str, Any]:
    correct = wrong = unanswered = partial_count = injection_flagged_count = 0
    earned_points = 0.0
    total_points = 0.0
    all_mcq = all(item.get("question_type", "mcq") == "mcq" for item in per_question)

    for item in per_question:
        earned_points += float(item.get("earned_points") or 0.0)
        total_points += float(item.get("max_points") or 1.0)
        if item.get("injection_flagged"):
            injection_flagged_count += 1
        if item.get("correct"):
            correct += 1
        elif item.get("unanswered"):
            unanswered += 1
        else:
            wrong += 1
            if item.get("partial"):
                partial_count += 1

    total = len(per_question)
    if exam_type == "konkoor" and all_mcq:
        score = round((correct - wrong / 3) / total * 100, 2) if total else 0.0
        scale = "percent"
    else:
        score = round(earned_points / total_points * 20, 2) if total_points > 0 else 0.0
        scale = "out_of_20"

    return {
        "score": score,
        "scale": scale,
        "correct": correct,
        "wrong": wrong,
        "unanswered": unanswered,
        "partial_count": partial_count,
        "earned_points": round(earned_points, 2),
        "total_points": round(total_points, 2),
        "injection_flagged_count": injection_flagged_count,
        "total_questions": total,
        "by_question": per_question,
    }


def grade_exam(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    *,
    exam_type: ExamType = "konkoor",
    strictness: str = "standard",
) -> dict[str, Any]:
    """Deterministically grade any combination of the 5 supported question types."""
    per_question = [
        grade_question_deterministic(
            question,
            answers.get(question["id"]),
            strictness=str(question.get("strictness") or strictness),
        )
        for question in questions
    ]
    return _aggregate_report(per_question, exam_type=exam_type)


async def grade_exam_async(
    db_session: AsyncSession | None,
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    *,
    exam_type: ExamType = "final",
    use_llm_grader: bool = False,
    user_id: str | None = None,
    book_id: int | None = None,
    strictness: str = "standard",
) -> dict[str, Any]:
    """Grade an exam with optional sandboxed LLM rubric grading on free-response items."""
    per_question: list[dict[str, Any]] = []
    for question in questions:
        q_strict = str(question.get("strictness") or strictness)
        item = await grade_free_response_async(
            db_session,
            question=question,
            raw_answer=answers.get(question["id"]),
            use_llm=use_llm_grader,
            user_id=user_id,
            book_id=book_id,
            strictness=q_strict,
        )
        per_question.append(item)
    return _aggregate_report(per_question, exam_type=exam_type)


def _normalize_submitted_answers(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
) -> dict[str, Any]:
    by_id = {q["id"]: q for q in questions}
    if any(question_id not in by_id for question_id in answers):
        raise ValueError("answers include an unknown question id")

    normalized: dict[str, Any] = {}
    for question_id, raw in answers.items():
        q = by_id[question_id]
        q_type = str(q.get("question_type") or "mcq")
        if q_type == "mcq":
            normalized[question_id] = raw if raw in {"A", "B", "C", "D"} else None
        elif q_type == "fill_blank":
            if isinstance(raw, list):
                normalized[question_id] = [sanitize_student_text(str(x or ""), max_len=300) for x in raw[:20]]
            elif isinstance(raw, dict):
                normalized[question_id] = {
                    str(k)[:10]: sanitize_student_text(str(v or ""), max_len=300)
                    for k, v in list(raw.items())[:20]
                }
            elif isinstance(raw, str) and raw.strip():
                normalized[question_id] = sanitize_student_text(raw, max_len=1000)
            else:
                normalized[question_id] = None
        elif q_type == "matching":
            if isinstance(raw, dict):
                cleaned = {
                    str(k)[:32]: str(v)[:32]
                    for k, v in list(raw.items())[:25]
                    if v is not None and str(v).strip()
                }
                normalized[question_id] = cleaned or None
            else:
                normalized[question_id] = None
        else:
            # short_answer / essay
            if isinstance(raw, str) and raw.strip():
                normalized[question_id] = sanitize_student_text(raw, max_len=4000)
            else:
                normalized[question_id] = None
    return normalized


def _resolve_requested_types(
    exam_type: ExamType,
    question_types: list[QuestionType] | None,
) -> list[QuestionType]:
    if question_types:
        cleaned = [t for t in dict.fromkeys(question_types) if t in QUESTION_TYPES]
        if cleaned:
            return cleaned  # type: ignore[return-value]
    if exam_type == "mixed":
        return ["mcq", "short_answer", "fill_blank", "matching", "essay"]
    if exam_type == "descriptive":
        return ["short_answer", "essay"]
    return ["mcq"]


def serialize_bank_item(
    row: QuestionBankItem,
    *,
    include_answer_key: bool = True,
    rubric: ExamRubric | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row.id,
        "book_id": row.book_id,
        "chapter_number": row.chapter_number,
        "chapter_title": row.chapter_title,
        "printed_page_number": row.printed_page_number,
        "pdf_page_index": row.pdf_page_index,
        "grade_number": row.grade_number,
        "question_type": row.question_type,
        "difficulty": row.difficulty,
        "bloom_level": row.bloom_level,
        "points": float(row.points),
        "prompt_md": row.prompt_md,
        "payload": dict(row.payload_json or {}),
        "rubric_id": row.rubric_id,
        "rubric_title": rubric.title if rubric is not None else None,
        "tags": list(row.tags_json or []),
        "source": dict(row.source_json or {}),
        "status": row.status,
        "usage_count": int(row.usage_count or 0),
        "created_by": row.created_by,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }
    if include_answer_key:
        data["answer_key"] = dict(row.answer_key_json or {})
        data["explanation_md"] = row.explanation_md or ""
    return data


async def _load_bank_questions(
    session: AsyncSession,
    *,
    book_id: int,
    book_title: str | None,
    requested_types: list[QuestionType],
    limit: int,
    chapter_title: str | None = None,
    difficulty: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(QuestionBankItem)
        .where(
            QuestionBankItem.book_id == book_id,
            QuestionBankItem.status == "approved",
            QuestionBankItem.question_type.in_(requested_types),
        )
        .order_by(QuestionBankItem.usage_count.asc(), QuestionBankItem.created_at.desc())
        .limit(limit * 3)
    )
    if chapter_title and chapter_title.strip():
        stmt = stmt.where(QuestionBankItem.chapter_title.ilike(f"%{chapter_title.strip()}%"))
    if difficulty in DIFFICULTY_LEVELS:
        stmt = stmt.where(QuestionBankItem.difficulty == difficulty)

    rows = list((await session.scalars(stmt)).all())
    if not rows:
        return []

    # Round-robin across requested types so mixed exams actually stay diverse.
    buckets: dict[str, list[QuestionBankItem]] = {t: [] for t in requested_types}
    for row in rows:
        buckets.setdefault(row.question_type, []).append(row)

    picked: list[QuestionBankItem] = []
    while len(picked) < limit:
        added_any = False
        for t in requested_types:
            if buckets.get(t):
                picked.append(buckets[t].pop(0))
                added_any = True
                if len(picked) >= limit:
                    break
        if not added_any:
            break

    rubric_ids = {r.rubric_id for r in picked if r.rubric_id}
    rubrics: dict[str, ExamRubric] = {}
    if rubric_ids:
        r_rows = list(
            (await session.scalars(select(ExamRubric).where(ExamRubric.id.in_(rubric_ids)))).all()
        )
        rubrics = {r.id: r for r in r_rows}

    result: list[dict[str, Any]] = []
    for row in picked:
        row.usage_count = int(row.usage_count or 0) + 1
        pub = dict(row.payload_json or {})
        key = dict(row.answer_key_json or {})
        rub = rubrics.get(row.rubric_id) if row.rubric_id else None
        rubric_criteria = key.get("rubric_criteria") or (
            list(rub.criteria_json or []) if rub is not None else None
        )
        src = dict(row.source_json or {})
        src.setdefault("book_id", row.book_id)
        if book_title:
            src.setdefault("book_title", book_title)
        if row.chapter_number is not None:
            src.setdefault("chapter_number", row.chapter_number)
        if row.chapter_title:
            src.setdefault("chapter_title", row.chapter_title)
        if row.printed_page_number is not None:
            src.setdefault("printed_page_number", row.printed_page_number)
        if row.pdf_page_index is not None:
            src.setdefault("pdf_page_index", row.pdf_page_index)

        entry: dict[str, Any] = {
            "question_type": row.question_type,
            "prompt": row.prompt_md,
            "points": round(float(row.points or 1.0), 2),
            "difficulty": row.difficulty,
            "bloom_level": row.bloom_level,
            "explanation": row.explanation_md or key.get("model_answer") or "",
            "source": src,
            "bank_item_id": row.id,
            **pub,
            **key,
        }
        if rubric_criteria:
            entry["rubric_criteria"] = rubric_criteria
        if rub is not None:
            entry["strictness"] = rub.strictness
        result.append(entry)
    return result


async def _fetch_exam_sources(
    session: AsyncSession,
    *,
    book_id: int,
    grade_number: int,
    major_code: str | None,
    chapter_title: str | None,
    top_k: int,
) -> list[dict[str, Any]]:
    query = (
        f"مفاهیم، تعریف‌ها، فرمول‌ها و تمرین‌های فصل {chapter_title}"
        if chapter_title
        else "مفاهیم و فرمول‌های کلیدی کتاب"
    )
    sources = await search_textbook(
        query,
        grade_number=grade_number,
        major_code=major_code,
        book_id=book_id,
        top_k=top_k,
    )
    if sources:
        return sources

    selected_major = major_code or "general"
    stmt = (
        select(BookPage, Book.title, Grade.number, func.coalesce(Major.code, "general"))
        .join(Book, BookPage.book_id == Book.id)
        .join(Grade, Book.grade_id == Grade.id)
        .outerjoin(Major, Book.major_id == Major.id)
        .where(
            Book.id == book_id,
            student_visible_book_clause(),
            Grade.number == grade_number,
            func.coalesce(Major.code, "general") == selected_major,
            BookPage.status == PageStatus.done,
        )
        .order_by(BookPage.pdf_page_index.asc())
        .limit(top_k)
    )
    if chapter_title and chapter_title.strip():
        stmt = stmt.where(BookPage.chapter_title.ilike(f"%{chapter_title.strip()}%"))
    rows = (await session.execute(stmt)).all()
    return [
        {
            "book_id": page.book_id,
            "book_title": book_title,
            "grade_number": grade_num,
            "major_code": maj_code,
            "pdf_page_index": page.pdf_page_index,
            "printed_page_number": page.printed_page_number,
            "chapter_number": page.chapter_number,
            "chapter_title": page.chapter_title,
            "full_text": page_embedding_text(page.markdown_content, page.visual_elements),
            "markdown_content": page.markdown_content,
            "visual_elements": page.visual_elements or [],
        }
        for page, book_title, grade_num, maj_code in rows
    ]


async def create_exam(
    session: AsyncSession,
    *,
    book_id: int,
    grade_number: int,
    major_code: str | None,
    question_count: int,
    time_limit_minutes: int,
    exam_type: ExamType,
    branch_code: str | None = None,
    chapter_title: str | None = None,
    user_id: str | None = None,
    question_types: list[QuestionType] | None = None,
    difficulty: Literal["easy", "medium", "hard", "mixed"] | None = None,
    source_mode: Literal["auto", "ai", "bank"] = "auto",
    include_bank_questions: bool = True,
) -> ExamSession:
    if not 3 <= question_count <= 20:
        raise ValueError("question_count must be between 3 and 20")
    if not 5 <= time_limit_minutes <= 120:
        raise ValueError("time_limit_minutes must be between 5 and 120")

    requested_types = _resolve_requested_types(exam_type, question_types)
    diff_filter = difficulty if difficulty in DIFFICULTY_LEVELS else None
    book_row = await session.get(Book, book_id) if hasattr(session, "get") else None
    book_title = book_row.title if book_row is not None else None

    bank_picked: list[dict[str, Any]] = []
    if hasattr(session, "scalars") and (
        source_mode == "bank" or (source_mode == "auto" and include_bank_questions)
    ):
        bank_picked = await _load_bank_questions(
            session,
            book_id=book_id,
            book_title=book_title,
            requested_types=requested_types,
            limit=question_count,
            chapter_title=chapter_title,
            difficulty=diff_filter,
        )

    if source_mode == "bank":
        if not bank_picked:
            raise LookupError("no approved question bank items found for the requested exam")
        exam_id = str(uuid4())
        questions = [
            {"id": f"q{idx}", **item}
            for idx, item in enumerate(bank_picked[:question_count], start=1)
        ]
        now = datetime.now(timezone.utc)
        title_prefix = {
            "konkoor": "آزمون کنکوری",
            "final": "آزمون پایانی",
            "mixed": "آزمون جامع ترکیبی",
            "descriptive": "آزمون تشریحی",
        }.get(exam_type, "آزمون")
        exam = ExamSession(
            id=exam_id,
            book_id=book_id,
            user_id=user_id,
            grade_number=grade_number,
            major_code=major_code or "general",
            branch_code=branch_code,
            title=f"{title_prefix} {chapter_title or 'مروری'}",
            exam_type=exam_type,
            time_limit_seconds=time_limit_minutes * 60,
            status=ExamStatus.active,
            questions=questions,
            expires_at=now + timedelta(minutes=time_limit_minutes),
        )
        session.add(exam)
        await session.commit()
        await session.refresh(exam)
        return exam

    remaining_count = max(0, question_count - len(bank_picked))
    exam_id = str(uuid4())
    generated_items: list[dict[str, Any]] = []
    validation_decisions: list[tuple[Any, dict[str, Any]]] = []

    if remaining_count > 0:
        top_k = min(20, max(remaining_count, 8))
        sources = await _fetch_exam_sources(
            session,
            book_id=book_id,
            grade_number=grade_number,
            major_code=major_code,
            chapter_title=chapter_title,
            top_k=top_k,
        )
        if not sources:
            if bank_picked:
                remaining_count = 0
            else:
                raise LookupError("no approved textbook pages found for the requested exam")

    if remaining_count > 0:
        context_parts = [
            f"[منبع {index}: {source.get('book_title')}، {source.get('chapter_title') or 'فصل نامشخص'}، "
            f"صفحه چاپی {source.get('printed_page_number')}]\n{source.get('full_text', '')}"
            for index, source in enumerate(sources)
        ]
        settings = get_settings()
        if not settings.tutor_model:
            raise RuntimeError("TUTOR_MODEL must be configured before generating an exam")

        from app.services.capability_runtime import run_capability_json
        from app.services.quiz_validator import validate_questions as validate_generated_questions

        generation_context = "\n\n---\n\n".join(context_parts)[:28_000]
        is_pure_mcq = requested_types == ["mcq"]

        if is_pure_mcq:
            system_prompt = (
                "تو طراح آزمون چهارگزینه‌ای برای دانش‌آموزان ایرانی هستی. فقط از محتوای منبع‌های ارائه‌شده سؤال بساز. "
                "هیچ نکته یا عددی را از بیرون اضافه نکن. هر سؤال دقیقاً چهار گزینه A,B,C,D داشته باشد، "
                "یک پاسخ قطعی داشته باشد و توضیح کوتاه مستند ارائه کند. برای هر سؤال source_index را برابر شمارهٔ "
                "یکی از منبع‌های داده‌شده قرار بده. متن سؤال و گزینه‌ها فارسی باشند و فرمول‌ها LaTeX باشند. "
                f"دقیقاً {remaining_count} سؤال تولید کن و فقط JSON با ساختار {{\"questions\":[{{"
                "\"prompt\":\"...\",\"choices\":{\"A\":\"...\",\"B\":\"...\",\"C\":\"...\",\"D\":\"...\"},"
                "\"correct_option\":\"A|B|C|D\",\"explanation\":\"...\",\"source_index\":0}}]}} برگردان."
            )
            gateway_result, _skill = await run_capability_json(
                session=session,
                capability_key="quiz",
                feature_key="quiz",
                user_text=generation_context,
                user_id=user_id,
                book_id=book_id,
                textbook_strict=True,
                citations=sources,
                rag_hit_count=len(sources),
                model=settings.tutor_model,
                enforce=False,
                extra_system=system_prompt,
            )
            generated = gateway_result.content
            try:
                parsed_questions = validate_questions(
                    generated, expected_count=remaining_count, source_count=len(sources)
                )
            except ValueError:
                invalid_output = json.dumps(generated, ensure_ascii=False, default=str)[:12_000]
                try:
                    repaired_result, _skill = await run_capability_json(
                        session=session,
                        capability_key="quiz",
                        feature_key="quiz",
                        user_text=(
                            f"{generation_context}\n\n"
                            f"خروجی JSON نامعتبر قبلی:\n{invalid_output}\n\n"
                            "خروجی قبلی را اصلاح کن. تعداد سؤال‌ها باید دقیقاً "
                            f"{remaining_count} باشد. source_index فقط می‌تواند یکی از "
                            f"اعداد 0 تا {len(sources) - 1} باشد. همهٔ سؤال‌ها باید چهار گزینه "
                            "غیرخالی A,B,C,D، یک correct_option از همین چهار گزینه و explanation "
                            "داشته باشند. فقط JSON معتبر با کلید questions برگردان."
                        ),
                        user_id=user_id,
                        book_id=book_id,
                        textbook_strict=True,
                        citations=sources,
                        rag_hit_count=len(sources),
                        model=settings.tutor_model,
                        enforce=False,
                        extra_system=system_prompt,
                    )
                    parsed_questions = validate_questions(
                        repaired_result.content,
                        expected_count=remaining_count,
                        source_count=len(sources),
                    )
                except Exception:
                    await session.commit()
                    raise

            candidates = [
                {
                    "question": {
                        "question_type": "mcq",
                        "prompt": question.prompt,
                        "choices": question.choices,
                        "correct_option": question.correct_option,
                        "explanation": question.explanation,
                        "source": _source_payload(sources[question.source_index]),
                    },
                    "source_text": sources[question.source_index].get("full_text", ""),
                }
                for question in parsed_questions
            ]
            outcome = await validate_generated_questions(
                session, items=candidates, user_id=user_id, book_id=book_id, exam_id=exam_id
            )
            if not outcome.accepted and not bank_picked:
                raise ValueError("بازبین آزمون هیچ سؤالی را تأیید نکرد؛ آزمون دیگری بسازید.")
            for q in outcome.accepted:
                generated_items.append(
                    {
                        "question_type": "mcq",
                        "prompt": q["prompt"],
                        "choices": q["choices"],
                        "correct_option": q["correct_option"],
                        "explanation": q["explanation"],
                        "points": 1.0,
                        "source": q["source"],
                    }
                )
            for decision in outcome.decisions:
                validation_decisions.append((decision, candidates[decision.index]["question"]))
        else:
            # Multi-type structured generation across requested types.
            type_plan = [requested_types[i % len(requested_types)] for i in range(remaining_count)]
            type_plan_str = ", ".join(type_plan)
            diff_note = f"سطح دشواری ترجیحی: {diff_filter}." if diff_filter else ""
            system_prompt = (
                "تو طراح آزمون جامع برای دانش‌آموزان ایرانی هستی. فقط از محتوای منبع‌های ارائه‌شده سؤال بساز "
                "و هیچ نکته یا عددی از بیرون کتاب اضافه نکن. متن سؤال‌ها فارسی و فرمول‌ها LaTeX باشند. "
                f"دقیقاً {remaining_count} سؤال به ترتیب با این نوع‌ها بساز: [{type_plan_str}]. {diff_note} "
                "فقط JSON معتبر با کلید questions برگردان:\n"
                "- mcq: {question_type:'mcq', prompt, choices:{A,B,C,D}, correct_option:'A|B|C|D', points:1, explanation, source_index}\n"
                "- short_answer: {question_type:'short_answer', prompt, accepted_answers:['...'], model_answer:'...', keywords:['...'], points:1, explanation, source_index}\n"
                "- essay: {question_type:'essay', prompt, model_answer:'...', keywords:['...'], rubric_criteria:[{criterion:'...', max_points:1, expected_keywords:['...'], description_fa:'...'}], points:2, explanation, source_index}\n"
                "- fill_blank: {question_type:'fill_blank', prompt:'متن با ___', blanks:[['پاسخ۱','مترادف']], points:1, explanation, source_index}\n"
                "- matching: {question_type:'matching', prompt, left_items:[{id:'L1',text:'...'},{id:'L2',text:'...'}], right_items:[{id:'R1',text:'...'},{id:'R2',text:'...'}], pairs:{L1:'R1',L2:'R2'}, points:1.5, explanation, source_index}"
            )
            gateway_result, _skill = await run_capability_json(
                session=session,
                capability_key="quiz",
                feature_key="quiz",
                user_text=generation_context,
                user_id=user_id,
                book_id=book_id,
                textbook_strict=True,
                citations=sources,
                rag_hit_count=len(sources),
                model=settings.tutor_model,
                enforce=False,
                extra_system=system_prompt,
            )
            try:
                parsed_multi = validate_multi_questions(
                    gateway_result.content,
                    expected_count=remaining_count,
                    source_count=len(sources),
                )
            except ValueError:
                invalid_output = json.dumps(gateway_result.content, ensure_ascii=False, default=str)[:12_000]
                try:
                    repaired, _skill = await run_capability_json(
                        session=session,
                        capability_key="quiz",
                        feature_key="quiz",
                        user_text=(
                            f"{generation_context}\n\n"
                            f"خروجی نامعتبر قبلی:\n{invalid_output}\n\n"
                            f"دقیقاً {remaining_count} سؤال معتبر با source_index بین 0 و {len(sources) - 1} برگردان."
                        ),
                        user_id=user_id,
                        book_id=book_id,
                        textbook_strict=True,
                        citations=sources,
                        rag_hit_count=len(sources),
                        model=settings.tutor_model,
                        enforce=False,
                        extra_system=system_prompt,
                    )
                    parsed_multi = validate_multi_questions(
                        repaired.content,
                        expected_count=remaining_count,
                        source_count=len(sources),
                    )
                except Exception:
                    await session.commit()
                    raise

            for item in parsed_multi:
                src_idx = int(item.pop("source_index", 0))
                item["source"] = _source_payload(sources[src_idx])
                generated_items.append(item)

    combined = [*bank_picked, *generated_items]
    questions = [
        {"id": f"q{idx}", **item}
        for idx, item in enumerate(combined, start=1)
    ]
    now = datetime.now(timezone.utc)
    title = (
        f"آزمون {chapter_title or 'مروری'}"
        if exam_type in ("konkoor", "final")
        else (
            f"آزمون تشریحی {chapter_title or 'مروری'}"
            if exam_type == "descriptive"
            else f"آزمون جامع {chapter_title or 'مروری'}"
        )
    )
    exam = ExamSession(
        id=exam_id,
        book_id=book_id,
        user_id=user_id,
        grade_number=grade_number,
        major_code=major_code or "general",
        branch_code=branch_code,
        title=title,
        exam_type=exam_type,
        time_limit_seconds=time_limit_minutes * 60,
        status=ExamStatus.active,
        questions=questions,
        expires_at=now + timedelta(minutes=time_limit_minutes),
    )
    session.add(exam)

    if validation_decisions:
        from app.models.phase5 import QuizValidationLog

        for decision, original in validation_decisions:
            session.add(
                QuizValidationLog(
                    user_id=user_id,
                    exam_id=exam_id,
                    book_id=book_id,
                    question_index=decision.index,
                    verdict=decision.verdict,
                    reasons_json=list(decision.reasons),
                    question_json={"original": original, "repaired": decision.question},
                    audit_id=decision.audit_id,
                )
            )
    await session.commit()
    await session.refresh(exam)
    return exam


def submit_exam(
    session: ExamSession, answers: dict[str, Any], *, now: datetime | None = None
) -> dict[str, Any]:
    """Synchronously validate, grade, and finalize an exam session."""
    current = now or datetime.now(timezone.utc)
    status = session.status.value if hasattr(session.status, "value") else session.status
    if status != ExamStatus.active.value:
        raise ValueError("exam is not active")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if current > expires_at:
        session.status = ExamStatus.expired
        raise TimeoutError("exam time has expired")

    normalized = _normalize_submitted_answers(session.questions, answers)
    report = grade_exam(session.questions, normalized, exam_type=session.exam_type)  # type: ignore[arg-type]
    session.status = ExamStatus.submitted
    session.submitted_answers = normalized
    session.report_card = report
    session.submitted_at = current
    return report


async def submit_exam_async(
    db_session: AsyncSession,
    exam_session: ExamSession,
    answers: dict[str, Any],
    *,
    now: datetime | None = None,
    use_llm_grader: bool | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Asynchronously grade an exam (supports sandboxed LLM rubric grading on free-response)."""
    current = now or datetime.now(timezone.utc)
    status = exam_session.status.value if hasattr(exam_session.status, "value") else exam_session.status
    if status != ExamStatus.active.value:
        raise ValueError("exam is not active")
    expires_at = exam_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if current > expires_at:
        exam_session.status = ExamStatus.expired
        raise TimeoutError("exam time has expired")

    normalized = _normalize_submitted_answers(exam_session.questions, answers)
    has_free_response = any(
        str(q.get("question_type") or "mcq") in ("essay", "short_answer")
        for q in (exam_session.questions or [])
    )
    if use_llm_grader is None:
        cfg = await get_learning_science_config(db_session)
        effective_llm = cfg.exam_enable_llm_grader and has_free_response
    else:
        effective_llm = bool(use_llm_grader) and has_free_response

    report = await grade_exam_async(
        db_session,
        exam_session.questions,
        normalized,
        exam_type=exam_session.exam_type,  # type: ignore[arg-type]
        use_llm_grader=effective_llm,
        user_id=user_id,
        book_id=exam_session.book_id,
    )
    exam_session.status = ExamStatus.submitted
    exam_session.submitted_answers = normalized
    exam_session.report_card = report
    exam_session.submitted_at = current
    return report


__all__ = [
    "BLOOM_LEVELS",
    "DIFFICULTY_LEVELS",
    "ExamType",
    "GeneratedMultiQuestion",
    "GeneratedMultiQuestionSet",
    "GeneratedQuestion",
    "GeneratedQuestionSet",
    "QUESTION_TYPES",
    "QuestionType",
    "create_exam",
    "effective_exam_status",
    "exam_summary",
    "grade_exam",
    "grade_exam_async",
    "public_exam",
    "serialize_bank_item",
    "submit_exam",
    "submit_exam_async",
    "validate_and_normalize_bank_question",
    "validate_multi_questions",
    "validate_questions",
]
