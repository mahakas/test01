"""Phase 10: chat normalization mirror + learning events ledger.

Expand step of ADR-PHASE-10-DATA-NORMALIZATION. Purely additive:
- 4 relational mirror tables for the legacy ``chat_sessions.messages`` JSON
  (the JSON column stays the source of truth until the Contract step).
- 1 append-only idempotent ``learning_events`` ledger.
- 1 backfill checkpoint table for the restartable chat backfill job.

No column of an existing table is altered; no data is moved or deleted.
Downgrade only drops the new structures (the JSON blob remains intact), so no
sole copy of data can be lost.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a7b6c5d4e3f2"
down_revision: Union[str, Sequence[str], None] = "d9e0f1a2b3c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_json_type = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.String(length=128), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provenance", sa.String(length=16), nullable=False, server_default="backfill"),
        sa.Column("source_checksum", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", _json_type, nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_row_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.UniqueConstraint("session_id", "message_id", name="uq_chat_messages_session_message"),
    )
    op.create_index("ix_chat_messages_session_id", "chat_messages", ["session_id"])
    op.create_index("ix_chat_messages_session_seq", "chat_messages", ["session_id", "seq"])

    op.create_table(
        "chat_message_parts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_row_id", sa.Integer(), sa.ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("part_index", sa.Integer(), nullable=False),
        sa.Column("part_type", sa.String(length=32), nullable=False, server_default="text"),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("payload_json", _json_type, nullable=True),
        sa.UniqueConstraint("message_row_id", "part_index", name="uq_chat_message_parts_order"),
    )
    op.create_index("ix_chat_message_parts_message_row_id", "chat_message_parts", ["message_row_id"])

    op.create_table(
        "chat_message_citations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_row_id", sa.Integer(), sa.ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("citation_index", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("book_title", sa.String(length=255), nullable=True),
        sa.Column("grade_number", sa.Integer(), nullable=True),
        sa.Column("chapter_number", sa.Integer(), nullable=True),
        sa.Column("chapter_title", sa.String(length=255), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("printed_page_number", sa.Integer(), nullable=True),
        sa.Column("chunk_ref", sa.String(length=160), nullable=True),
        sa.Column("payload_json", _json_type, nullable=False),
        sa.UniqueConstraint("message_row_id", "citation_index", name="uq_chat_message_citations_order"),
    )
    op.create_index("ix_chat_message_citations_message_row_id", "chat_message_citations", ["message_row_id"])
    op.create_index("ix_chat_message_citations_book_id", "chat_message_citations", ["book_id"])

    op.create_table(
        "chat_message_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_row_id", sa.Integer(), sa.ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attachment_index", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("user_file_id", sa.String(length=36), nullable=True),
        sa.Column("payload_json", _json_type, nullable=True),
        sa.UniqueConstraint("message_row_id", "attachment_index", name="uq_chat_message_attachments_order"),
    )
    op.create_index("ix_chat_message_attachments_message_row_id", "chat_message_attachments", ["message_row_id"])

    op.create_table(
        "learning_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_reference", sa.String(length=255), nullable=False),
        sa.Column("entity_type", sa.String(length=48), nullable=True),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("provenance", _json_type, nullable=True),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_learning_events_idempotency_key"),
        sa.UniqueConstraint("event_id", name="uq_learning_events_event_id"),
    )
    op.create_index("ix_learning_events_user_id", "learning_events", ["user_id"])
    op.create_index("ix_learning_events_event_type", "learning_events", ["event_type"])
    op.create_index("ix_learning_events_user_time", "learning_events", ["user_id", "occurred_at"])
    op.create_index("ix_learning_events_type_time", "learning_events", ["event_type", "occurred_at"])

    op.create_table(
        "phase10_backfill_checkpoints",
        sa.Column("job_name", sa.String(length=64), primary_key=True),
        sa.Column("last_processed_key", sa.String(length=255), nullable=True),
        sa.Column("processed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("batch_size", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="running"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    )


def downgrade() -> None:
    """Guarded, non-destructive downgrade (ADR-PHASE-10 §11).

    The legacy JSON stays the source of truth, so a fully **empty** mirror set
    (or one holding only backfill rows, which are exactly reproducible from the
    JSON) can be dropped safely. The downgrade refuses to run — with a clear
    error — when it would destroy the only copy of new information:

    - ``learning_events`` is append-only history the legacy schema cannot hold.
    - ``chat_messages`` rows with ``provenance='live'`` carry a real UTC
      ``created_at`` that the JSON cannot reconstruct.
    - A checkpoint with ``status='running'`` may still be needed for resume.
    """
    bind = op.get_bind()

    event_count = bind.execute(sa.text("SELECT COUNT(*) FROM learning_events")).scalar() or 0
    if event_count:
        raise RuntimeError(
            f"learning_events holds {event_count} append-only row(s) that the "
            "previous schema cannot store. Export or explicitly clear the "
            "ledger (with owner approval) before retrying the downgrade."
        )

    live_messages = bind.execute(
        sa.text("SELECT COUNT(*) FROM chat_messages WHERE provenance = 'live'")
    ).scalar() or 0
    if live_messages:
        raise RuntimeError(
            f"chat_messages holds {live_messages} live row(s) with real "
            "created_at values that cannot be rebuilt from the JSON source. "
            "Resolve them (reconciliation report) before retrying the downgrade."
        )

    running_checkpoints = bind.execute(
        sa.text("SELECT COUNT(*) FROM phase10_backfill_checkpoints WHERE status = 'running'")
    ).scalar() or 0
    if running_checkpoints:
        raise RuntimeError(
            f"{running_checkpoints} backfill checkpoint(s) are still 'running'; "
            "mark them completed/failed (or confirm no resume is needed) before "
            "retrying the downgrade."
        )

    # Backfill-only mirror rows are exactly reproducible from the JSON source
    # (no invented timestamps), so dropping them loses nothing.
    op.drop_table("phase10_backfill_checkpoints")
    op.drop_index("ix_learning_events_user_time", table_name="learning_events")
    op.drop_index("ix_learning_events_type_time", table_name="learning_events")
    op.drop_index("ix_learning_events_user_id", table_name="learning_events")
    op.drop_index("ix_learning_events_event_type", table_name="learning_events")
    op.drop_table("learning_events")
    op.drop_index("ix_chat_message_attachments_message_row_id", table_name="chat_message_attachments")
    op.drop_table("chat_message_attachments")
    op.drop_index("ix_chat_message_citations_book_id", table_name="chat_message_citations")
    op.drop_index("ix_chat_message_citations_message_row_id", table_name="chat_message_citations")
    op.drop_table("chat_message_citations")
    op.drop_index("ix_chat_message_parts_message_row_id", table_name="chat_message_parts")
    op.drop_table("chat_message_parts")
    op.drop_index("ix_chat_messages_session_seq", table_name="chat_messages")
    op.drop_index("ix_chat_messages_session_id", table_name="chat_messages")
    op.drop_table("chat_messages")
