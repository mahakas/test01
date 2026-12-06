"""Persisted student tutor conversation sessions.

Phase 10 adds a relational mirror of the legacy ``messages`` JSON blob
(``ChatSession.messages`` stays the source of truth until the Contract step of
ADR-PHASE-10-DATA-NORMALIZATION; both structures are written in the same
database transaction and can be reconciled row by row).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"), nullable=False, index=True)
    # Nullable until phase 6 introduces student accounts; SET NULL preserves history.
    user_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_chat_sessions_user_id_users"),
        nullable=True,
        index=True,
    )
    grade_number: Mapped[int] = mapped_column(Integer, nullable=False)
    major_code: Mapped[str] = mapped_column(String(64), nullable=False)
    branch_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mode: Mapped[str] = mapped_column(String(32), default="tutor", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    _json_type = JSON().with_variant(JSONB, "postgresql")
    messages: Mapped[list[dict[str, Any]]] = mapped_column(_json_type, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # Soft delete (Recycle Bin): hidden from students when set; admins still see it.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    # Pinned chats float to the top of the sidebar's recent list.
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )


# ---------------------------------------------------------------------------
# Phase 10: relational mirror of ChatSession.messages (ADR-PHASE-10).
# The legacy JSON column remains the read-source until reconciliation passes
# and the project owner approves the Contract step. Nothing is deleted here.
# ---------------------------------------------------------------------------

_MESSAGE_JSON_TYPE = JSON().with_variant(JSONB, "postgresql")
CHAT_MESSAGE_PROVENANCES: tuple[str, ...] = ("backfill", "live")
# v2: explicit verbatim preservation of sources/attachment null & empty shapes.
# v3: canonical checksum with fixed separators + deterministic fallback ids for
#     missing/empty/duplicate legacy ids. Rows mirrored by an older shape are
#     auto-refreshed by sync_session_messages on the next run.
CHAT_MESSAGE_SCHEMA_VERSION = 3


class ChatMessage(Base):
    """One legacy JSON message, mirrored row-by-row with its original id."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "message_id", name="uq_chat_messages_session_message"),
        Index("ix_chat_messages_session_seq", "session_id", "seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Original client-side message id, preserved verbatim ("شناسه‌های قدیمی حفظ شوند").
    message_id: Mapped[str] = mapped_column(String(128), nullable=False)
    # Exact position in the legacy JSON array; ordering must survive migration.
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Live dual-write rows get the wall-clock write time; backfilled rows keep
    # NULL because the legacy JSON carries no per-message timestamp (never invent one).
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provenance: Mapped[str] = mapped_column(String(16), nullable=False, default="backfill")
    # sha256 of the canonical JSON message dict — the reconciliation key.
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    # Any message keys outside the normalized columns, stored verbatim.
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        _MESSAGE_JSON_TYPE, nullable=False, default=dict
    )
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=CHAT_MESSAGE_SCHEMA_VERSION)
    created_row_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatMessagePart(Base):
    """Message content decomposed into ordered parts (text first; extensible)."""

    __tablename__ = "chat_message_parts"
    __table_args__ = (UniqueConstraint("message_row_id", "part_index", name="uq_chat_message_parts_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_row_id: Mapped[int] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    part_index: Mapped[int] = mapped_column(Integer, nullable=False)
    part_type: Mapped[str] = mapped_column(String(32), nullable=False, default="text")
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(_MESSAGE_JSON_TYPE, nullable=True)


class ChatMessageCitation(Base):
    """Citation provenance preserved field-by-field plus the full original dict."""

    __tablename__ = "chat_message_citations"
    __table_args__ = (
        UniqueConstraint("message_row_id", "citation_index", name="uq_chat_message_citations_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_row_id: Mapped[int] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    citation_index: Mapped[int] = mapped_column(Integer, nullable=False)
    book_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    book_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    grade_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pdf_page_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    printed_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # The complete original citation dict; nothing from the JSON is dropped.
    payload_json: Mapped[dict[str, Any]] = mapped_column(_MESSAGE_JSON_TYPE, nullable=False, default=dict)


class ChatMessageAttachment(Base):
    """Attachment reference (filename) with best-effort link to the owned UserFile."""

    __tablename__ = "chat_message_attachments"
    __table_args__ = (
        UniqueConstraint("message_row_id", "attachment_index", name="uq_chat_message_attachments_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_row_id: Mapped[int] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attachment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    # Resolved owner-scoped file row when uniquely matchable; never guessed.
    user_file_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(_MESSAGE_JSON_TYPE, nullable=True)
