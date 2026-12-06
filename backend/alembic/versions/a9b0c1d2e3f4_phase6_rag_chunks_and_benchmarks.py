"""Phase 6 (T6.1–T6.4): books.source_type, document_chunks (Parent-Child) & rag_benchmark_cases.

Revision ID: a9b0c1d2e3f4
Revises: f5a6b7c8d9e0
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "a9b0c1d2e3f4"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def _column_exists(table: str, column: str) -> bool:
    return any(col["name"] == column for col in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    if _table_exists("books") and not _column_exists("books", "source_type"):
        with op.batch_alter_table("books") as batch_op:
            batch_op.add_column(
                sa.Column(
                    "source_type",
                    sa.String(length=24),
                    nullable=False,
                    server_default="official",
                )
            )

    if not _table_exists("document_chunks"):
        op.create_table(
            "document_chunks",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "book_id",
                sa.Integer(),
                sa.ForeignKey("books.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "book_page_id",
                sa.Integer(),
                sa.ForeignKey("book_pages.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column(
                "parent_chunk_id",
                sa.Integer(),
                sa.ForeignKey("document_chunks.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("pdf_page_index", sa.Integer(), nullable=False),
            sa.Column("printed_page_number", sa.Integer(), nullable=True),
            sa.Column("chapter_number", sa.Integer(), nullable=True),
            sa.Column("chapter_title", sa.String(length=255), nullable=True),
            sa.Column(
                "chunk_level",
                sa.String(length=16),
                nullable=False,
                server_default="child",
            ),
            sa.Column(
                "chunk_type",
                sa.String(length=24),
                nullable=False,
                server_default="text",
            ),
            sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("heading_path", sa.String(length=512), nullable=True),
            sa.Column("content_markdown", sa.Text(), nullable=False),
            sa.Column("normalized_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("token_estimate", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("content_hash", sa.String(length=64), nullable=False),
            sa.Column("bbox_json", sa.JSON(), nullable=True),
            sa.Column(
                "source_type",
                sa.String(length=24),
                nullable=False,
                server_default="official",
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_document_chunks_book_id", "document_chunks", ["book_id"])
        op.create_index("ix_document_chunks_book_page_id", "document_chunks", ["book_page_id"])
        op.create_index("ix_document_chunks_parent_chunk_id", "document_chunks", ["parent_chunk_id"])
        op.create_index("ix_document_chunks_pdf_page_index", "document_chunks", ["pdf_page_index"])
        op.create_index("ix_document_chunks_chapter_number", "document_chunks", ["chapter_number"])
        op.create_index("ix_document_chunks_chunk_level", "document_chunks", ["chunk_level"])
        op.create_index("ix_document_chunks_chunk_type", "document_chunks", ["chunk_type"])
        op.create_index("ix_document_chunks_content_hash", "document_chunks", ["content_hash"])

    if not _table_exists("rag_benchmark_cases"):
        op.create_table(
            "rag_benchmark_cases",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "book_id",
                sa.Integer(),
                sa.ForeignKey("books.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("question", sa.Text(), nullable=False),
            sa.Column("expected_page_indices_json", sa.JSON(), nullable=False),
            sa.Column("expected_printed_pages_json", sa.JSON(), nullable=False),
            sa.Column("expected_keywords_json", sa.JSON(), nullable=False),
            sa.Column("notes", sa.String(length=255), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_by", sa.String(length=128), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_rag_benchmark_cases_book_id", "rag_benchmark_cases", ["book_id"])


def downgrade() -> None:
    if _table_exists("rag_benchmark_cases"):
        op.drop_table("rag_benchmark_cases")
    if _table_exists("document_chunks"):
        op.drop_table("document_chunks")
    if _table_exists("books") and _column_exists("books", "source_type"):
        with op.batch_alter_table("books") as batch_op:
            batch_op.drop_column("source_type")
