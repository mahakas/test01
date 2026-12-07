"""Phase 12 (T12.1): Parent School courses, lessons & guardian learning progress models."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_JSON = JSON().with_variant(JSONB, "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ParentSchoolCourse(Base):
    """Curated educational course for parents/guardians in Parent School CMS."""

    __tablename__ = "parent_school_courses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    title_fa: Mapped[str] = mapped_column(String(180), nullable=False)
    subtitle_fa: Mapped[str | None] = mapped_column(String(280), nullable=True)
    description_md: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    cover_image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    category: Mapped[str] = mapped_column(
        String(48), default="parenting", server_default="parenting", index=True, nullable=False
    )
    age_group: Mapped[str] = mapped_column(
        String(40), default="all", server_default="all", index=True, nullable=False
    )
    min_grade: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    max_grade: Mapped[int] = mapped_column(
        Integer, default=12, server_default="12", nullable=False
    )
    estimated_minutes: Mapped[int] = mapped_column(
        Integer, default=30, server_default="30", nullable=False
    )
    difficulty: Mapped[str] = mapped_column(
        String(24), default="beginner", server_default="beginner", nullable=False
    )
    allowed_plans_json: Mapped[list] = mapped_column(
        _JSON, default=list, server_default="[]", nullable=False
    )
    allowed_roles_json: Mapped[list] = mapped_column(
        _JSON,
        default=lambda: ["guardian", "admin", "super_admin"],
        server_default='["guardian","admin","super_admin"]',
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24), default="draft", server_default="draft", index=True, nullable=False
    )
    is_featured: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa.false(), nullable=False
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, default=10, server_default="10", nullable=False
    )
    author_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    safety_disclaimer_fa: Mapped[str | None] = mapped_column(String(400), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ParentSchoolLesson(Base):
    """Lesson inside a Parent School course (article, video/audio, file, checklist, short quiz)."""

    __tablename__ = "parent_school_lessons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    course_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("parent_school_courses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title_fa: Mapped[str] = mapped_column(String(180), nullable=False)
    summary_fa: Mapped[str | None] = mapped_column(String(320), nullable=True)
    content_type: Mapped[str] = mapped_column(
        String(24), default="article", server_default="article", index=True, nullable=False
    )
    body_md: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    media_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    attachment_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    attachment_title_fa: Mapped[str | None] = mapped_column(String(160), nullable=True)
    checklist_json: Mapped[list] = mapped_column(
        _JSON, default=list, server_default="[]", nullable=False
    )
    quiz_json: Mapped[list] = mapped_column(
        _JSON, default=list, server_default="[]", nullable=False
    )
    duration_minutes: Mapped[int] = mapped_column(
        Integer, default=8, server_default="8", nullable=False
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    is_preview: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa.false(), nullable=False
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sa.true(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ParentSchoolProgress(Base):
    """Per-guardian, per-lesson completion, checklist state, quiz score & reflection note."""

    __tablename__ = "parent_school_progress"
    __table_args__ = (
        UniqueConstraint("user_id", "lesson_id", name="uq_parent_school_progress_user_lesson"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    course_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("parent_school_courses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    lesson_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("parent_school_lessons.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24), default="in_progress", server_default="in_progress", index=True, nullable=False
    )
    checked_items_json: Mapped[list] = mapped_column(
        _JSON, default=list, server_default="[]", nullable=False
    )
    quiz_answers_json: Mapped[dict] = mapped_column(
        _JSON, default=dict, server_default="{}", nullable=False
    )
    quiz_score_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    quiz_attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    time_spent_seconds: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    reflection_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
