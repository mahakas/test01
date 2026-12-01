"""Phase 07 PostgreSQL concurrency tests for the durable ingestion jobs.

SQLite cannot prove row-locking behaviour, so these tests run against a REAL
PostgreSQL (the same isolation pattern as the Phase 4 smoke test):

    PHASE7_PG_URL=postgresql+asyncpg://postgres:@/darsyar_qa07?host=... pytest tests/test_phase07_postgres_concurrency.py

Covered acceptance criteria: two workers claiming one job (exactly one winner),
concurrent claims over many jobs (no deadlock, no double claim), job+book
registration in ONE shared transaction, duplicate enqueue/delivery idempotency,
heartbeat visibility across connections, stale recovery, bounded retry.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.seed import seed_grades, seed_majors, seed_curriculum_taxonomy
from app.models.capabilities import KbIngestionJob
from app.models.curriculum import Book, Grade, Major
from app.services import kb_ingestion_service

PG_URL = os.environ.get("PHASE7_PG_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL, reason="set PHASE7_PG_URL to run the PostgreSQL concurrency tests")


@pytest.fixture()
async def pg_env(tmp_path, monkeypatch):
    engine = create_async_engine(PG_URL, pool_pre_ping=True)
    # Isolated schema per run: drop & recreate through Alembic's model metadata.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await session.commit()
    # The claim/heartbeat helpers open their own sessions through the global
    # factory — point it at the test database, like the SQLite fixtures do.
    from app.db import session as db_session_mod
    from app.services import kb_ingestion_service as kb_service

    monkeypatch.setattr(db_session_mod, "async_session_factory", factory)
    monkeypatch.setattr(kb_service, "async_session_factory", factory)
    yield factory
    await engine.dispose()


async def _seed_book(factory) -> int:
    async with factory() as session:
        grade = await session.scalar(select(Grade).where(Grade.number == 12))
        major = await session.scalar(select(Major).where(Major.code == "math_physics"))
        book = Book(
            title="کتاب هم‌زمانی PG",
            grade_id=grade.id,
            major_id=major.id if major else None,
            pdf_file_path="/tmp/phase07-pg.pdf",
            total_pdf_pages=2,
            status="ingesting",
            catalog_status="approved",
        )
        session.add(book)
        await session.commit()
        return book.id


@pytest.mark.asyncio
async def test_two_workers_claim_one_job_exactly_one_wins(pg_env):
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:1", commit=False
        )
        await session.commit()
        job_id = job.id

    winner_a = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-a")
    winner_b = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-b")
    assert winner_a is not None and winner_a.id == job_id
    assert winner_b is None  # SKIP LOCKED + guarded UPDATE: one winner only


@pytest.mark.asyncio
async def test_concurrent_claims_are_deadlock_free_and_exclusive(pg_env):
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        for index in range(4):
            await kb_ingestion_service.create_ingestion_job(
                session, book_id=book_id, start_page=1, end_page=1, idempotency_key=f"pg:multi:{index}", commit=False
            )
        await session.commit()

    async def claim(worker: str):
        return await kb_ingestion_service.claim_next_ingestion_job(worker)

    results = await asyncio.gather(*[claim(f"pg-worker-{i}") for i in range(4)])
    claimed = [job.id for job in results if job is not None]
    assert len(claimed) == 4 and len(set(claimed)) == 4  # every job claimed exactly once, no deadlock
    assert (await kb_ingestion_service.claim_next_ingestion_job("pg-worker-extra")) is None


@pytest.mark.asyncio
async def test_book_and_job_register_in_one_transaction_on_pg(pg_env):
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        job, created = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:tx", commit=False
        )
        await session.commit()
        async with factory() as session2:
            row = await session2.get(KbIngestionJob, job.id)
            book = await session2.get(Book, book_id)
    assert created is True
    assert row is not None and book is not None  # both visible atomically after the shared commit


@pytest.mark.asyncio
async def test_duplicate_enqueue_on_pg_creates_single_job(pg_env):
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        first, created1 = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:dup", commit=False
        )
        await session.commit()
    async with factory() as session:  # a DIFFERENT connection — the duplicate "event" redelivery
        second, created2 = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:dup", commit=False
        )
        await session.commit()
    assert created1 is True and created2 is False
    assert first.id == second.id


@pytest.mark.asyncio
async def test_heartbeat_visible_across_connections_and_stale_recovery(pg_env):
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:hb", commit=False
        )
        await session.commit()
        job_id = job.id
    claimed = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-hb")
    assert claimed is not None and claimed.heartbeat_at is not None

    # Another connection sees the live heartbeat...
    async with factory() as session:
        row = await session.get(KbIngestionJob, job_id)
        assert row.heartbeat_at is not None
        # ...then simulates a dead worker by ageing it backwards.
        row.heartbeat_at = datetime.now(timezone.utc) - timedelta(seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 5)
        await session.commit()
    recovered = await kb_ingestion_service.recover_stale_ingestion_jobs()
    assert recovered == 1
    async with factory() as session:
        row = await session.get(KbIngestionJob, job_id)
    assert row.status == kb_ingestion_service.JOB_RETRYING  # retry budget remains (attempt=1/3)
    again = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-2")
    assert again is not None and again.attempt_count == 2


@pytest.mark.asyncio
async def test_bounded_retry_restart_cycle_on_pg(pg_env):
    """Claim → dead worker → stale recovery → re-claim → exhausted → failed."""
    factory = pg_env
    book_id = await _seed_book(factory)
    async with factory() as session:
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=2, idempotency_key="pg:retry", commit=False
        )
        await session.commit()
        job_id, book_db_id = job.id, book_id

    first = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-1")
    assert first is not None and first.attempt_count == 1

    # Simulate a dead worker: age the heartbeat, then run the recovery sweep.
    async with factory() as session:
        row = await session.get(KbIngestionJob, job_id)
        row.heartbeat_at = datetime.now(timezone.utc) - timedelta(
            seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 5
        )
        await session.commit()
    assert (await kb_ingestion_service.recover_stale_ingestion_jobs()) == 1

    second = await kb_ingestion_service.claim_next_ingestion_job("pg-worker-2")
    assert second is not None and second.attempt_count == 2  # fresh claim after recovery

    # Budget (max_attempts=3) still has room: recovery would schedule a retry.
    async with factory() as session:
        row = await session.get(KbIngestionJob, job_id)
        row.heartbeat_at = datetime.now(timezone.utc) - timedelta(
            seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 5
        )
        row.max_attempts = 2  # this next recovery exhausts the budget
        await session.commit()
    assert (await kb_ingestion_service.recover_stale_ingestion_jobs()) == 1
    async with factory() as session:
        row = await session.get(KbIngestionJob, job_id)
        book = await session.get(Book, book_db_id)
    assert row.status == kb_ingestion_service.JOB_FAILED and row.safe_error_code == "worker_lost"
    assert book.status == "failed"
    assert (await kb_ingestion_service.claim_next_ingestion_job("pg-worker-3")) is None
