"""Phase 10 ORM models: Teacher portal, Parent-Student linking, Study Planner & Notification Hub.

Tables (10):
- T10.1: classrooms, classroom_members, assignments, assignment_submissions
- T10.2: parent_student_links
- T10.3: study_plans, study_plan_tasks, study_exam_targets
- T10.5: notifications, notification_deliveries
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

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
    false as sa_false,
    true as sa_true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


ASSIGNMENT_TYPES: tuple[str, ...] = ("homework", "quiz", "reading", "essay")
ASSIGNMENT_STATUSES: tuple[str, ...] = ("draft", "published", "closed")
SUBMISSION_STATUSES: tuple[str, ...] = ("submitted", "graded", "returned")
PARENT_LINK_STATUSES: tuple[str, ...] = (
    "pending_student",
    "active",
    "rejected",
    "revoked",
)
STUDY_PLAN_STATUSES: tuple[str, ...] = ("active", "completed", "archived")
STUDY_TASK_TYPES: tuple[str, ...] = (
    "read",
    "flashcards",
    "exam",
    "mistakes",
    "deep_solve",
    "assignment",
    "custom",
)
STUDY_TASK_STATUSES: tuple[str, ...] = ("pending", "in_progress", "done", "skipped")
NOTIFICATION_CATEGORIES: tuple[str, ...] = (
    "usage_alerts",
    "plan_expiry_reminders",
    "exam_reminders",
    "security_alerts",
    "email_updates",
    "classroom",
    "parent_link",
    "planner",
    "system",
)
NOTIFICATION_SEVERITIES: tuple[str, ...] = ("info", "success", "warning", "urgent")
NOTIFICATION_CHANNELS: tuple[str, ...] = ("in_app", "sms", "email")


# ---------------------------------------------------------------------------
# T10.1 — Teacher Portal: Classrooms, Members, Assignments & Submissions
# ---------------------------------------------------------------------------


class Classroom(Base):
    __tablename__ = "classrooms"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    teacher_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    subject_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    major_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True, index=True
    )
    join_code: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa_true())
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa_false())
    max_members: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default="100")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    __table_args__ = (
        Index("ix_classrooms_join_code", "join_code", unique=True),
    )


class ClassroomMember(Base):
    __tablename__ = "classroom_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    classroom_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_role: Mapped[str] = mapped_column(String(24), nullable=False, default="student", server_default="student")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_classroom_members_room_user", "classroom_id", "user_id", unique=True),
    )


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    classroom_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    instructions_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assignment_type: Mapped[str] = mapped_column(String(24), nullable=False, default="homework", server_default="homework")
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True
    )
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=20.0, server_default="20.0")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    exam_config_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="published", server_default="published")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AssignmentSubmission(Base):
    __tablename__ = "assignment_submissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    assignment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    exam_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    answers_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted", server_default="submitted")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback_fa: Mapped[str | None] = mapped_column(Text, nullable=True)
    graded_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    __table_args__ = (
        Index("ix_assignment_submissions_asgn_student", "assignment_id", "student_id", unique=True),
    )


# ---------------------------------------------------------------------------
# T10.2 — Parent / Guardian Two-Way Verified Linking & Spending Caps
# ---------------------------------------------------------------------------


class ParentStudentLink(Base):
    __tablename__ = "parent_student_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    guardian_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_label: Mapped[str] = mapped_column(String(40), nullable=False, default="والد", server_default="والد")
    verification_code_hash: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_student", server_default="pending_student", index=True
    )
    initiated_by: Mapped[str] = mapped_column(String(20), nullable=False, default="guardian", server_default="guardian")
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    daily_credit_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_credit_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alert_on_low_score: Mapped[float | None] = mapped_column(Float, nullable=True, default=12.0, server_default="12.0")
    alert_on_credit_pct: Mapped[int | None] = mapped_column(Integer, nullable=True, default=80, server_default="80")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    __table_args__ = (
        Index("ix_parent_student_links_pair", "guardian_id", "student_id", unique=True),
    )


# ---------------------------------------------------------------------------
# T10.3 — Study Planner & Exam Targets
# ---------------------------------------------------------------------------


class StudyPlan(Base):
    __tablename__ = "study_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    week_start_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    exam_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    exam_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True
    )
    daily_target_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=90, server_default="90")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class StudyPlanTask(Base):
    __tablename__ = "study_plan_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    task_type: Mapped[str] = mapped_column(String(24), nullable=False, default="read", server_default="read")
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True
    )
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=2, server_default="2")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class StudyExamTarget(Base):
    __tablename__ = "study_exam_targets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True
    )
    exam_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    target_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# ---------------------------------------------------------------------------
# T10.5 — Notification Inbox & Multi-Channel Delivery Audit
# ---------------------------------------------------------------------------


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="system", index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="info", server_default="info")
    action_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa_false(), index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    notification_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    recipient: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


__all__ = [
    "ASSIGNMENT_TYPES",
    "ASSIGNMENT_STATUSES",
    "SUBMISSION_STATUSES",
    "PARENT_LINK_STATUSES",
    "STUDY_PLAN_STATUSES",
    "STUDY_TASK_TYPES",
    "STUDY_TASK_STATUSES",
    "NOTIFICATION_CATEGORIES",
    "NOTIFICATION_SEVERITIES",
    "NOTIFICATION_CHANNELS",
    "Classroom",
    "ClassroomMember",
    "Assignment",
    "AssignmentSubmission",
    "ParentStudentLink",
    "StudyPlan",
    "StudyPlanTask",
    "StudyExamTarget",
    "Notification",
    "NotificationDelivery",
]
