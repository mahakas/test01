"""Phase 10 models: append-only learning-event ledger and backfill checkpoints.

Per ADR-PHASE-10-DATA-NORMALIZATION:

- ``LearningEvent`` is an idempotent append-only ledger for valid learning
  events. It never replaces the domain state (SM-2 rows, exam grades); it only
  adds an auditable, analytics-ready record. Duplicate delivery of the same
  event must not be counted twice — enforced by the unique ``idempotency_key``.
- ``Phase10BackfillCheckpoint`` stores restartable, per-job progress for the
  chat messages backfill (batch cursor + counters).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import DateTime, Index, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_json_type = JSON().with_variant(JSONB, "postgresql")

# Event vocabulary of the phase spec (§9). Only the first two are produced in
# this phase; the rest are reserved for the remaining normalization slices.
LEARNING_EVENT_TYPES: tuple[str, ...] = (
    "exercise_answered",
    "exam_submitted",
    "flashcard_reviewed",
    "study_activity_recorded",
    "mistake_created",
    "mistake_resolved",
    "learning_objective_updated",
)

LEARNING_EVENT_SCHEMA_VERSION = 1


class LearningEvent(Base):
    """Append-only, idempotent learning-event record (one owner per row)."""

    __tablename__ = "learning_events"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_learning_events_idempotency_key"),
        Index("ix_learning_events_user_time", "user_id", "occurred_at"),
        Index("ix_learning_events_type_time", "event_type", "occurred_at"),
        # Phase 14 (T14.4): analytics range scans filter on created_at alone.
        Index("ix_learning_events_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    # External tracking id (surfaced in logs/responses without exposing the PK).
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provenance: Mapped[dict[str, Any] | None] = mapped_column(_json_type, nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=LEARNING_EVENT_SCHEMA_VERSION)
    # Deterministic dedup key; re-delivery of an event must reuse the same key.
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Phase10BackfillCheckpoint(Base):
    """Restartable checkpoint for one named backfill job."""

    __tablename__ = "phase10_backfill_checkpoints"

    job_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Key of the last committed batch (highest chat_sessions.id processed).
    last_processed_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
