"""Web KB Pipeline (Phase 2).

Replaces the CLI-only ``scripts/ingest_book.py`` flow with an admin-driven,
database-tracked pipeline:

- :func:`create_ingestion_job` + :func:`run_ingestion_job` — background jobs
  (``kb_ingestion_jobs``) that drive :func:`ingest_book_pages` with live
  progress (processed/failed page counters) and cooperative cancellation.
- :func:`extract_source_figures` — pull embedded images out of PDF pages into
  ``storage/books/{id}/figures/`` and register ``source_figures`` rows so
  Vision chat can reference the actual textbook diagrams.
- :func:`reindex_page` / :func:`reindex_chapter` — re-run extraction for a
  single page or a whole chapter (force mode).
- :func:`benchmark_models` — Model Benchmark Lab: run the vision OCR skill
  with several models on sample pages and compare quality/latency/tokens.

All model calls go through the Central AI Gateway (``ingest_book_pages``
already uses ``vision_json_via_gateway``), so every page extraction lands in
``ai_audit_logs``.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import async_session_factory
from app.models.capabilities import KbIngestionJob, SourceFigure
from app.models.curriculum import Book, BookPage, BookStatus, Grade, Major
from app.services.ingestion_service import (
    STORAGE_DIR,
    ingest_book_pages,
    pdf_page_count,
)

logger = logging.getLogger(__name__)

JOB_QUEUED = "queued"
JOB_RUNNING = "running"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_CANCELLED = "cancelled"
JOB_RETRYING = "retrying"

# A job counts as "active" while a worker may still pick it up or run it.
JOB_ACTIVE_STATUSES = (JOB_QUEUED, JOB_RUNNING, JOB_RETRYING)

# Phase 07 (mirrors podcast_service): a running job whose heartbeat is older
# than this is considered lost to a dead worker/API and becomes retryable.
STALE_AFTER_SECONDS = 900

CLAIMABLE_STATUSES = (JOB_QUEUED, JOB_RETRYING)

FIGURE_DIR_NAME = "figures"


def figures_dir(book_id: int | str) -> Path:
    return STORAGE_DIR / "books" / str(book_id) / FIGURE_DIR_NAME


def serialize_job(job: KbIngestionJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "book_id": job.book_id,
        "job_type": job.job_type,
        "status": job.status,
        "total_pages": job.total_pages,
        "processed_pages": job.processed_pages,
        "failed_pages": job.failed_pages,
        "start_page": job.start_page,
        "end_page": job.end_page,
        "current_stage": job.current_stage,
        "attempt_count": job.attempt_count,
        "max_attempts": job.max_attempts,
        "heartbeat_at": job.heartbeat_at.isoformat() if job.heartbeat_at else None,
        "claimed_by": job.claimed_by,
        "safe_error_code": job.safe_error_code,
        "result_reference": job.result_reference,
        "error_log": job.error_log,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }


async def create_ingestion_job(
    session: AsyncSession,
    *,
    book_id: int,
    start_page: int,
    end_page: int,
    job_type: str = "book_ingest",
    idempotency_key: str | None = None,
    commit: bool = True,
) -> tuple[KbIngestionJob, bool]:
    """Register a durable ingestion job.

    Phase 07 idempotency: when ``idempotency_key`` is given and an ACTIVE job
    (queued/running/retrying) with the same key already exists, that job is
    returned unchanged instead of creating a duplicate row — a duplicate
    enqueue or duplicate delivery can never start a second full run. When
    ``commit=False`` the caller owns the transaction (the upload path registers
    the job in the SAME transaction that commits the book, so an API crash
    between the two writes can never lose or orphan a job).
    """
    if idempotency_key:
        existing = await session.scalar(
            select(KbIngestionJob)
            .where(
                KbIngestionJob.idempotency_key == idempotency_key,
                KbIngestionJob.status.in_(JOB_ACTIVE_STATUSES),
            )
            .order_by(KbIngestionJob.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            return existing, False
    job = KbIngestionJob(
        book_id=book_id,
        job_type=job_type,
        status=JOB_QUEUED,
        total_pages=end_page - start_page + 1,
        processed_pages=0,
        failed_pages=0,
        start_page=start_page,
        end_page=end_page,
        idempotency_key=idempotency_key,
    )
    session.add(job)
    if commit:
        await session.commit()
        await session.refresh(job)
    return job, True


async def get_job(session: AsyncSession, job_id: str) -> KbIngestionJob | None:
    return await session.get(KbIngestionJob, job_id)


async def list_jobs(session: AsyncSession, *, book_id: int | None = None) -> list[KbIngestionJob]:
    query = select(KbIngestionJob).order_by(KbIngestionJob.created_at.desc())
    if book_id is not None:
        query = query.where(KbIngestionJob.book_id == book_id)
    rows = await session.scalars(query)
    return list(rows)


async def _update_job(job_id: str, **fields: Any) -> None:
    async with async_session_factory() as session:
        job = await session.get(KbIngestionJob, job_id)
        if job is None:
            return
        for key, value in fields.items():
            setattr(job, key, value)
        await session.commit()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def claim_next_ingestion_job(worker_id: str) -> KbIngestionJob | None:
    """Atomically claim the oldest queued/retrying job for one worker.

    The guarded ``UPDATE … WHERE status IN (queued, retrying)`` decides the
    winner by rowcount — only the worker whose update actually flips the row
    owns the job, so two workers (or an API fast-path and a worker) can never
    run the same job at once. If another worker wins the selected candidate,
    roll back and retry against the remaining queue rather than leaving
    claimable work idle. On PostgreSQL the candidate row is additionally
    selected ``FOR UPDATE SKIP LOCKED`` to avoid contention between workers.
    """
    from sqlalchemy import update

    async with async_session_factory() as session:
        while True:
            candidate_query = (
                select(KbIngestionJob.id)
                .where(KbIngestionJob.status.in_(CLAIMABLE_STATUSES))
                .order_by(KbIngestionJob.created_at.asc())
                .limit(1)
            )
            if session.bind.dialect.name == "postgresql":
                candidate_query = candidate_query.with_for_update(skip_locked=True)
            candidate = (await session.scalars(candidate_query)).first()
            if candidate is None:
                return None
            now = _utc_now()
            result = await session.execute(
                update(KbIngestionJob)
                .where(
                    KbIngestionJob.id == candidate,
                    KbIngestionJob.status.in_(CLAIMABLE_STATUSES),
                )
                .values(
                    status=JOB_RUNNING,
                    claimed_by=worker_id[:120],
                    started_at=now,
                    heartbeat_at=now,
                    attempt_count=KbIngestionJob.attempt_count + 1,
                    current_stage="شروع پردازش",
                    error_log=None,
                    safe_error_code=None,
                    finished_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                # SQLite does not support SKIP LOCKED. Another worker can win
                # between selection and update; a fresh transaction sees that
                # row as running and selects the next claimable job.
                await session.rollback()
                continue
            await session.commit()
            job = await session.get(KbIngestionJob, candidate)
            return job


async def recover_stale_ingestion_jobs(session: AsyncSession | None = None) -> int:
    """Startup/manual sweep: running jobs whose worker died become retryable.

    A job in ``running`` with an old (or missing) heartbeat was abandoned by a
    crashed API/worker — it is moved to ``retrying`` when attempts remain, or
    to a final ``failed`` (safe ``worker_lost`` code) otherwise, so the job can
    never silently disappear after a restart. Queued jobs are untouched: they
    are durable rows any worker picks up after restart.
    """
    from datetime import timedelta

    own_session = session is None
    if own_session:
        session = async_session_factory()  # type: ignore[assignment]
    try:
        threshold = _utc_now() - timedelta(seconds=STALE_AFTER_SECONDS)
        rows = list(
            (
                await session.scalars(  # type: ignore[union-attr]
                    select(KbIngestionJob).where(
                        KbIngestionJob.status == JOB_RUNNING,
                        or_(
                            KbIngestionJob.heartbeat_at.is_(None),
                            KbIngestionJob.heartbeat_at < threshold,
                        ),
                    )
                )
            ).all()
        )
        recovered = 0
        for job in rows:
            job.heartbeat_at = _utc_now()
            job.claimed_by = None
            job.finished_at = None
            if job.attempt_count < job.max_attempts:
                job.status = JOB_RETRYING
                job.safe_error_code = "worker_lost"
                job.error_log = "پردازش ایندکس نیمه‌کاره ماند (قطع Worker یا ری‌استارت سرور)؛ برای تلاش دوباره صف شد."
                job.current_stage = "در انتظار تلاش مجدد"
            else:
                job.status = JOB_FAILED
                job.safe_error_code = "worker_lost"
                job.error_log = "پردازش ایندکس پس از سقف تلاش‌ها ناتمام ماند (قطع Worker یا ری‌استارت سرور)."
                job.finished_at = _utc_now()
                await _set_book_status_failed(job.book_id)
            recovered += 1
        if rows:
            await session.flush()  # type: ignore[union-attr]
            await session.commit()  # type: ignore[union-attr]
        return recovered
    finally:
        if own_session:
            await session.close()  # type: ignore[union-attr]


async def retry_ingestion_job(session: AsyncSession, job_id: str) -> KbIngestionJob | None:
    """Admin retry: grant a fresh, bounded attempt budget to a finished job.

    Idempotent: retrying a job that is already queued/running/retrying returns
    it unchanged. ``attempt_count`` resets so the new run owns a full budget.
    """
    job = await session.get(KbIngestionJob, job_id)
    if job is None:
        return None
    if job.status in JOB_ACTIVE_STATUSES:
        return job
    job.status = JOB_RETRYING
    job.attempt_count = 0
    job.error_log = None
    job.safe_error_code = None
    job.finished_at = None
    job.current_stage = "در انتظار تلاش مجدد"
    await session.commit()
    await session.refresh(job)
    return job


async def _set_book_status_failed(book_id: int) -> None:
    await _set_book_status(book_id, BookStatus.failed)


async def _extract_figures_safely(book_id: int, start_page: int, end_page: int) -> int | None:
    try:
        async with async_session_factory() as session:
            result = await extract_source_figures(
                session, book_id=book_id, start_page=start_page, end_page=end_page
            )
        return int(result["figures_created"])
    except Exception:  # noqa: BLE001
        logger.exception("kb source figure extraction failed book=%s", book_id)
        return None


async def _set_book_status(book_id: int, status: BookStatus) -> None:
    async with async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is not None:
            book.status = status
            await session.commit()


async def _mark_book_awaiting_qa(book_id: int) -> None:
    """Move an ingested edition into the human QA queue (never auto-publish)."""
    from app.services.curriculum_access import QA_STATUS_PENDING

    async with async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is not None:
            book.status = BookStatus.created
            book.catalog_status = QA_STATUS_PENDING
            book.approved_at = None
            await session.commit()


async def run_ingestion_job(job_id: str, worker_id: str = "inline") -> dict[str, Any]:
    """Execute a claimed ingestion job with durable bookkeeping.

    Phase 07 contract (worker or inline callers both go through here):

    * The guarded claim prevents a second execution while the job is already
      ``running`` (two workers / a re-delivery can never double-process).
    * A heartbeat plus the real stage/progress counters are committed on every
      page tick, so a restart can tell exactly where the job stopped.
    * Cancellation is checked *between pages* (real cooperative cancel).
    * Failures retry up to ``max_attempts`` (status ``retrying`` → a worker
      picks it up again); exhausted attempts end in ``failed`` with a safe
      error code. The book then goes to ``failed`` — never to ``ready``.
    * Resume is checkpoint-safe: pages already ``done`` are skipped by the
      pipeline, so a retry never re-charges OCR/model cost for finished pages.
    """
    async with async_session_factory() as session:
        job = await session.get(KbIngestionJob, job_id)
        if job is None:
            return {"ok": False, "error": "job not found"}
        if job.status == JOB_CANCELLED:
            return {"ok": False, "error": "job cancelled before start"}
        # Guarded claim: only one execution may own the job. A queued/retrying
        # job is claimed here (attempt +1); a job ALREADY claimed by this same
        # worker id (claim_next_ingestion_job won it atomically before handing
        # it over) is acknowledged without a second attempt count.
        from sqlalchemy import update as _update

        now = _utc_now()
        taking_over = job.status == JOB_RUNNING and job.claimed_by == worker_id
        if taking_over:
            claimed = await session.execute(
                _update(KbIngestionJob)
                .where(
                    KbIngestionJob.id == job_id,
                    KbIngestionJob.status == JOB_RUNNING,
                    KbIngestionJob.claimed_by == worker_id,
                )
                .values(heartbeat_at=now, current_stage="شروع پردازش", finished_at=None)
                .execution_options(synchronize_session=False)
            )
            attempt = job.attempt_count
        else:
            claimed = await session.execute(
                _update(KbIngestionJob)
                .where(KbIngestionJob.id == job_id, KbIngestionJob.status.in_(CLAIMABLE_STATUSES))
                .values(
                    status=JOB_RUNNING,
                    claimed_by=worker_id[:120],
                    started_at=now,
                    heartbeat_at=now,
                    attempt_count=KbIngestionJob.attempt_count + 1,
                    current_stage="شروع پردازش",
                    error_log=None,
                    safe_error_code=None,
                    finished_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            attempt = job.attempt_count + 1
        if claimed.rowcount != 1:
            return {"ok": False, "error": "job already claimed or not claimable"}
        await session.commit()
        book = await session.get(Book, job.book_id)
        if book is None:
            await _update_job(job_id, status=JOB_FAILED, error_log="کتاب یافت نشد.", safe_error_code="book_missing", finished_at=_utc_now())
            return {"ok": False, "error": "book not found"}
        pdf_path = Path(book.pdf_file_path)
        grade = await session.get(Grade, book.grade_id)
        major = await session.get(Major, book.major_id) if book.major_id else None
        start_page = job.start_page or 1
        end_page = job.end_page or pdf_page_count(pdf_path)
        book_title = book.title
        book_db_id = book.id
        grade_number = grade.number if grade else None
        major_code = major.code if major else None
        max_attempts = job.max_attempts

    settings = get_settings()

    processed = 0
    failed = 0
    pending: set[asyncio.Task] = set()
    # Progress writes are serialised and read the counter when they run, so an
    # older write can never overwrite a newer count (out-of-order commits).
    progress_lock = asyncio.Lock()

    async def _flush_progress(stage: str | None = None) -> None:
        async with progress_lock:
            await _update_job(
                job_id,
                processed_pages=processed,
                failed_pages=failed,
                heartbeat_at=_utc_now(),
                current_stage=stage or "در حال استخراج صفحات",
            )

    def _progress(payload: dict[str, Any]) -> None:
        nonlocal processed
        # ingest_book_pages ticks once per page with status done|skipped.
        if payload.get("status") in ("done", "skipped"):
            processed += 1
        task = asyncio.get_running_loop().create_task(_flush_progress())
        pending.add(task)
        task.add_done_callback(pending.discard)

    async def _is_cancelled() -> bool:
        async with async_session_factory() as session:
            job = await session.get(KbIngestionJob, job_id)
            return job is None or job.status == JOB_CANCELLED

    try:
        report = await ingest_book_pages(
            pdf_path=pdf_path,
            book_id=book_db_id,
            grade_number=grade_number,
            major_code=major_code,
            book_title=book_title,
            start_page=start_page,
            end_page=end_page,
            model_primary=settings.vision_model_primary,
            model_escalation=settings.vision_model_escalation,
            escalate_figures=settings.escalate_figures,
            use_db=True,
            progress_callback=_progress,
            cancel_check=_is_cancelled,
        )
        if pending:
            await asyncio.gather(*list(pending), return_exceptions=True)
        failed = len(report.get("failed_pages") or [])
        cancelled = await _is_cancelled()
        if cancelled:
            await _update_job(
                job_id,
                status=JOB_CANCELLED,
                processed_pages=processed,
                failed_pages=failed,
                current_stage="لغوشده توسط مدیر",
                finished_at=_utc_now(),
                heartbeat_at=_utc_now(),
            )
            return {"ok": False, "error": "cancelled", "report": report}
        # Human QA gate (Policy decision #2): finished ingestion never auto-publishes;
        # the edition remains unpublished (`created` + `pending_review`) until an admin
        # explicitly reviews and approves it.
        await _mark_book_awaiting_qa(book_db_id)
        # Source figures are part of the pipeline, not a manual step. A figure
        # failure must not fail the (already successful) text ingestion.
        figures_count = await _extract_figures_safely(book_db_id, start_page, end_page)
        if figures_count is not None:
            report = {**report, "figures_created": figures_count}
        await _update_job(
            job_id,
            status=JOB_COMPLETED,
            processed_pages=processed,
            failed_pages=failed,
            current_stage="در انتظار تأیید QA انسانی",
            result_reference=f"book:{book_db_id}",
            finished_at=_utc_now(),
            heartbeat_at=_utc_now(),
        )
        return {"ok": True, "report": report}
    except Exception as exc:  # noqa: BLE001
        logger.exception("kb ingestion job %s failed", job_id)
        if attempt < max_attempts:
            # Bounded retry: the job goes back to the queue with a safe error;
            # finished pages are skipped on resume (no duplicate model cost).
            await _update_job(
                job_id,
                status=JOB_RETRYING,
                error_log=f"{type(exc).__name__}: {str(exc)[:500]}",
                safe_error_code="processing_error",
                current_stage="در انتظار تلاش مجدد",
                heartbeat_at=_utc_now(),
                finished_at=None,
            )
            return {"ok": False, "error": str(exc)[:500], "retry_scheduled": True}
        await _set_book_status(book_db_id, BookStatus.failed)
        await _update_job(
            job_id,
            status=JOB_FAILED,
            error_log=f"{type(exc).__name__}: {str(exc)[:500]}",
            safe_error_code="processing_error",
            current_stage="ناموفق",
            finished_at=_utc_now(),
            heartbeat_at=_utc_now(),
        )
        return {"ok": False, "error": str(exc)[:500]}


async def cancel_ingestion_job(session: AsyncSession, job_id: str) -> KbIngestionJob | None:
    job = await session.get(KbIngestionJob, job_id)
    if job is None:
        return None
    if job.status in JOB_ACTIVE_STATUSES:
        job.status = JOB_CANCELLED
        job.current_stage = "لغوشده توسط مدیر"
        job.finished_at = _utc_now()
        job.heartbeat_at = _utc_now()
        await session.commit()
        await session.refresh(job)
    return job


# ---------------------------------------------------------------------------
# Source figures
# ---------------------------------------------------------------------------


def serialize_figure(figure: SourceFigure) -> dict[str, Any]:
    return {
        "id": figure.id,
        "book_id": figure.book_id,
        "book_page_id": figure.book_page_id,
        "pdf_page_index": figure.pdf_page_index,
        "printed_page_number": figure.printed_page_number,
        "chapter_number": figure.chapter_number,
        "image_path": figure.image_path,
        "figure_label": figure.figure_label,
        "figure_type": figure.figure_type,
        "caption": figure.caption,
        "description": figure.description,
        "bbox": figure.bbox_json,
        "width": figure.width,
        "height": figure.height,
    }


async def list_figures(
    session: AsyncSession, *, book_id: int, page_index: int | None = None
) -> list[SourceFigure]:
    query = (
        select(SourceFigure)
        .where(SourceFigure.book_id == book_id)
        .order_by(SourceFigure.pdf_page_index.asc(), SourceFigure.id.asc())
    )
    if page_index is not None:
        query = query.where(SourceFigure.pdf_page_index == page_index)
    rows = await session.scalars(query)
    return list(rows)


def _xref_has_key(doc: pymupdf.Document, xref: int, key: str) -> bool:
    """Return whether a PDF object has an explicit key; fail closed on uncertainty."""
    try:
        key_type, _ = doc.xref_get_key(xref, key)
    except Exception:  # noqa: BLE001
        return True
    return key_type != "null"


def _apply_simple_soft_mask(
    doc: pymupdf.Document, image_info: tuple, pix: pymupdf.Pixmap
) -> pymupdf.Pixmap:
    """Preserve only plain, same-size grayscale soft masks as PNG alpha."""
    image_xref, smask_xref = image_info[:2]
    if smask_xref <= 0 or pix.alpha:
        return pix

    # Do not guess how non-default decode, matte, or transfer semantics apply.
    if any(
        _xref_has_key(doc, xref, key)
        for xref in (image_xref, smask_xref)
        for key in ("Matte", "Decode", "TR")
    ):
        return pix

    try:
        mask = pymupdf.Pixmap(doc, smask_xref)
        if (
            mask.colorspace is None
            or mask.colorspace.name != "DeviceGray"
            or mask.alpha
            or mask.width != pix.width
            or mask.height != pix.height
        ):
            return pix
        return pymupdf.Pixmap(pix, mask)
    except Exception:  # noqa: BLE001
        logger.debug(
            "Could not apply simple soft mask to source figure xref=%s; exporting base image",
            image_xref,
            exc_info=True,
        )
        return pix


def _png_compatible_pixmap(pix: pymupdf.Pixmap) -> pymupdf.Pixmap:
    """Convert source colorspaces unsupported by PNG encoding to DeviceRGB."""
    colorspace = pix.colorspace
    if colorspace is not None and colorspace.name in {"DeviceGray", "DeviceRGB"}:
        return pix
    return pymupdf.Pixmap(pymupdf.csRGB, pix)


async def extract_source_figures(
    session: AsyncSession,
    *,
    book_id: int,
    start_page: int | None = None,
    end_page: int | None = None,
    replace: bool = True,
) -> dict[str, Any]:
    """Extract embedded images from the book PDF and register source figures.

    Uses PyMuPDF's image XObject listing per page; each unique image is saved
    under ``storage/books/{book_id}/figures/`` and linked to its page row (when
    the page has been ingested) so Vision chat can cite the real diagram.
    """
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")
    pdf_path = Path(book.pdf_file_path)
    if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
        raise ValueError("فایل PDF اصلی این کتاب در دسترس نیست.")

    page_rows = list(
        (
            await session.scalars(
                select(BookPage).where(BookPage.book_id == book_id)
            )
        ).all()
    )
    page_by_index = {row.pdf_page_index: row for row in page_rows}

    doc = pymupdf.open(pdf_path)
    out_dir = figures_dir(book_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    skipped = 0
    try:
        first = start_page or 1
        last = end_page or doc.page_count
        for page_number in range(first, min(last, doc.page_count) + 1):
            page = doc[page_number - 1]
            images = page.get_images(full=True)
            if not images:
                continue
            page_row = page_by_index.get(page_number)
            if replace:
                stale = list(
                    (
                        await session.scalars(
                            select(SourceFigure).where(
                                SourceFigure.book_id == book_id,
                                SourceFigure.pdf_page_index == page_number,
                            )
                        )
                    ).all()
                )
                for old in stale:
                    await session.delete(old)
                await session.flush()
            for img_index, image_info in enumerate(images, start=1):
                xref = image_info[0]
                try:
                    pix = pymupdf.Pixmap(doc, xref)
                    pix = _apply_simple_soft_mask(doc, image_info, pix)
                    pix = _png_compatible_pixmap(pix)
                    png_bytes = pix.tobytes("png")
                except Exception:  # noqa: BLE001
                    skipped += 1
                    logger.warning(
                        "Skipping unencodable source figure on page %s (xref=%s)",
                        page_number,
                        xref,
                        exc_info=True,
                    )
                    continue
                filename = f"page_{page_number:04d}_fig_{img_index:02d}.png"
                target = out_dir / filename
                target.write_bytes(png_bytes)
                figure = SourceFigure(
                    book_id=book_id,
                    book_page_id=page_row.id if page_row else None,
                    pdf_page_index=page_number,
                    printed_page_number=page_row.printed_page_number if page_row else None,
                    chapter_number=page_row.chapter_number if page_row else None,
                    image_path=str(target),
                    figure_label=f"شکل {img_index} صفحهٔ {page_number}",
                    figure_type="embedded_image",
                    width=pix.width,
                    height=pix.height,
                )
                session.add(figure)
                created += 1
            await session.commit()
    finally:
        doc.close()
    return {"book_id": book_id, "figures_created": created, "skipped": skipped}


# ---------------------------------------------------------------------------
# Re-index helpers
# ---------------------------------------------------------------------------


async def reindex_page(
    session: AsyncSession, *, book_id: int, pdf_page_index: int
) -> dict[str, Any]:
    """Re-run vision extraction for a single page (force mode)."""
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")
    pdf_path = Path(book.pdf_file_path)
    if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
        raise ValueError("فایل PDF اصلی این کتاب در دسترس نیست.")
    settings = get_settings()
    grade = await session.get(Grade, book.grade_id)
    major = await session.get(Major, book.major_id) if book.major_id else None
    report = await ingest_book_pages(
        pdf_path=pdf_path,
        book_id=book_id,
        grade_number=grade.number if grade else None,
        major_code=major.code if major else None,
        book_title=book.title,
        start_page=pdf_page_index,
        end_page=pdf_page_index,
        model_primary=settings.vision_model_primary,
        model_escalation=settings.vision_model_escalation,
        escalate_figures=settings.escalate_figures,
        use_db=True,
        force=True,
    )
    return {"book_id": book_id, "pdf_page_index": pdf_page_index, "report": report}


async def reindex_chapter(
    session: AsyncSession, *, book_id: int, chapter_number: int
) -> dict[str, Any]:
    """Re-run vision extraction for every ingested page of a chapter."""
    rows = list(
        (
            await session.scalars(
                select(BookPage.pdf_page_index)
                .where(
                    BookPage.book_id == book_id,
                    BookPage.chapter_number == chapter_number,
                )
                .order_by(BookPage.pdf_page_index.asc())
            )
        ).all()
    )
    if not rows:
        raise ValueError(f"صفحه‌ای از فصل {chapter_number} در این کتاب ثبت نشده است.")
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")
    pdf_path = Path(book.pdf_file_path)
    if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
        raise ValueError("فایل PDF اصلی این کتاب در دسترس نیست.")
    settings = get_settings()
    grade = await session.get(Grade, book.grade_id)
    major = await session.get(Major, book.major_id) if book.major_id else None
    report = await ingest_book_pages(
        pdf_path=pdf_path,
        book_id=book_id,
        grade_number=grade.number if grade else None,
        major_code=major.code if major else None,
        book_title=book.title,
        start_page=min(rows),
        end_page=max(rows),
        model_primary=settings.vision_model_primary,
        model_escalation=settings.vision_model_escalation,
        escalate_figures=settings.escalate_figures,
        use_db=True,
        force=True,
    )
    return {
        "book_id": book_id,
        "chapter_number": chapter_number,
        "pages": list(rows),
        "report": report,
    }


# ---------------------------------------------------------------------------
# Model Benchmark Lab
# ---------------------------------------------------------------------------


async def benchmark_models(
    session: AsyncSession,
    *,
    book_id: int,
    models: list[str],
    pages: list[int],
) -> dict[str, Any]:
    """Compare vision OCR models on sample pages (compare mode, no DB writes
    to the production page rows beyond the compare artifacts)."""
    if not models:
        raise ValueError("حداقل یک مدل برای مقایسه لازم است.")
    if not pages:
        raise ValueError("حداقل یک صفحه برای نمونه لازم است.")
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")
    pdf_path = Path(book.pdf_file_path)
    if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
        raise ValueError("فایل PDF اصلی این کتاب در دسترس نیست.")
    grade = await session.get(Grade, book.grade_id)
    major = await session.get(Major, book.major_id) if book.major_id else None
    start_page, end_page = min(pages), max(pages)
    report = await ingest_book_pages(
        pdf_path=pdf_path,
        book_id=book_id,
        grade_number=grade.number if grade else None,
        major_code=major.code if major else None,
        book_title=book.title,
        start_page=start_page,
        end_page=end_page,
        models=models,
        use_db=False,
        force=True,
    )
    totals = report.get("totals") or {}
    comparison = []
    for model in models:
        total = totals.get(model) or {}
        comparison.append(
            {
                "model": model,
                "pages": total.get("pages", 0),
                "done": total.get("done", 0),
                "failed": total.get("failed", 0),
                "needs_review": total.get("needs_review", 0),
                "warnings": total.get("warnings", 0),
                "tokens": total.get("tokens", 0),
                "latency_seconds": round(float(total.get("latency", 0.0)), 3),
            }
        )
    return {
        "book_id": book_id,
        "pages": pages,
        "models": models,
        "comparison": comparison,
        "totals": totals,
    }
