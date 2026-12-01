"""Phase 10 restartable, idempotent chat-messages backfill.

Per ADR-PHASE-10-DATA-NORMALIZATION §9:

- Small batches (default 25 sessions), checkpoint stored in
  ``phase10_backfill_checkpoints`` and committed **in the same transaction**
  as its batch, so the cursor never advances past uncommitted work.
- Idempotent: ``sync_session_messages`` upserts by (session_id, message_id)
  with checksum comparison — re-running never duplicates or corrupts rows.
- A failed session stops the batch (fail-fast): progress committed so far is
  kept, the failure is reported with its session id, and a restart resumes
  exactly at the failed session. No failed record is hidden.
"""

from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat import ChatSession
from app.models.phase10 import Phase10BackfillCheckpoint
from app.services.chat_normalization import sync_session_messages

logger = logging.getLogger(__name__)

DEFAULT_JOB_NAME = "chat_messages_backfill"


async def run_chat_backfill(
    db: AsyncSession,
    *,
    batch_size: int = 25,
    job_name: str = DEFAULT_JOB_NAME,
    provenance: str = "backfill",
    max_batches: int | None = None,
    reset: bool = False,
) -> dict[str, object]:
    """Run (or resume) the backfill. Returns a report dict.

    ``reset=True`` clears the checkpoint cursor so the job re-verifies every
    session from the start (idempotent: already-mirrored sessions come back as
    ``unchanged`` and nothing is duplicated).
    """
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    checkpoint = await db.get(Phase10BackfillCheckpoint, job_name)
    if checkpoint is None:
        checkpoint = Phase10BackfillCheckpoint(
            job_name=job_name, batch_size=batch_size, status="running"
        )
        db.add(checkpoint)
        await db.flush()
    if reset:
        checkpoint.last_processed_key = None
        checkpoint.processed_count = 0
        checkpoint.skipped_count = 0
        checkpoint.error_count = 0
    checkpoint.status = "running"
    checkpoint.batch_size = batch_size

    # chat_sessions.id is a UUID string; lexicographic ordering is deterministic
    # and stable for cursor paging on both SQLite and PostgreSQL.
    last_key: str | None = checkpoint.last_processed_key or None
    processed = skipped = errors = replaced = 0
    batches = 0
    failed_sessions: list[dict[str, str]] = []
    status = "completed"

    while True:
        stmt = select(ChatSession).order_by(ChatSession.id).limit(batch_size)
        if last_key is not None:
            stmt = stmt.where(ChatSession.id > last_key)
        sessions = (await db.scalars(stmt)).all()
        if not sessions:
            break

        batch_synced = batch_unchanged = 0
        batch_replaced = 0
        committed_key: str | None = None
        failure: dict[str, str] | None = None
        for chat in sessions:
            try:
                # ADR §14.4: sync locks the session row and re-reads its
                # current messages from the database before mirroring.
                report = await sync_session_messages(db, chat, provenance=provenance)
            except Exception as exc:  # noqa: BLE001 - reported, never hidden
                failure = {"session_id": chat.id, "error": str(exc)[:500]}
                logger.exception("phase10 backfill session failed session=%s", chat.id)
                break
            batch_synced += report.inserted + report.updated
            batch_unchanged += report.unchanged
            batch_replaced += report.replaced_ids
            committed_key = chat.id
        # Advance the checkpoint only to the last session that synced cleanly.
        if committed_key is not None:
            checkpoint.last_processed_key = str(committed_key)
            checkpoint.processed_count += batch_synced
            checkpoint.skipped_count += batch_unchanged
            processed += batch_synced
            skipped += batch_unchanged
            replaced += batch_replaced
        if failure is not None:
            checkpoint.error_count += 1
            errors += 1
            failed_sessions.append(failure)
            status = "failed"
            await db.commit()
            batches += 1
            break

        await db.commit()
        last_key = committed_key or last_key
        batches += 1
        if max_batches is not None and batches >= max_batches:
            # Simulated interruption / caller-limited run: resumable state kept.
            status = "interrupted"
            break

    if status == "completed":
        remaining = await db.scalar(
            select(func.count())
            .select_from(ChatSession)
            .where(ChatSession.id > (last_key or ""))
        )
        if not remaining:
            checkpoint.status = "completed"
        else:
            checkpoint.status = "running"
    await db.commit()

    return {
        "job": job_name,
        "status": status,
        "batches": batches,
        "processed_rows": processed,
        "unchanged_rows": skipped,
        "replaced_ids": replaced,
        "errors": errors,
        "failed_sessions": failed_sessions,
        "last_processed_key": checkpoint.last_processed_key,
        "checkpoint": {
            "processed_count": checkpoint.processed_count,
            "skipped_count": checkpoint.skipped_count,
            "error_count": checkpoint.error_count,
            "batch_size": checkpoint.batch_size,
            "status": checkpoint.status,
        },
    }
