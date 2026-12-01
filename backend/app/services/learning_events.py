"""Phase 10 learning-event ledger: idempotent append-only recording.

Per ADR-PHASE-10-DATA-NORMALIZATION §8 + §14 (Amendment — Transactional
Integrity & Operation-Level Idempotency). The ledger never replaces domain
state (SM-2 rows, exam grades); it adds an auditable, analytics-ready record.

Transaction contract (ADR §14.1, proven empirically on SQLite 3.53 / aiosqlite
0.22 / SQLAlchemy 2.1 and by dialect compile on PostgreSQL):

- The event is written with a **dialect-native
  ``INSERT … ON CONFLICT (idempotency_key) DO NOTHING``** — a single DML
  statement inside the caller's transaction. No SAVEPOINT is used: on the
  pysqlite driver a ``RELEASE SAVEPOINT`` commits the driver transaction,
  which would break the "caller rollback ⇒ event rollback" guarantee.
- Main action commits ⇒ event commits. Main action rolls back ⇒ event rolls
  back. A database error while recording propagates so the caller's commit
  never happens. No event-recording path commits on its own.
- Duplicate delivery of the same ``idempotency_key`` (committed or concurrent)
  is absorbed by the unique constraint itself: ``claim_learning_event`` returns
  ``False`` instead of raising, so the caller's transaction stays usable.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase10 import LEARNING_EVENT_SCHEMA_VERSION, LearningEvent

logger = logging.getLogger(__name__)


def build_event_id() -> str:
    return f"evt-{uuid4().hex[:24]}"


def _event_values(
    *,
    event_id: str,
    user_id: str,
    event_type: str,
    source: str,
    source_reference: str,
    occurred_at: datetime,
    entity_type: str | None,
    entity_id: str | None,
    provenance: dict | None,
    idempotency_key: str,
) -> dict:
    return {
        "event_id": event_id,
        "user_id": user_id,
        "event_type": event_type,
        "occurred_at": occurred_at,
        "source": source,
        "source_reference": source_reference,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "provenance": provenance,
        "schema_version": LEARNING_EVENT_SCHEMA_VERSION,
        "idempotency_key": idempotency_key,
    }


async def claim_learning_event(
    db: AsyncSession,
    *,
    user_id: str,
    event_type: str,
    source: str,
    source_reference: str,
    occurred_at: datetime | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    provenance: dict | None = None,
    idempotency_key: str | None = None,
) -> tuple[str | None, bool]:
    """Atomically claim an operation slot by inserting the ledger event.

    Returns ``(event_id, won)``:

    - ``(event_id, True)`` — this transaction now owns the idempotency key.
      The event row commits or rolls back together with the caller's
      transaction (it is plain DML in that same transaction).
    - ``(None, False)`` — the key is already owned by another (committed or
      concurrently in-flight) transaction; nothing was written and the
      caller's transaction is unaffected.

    Uses the dialect-native ``ON CONFLICT (idempotency_key) DO NOTHING`` so a
    concurrent duplicate is decided by the unique constraint — a SELECT
    pre-check alone can never arbitrate simultaneous requests. Any other
    database error propagates (the caller must not commit a partially-failed
    operation).
    """
    if occurred_at is None:
        occurred_at = datetime.now(timezone.utc)
    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=timezone.utc)
    if idempotency_key is None:
        idempotency_key = f"{source}:{event_type}:{uuid4().hex}"
    event_id = build_event_id()
    values = _event_values(
        event_id=event_id,
        user_id=user_id,
        event_type=event_type,
        source=source,
        source_reference=source_reference,
        occurred_at=occurred_at,
        entity_type=entity_type,
        entity_id=entity_id,
        provenance=provenance,
        idempotency_key=idempotency_key,
    )
    bind = db.bind.sync_engine.dialect.name if db.bind is not None else "sqlite"
    if bind == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    stmt = dialect_insert(LearningEvent).values(**values).on_conflict_do_nothing(
        index_elements=["idempotency_key"]
    )
    result = await db.execute(stmt)
    won = bool(result.rowcount)
    if not won:
        logger.info(
            "phase10 learning_event duplicate skipped key=%s type=%s user=%s",
            idempotency_key,
            event_type,
            user_id,
        )
        return None, False
    return event_id, True


async def record_learning_event(
    db: AsyncSession,
    *,
    user_id: str,
    event_type: str,
    source: str,
    source_reference: str,
    occurred_at: datetime | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    provenance: dict | None = None,
    idempotency_key: str | None = None,
) -> str | None:
    """Append one learning event; returns ``event_id`` or ``None`` on duplicate.

    Same transactional contract as :func:`claim_learning_event` — the event is
    plain DML inside the caller's transaction (commit/rollback together), and
    duplicates (committed or concurrent) return ``None`` without raising.
    """
    # Fast path: a committed duplicate needs no INSERT attempt at all.
    if idempotency_key is not None:
        existing = await db.scalar(
            select(LearningEvent.id).where(LearningEvent.idempotency_key == idempotency_key)
        )
        if existing is not None:
            logger.info(
                "phase10 learning_event duplicate skipped key=%s type=%s user=%s",
                idempotency_key,
                event_type,
                user_id,
            )
            return None
    event_id, won = await claim_learning_event(
        db,
        user_id=user_id,
        event_type=event_type,
        source=source,
        source_reference=source_reference,
        occurred_at=occurred_at,
        entity_type=entity_type,
        entity_id=entity_id,
        provenance=provenance,
        idempotency_key=idempotency_key,
    )
    return event_id if won else None
