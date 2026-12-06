"""Web KB Pipeline API (Phase 2) — admin-only.

Admin endpoints for the database-tracked ingestion pipeline: trigger/resume/
cancel ingestion jobs, re-index a single page or chapter, extract and inspect
source figures, and run the Model Benchmark Lab.

Phase 07 durability: triggering an ingestion no longer dispatches work into
the API process. The job row is the durable record (registered with an
idempotency key); the standalone worker (``backend/scripts/ingestion_worker.py``)
claims and runs it, so jobs survive API restarts. Retry / stale-recovery are
explicit manual admin actions and are audited through the shared
``admin_action_log`` infrastructure.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin import require_admin
from app.db.session import get_session
from app.services import kb_ingestion_service
from app.services.admin_action_log import log_admin_action
from app.services.ingestion_service import pdf_page_count

router = APIRouter(
    prefix="/api/v1/admin/kb",
    tags=["admin-kb"],
    dependencies=[Depends(require_admin)],
)


class IngestTriggerBody(BaseModel):
    start_page: int = Field(default=1, ge=1)
    end_page: int | None = None


@router.post("/books/{book_id}/ingest", status_code=202)
async def trigger_ingestion(
    book_id: int,
    request: Request,
    body: IngestTriggerBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    from app.models.curriculum import Book

    book = await session.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب یافت نشد.")
    pdf_path = Path(book.pdf_file_path)
    if not pdf_path.is_file():
        raise HTTPException(status_code=422, detail="فایل PDF اصلی این کتاب در دسترس نیست.")
    file_pages = pdf_page_count(pdf_path)
    end_page = body.end_page or file_pages
    if end_page > file_pages:
        raise HTTPException(status_code=422, detail=f"PDF فقط {file_pages} صفحه دارد.")
    if body.start_page < 1 or end_page < body.start_page:
        raise HTTPException(status_code=422, detail="بازهٔ صفحات نامعتبر است.")
    # Durable registration with an idempotency key: duplicate triggers while an
    # active job for the same book/range exists are a no-op (same job returned).
    job, created = await kb_ingestion_service.create_ingestion_job(
        session,
        book_id=book_id,
        start_page=body.start_page,
        end_page=end_page,
        idempotency_key=f"trigger:{book_id}:{body.start_page}:{end_page}",
    )
    await log_admin_action(
        session,
        request,
        action="kb.job.trigger",
        target=f"job:{job.id}",
        payload={"book_id": book_id, "start_page": body.start_page, "end_page": end_page,
                 "created": created, "job_status": job.status},
    )
    return {"job": kb_ingestion_service.serialize_job(job), "created": created}


@router.get("/jobs")
async def list_ingestion_jobs(
    book_id: int | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    jobs = await kb_ingestion_service.list_jobs(session, book_id=book_id)
    return {"jobs": [kb_ingestion_service.serialize_job(job) for job in jobs]}


@router.get("/jobs/{job_id}")
async def get_ingestion_job(
    job_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    job = await kb_ingestion_service.get_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="جاب ایندکس یافت نشد.")
    return {"job": kb_ingestion_service.serialize_job(job)}


@router.post("/jobs/recover-stale")
async def recover_stale_jobs(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Manual one-shot sweep: running jobs with a dead heartbeat become
    retryable (or finally failed). No scheduler — admins/workers run this
    explicitly (the worker also runs it at startup)."""
    recovered = await kb_ingestion_service.recover_stale_ingestion_jobs(session)
    await log_admin_action(
        session,
        request,
        action="kb.job.recover_stale",
        target="kb:jobs",
        payload={"recovered": recovered},
    )
    return {"recovered": recovered}


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_ingestion_job(
    job_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    job = await kb_ingestion_service.retry_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="جاب ایندکس یافت نشد.")
    await log_admin_action(
        session,
        request,
        action="kb.job.retry",
        target=f"job:{job.id}",
        payload={"book_id": job.book_id, "job_status": job.status, "attempt_count": job.attempt_count},
    )
    return {"job": kb_ingestion_service.serialize_job(job)}


@router.post("/jobs/{job_id}/cancel")
async def cancel_ingestion_job(
    job_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    job = await kb_ingestion_service.cancel_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="جاب ایندکس یافت نشد.")
    await log_admin_action(
        session,
        request,
        action="kb.job.cancel",
        target=f"job:{job.id}",
        payload={"book_id": job.book_id, "job_status": job.status},
    )
    return {"job": kb_ingestion_service.serialize_job(job)}


class ReindexPageBody(BaseModel):
    pdf_page_index: int = Field(ge=1)


@router.post("/books/{book_id}/reindex-page")
async def reindex_single_page(
    book_id: int,
    body: ReindexPageBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        result = await kb_ingestion_service.reindex_page(
            session, book_id=book_id, pdf_page_index=body.pdf_page_index
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


class ReindexChapterBody(BaseModel):
    chapter_number: int = Field(ge=1)


@router.post("/books/{book_id}/reindex-chapter")
async def reindex_chapter(
    book_id: int,
    body: ReindexChapterBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        result = await kb_ingestion_service.reindex_chapter(
            session, book_id=book_id, chapter_number=body.chapter_number
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


class ExtractFiguresBody(BaseModel):
    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    replace: bool = True


@router.post("/books/{book_id}/figures/extract")
async def extract_figures(
    book_id: int,
    body: ExtractFiguresBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        result = await kb_ingestion_service.extract_source_figures(
            session,
            book_id=book_id,
            start_page=body.start_page,
            end_page=body.end_page,
            replace=body.replace,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@router.get("/books/{book_id}/figures")
async def list_book_figures(
    book_id: int,
    page_index: int | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    figures = await kb_ingestion_service.list_figures(
        session, book_id=book_id, page_index=page_index
    )
    return {"figures": [kb_ingestion_service.serialize_figure(f) for f in figures]}


@router.get("/figures/{figure_id}/image")
async def get_figure_image(
    figure_id: int,
    session: AsyncSession = Depends(get_session),
):
    from app.models.capabilities import SourceFigure

    figure = await session.get(SourceFigure, figure_id)
    if figure is None:
        raise HTTPException(status_code=404, detail="شکل یافت نشد.")
    path = Path(figure.image_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="فایل تصویر شکل در دسترس نیست.")
    return FileResponse(path, media_type="image/png")


class BenchmarkBody(BaseModel):
    models: list[str] = Field(min_length=1, max_length=6)
    pages: list[int] = Field(min_length=1, max_length=20)


@router.post("/books/{book_id}/benchmark")
async def benchmark_book_models(
    book_id: int,
    body: BenchmarkBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    try:
        result = await kb_ingestion_service.benchmark_models(
            session, book_id=book_id, models=body.models, pages=body.pages
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


class ExtractArtifactsBody(BaseModel):
    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    replace: bool = True
    attach_pdf_bboxes: bool = True


@router.get("/pdf-isolation/status")
def pdf_isolation_status() -> dict[str, Any]:
    """Inspect isolated PDF decode subprocess configuration without spawning a child."""
    from app.services.pdf_isolated import inspect_pdf_isolation_status

    return inspect_pdf_isolation_status()


@router.post("/books/{book_id}/artifacts/extract")
async def extract_book_artifacts(
    book_id: int,
    request: Request,
    body: ExtractArtifactsBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Extract structured formulas, tables, charts & optional PDF bounding boxes."""
    from app.services.structured_extraction_service import extract_book_structured_artifacts

    try:
        summary = await extract_book_structured_artifacts(
            session,
            book_id=book_id,
            start_page=body.start_page,
            end_page=body.end_page,
            replace=body.replace,
            attach_pdf_bboxes=body.attach_pdf_bboxes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="kb.artifacts.extract",
        target=f"book:{book_id}",
        payload=summary,
    )
    return summary


@router.get("/books/{book_id}/artifacts")
async def get_book_artifacts(
    book_id: int,
    page_index: int | None = None,
    kind: str = "all",
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return structured extracted formulas, tables & charts (with normalized bboxes)."""
    from app.services.structured_extraction_service import list_book_structured_artifacts

    if kind not in {"all", "formulas", "tables", "charts"}:
        raise HTTPException(status_code=422, detail="kind must be all, formulas, tables, or charts")
    return await list_book_structured_artifacts(
        session, book_id=book_id, page_index=page_index, kind=kind
    )
