"""Phase 9 domain models: BKT skill states, exam rubrics, and question bank items.

- ``bkt_skill_states`` (T9.2) — per-(user, book, skill_key) Bayesian Knowledge
  Tracing posterior state maintained alongside weighted chapter mastery.
- ``exam_rubrics`` (T9.3 / T9.4) — structured multi-criterion rubrics for
  descriptive, short-answer, fill-in-the-blank, and matching grading.
- ``question_bank_items`` (T9.4) — admin-curated bank of multi-type textbook
  questions (`mcq`, `short_answer`, `essay`, `fill_blank`, `matching`) with
  strictly separated public ``payload_json`` and private ``answer_key_json``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_json_type = JSON().with_variant(JSONB, "postgresql")

SCHEDULER_ALGOS: tuple[str, ...] = ("sm2", "fsrs")
FSRS_STATES: tuple[str, ...] = ("new", "learning", "review", "relearning")
BKT_MASTERY_MODES: tuple[str, ...] = ("off", "shadow", "blend", "bkt_only")

QUESTION_TYPES: tuple[str, ...] = (
    "mcq",
    "short_answer",
    "essay",
    "fill_blank",
    "matching",
)
DIFFICULTY_LEVELS: tuple[str, ...] = ("easy", "medium", "hard")
BLOOM_LEVELS: tuple[str, ...] = (
    "remember",
    "understand",
    "apply",
    "analyze",
    "evaluate",
    "create",
)
QUESTION_BANK_STATUSES: tuple[str, ...] = ("draft", "approved", "archived")
RUBRIC_STRICTNESS_LEVELS: tuple[str, ...] = ("lenient", "standard", "strict")


class BktSkillState(Base):
    """Per-learner Bayesian Knowledge Tracing posterior for one textbook skill."""

    __tablename__ = "bkt_skill_states"
    __table_args__ = (
        Index(
            "ix_bkt_skill_states_user_book_skill",
            "user_id",
            "book_id",
            "skill_key",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_key: Mapped[str] = mapped_column(String(128), nullable=False)
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    objective_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p_know: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.2, server_default="0.2"
    )
    p_init: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.2, server_default="0.2"
    )
    p_transit: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.15, server_default="0.15"
    )
    p_slip: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.1, server_default="0.1"
    )
    p_guess: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.2, server_default="0.2"
    )
    observations: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    correct_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_component: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ExamRubric(Base):
    """Reusable scoring rubric for free-response and structured exam questions."""

    __tablename__ = "exam_rubrics"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    question_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="essay", server_default="essay"
    )
    book_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    max_points: Mapped[float] = mapped_column(
        Float, nullable=False, default=2.0, server_default="2.0"
    )
    criteria_json: Mapped[list[dict[str, Any]]] = mapped_column(
        _json_type, nullable=False, default=list
    )
    grading_notes_fa: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    strictness: Mapped[str] = mapped_column(
        String(16), nullable=False, default="standard", server_default="standard"
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class QuestionBankItem(Base):
    """Curated textbook question supporting 5 formats with private answer key."""

    __tablename__ = "question_bank_items"
    __table_args__ = (
        Index(
            "ix_question_bank_book_type_status",
            "book_id",
            "question_type",
            "status",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chapter_number: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )
    chapter_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    printed_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pdf_page_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="mcq", server_default="mcq"
    )
    difficulty: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium", server_default="medium"
    )
    bloom_level: Mapped[str] = mapped_column(
        String(24), nullable=False, default="understand", server_default="understand"
    )
    points: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0, server_default="1.0"
    )
    prompt_md: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        _json_type, nullable=False, default=dict
    )
    answer_key_json: Mapped[dict[str, Any]] = mapped_column(
        _json_type, nullable=False, default=dict
    )
    explanation_md: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    rubric_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("exam_rubrics.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    tags_json: Mapped[list[str]] = mapped_column(
        _json_type, nullable=False, default=list
    )
    source_json: Mapped[dict[str, Any]] = mapped_column(
        _json_type, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="approved", server_default="approved"
    )
    usage_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
