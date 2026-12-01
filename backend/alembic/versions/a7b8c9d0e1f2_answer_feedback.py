"""Student answer feedback: per-answer votes with a review queue.

Adds ``answer_feedback`` — one row per student vote on one AI answer, with an
optional reason and note, and the admin review fields used by
``/admin`` → Observability → «بازخورد پاسخ‌ها».

The table is independent of ``ai_audit_logs`` (the FK is ``SET NULL``), so a
vote and its triage survive audit retention.

Revision ID: a7b8c9d0e1f2
Revises: d2e3f4a5b6c7
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "a7b8c9d0e1f2"
down_revision = "d2e3f4a5b6c7"
branch_labels = None
depends_on = None

_TABLE = "answer_feedback"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("audit_id", sa.String(length=36), nullable=True),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("chat_session_id", sa.String(length=64), nullable=True),
        sa.Column("feature_key", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=True),
        sa.Column("verdict", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=48), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("answer_preview", sa.String(length=400), nullable=True),
        sa.Column("review_status", sa.String(length=24), server_default="open", nullable=False),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("admin_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["ai_audit_logs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_answer_feedback_audit_id", _TABLE, ["audit_id"])
    op.create_index("ix_answer_feedback_user_id", _TABLE, ["user_id"])
    op.create_index("ix_answer_feedback_created_at", _TABLE, ["created_at"])
    op.create_index("ix_answer_feedback_review_status", _TABLE, ["review_status"])


def downgrade() -> None:
    for name in (
        "ix_answer_feedback_review_status",
        "ix_answer_feedback_created_at",
        "ix_answer_feedback_user_id",
        "ix_answer_feedback_audit_id",
    ):
        op.drop_index(name, table_name=_TABLE)
    op.drop_table(_TABLE)
