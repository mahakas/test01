"""Phase 8 (T8.1–T8.3): answer_verification_policies & answer_verification_logs.

Revision ID: c1d2e3f4a5b6
Revises: b0c1d2e3f4a5
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c1d2e3f4a5b6"
down_revision = "b0c1d2e3f4a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "answer_verification_policies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("policy_key", sa.String(length=120), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column("subject_key", sa.String(length=120), nullable=True),
        sa.Column("strictness_mode", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("enable_citation_check", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enable_quote_check", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enable_math_check", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enable_llm_verifier", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("enable_auto_repair", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("min_quote_overlap", sa.Float(), nullable=False, server_default="0.72"),
        sa.Column("min_confidence_score", sa.Float(), nullable=False, server_default="0.65"),
        sa.Column("fail_closed_on_math_error", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("fail_closed_on_quote_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("max_repair_attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.String(length=400), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_answer_verification_policies_policy_key",
        "answer_verification_policies",
        ["policy_key"],
        unique=True,
    )
    op.create_index(
        "ix_answer_verification_policies_grade_number",
        "answer_verification_policies",
        ["grade_number"],
        unique=False,
    )
    op.create_index(
        "ix_answer_verification_policies_subject_key",
        "answer_verification_policies",
        ["subject_key"],
        unique=False,
    )
    op.create_index(
        "ix_avp_grade_subject",
        "answer_verification_policies",
        ["grade_number", "subject_key"],
        unique=False,
    )

    op.create_table(
        "answer_verification_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("audit_id", sa.String(length=36), nullable=True),
        sa.Column("feedback_id", sa.String(length=36), nullable=True),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("feature_key", sa.String(length=64), nullable=False, server_default="chat"),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column("subject_key", sa.String(length=120), nullable=True),
        sa.Column("policy_key", sa.String(length=120), nullable=False, server_default="default"),
        sa.Column("strictness_mode", sa.String(length=24), nullable=False, server_default="standard"),
        sa.Column("verdict", sa.String(length=24), nullable=False, server_default="pass"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("confidence_label", sa.String(length=24), nullable=False, server_default="high"),
        sa.Column("citation_ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("quote_ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("math_ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("llm_ok", sa.Boolean(), nullable=True),
        sa.Column("repair_attempted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("repair_succeeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("math_engine", sa.String(length=24), nullable=True),
        sa.Column("math_claims_checked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quote_claims_checked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("issues_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("question_preview", sa.String(length=400), nullable=True),
        sa.Column("original_answer_preview", sa.String(length=600), nullable=True),
        sa.Column("final_answer_preview", sa.String(length=600), nullable=True),
        sa.Column("layer_results_json", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False, server_default="none"),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["ai_audit_logs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["feedback_id"], ["answer_feedback.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in (
        "audit_id",
        "feedback_id",
        "user_id",
        "book_id",
        "feature_key",
        "grade_number",
        "subject_key",
        "verdict",
        "issues_count",
        "review_status",
        "created_at",
    ):
        op.create_index(
            f"ix_answer_verification_logs_{col}",
            "answer_verification_logs",
            [col],
            unique=False,
        )
    op.create_index(
        "ix_avl_verdict_created",
        "answer_verification_logs",
        ["verdict", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_avl_review_created",
        "answer_verification_logs",
        ["review_status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_avl_review_created", table_name="answer_verification_logs")
    op.drop_index("ix_avl_verdict_created", table_name="answer_verification_logs")
    for col in (
        "created_at",
        "review_status",
        "issues_count",
        "verdict",
        "subject_key",
        "grade_number",
        "feature_key",
        "book_id",
        "user_id",
        "feedback_id",
        "audit_id",
    ):
        op.drop_index(
            f"ix_answer_verification_logs_{col}",
            table_name="answer_verification_logs",
        )
    op.drop_table("answer_verification_logs")

    op.drop_index("ix_avp_grade_subject", table_name="answer_verification_policies")
    op.drop_index(
        "ix_answer_verification_policies_subject_key",
        table_name="answer_verification_policies",
    )
    op.drop_index(
        "ix_answer_verification_policies_grade_number",
        table_name="answer_verification_policies",
    )
    op.drop_index(
        "ix_answer_verification_policies_policy_key",
        table_name="answer_verification_policies",
    )
    op.drop_table("answer_verification_policies")
