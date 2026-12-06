"""Phase 9: learning sciences — FSRS review columns, BKT skill states, exam rubrics & question bank.

Revision ID: e3f4a5b6c7d8
Revises: c1d2e3f4a5b6
Create Date: 2026-12-06
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e3f4a5b6c7d8"
down_revision: Union[str, Sequence[str], None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    # 1. Soft-migration FSRS columns on flashcard_reviews (T9.1)
    with op.batch_alter_table("flashcard_reviews") as batch_op:
        batch_op.add_column(
            sa.Column(
                "scheduler_algo",
                sa.String(length=16),
                nullable=False,
                server_default="sm2",
            )
        )
        batch_op.add_column(sa.Column("fsrs_stability", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("fsrs_difficulty", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "fsrs_elapsed_days",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "fsrs_scheduled_days",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "fsrs_lapses",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "fsrs_state",
                sa.String(length=16),
                nullable=False,
                server_default="new",
            )
        )
        batch_op.add_column(sa.Column("fsrs_retrievability", sa.Float(), nullable=True))

    # 2. bkt_skill_states (T9.2)
    op.create_table(
        "bkt_skill_states",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("skill_key", sa.String(length=128), nullable=False),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.Column("objective_id", sa.Integer(), nullable=True),
        sa.Column("p_know", sa.Float(), nullable=False, server_default="0.2"),
        sa.Column("p_init", sa.Float(), nullable=False, server_default="0.2"),
        sa.Column("p_transit", sa.Float(), nullable=False, server_default="0.15"),
        sa.Column("p_slip", sa.Float(), nullable=False, server_default="0.1"),
        sa.Column("p_guess", sa.Float(), nullable=False, server_default="0.2"),
        sa.Column("observations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_component", sa.String(length=24), nullable=True),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index("ix_bkt_skill_states_user_id", "bkt_skill_states", ["user_id"])
    op.create_index("ix_bkt_skill_states_book_id", "bkt_skill_states", ["book_id"])
    op.create_index(
        "ix_bkt_skill_states_user_book_skill",
        "bkt_skill_states",
        ["user_id", "book_id", "skill_key"],
        unique=True,
    )

    # 3. exam_rubrics (T9.3 / T9.4)
    op.create_table(
        "exam_rubrics",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "question_type",
            sa.String(length=24),
            nullable=False,
            server_default="essay",
        ),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column("subject_key", sa.String(length=120), nullable=True),
        sa.Column("max_points", sa.Float(), nullable=False, server_default="2.0"),
        sa.Column("criteria_json", _json_type, nullable=False),
        sa.Column(
            "grading_notes_fa",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
        sa.Column(
            "strictness",
            sa.String(length=16),
            nullable=False,
            server_default="standard",
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index("ix_exam_rubrics_book_id", "exam_rubrics", ["book_id"])

    # 4. question_bank_items (T9.4)
    op.create_table(
        "question_bank_items",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.Column("chapter_title", sa.String(length=255), nullable=True),
        sa.Column("printed_page_number", sa.Integer(), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column(
            "question_type",
            sa.String(length=24),
            nullable=False,
            server_default="mcq",
        ),
        sa.Column(
            "difficulty",
            sa.String(length=16),
            nullable=False,
            server_default="medium",
        ),
        sa.Column(
            "bloom_level",
            sa.String(length=24),
            nullable=False,
            server_default="understand",
        ),
        sa.Column("points", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("prompt_md", sa.Text(), nullable=False),
        sa.Column("payload_json", _json_type, nullable=False),
        sa.Column("answer_key_json", _json_type, nullable=False),
        sa.Column(
            "explanation_md",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
        sa.Column(
            "rubric_id",
            sa.String(length=36),
            sa.ForeignKey("exam_rubrics.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tags_json", _json_type, nullable=False),
        sa.Column("source_json", _json_type, nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="approved",
        ),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index("ix_question_bank_items_book_id", "question_bank_items", ["book_id"])
    op.create_index(
        "ix_question_bank_items_chapter_number",
        "question_bank_items",
        ["chapter_number"],
    )
    op.create_index(
        "ix_question_bank_items_rubric_id", "question_bank_items", ["rubric_id"]
    )
    op.create_index(
        "ix_question_bank_book_type_status",
        "question_bank_items",
        ["book_id", "question_type", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_question_bank_book_type_status", table_name="question_bank_items")
    op.drop_index("ix_question_bank_items_rubric_id", table_name="question_bank_items")
    op.drop_index("ix_question_bank_items_chapter_number", table_name="question_bank_items")
    op.drop_index("ix_question_bank_items_book_id", table_name="question_bank_items")
    op.drop_table("question_bank_items")

    op.drop_index("ix_exam_rubrics_book_id", table_name="exam_rubrics")
    op.drop_table("exam_rubrics")

    op.drop_index("ix_bkt_skill_states_user_book_skill", table_name="bkt_skill_states")
    op.drop_index("ix_bkt_skill_states_book_id", table_name="bkt_skill_states")
    op.drop_index("ix_bkt_skill_states_user_id", table_name="bkt_skill_states")
    op.drop_table("bkt_skill_states")

    with op.batch_alter_table("flashcard_reviews") as batch_op:
        batch_op.drop_column("fsrs_retrievability")
        batch_op.drop_column("fsrs_state")
        batch_op.drop_column("fsrs_lapses")
        batch_op.drop_column("fsrs_scheduled_days")
        batch_op.drop_column("fsrs_elapsed_days")
        batch_op.drop_column("fsrs_difficulty")
        batch_op.drop_column("fsrs_stability")
        batch_op.drop_column("scheduler_algo")
