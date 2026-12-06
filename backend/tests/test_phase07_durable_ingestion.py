"""Phase 07 unit tests: durable KB ingestion job lifecycle (SQLite).

Covers the durable contract end-to-end at the service/API level:

* idempotent registration (duplicate enqueue / duplicate delivery = no-op)
* atomic claim (two workers cannot run one job; concurrent claims split work)
* heartbeat + real stage/progress bookkeeping per page tick
* bounded retry (retrying → worker reclaim → exhaustion → failed + book failed)
* stale recovery (dead worker → retrying / final failure; queued untouched)
* real cooperative cancellation (between pages) and admin retry (idempotent)
* durable registration on upload (book + job in one transaction, audited)
* admin audit rows via the shared admin_action_log infrastructure

The real page pipeline (vision OCR, page statuses, auto-publish on ready) is
covered by the existing Phase 2 suite and the Phase 07 browser QA; these tests
stub ``ingest_book_pages`` to isolate the durable-job mechanics.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.db.base import Base
from app.db.seed import seed_billing_settings, seed_curriculum_taxonomy, seed_grades, seed_majors, seed_plans
from app.db.session import get_session
from app.main import app
from app.models.capabilities import KbIngestionJob
from app.models.curriculum import Book, BookStatus
from app.models.phase5 import AdminActionLog
from app.services import capability_service, kb_ingestion_service, skill_seed
from test_phase2_capabilities_kb import ADMIN_HEADERS, _client, _make_pdf_with_image, _seed_book


@pytest.fixture
async def phase2_env(tmp_path, monkeypatch):
    """Same environment as the Phase 2 suite (DB-as-source-of-truth factory)."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'phase07.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        await seed_billing_settings(session)
        await capability_service.seed_capabilities(session)
        await skill_seed.seed_skills(session)
        await session.commit()

    async def override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    from app.db import session as db_session_mod

    monkeypatch.setattr(db_session_mod, "async_session_factory", factory)
    for module_name in (
        "app.api.admin",
        "app.api.kb",
        "app.services.kb_ingestion_service",
    ):
        module = __import__(module_name, fromlist=["x"])
        if hasattr(module, "async_session_factory"):
            monkeypatch.setattr(module, "async_session_factory", factory)

    settings = SimpleNamespace(
        demo_mode=True,
        admin_username="admin",
        admin_password="123",
        admin_session_ttl_seconds=3600,
        admin_session_secret=None,
        secret_key="phase7-test-secret-key",
        auth_secret="phase7-auth-secret",
        llm_api_key="phase7-llm-key",
        llm_base_url="https://example.invalid/v1",
        tutor_model="route-default-model",
        vision_model_primary="route-vision-model",
        vision_model_escalation=None,
        speech_to_text_model="route-stt-model",
        embedding_model="route-embed-model",
        otp_ttl_seconds=300,
        otp_resend_seconds=0,
        otp_max_attempts=5,
        user_session_ttl_seconds=86400,
        redis_url=None,
        rate_limit_enabled=False,
        sms_provider="demo",
        payment_provider="demo",
        qdrant_url="http://127.0.0.1:6333",
        qdrant_collection="test",
        zarinpal_merchant_id=None,
        zarinpal_sandbox=False,
        public_app_url=None,
        sms_api_key=None,
        sms_template=None,
        sms_sender=None,
        sms_webhook_url=None,
        vision_model_a="route-vision-a",
        vision_model_b="route-vision-b",
        vector_backend="qdrant",
        embedding_base_url=None,
        embedding_api_key=None,
        embedding_dimension=64,
        audio_base_url=None,
        audio_api_key=None,
        escalate_figures=False,
        llm_timeout=30,
        max_concurrency=2,
        storage_dir=str(tmp_path / "storage"),
    )
    for module_path in (
        "app.api.admin",
        "app.api.kb",
        "app.core.config",
        "app.services.kb_ingestion_service",
        "app.services.ingestion_service",
    ):
        monkeypatch.setattr(f"{module_path}.get_settings", lambda: settings, raising=False)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr(kb_ingestion_service, "STORAGE_DIR", tmp_path / "storage")
    try:
        yield factory
    finally:
        app.dependency_overrides.pop(get_session, None)
        await engine.dispose()


# ---------------------------------------------------------------------------
# registration & idempotency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_idempotent_registration_duplicate_enqueue_is_noop(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        first, created1 = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:1"
        )
        second, created2 = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:1"
        )
        rows = list((await session.scalars(select(KbIngestionJob))).all())
    assert created1 is True and created2 is False
    assert first.id == second.id
    assert len(rows) == 1  # duplicate enqueue never created a second job


@pytest.mark.asyncio
async def test_completed_job_with_same_key_allows_new_job(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        first, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:2"
        )
        first.status = kb_ingestion_service.JOB_COMPLETED
        await session.commit()
        second, created = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:2"
        )
        await session.commit()
    assert created is True and second.id != first.id


# ---------------------------------------------------------------------------
# atomic claim
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_claim_is_exclusive_between_two_workers(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:3"
        )
    winner = await kb_ingestion_service.claim_next_ingestion_job("worker-a")
    loser = await kb_ingestion_service.claim_next_ingestion_job("worker-b")
    assert winner is not None and winner.status == kb_ingestion_service.JOB_RUNNING
    assert winner.claimed_by == "worker-a" and winner.attempt_count == 1
    assert loser is None  # the same job can never be claimed twice


@pytest.mark.asyncio
async def test_concurrent_claims_split_distinct_jobs(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:4"
        )
        await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=2, end_page=2, idempotency_key="k:5"
        )
    results = await asyncio.gather(
        kb_ingestion_service.claim_next_ingestion_job("worker-a"),
        kb_ingestion_service.claim_next_ingestion_job("worker-b"),
    )
    claimed_ids = {job.id for job in results if job is not None}
    assert len(claimed_ids) == 2  # both workers own different jobs


# ---------------------------------------------------------------------------
# heartbeat / progress
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_heartbeat_stage_and_progress_written_per_page(phase2_env, tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf, pages=3)

    async def _fake_ingest(**kwargs):
        progress = kwargs.get("progress_callback")
        for _ in range(kwargs["end_page"] - kwargs["start_page"] + 1):
            progress({"status": "done", "tokens": 0})
        return {"failed_pages": [], "totals": {}}

    monkeypatch.setattr(kb_ingestion_service, "ingest_book_pages", _fake_ingest)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=3)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=3
        )
        job_id, book_id = job.id, book.id
    result = await kb_ingestion_service.run_ingestion_job(job_id, "worker-hb")
    assert result["ok"] is True
    async with phase2_env() as session:
        job = await session.get(KbIngestionJob, job_id)
        book = await session.get(Book, book_id)
    assert job.status == kb_ingestion_service.JOB_COMPLETED
    assert job.processed_pages == 3
    assert job.heartbeat_at is not None
    assert job.current_stage == "در انتظار تأیید QA انسانی"
    assert job.claimed_by == "worker-hb"
    assert job.result_reference == f"book:{book_id}"
    assert book.status == BookStatus.created  # Human QA gate: never auto-published
    assert book.catalog_status == "pending_review"


# ---------------------------------------------------------------------------
# retry & exhaustion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bounded_retry_then_exhaustion_marks_book_failed(phase2_env, tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)

    async def _boom(**kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(kb_ingestion_service, "ingest_book_pages", _boom)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:6"
        )
        await session.refresh(job)
        job.max_attempts = 2
        await session.commit()
        job_id, book_id = job.id, book.id

    first = await kb_ingestion_service.run_ingestion_job(job_id, "worker-r1")
    assert first["ok"] is False and first.get("retry_scheduled") is True
    second = await kb_ingestion_service.run_ingestion_job(job_id, "worker-r2")
    assert second["ok"] is False and "retry_scheduled" not in second

    async with phase2_env() as session:
        job = await session.get(KbIngestionJob, job_id)
        book = await session.get(Book, book_id)
    assert job.status == kb_ingestion_service.JOB_FAILED
    assert job.attempt_count == 2  # bounded, never unbounded
    assert job.safe_error_code == "processing_error"
    assert "provider down" in (job.error_log or "")
    assert book.status == BookStatus.failed  # never silently "ready"


# ---------------------------------------------------------------------------
# stale recovery
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_recovery_running_to_retrying_and_final_failure(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    old = datetime.now(timezone.utc) - timedelta(seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 60)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job_a, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:7"
        )
        job_b, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=2, end_page=2, idempotency_key="k:8"
        )
        job_a.status = kb_ingestion_service.JOB_RUNNING
        job_a.attempt_count = 1
        job_a.max_attempts = 3
        job_a.heartbeat_at = old
        job_b.status = kb_ingestion_service.JOB_RUNNING
        job_b.attempt_count = 3
        job_b.max_attempts = 3
        job_b.heartbeat_at = old
        await session.commit()
        id_a, id_b = job_a.id, job_b.id
        book_id = book.id

    recovered = await kb_ingestion_service.recover_stale_ingestion_jobs()
    assert recovered == 2
    async with phase2_env() as session:
        job_a = await session.get(KbIngestionJob, id_a)
        job_b = await session.get(KbIngestionJob, id_b)
        book = await session.get(Book, book_id)
    assert job_a.status == kb_ingestion_service.JOB_RETRYING  # attempts remain → retryable
    assert job_a.safe_error_code == "worker_lost"
    assert job_b.status == kb_ingestion_service.JOB_FAILED  # budget exhausted → final
    assert book.status == BookStatus.failed

    # Queued jobs are durable rows — recovery must never touch them.
    async with phase2_env() as session:
        job_c, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book_id, start_page=1, end_page=1, idempotency_key="k:9"
        )
    await kb_ingestion_service.recover_stale_ingestion_jobs()
    async with phase2_env() as session:
        job_c = await session.get(KbIngestionJob, job_c.id)
    assert job_c.status == kb_ingestion_service.JOB_QUEUED


@pytest.mark.asyncio
async def test_worker_startup_sweep_recovers_stale_jobs(phase2_env, tmp_path, monkeypatch):
    from scripts import ingestion_worker

    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    old = datetime.now(timezone.utc) - timedelta(seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 60)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:10"
        )
        job.status = kb_ingestion_service.JOB_RUNNING
        job.heartbeat_at = old
        await session.commit()

    recovered = await ingestion_worker._startup_recover()
    assert recovered == 1
    async with phase2_env() as session:
        job = await session.get(KbIngestionJob, job.id)
    assert job.status == kb_ingestion_service.JOB_RETRYING


# ---------------------------------------------------------------------------
# cancellation (real, between pages)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cancel_queued_blocks_claim(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:11"
        )
        await kb_ingestion_service.cancel_ingestion_job(session, job.id)
    claimed = await kb_ingestion_service.claim_next_ingestion_job("worker-x")
    assert claimed is None  # cancelled jobs are never claimed


@pytest.mark.asyncio
async def test_cancel_midrun_via_pipeline_cancel_check(phase2_env, tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf, pages=3)
    seen: dict[str, object] = {}

    async def _fake_ingest(**kwargs):
        seen["has_cancel_check"] = kwargs.get("cancel_check") is not None
        # first page done, then wait until the admin's cancel becomes visible
        # between pages (exactly what the real pipeline does per page)
        progress = kwargs.get("progress_callback")
        progress({"status": "done", "tokens": 0})
        if kwargs.get("cancel_check") is not None:
            while not await kwargs["cancel_check"]():
                await asyncio.sleep(0.01)
            seen["cancel_observed"] = True
            return {"failed_pages": [], "totals": {}, "cancelled": True}
        progress({"status": "done", "tokens": 0})
        return {"failed_pages": [], "totals": {}}

    monkeypatch.setattr(kb_ingestion_service, "ingest_book_pages", _fake_ingest)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=3)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=3, idempotency_key="k:12"
        )
        job_id = job.id

    run_task = asyncio.create_task(kb_ingestion_service.run_ingestion_job(job_id, "worker-c"))
    await asyncio.sleep(0.05)
    async with phase2_env() as session:
        await kb_ingestion_service.cancel_ingestion_job(session, job_id)
    result = await run_task

    assert seen["has_cancel_check"] is True
    assert seen["cancel_observed"] is True
    assert result["ok"] is False
    async with phase2_env() as session:
        job = await session.get(KbIngestionJob, job_id)
    assert job.status == kb_ingestion_service.JOB_CANCELLED


# ---------------------------------------------------------------------------
# API surface: durable registration + audited admin ops
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_registers_job_in_same_transaction_and_audits(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with _client() as client:
        with open(pdf, "rb") as fh:
            resp = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                data={
                    "grade_number": "12",
                    "major_code": "math_physics",
                    "book_title": "کتاب بارگذاری فاز ۰۷",
                    "start_page": "1",
                    "end_page": "1",
                },
                files={"file": ("textbook.pdf", fh, "application/pdf")},
            )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        job_id = body["job_id"]
        async with phase2_env() as session:
            job = await session.get(KbIngestionJob, job_id)
            audits = list(
                (await session.scalars(select(AdminActionLog).where(AdminActionLog.action == "book.upload"))).all()
            )
    assert job is not None and job.status == kb_ingestion_service.JOB_QUEUED
    assert job.idempotency_key.startswith("upload:")
    assert len(audits) == 1 and audits[0].payload_json.get("job_id") == job_id
    assert "PDF" not in str(audits[0].payload_json)  # no file content in audit


@pytest.mark.asyncio
async def test_trigger_is_idempotent_and_audited(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        book_id = book.id
    async with _client() as client:
        first = await client.post(
            f"/api/v1/admin/kb/books/{book_id}/ingest",
            headers=ADMIN_HEADERS,
            json={"start_page": 1, "end_page": 2},
        )
        assert first.status_code == 202
        second = await client.post(
            f"/api/v1/admin/kb/books/{book_id}/ingest",
            headers=ADMIN_HEADERS,
            json={"start_page": 1, "end_page": 2},
        )
        assert second.status_code == 202
        async with phase2_env() as session:
            jobs = list(
                (await session.scalars(select(KbIngestionJob).where(KbIngestionJob.book_id == book_id))).all()
            )
            audits = list(
                (await session.scalars(select(AdminActionLog).where(AdminActionLog.action == "kb.job.trigger"))).all()
            )
    assert first.json()["created"] is True
    assert second.json()["created"] is False
    assert second.json()["job"]["id"] == first.json()["job"]["id"]
    assert len(jobs) == 1  # duplicate trigger = same job, not a second run
    assert len(audits) == 2


@pytest.mark.asyncio
async def test_retry_endpoint_idempotent_and_audited(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:13"
        )
        job.status = kb_ingestion_service.JOB_FAILED
        job.safe_error_code = "processing_error"
        await session.commit()
        job_id = job.id
    async with _client() as client:
        anon = await client.post(f"/api/v1/admin/kb/jobs/{job_id}/retry")
        assert anon.status_code == 401
        first = await client.post(f"/api/v1/admin/kb/jobs/{job_id}/retry", headers=ADMIN_HEADERS)
        assert first.status_code == 202
        second = await client.post(f"/api/v1/admin/kb/jobs/{job_id}/retry", headers=ADMIN_HEADERS)
        assert second.status_code == 202  # idempotent on an already-active job
        async with phase2_env() as session:
            job = await session.get(KbIngestionJob, job_id)
            audits = list(
                (await session.scalars(select(AdminActionLog).where(AdminActionLog.action == "kb.job.retry"))).all()
            )
    assert job.status == kb_ingestion_service.JOB_RETRYING
    assert job.attempt_count == 0  # fresh bounded budget
    assert len(audits) == 2


@pytest.mark.asyncio
async def test_recover_stale_endpoint_is_audited(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    old = datetime.now(timezone.utc) - timedelta(seconds=kb_ingestion_service.STALE_AFTER_SECONDS + 60)
    async with phase2_env() as session:
        book = await _seed_book(session, pdf, pages=2)
        job, _ = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=1, end_page=2, idempotency_key="k:14"
        )
        job.status = kb_ingestion_service.JOB_RUNNING
        job.heartbeat_at = old
        await session.commit()
        job_id = job.id
    async with _client() as client:
        resp = await client.post("/api/v1/admin/kb/jobs/recover-stale", headers=ADMIN_HEADERS)
        assert resp.status_code == 200
        async with phase2_env() as session:
            job = await session.get(KbIngestionJob, job_id)
            audits = list(
                (await session.scalars(select(AdminActionLog).where(AdminActionLog.action == "kb.job.recover_stale"))).all()
            )
    assert resp.json()["recovered"] == 1
    assert job.status == kb_ingestion_service.JOB_RETRYING
    assert len(audits) == 1
