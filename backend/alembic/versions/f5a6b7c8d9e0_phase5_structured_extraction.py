"""Phase 5 (T5.3): Structured extraction tables (extracted_formulas, extracted_tables, extracted_charts).

Revision ID: f5a6b7c8d9e0
Revises: c0d1e2f3a4b5
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "f5a6b7c8d9e0"
down_revision = "c0d1e2f3a4b5"
branch_labels = None
depends_on = None


def _table_exists(name: str) -> bool:
    bind = op.get_bind()
    return name in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if not _table_exists("extracted_formulas"):
        op.create_table(
            "extracted_formulas",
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
            sa.Column("pdf_page_index", sa.Integer(), nullable=False),
            sa.Column("sequence_index", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("latex", sa.Text(), nullable=False),
            sa.Column("raw_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("is_display", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("label", sa.String(length=120), nullable=True),
            sa.Column("variables_json", sa.JSON(), nullable=False),
            sa.Column("bbox_json", sa.JSON(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column(
                "source_kind",
                sa.String(length=32),
                nullable=False,
                server_default="markdown_latex",
            ),
            sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_extracted_formulas_book_id", "extracted_formulas", ["book_id"])
        op.create_index("ix_extracted_formulas_book_page_id", "extracted_formulas", ["book_page_id"])
        op.create_index("ix_extracted_formulas_pdf_page_index", "extracted_formulas", ["pdf_page_index"])

    if not _table_exists("extracted_tables"):
        op.create_table(
            "extracted_tables",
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
            sa.Column("pdf_page_index", sa.Integer(), nullable=False),
            sa.Column("sequence_index", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("caption", sa.String(length=255), nullable=True),
            sa.Column("headers_json", sa.JSON(), nullable=False),
            sa.Column("rows_json", sa.JSON(), nullable=False),
            sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("col_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("markdown_source", sa.Text(), nullable=False, server_default=""),
            sa.Column("bbox_json", sa.JSON(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column(
                "source_kind",
                sa.String(length=32),
                nullable=False,
                server_default="markdown_table",
            ),
            sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_extracted_tables_book_id", "extracted_tables", ["book_id"])
        op.create_index("ix_extracted_tables_book_page_id", "extracted_tables", ["book_page_id"])
        op.create_index("ix_extracted_tables_pdf_page_index", "extracted_tables", ["pdf_page_index"])

    if not _table_exists("extracted_charts"):
        op.create_table(
            "extracted_charts",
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
            sa.Column("pdf_page_index", sa.Integer(), nullable=False),
            sa.Column("sequence_index", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("chart_type", sa.String(length=48), nullable=False, server_default="figure"),
            sa.Column("title", sa.String(length=255), nullable=True),
            sa.Column("x_axis_label", sa.String(length=120), nullable=True),
            sa.Column("y_axis_label", sa.String(length=120), nullable=True),
            sa.Column("series_json", sa.JSON(), nullable=False),
            sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
            sa.Column("bbox_json", sa.JSON(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column(
                "source_kind",
                sa.String(length=32),
                nullable=False,
                server_default="visual_element",
            ),
            sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_extracted_charts_book_id", "extracted_charts", ["book_id"])
        op.create_index("ix_extracted_charts_book_page_id", "extracted_charts", ["book_page_id"])
        op.create_index("ix_extracted_charts_pdf_page_index", "extracted_charts", ["pdf_page_index"])


def downgrade() -> None:
    if _table_exists("extracted_charts"):
        op.drop_table("extracted_charts")
    if _table_exists("extracted_tables"):
        op.drop_table("extracted_tables")
    if _table_exists("extracted_formulas"):
        op.drop_table("extracted_formulas")
