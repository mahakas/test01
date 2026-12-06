"""Phase 6 RAG upgrade models: sub-page Parent-Child chunks & golden benchmark cases."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentChunk(Base):
    """Structure-aware Parent-Child textbook chunk linked to ``book_pages`` and optional ``bbox``."""

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    book_page_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("book_pages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    parent_chunk_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    printed_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    chapter_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    chunk_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="child", server_default="child", index=True
    )
    chunk_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="text", server_default="text", index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    heading_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    bbox_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="official", server_default="official"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class RagBenchmarkCase(Base):
    """Golden benchmark evaluation case persisted for live RAG Precision@k / MRR scoring."""

    __tablename__ = "rag_benchmark_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    expected_page_indices_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    expected_printed_pages_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    expected_keywords_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
