"""Phase 10 chat normalization: transactional mirror-sync and Shadow-Read policy.

Implements the Expand + Dual-Write + Shadow-Read steps of
``ADR-PHASE-10-DATA-NORMALIZATION`` for the legacy ``ChatSession.messages``
JSON blob:

- The JSON column stays the **source of truth** for the whole phase. Even in
  ``dual`` mode the API/Frontend are always served the JSON messages; the
  relational mirror is read for **parity verification only** (Shadow-Read).
  Relational-Read cutover is forbidden in Phase 10.
- Every API write of ``messages`` mirrors the array into the relational tables
  (``chat_messages`` / ``_parts`` / ``_citations`` / ``_attachments``) **in the
  same database transaction**, so a partial dual-write is impossible. This
  function never commits.
- The owning session is re-loaded from the database inside the caller's
  transaction (``SELECT ... FOR UPDATE`` on PostgreSQL) so concurrent writers
  serialize and ownership is verified from the authoritative row.
- Legacy messages with a missing/empty/duplicate id are **never dropped**: a
  deterministic, session-scoped fallback id is derived (stable across
  backfill re-runs — no random UUIDs) and the original value is preserved in
  ``metadata_json`` with an ``id_replaced`` marker.
- Attachments are resolved to ``UserFile`` rows only under a strict, unique
  owner+session match; anything ambiguous stays ``user_file_id=NULL`` and the
  original value is preserved. Another user's file is never linked.

Nothing here rewrites, summarizes or drops message content; unknown message
keys are preserved verbatim in ``metadata_json``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import UserFile
from app.models.chat import (
    CHAT_MESSAGE_PROVENANCES,
    CHAT_MESSAGE_SCHEMA_VERSION,
    ChatMessage,
    ChatMessageAttachment,
    ChatMessageCitation,
    ChatMessagePart,
    ChatSession,
)

#: Keys normalized into dedicated columns; everything else is preserved as-is.
_NORMALIZED_KEYS = ("id", "role", "content", "sources", "attachment")

#: Citation dict keys promoted to columns (ADR §7); the full dict is kept too.
_CITATION_COLUMN_KEYS = (
    "book_id",
    "book_title",
    "grade_number",
    "chapter_number",
    "chapter_title",
    "pdf_page_index",
    "printed_page_number",
    "chunk_ref",
)


def canonical_message_checksum(message: dict[str, Any]) -> str:
    """Stable sha256 of the **full** message dict — the reconciliation key.

    Canonical JSON: ``sort_keys=True`` + fixed separators + UTF-8 +
    ``ensure_ascii=False``. Any change to any field changes the checksum.
    """
    payload = json.dumps(
        message,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def deterministic_fallback_message_id(session_id: str, seq: int, message: dict[str, Any]) -> str:
    """Session-scoped deterministic id for messages with a missing/empty/duplicate
    legacy id. Depends only on (session, position, content), so backfill re-runs
    always derive the same value — never a fresh random UUID.
    """
    digest = hashlib.sha256(
        f"{session_id}|{seq}|{canonical_message_checksum(message)}".encode("utf-8")
    ).hexdigest()[:12]
    return f"auto-{seq:04d}-{digest}"


@dataclass
class MessageParts:
    """Decomposed view of one legacy JSON message."""

    message_id: str
    role: str
    content: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)
    has_sources_key: bool = False
    has_attachment_key: bool = False
    # The raw legacy "id" value (None when the key is absent, "" when empty)
    # so a replacement can preserve the original verbatim in metadata.
    raw_id: Any = None
    checksum: str = ""


def split_message(message: dict[str, Any]) -> MessageParts:
    """Split a legacy JSON message into its normalized pieces (no data loss).

    ``sources`` / ``attachment`` are promoted to rows **only** when they carry
    real content. Any other shape (``None``, ``[]``, malformed) is preserved
    verbatim in ``extras`` so the canonical checksum round-trips exactly.
    """
    known = set(_NORMALIZED_KEYS)
    extras = {k: v for k, v in message.items() if k not in known}
    sources = message.get("sources")
    normalized_sources: list[dict[str, Any]] = []
    if (
        isinstance(sources, list)
        and sources
        and all(isinstance(c, dict) for c in sources)
    ):
        normalized_sources = list(sources)
    elif "sources" in message:
        extras["sources"] = sources
    attachment = message.get("attachment")
    normalized_attachments: list[str] = []
    if isinstance(attachment, str) and attachment:
        normalized_attachments = [attachment]
    elif "attachment" in message:
        extras["attachment"] = attachment
    return MessageParts(
        message_id=str(message.get("id") or ""),
        role=str(message.get("role") or "user"),
        content=str(message.get("content") or ""),
        citations=normalized_sources,
        attachments=normalized_attachments,
        extras=extras,
        has_sources_key="sources" in message,
        has_attachment_key="attachment" in message,
        raw_id=message.get("id"),
        checksum=canonical_message_checksum(message),
    )


def _rebuild_message(row: ChatMessage, parts: list[ChatMessagePart], citations: list[ChatMessageCitation],
                     attachments: list[ChatMessageAttachment]) -> dict[str, Any]:
    """Rebuild the legacy JSON dict from relational rows (exact round-trip).

    Keys preserved verbatim in ``metadata_json`` stay untouched; keys that were
    normalized into rows are reconstructed in their original shape.
    """
    message: dict[str, Any] = dict(row.metadata_json or {})
    message["id"] = row.message_id
    message["role"] = row.role
    message["content"] = row.content
    if "sources" not in message:
        message["sources"] = [c.payload_json for c in citations] if citations else None
    if "attachment" not in message:
        message["attachment"] = attachments[0].filename if attachments else None
    return message


@dataclass
class SyncReport:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    deleted: int = 0
    invalid: int = 0
    # Messages whose legacy id was missing/empty/duplicated and received the
    # deterministic fallback id (original preserved in metadata_json).
    replaced_ids: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "inserted": self.inserted,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "deleted": self.deleted,
            "invalid": self.invalid,
            "replaced_ids": self.replaced_ids,
        }


async def _clear_message_children(db: AsyncSession, row_id: int) -> None:
    for table in (ChatMessagePart, ChatMessageCitation, ChatMessageAttachment):
        await db.execute(delete(table).where(table.__table__.c.message_row_id == row_id))


async def _resolve_attachment_user_file(
    db: AsyncSession, chat: ChatSession, filename: str
) -> str | None:
    """Strictly resolve an attachment filename to an owned ``UserFile`` id.

    A link is made **only** when exactly one active file owned by the session's
    user is bound to THIS chat session with this original filename. Ownership
    and the session relationship are both verified; ambiguity (0 or >1
    matches, or a NULL owner) yields ``None`` — never a guessed or cross-user
    link.
    """
    if chat.user_id is None:
        return None
    matches = (
        (
            await db.execute(
                select(UserFile.id).where(
                    UserFile.user_id == chat.user_id,
                    UserFile.chat_session_id == chat.id,
                    UserFile.original_filename == filename,
                    UserFile.status == "active",
                )
            )
        )
        .scalars()
        .all()
    )
    unique = set(matches)
    return unique.pop() if len(unique) == 1 else None


def _write_children(db: AsyncSession, row: ChatMessage, parts: MessageParts) -> None:
    """(Re)create the parts/citations/attachment rows for one message row."""
    db.add(ChatMessagePart(
        message_row_id=row.id,
        part_index=0,
        part_type="text",
        text=parts.content,
        payload_json=None,
    ))
    for citation_index, citation in enumerate(parts.citations):
        db.add(ChatMessageCitation(
            message_row_id=row.id,
            citation_index=citation_index,
            book_id=_to_int(citation.get("book_id")),
            book_title=_to_str(citation.get("book_title"), 255),
            grade_number=_to_int(citation.get("grade_number")),
            chapter_number=_to_int(citation.get("chapter_number")),
            chapter_title=_to_str(citation.get("chapter_title"), 255),
            pdf_page_index=_to_int(citation.get("pdf_page_index")),
            printed_page_number=_to_int(citation.get("printed_page_number")),
            chunk_ref=_to_str(citation.get("chunk_ref"), 160),
            payload_json=citation,
        ))
    for attachment_index, filename in enumerate(parts.attachments):
        db.add(ChatMessageAttachment(
            message_row_id=row.id,
            attachment_index=attachment_index,
            filename=filename[:512],
            # user_file_id is filled right after by the strict resolver.
            user_file_id=None,
            payload_json=None,
        ))


async def sync_session_messages(
    db: AsyncSession,
    chat: Any,
    *,
    provenance: str,
) -> SyncReport:
    """Mirror ``chat.messages`` JSON into the relational tables.

    MUST be called before the caller's ``db.commit()`` so both structures commit
    atomically (no partial dual-write); this function never commits. Idempotent:
    replaying the same JSON for the same session yields the same relational
    state.

    Ordering per ADR §14.4 + Final Amendment §3: the session id is taken from
    the caller, pending changes are flushed, the row is then LOCKED in the
    database (``SELECT ... FOR UPDATE`` on PostgreSQL) and refreshed with
    ``populate_existing=True`` (a real ORM refresh — identity-map objects are
    otherwise left stale), ownership is verified, and only then is the mirror
    written from the refreshed ``messages`` with the shared canonical checksum.
    A stale caller-held snapshot is never mirrored.
    """
    if provenance not in CHAT_MESSAGE_PROVENANCES:
        raise ValueError(f"unknown provenance: {provenance!r}")

    # Final Amendment §3, step 2: flush the caller's pending JSON mutation
    # BEFORE the locked refresh — ``populate_existing`` overwrites object
    # attributes with the database value, so the intended state must be in the
    # transaction first (with autoflush this is also implied; explicit is safe).
    await db.flush()

    # Authoritative session row + write serialization (PostgreSQL row lock).
    # Final Amendment §3, steps 3-5: a plain re-select DISCARDS the newly
    # selected data when the object is already in the identity map (proven
    # empirically: a stale object keeps its old ``messages``). Forcing
    # ``populate_existing=True`` makes the ORM replace the object's state with
    # the current row. On SQLite the dialect does not support FOR UPDATE; the
    # clause is only emitted for PostgreSQL and single-writer arbitration is
    # documented, never claimed to be a row lock.
    session_stmt = (
        select(ChatSession)
        .where(ChatSession.id == chat.id)
        .execution_options(populate_existing=True)
    )
    if (await db.connection()).dialect.name == "postgresql":
        session_stmt = session_stmt.with_for_update()
    authoritative = (await db.execute(session_stmt)).scalar_one_or_none()
    if authoritative is None:
        raise ValueError(f"chat session {chat.id!r} not found in database")
    caller_owner = getattr(chat, "user_id", None)
    if caller_owner is not None and authoritative.user_id != caller_owner:
        raise PermissionError(
            f"chat session {chat.id!r} is not owned by user {caller_owner!r}"
        )
    chat = authoritative
    # Mirror the CURRENT database state of the session, read after the lock —
    # never a caller-held pre-lock snapshot (ADR §14.4). On the API paths the
    # caller mutated this same ORM object in this transaction, so the value it
    # wrote is exactly what gets mirrored and committed together.
    messages = chat.messages

    report = SyncReport()
    rows = (
        (await db.execute(select(ChatMessage).where(ChatMessage.session_id == chat.id))).scalars().all()
    )
    by_message_id = {row.message_id: row for row in rows}

    seen_ids: set[str] = set()
    now = datetime.now(timezone.utc)
    for seq, raw in enumerate(messages or []):
        if not isinstance(raw, dict):
            report.invalid += 1
            continue
        parts = split_message(raw)
        original_id = parts.message_id
        # A legacy id is usable only when present, non-empty, unique in this
        # array and within the column length. Anything else gets the
        # deterministic fallback id — the message itself is never dropped.
        usable = (
            bool(original_id)
            and original_id not in seen_ids
            and len(original_id) <= 128
        )
        if usable:
            effective_id = original_id
        else:
            effective_id = deterministic_fallback_message_id(chat.id, seq, raw)
            while effective_id in seen_ids:  # deterministic collision suffix
                effective_id = f"{effective_id}-r"
            # Preserve the original value verbatim (None vs "" kept distinct).
            parts.extras["legacy_id"] = parts.raw_id
            parts.extras["id_replaced"] = True
            report.replaced_ids += 1
        seen_ids.add(effective_id)
        parts.message_id = effective_id

        row = by_message_id.get(parts.message_id)
        if (
            row is not None
            and row.source_checksum == parts.checksum
            and row.schema_version == CHAT_MESSAGE_SCHEMA_VERSION
            and row.seq == seq
        ):
            report.unchanged += 1
            continue

        if row is None:
            row = ChatMessage(
                session_id=chat.id,
                message_id=parts.message_id,
                seq=seq,
                role=parts.role,
                content=parts.content,
                created_at=now if provenance == "live" else None,
                provenance=provenance,
                source_checksum=parts.checksum,
                metadata_json=parts.extras,
            )
            db.add(row)
            report.inserted += 1
        else:
            row.seq = seq
            row.role = parts.role
            row.content = parts.content
            row.source_checksum = parts.checksum
            row.metadata_json = parts.extras
            row.schema_version = CHAT_MESSAGE_SCHEMA_VERSION
            if provenance == "live":
                # Live API write: the row becomes live and gets a real UTC
                # timestamp the first time it is touched by a live write. An
                # existing live timestamp is never rewritten.
                row.provenance = "live"
                if row.created_at is None:
                    row.created_at = now
            # provenance == "backfill": refresh the mirror to the JSON source
            # of truth without touching provenance or created_at (never
            # invents or rewrites a timestamp, never demotes a live row).
            report.updated += 1

        await db.flush()  # assigns row.id for children
        await _clear_message_children(db, row.id)
        _write_children(db, row, parts)
        # Strict attachment resolution (owner + session + unique filename).
        for attachment_row in (
            (await db.execute(
                select(ChatMessageAttachment).where(ChatMessageAttachment.message_row_id == row.id)
            ))
            .scalars()
            .all()
        ):
            attachment_row.user_file_id = await _resolve_attachment_user_file(
                db, chat, attachment_row.filename
            )

    # Messages removed/regenerated by the client disappear from the mirror too.
    orphan_ids = [row.id for mid, row in by_message_id.items() if mid not in seen_ids]
    for row_id in orphan_ids:
        await _clear_message_children(db, row_id)
    if orphan_ids:
        await db.execute(delete(ChatMessage).where(ChatMessage.id.in_(orphan_ids)))
    report.deleted = len(orphan_ids)
    return report


async def delete_session_mirror(db: AsyncSession, session_id: str) -> int:
    """Remove all mirror rows of one session (used by hard-delete/purge).

    Returns the number of message rows removed. Callers run this in the same
    transaction as the session deletion so the mirror can never outlive its
    session on dialects without enforced FK cascades (SQLite).
    """
    row_ids = (
        (await db.scalars(select(ChatMessage.id).where(ChatMessage.session_id == session_id)))
        .all()
    )
    for row_id in row_ids:
        await _clear_message_children(db, row_id)
    if row_ids:
        await db.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))
    return len(row_ids)


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_str(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text[:limit]


@dataclass
class ReadResult:
    """Shadow-Read result: the caller always serves ``messages`` (JSON)."""

    messages: list[dict[str, Any]]
    read_mode: str  # "json" (legacy) | "dual" (shadow parity check ran)
    conflicts: list[dict[str, Any]] = field(default_factory=list)


async def read_session_messages(db: AsyncSession, chat: Any, *, read_mode: str) -> ReadResult:
    """Shadow-Read with explicit policy and conflict detection.

    ``json`` → legacy behaviour, returns ``chat.messages`` untouched.
    ``dual`` → the relational mirror is rebuilt and compared against the JSON
    source for parity; **the JSON messages are always what the caller serves**.
    Any divergence (in either direction) is reported in ``conflicts`` and the
    JSON wins. No relational data is ever delivered to a client in Phase 10.
    """
    json_messages = list(chat.messages or [])
    if read_mode != "dual":
        return ReadResult(messages=json_messages, read_mode="json")
    rows = (
        (await db.execute(
            select(ChatMessage).where(ChatMessage.session_id == chat.id).order_by(ChatMessage.seq)
        ))
        .scalars()
        .all()
    )
    conflicts: list[dict[str, Any]] = []
    if not rows:
        return ReadResult(
            messages=json_messages,
            read_mode="dual",
            conflicts=[{"message_id": None, "reason": "empty_mirror"}],
        )
    row_ids = [row.id for row in rows]
    part_rows = (await db.execute(
        select(ChatMessagePart).where(ChatMessagePart.message_row_id.in_(row_ids)).order_by(ChatMessagePart.part_index)
    )).scalars().all()
    citation_rows = (await db.execute(
        select(ChatMessageCitation).where(ChatMessageCitation.message_row_id.in_(row_ids)).order_by(ChatMessageCitation.citation_index)
    )).scalars().all()
    attachment_rows = (await db.execute(
        select(ChatMessageAttachment).where(ChatMessageAttachment.message_row_id.in_(row_ids)).order_by(ChatMessageAttachment.attachment_index)
    )).scalars().all()

    parts_by_message: dict[int, list[ChatMessagePart]] = {}
    citations_by_message: dict[int, list[ChatMessageCitation]] = {}
    attachments_by_message: dict[int, list[ChatMessageAttachment]] = {}
    for part in part_rows:
        parts_by_message.setdefault(part.message_row_id, []).append(part)
    for citation in citation_rows:
        citations_by_message.setdefault(citation.message_row_id, []).append(citation)
    for attachment in attachment_rows:
        attachments_by_message.setdefault(attachment.message_row_id, []).append(attachment)

    # Parity by position (seq): fallback ids make id-based matching wrong for
    # replaced legacy ids; seq is the authoritative order in both structures.
    for seq, json_message in enumerate(json_messages):
        if not isinstance(json_message, dict):
            continue
        if seq >= len(rows):
            conflicts.append({
                "message_id": json_message.get("id"),
                "seq": seq,
                "reason": "missing_in_relational",
            })
            continue
        row = rows[seq]
        rebuilt = _rebuild_message(
            row,
            parts_by_message.get(row.id, []),
            citations_by_message.get(row.id, []),
            attachments_by_message.get(row.id, []),
        )
        rebuilt_checksum = canonical_message_checksum(rebuilt)
        json_checksum = canonical_message_checksum(json_message)
        if rebuilt_checksum != json_checksum:
            conflicts.append({
                "message_id": row.message_id,
                "seq": seq,
                "reason": "checksum_mismatch",
                "relational_checksum": rebuilt_checksum,
                "json_checksum": json_checksum,
            })
    if len(rows) > len(json_messages):
        for row in rows[len(json_messages):]:
            conflicts.append({
                "message_id": row.message_id,
                "seq": row.seq,
                "reason": "extra_in_relational",
            })
    return ReadResult(messages=json_messages, read_mode="dual", conflicts=conflicts)
