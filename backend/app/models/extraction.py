"""Structured multimedia extraction models with bounding boxes (Phase 5 — T5.3)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExtractedFormula(Base):
    """Structured LaTeX / OMML mathematical formula extracted from a textbook page."""

    __tablename__ = "extracted_formulas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    book_page_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("book_pages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    latex: Mapped[str] = mapped_column(Text, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_display: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    variables_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    bbox_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    source_kind: Mapped[str] = mapped_column(
        String(32), nullable=False, default="markdown_latex"
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ExtractedTable(Base):
    """Structured row/column JSON table extracted from a textbook or Office page."""

    __tablename__ = "extracted_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    book_page_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("book_pages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    caption: Mapped[str | None] = mapped_column(String(255), nullable=True)
    headers_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rows_json: Mapped[list[list[str]]] = mapped_column(JSON, nullable=False, default=list)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    col_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    markdown_source: Mapped[str] = mapped_column(Text, nullable=False, default="")
    bbox_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    source_kind: Mapped[str] = mapped_column(
        String(32), nullable=False, default="markdown_table"
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ExtractedChart(Base):
    """Structured chart, graph, diagram or figure metadata with optional page bbox."""

    __tablename__ = "extracted_charts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    book_page_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("book_pages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    chart_type: Mapped[str] = mapped_column(String(48), nullable=False, default="figure")
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    x_axis_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    y_axis_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    series_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    description_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    bbox_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    source_kind: Mapped[str] = mapped_column(
        String(32), nullable=False, default="visual_element"
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
