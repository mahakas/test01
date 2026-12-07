"""Phase 12 (T12.1): Parent School courses, lessons & guardian progress tables.

Revision ID: f9a0b1c2d3e4
Revises: f8a9b0c1d2e3
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f9a0b1c2d3e4"
down_revision = "f8a9b0c1d2e3"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    if not _table_exists("parent_school_courses"):
        op.create_table(
            "parent_school_courses",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("slug", sa.String(length=100), nullable=False),
            sa.Column("title_fa", sa.String(length=180), nullable=False),
            sa.Column("subtitle_fa", sa.String(length=280), nullable=True),
            sa.Column("description_md", sa.Text(), nullable=False, server_default=""),
            sa.Column("cover_image_url", sa.String(length=512), nullable=True),
            sa.Column("category", sa.String(length=48), nullable=False, server_default="parenting"),
            sa.Column("age_group", sa.String(length=40), nullable=False, server_default="all"),
            sa.Column("min_grade", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("max_grade", sa.Integer(), nullable=False, server_default="12"),
            sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("difficulty", sa.String(length=24), nullable=False, server_default="beginner"),
            sa.Column("allowed_plans_json", json_type, nullable=False, server_default="[]"),
            sa.Column(
                "allowed_roles_json",
                json_type,
                nullable=False,
                server_default='["guardian","admin","super_admin"]',
            ),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
            sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("author_name", sa.String(length=120), nullable=True),
            sa.Column("safety_disclaimer_fa", sa.String(length=400), nullable=True),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_parent_school_courses_slug", "parent_school_courses", ["slug"], unique=True
        )
        op.create_index("ix_parent_school_courses_category", "parent_school_courses", ["category"])
        op.create_index("ix_parent_school_courses_age_group", "parent_school_courses", ["age_group"])
        op.create_index("ix_parent_school_courses_status", "parent_school_courses", ["status"])

    if not _table_exists("parent_school_lessons"):
        op.create_table(
            "parent_school_lessons",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "course_id",
                sa.String(length=36),
                sa.ForeignKey("parent_school_courses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title_fa", sa.String(length=180), nullable=False),
            sa.Column("summary_fa", sa.String(length=320), nullable=True),
            sa.Column(
                "content_type", sa.String(length=24), nullable=False, server_default="article"
            ),
            sa.Column("body_md", sa.Text(), nullable=False, server_default=""),
            sa.Column("media_url", sa.String(length=512), nullable=True),
            sa.Column("media_kind", sa.String(length=16), nullable=True),
            sa.Column("attachment_url", sa.String(length=512), nullable=True),
            sa.Column("attachment_title_fa", sa.String(length=160), nullable=True),
            sa.Column("checklist_json", json_type, nullable=False, server_default="[]"),
            sa.Column("quiz_json", json_type, nullable=False, server_default="[]"),
            sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="8"),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("is_preview", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_parent_school_lessons_course_id", "parent_school_lessons", ["course_id"]
        )
        op.create_index(
            "ix_parent_school_lessons_content_type", "parent_school_lessons", ["content_type"]
        )

    if not _table_exists("parent_school_progress"):
        op.create_table(
            "parent_school_progress",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "course_id",
                sa.String(length=36),
                sa.ForeignKey("parent_school_courses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "lesson_id",
                sa.String(length=36),
                sa.ForeignKey("parent_school_lessons.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="in_progress"),
            sa.Column("checked_items_json", json_type, nullable=False, server_default="[]"),
            sa.Column("quiz_answers_json", json_type, nullable=False, server_default="{}"),
            sa.Column("quiz_score_pct", sa.Float(), nullable=True),
            sa.Column("quiz_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("time_spent_seconds", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reflection_note", sa.Text(), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "user_id", "lesson_id", name="uq_parent_school_progress_user_lesson"
            ),
        )
        op.create_index(
            "ix_parent_school_progress_user_id", "parent_school_progress", ["user_id"]
        )
        op.create_index(
            "ix_parent_school_progress_course_id", "parent_school_progress", ["course_id"]
        )
        op.create_index(
            "ix_parent_school_progress_lesson_id", "parent_school_progress", ["lesson_id"]
        )
        op.create_index(
            "ix_parent_school_progress_status", "parent_school_progress", ["status"]
        )


def downgrade() -> None:
    if _table_exists("parent_school_progress"):
        op.drop_table("parent_school_progress")
    if _table_exists("parent_school_lessons"):
        op.drop_table("parent_school_lessons")
    if _table_exists("parent_school_courses"):
        op.drop_table("parent_school_courses")
