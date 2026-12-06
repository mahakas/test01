"""Add human QA publishing gate columns on books and ingestion_review_decisions table.

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "b9c0d1e2f3a4"
down_revision = "a8b9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing `books` rows with `catalog_status='legacy_unverified'` intentionally stay
    # unapproved (fail-closed) and appear in the admin QA queue (`GET /api/v1/admin/books/qa-queue`)
    # until explicitly approved by a human reviewer. Rows already marked `approved` or `demo`
    # remain published.
    with op.batch_alter_table("books") as batch_op:
        batch_op.add_column(sa.Column("qa_reviewed_by", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("qa_note", sa.Text(), nullable=True))

    op.create_table(
        "ingestion_review_decisions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("previous_catalog_status", sa.String(length=32), nullable=True),
        sa.Column("new_catalog_status", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reviewer_actor", sa.String(length=128), nullable=False),
        sa.Column(
            "reviewer_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pages_done_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages_needs_review_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages_failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_ingestion_review_decisions_book_id",
        "ingestion_review_decisions",
        ["book_id"],
    )
    op.create_index(
        "ix_ingestion_review_decisions_decision",
        "ingestion_review_decisions",
        ["decision"],
    )
    op.create_index(
        "ix_ingestion_review_decisions_reviewer_user_id",
        "ingestion_review_decisions",
        ["reviewer_user_id"],
    )
    op.create_index(
        "ix_ingestion_review_decisions_created_at",
        "ingestion_review_decisions",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_ingestion_review_decisions_created_at", table_name="ingestion_review_decisions")
    op.drop_index(
        "ix_ingestion_review_decisions_reviewer_user_id", table_name="ingestion_review_decisions"
    )
    op.drop_index("ix_ingestion_review_decisions_decision", table_name="ingestion_review_decisions")
    op.drop_index("ix_ingestion_review_decisions_book_id", table_name="ingestion_review_decisions")
    op.drop_table("ingestion_review_decisions")

    with op.batch_alter_table("books") as batch_op:
        batch_op.drop_column("qa_note")
        batch_op.drop_column("qa_reviewed_by")
