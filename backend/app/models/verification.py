"""Phase 8 (T8.1–T8.3): Multi-layer Answer Verification models.

Two tables:
1. ``answer_verification_policies`` — Admin-configurable strictness thresholds
   per grade and/or subject (with a guaranteed ``default`` policy row).
2. ``answer_verification_logs`` — Full glass-box audit log of every 5-layer
   verification run, linked back to ``ai_audit_logs`` and ``answer_feedback``
   for human QA review.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AnswerVerificationPolicy(Base):
    """Strictness and threshold profile for a grade, subject, or global default."""

    __tablename__ = "answer_verification_policies"
    __table_args__ = (
        Index("ix_avp_grade_subject", "grade_number", "subject_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_key: Mapped[str] = mapped_column(
        String(120), unique=True, index=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    subject_key: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # "off" | "advisory" | "standard" | "strict"
    strictness_mode: Mapped[str] = mapped_column(
        String(24), default="standard", nullable=False
    )
    enable_citation_check: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enable_quote_check: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enable_math_check: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enable_llm_verifier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enable_auto_repair: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_quote_overlap: Mapped[float] = mapped_column(Float, default=0.72, nullable=False)
    min_confidence_score: Mapped[float] = mapped_column(Float, default=0.65, nullable=False)
    fail_closed_on_math_error: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fail_closed_on_quote_mismatch: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    max_repair_attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(400), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AnswerVerificationLog(Base):
    """Persisted record of one 5-layer answer verification run."""

    __tablename__ = "answer_verification_logs"
    __table_args__ = (
        Index("ix_avl_verdict_created", "verdict", "created_at"),
        Index("ix_avl_review_created", "review_status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    audit_id: Mapped[str | None] = mapped_column(
        ForeignKey("ai_audit_logs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    feedback_id: Mapped[str | None] = mapped_column(
        ForeignKey("answer_feedback.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    book_id: Mapped[int | None] = mapped_column(
        ForeignKey("books.id", ondelete="SET NULL"), nullable=True, index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    feature_key: Mapped[str] = mapped_column(
        String(64), default="chat", nullable=False, index=True
    )
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    subject_key: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    policy_key: Mapped[str] = mapped_column(String(120), default="default", nullable=False)
    strictness_mode: Mapped[str] = mapped_column(String(24), default="standard", nullable=False)
    # "pass" | "repaired" | "refused" | "flagged"
    verdict: Mapped[str] = mapped_column(String(24), default="pass", nullable=False, index=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    # "high" | "medium" | "low" | "refused"
    confidence_label: Mapped[str] = mapped_column(String(24), default="high", nullable=False)
    citation_ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    quote_ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    math_ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    llm_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    repair_attempted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    repair_succeeded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    math_engine: Mapped[str | None] = mapped_column(String(24), nullable=True)
    math_claims_checked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quote_claims_checked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    question_preview: Mapped[str | None] = mapped_column(String(400), nullable=True)
    original_answer_preview: Mapped[str | None] = mapped_column(String(600), nullable=True)
    final_answer_preview: Mapped[str | None] = mapped_column(String(600), nullable=True)
    layer_results_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    # "none" | "pending" | "approved" | "rejected" | "escalated"
    review_status: Mapped[str] = mapped_column(
        String(24), default="none", nullable=False, index=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
