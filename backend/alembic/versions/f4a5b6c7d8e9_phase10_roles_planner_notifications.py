"""Phase 10: Teacher classrooms & assignments, two-way parent links, study planner & notification hub.

Revision ID: f4a5b6c7d8e9
Revises: e3f4a5b6c7d8
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "f4a5b6c7d8e9"
down_revision = "e3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "classrooms",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("teacher_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("subject_title", sa.String(length=120), nullable=True),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column("major_code", sa.String(length=40), nullable=True),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("join_code", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("max_members", sa.Integer(), server_default="100", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["teacher_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_classrooms_teacher_id", "classrooms", ["teacher_id"], unique=False)
    op.create_index("ix_classrooms_grade_number", "classrooms", ["grade_number"], unique=False)
    op.create_index("ix_classrooms_book_id", "classrooms", ["book_id"], unique=False)
    op.create_index("ix_classrooms_join_code", "classrooms", ["join_code"], unique=True)

    op.create_table(
        "classroom_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("classroom_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("member_role", sa.String(length=24), server_default="student", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["classroom_id"], ["classrooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_classroom_members_classroom_id", "classroom_members", ["classroom_id"], unique=False)
    op.create_index("ix_classroom_members_user_id", "classroom_members", ["user_id"], unique=False)
    op.create_index(
        "ix_classroom_members_room_user", "classroom_members", ["classroom_id", "user_id"], unique=True
    )

    op.create_table(
        "assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("classroom_id", sa.String(length=36), nullable=False),
        sa.Column("teacher_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("instructions_md", sa.Text(), nullable=False),
        sa.Column("assignment_type", sa.String(length=24), server_default="homework", nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.Column("max_score", sa.Float(), server_default="20.0", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exam_config_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="published", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["classroom_id"], ["classrooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["teacher_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assignments_classroom_id", "assignments", ["classroom_id"], unique=False)
    op.create_index("ix_assignments_teacher_id", "assignments", ["teacher_id"], unique=False)
    op.create_index("ix_assignments_due_at", "assignments", ["due_at"], unique=False)

    op.create_table(
        "assignment_submissions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("assignment_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("exam_session_id", sa.String(length=36), nullable=True),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="submitted", nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("feedback_fa", sa.Text(), nullable=True),
        sa.Column("graded_by_id", sa.String(length=36), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assignment_id"], ["assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["graded_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assignment_submissions_assignment_id", "assignment_submissions", ["assignment_id"], unique=False
    )
    op.create_index(
        "ix_assignment_submissions_student_id", "assignment_submissions", ["student_id"], unique=False
    )
    op.create_index(
        "ix_assignment_submissions_asgn_student",
        "assignment_submissions",
        ["assignment_id", "student_id"],
        unique=True,
    )

    op.create_table(
        "parent_student_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("guardian_id", sa.String(length=36), nullable=False),
        sa.Column("student_id", sa.String(length=36), nullable=False),
        sa.Column("relationship_label", sa.String(length=40), server_default="والد", nullable=False),
        sa.Column("verification_code_hash", sa.String(length=128), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending_student", nullable=False),
        sa.Column("initiated_by", sa.String(length=20), server_default="guardian", nullable=False),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_id", sa.String(length=36), nullable=True),
        sa.Column("daily_credit_limit", sa.Integer(), nullable=True),
        sa.Column("monthly_credit_limit", sa.Integer(), nullable=True),
        sa.Column("alert_on_low_score", sa.Float(), server_default="12.0", nullable=True),
        sa.Column("alert_on_credit_pct", sa.Integer(), server_default="80", nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["guardian_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_parent_student_links_guardian_id", "parent_student_links", ["guardian_id"], unique=False)
    op.create_index("ix_parent_student_links_student_id", "parent_student_links", ["student_id"], unique=False)
    op.create_index("ix_parent_student_links_status", "parent_student_links", ["status"], unique=False)
    op.create_index(
        "ix_parent_student_links_pair", "parent_student_links", ["guardian_id", "student_id"], unique=True
    )

    op.create_table(
        "study_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("week_start_date", sa.String(length=10), nullable=False),
        sa.Column("exam_date", sa.String(length=10), nullable=True),
        sa.Column("exam_title", sa.String(length=200), nullable=True),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("daily_target_minutes", sa.Integer(), server_default="90", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_plans_user_id", "study_plans", ["user_id"], unique=False)
    op.create_index("ix_study_plans_week_start_date", "study_plans", ["week_start_date"], unique=False)

    op.create_table(
        "study_plan_tasks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("plan_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("task_date", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("task_type", sa.String(length=24), server_default="read", nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("priority", sa.Integer(), server_default="2", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_plan_tasks_plan_id", "study_plan_tasks", ["plan_id"], unique=False)
    op.create_index("ix_study_plan_tasks_user_id", "study_plan_tasks", ["user_id"], unique=False)
    op.create_index("ix_study_plan_tasks_task_date", "study_plan_tasks", ["task_date"], unique=False)

    op.create_table(
        "study_exam_targets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("exam_date", sa.String(length=10), nullable=False),
        sa.Column("target_score", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_exam_targets_user_id", "study_exam_targets", ["user_id"], unique=False)
    op.create_index("ix_study_exam_targets_exam_date", "study_exam_targets", ["exam_date"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=16), server_default="info", nullable=False),
        sa.Column("action_url", sa.String(length=300), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"], unique=False)
    op.create_index("ix_notifications_category", "notifications", ["category"], unique=False)
    op.create_index("ix_notifications_is_read", "notifications", ["is_read"], unique=False)
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"], unique=False)

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("notification_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("recipient", sa.String(length=200), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("detail", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["notification_id"], ["notifications.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notification_deliveries_notification_id", "notification_deliveries", ["notification_id"], unique=False
    )
    op.create_index("ix_notification_deliveries_user_id", "notification_deliveries", ["user_id"], unique=False)
    op.create_index("ix_notification_deliveries_channel", "notification_deliveries", ["channel"], unique=False)
    op.create_index("ix_notification_deliveries_status", "notification_deliveries", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("notification_deliveries")
    op.drop_table("notifications")
    op.drop_table("study_exam_targets")
    op.drop_table("study_plan_tasks")
    op.drop_table("study_plans")
    op.drop_table("parent_student_links")
    op.drop_table("assignment_submissions")
    op.drop_table("assignments")
    op.drop_table("classroom_members")
    op.drop_table("classrooms")
