"""Admin RAG Control Center API routes (Phase 6 — T6.1 to T6.4).

Every operation carries ``require_admin`` at router level and records mutations
to ``admin_action_logs``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.db.session import get_session
from app.models.curriculum import Book
from app.models.rag import RagBenchmarkCase
from app.services.admin_action_log import log_admin_action
from app.services.admin_user_service import actor_for_request
from app.services.rag_chunking_service import list_book_chunks, rebuild_book_chunks
from app.services.rag_control_service import (
    get_rag_overview,
    run_golden_benchmark,
    run_rag_playground,
    serialize_benchmark_case,
)
from app.services.rag_reranker_service import RerankerMode

router = APIRouter(
    prefix="/api/v1/admin/rag",
    tags=["admin-rag"],
    dependencies=[Depends(_admin.require_admin)],
)


class RebuildChunksBody(BaseModel):
    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    only_approved_pages: bool = False
    max_chars: int | None = Field(default=None, ge=200, le=4000)
    overlap_chars: int | None = Field(default=None, ge=0, le=800)


class RagPlaygroundBody(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    book_ids: list[int] = Field(min_length=1, max_length=25)
    top_k: int = Field(default=5, ge=1, le=20)
    reranker_mode: RerankerMode = "lexical_cross"
    chapter_numbers: list[int] | None = None
    include_unapproved: bool = True
    official_weight: float | None = Field(default=None, gt=0.0, le=5.0)
    supplement_weight: float | None = Field(default=None, gt=0.0, le=5.0)


class CreateBenchmarkCaseBody(BaseModel):
    book_id: int = Field(ge=1)
    question: str = Field(min_length=3, max_length=1000)
    expected_page_indices: list[int] = Field(min_length=1, max_length=20)
    expected_printed_pages: list[int] = Field(default_factory=list, max_length=20)
    expected_keywords: list[str] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(default=None, max_length=255)


class RunBenchmarkBody(BaseModel):
    book_id: int | None = Field(default=None, ge=1)
    top_k: int = Field(default=5, ge=1, le=20)
    reranker_mode: RerankerMode = "lexical_cross"
    include_unapproved: bool = True


@router.get("/overview")
async def rag_overview(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """Return real chunk coverage, source distribution & reranker configuration."""
    return await get_rag_overview(session)


@router.post("/books/{book_id}/chunks/rebuild")
async def rebuild_chunks_endpoint(
    book_id: int,
    body: RebuildChunksBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Build or refresh Parent-Child structure-aware chunks for a textbook edition."""
    try:
        summary = await rebuild_book_chunks(
            session,
            book_id=book_id,
            start_page=body.start_page,
            end_page=body.end_page,
            only_approved_pages=body.only_approved_pages,
            max_chars=body.max_chars,
            overlap_chars=body.overlap_chars,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="rag.chunks.rebuild",
        target=f"book:{book_id}",
        payload=summary,
    )
    return summary


@router.get("/books/{book_id}/chunks")
async def get_chunks_endpoint(
    book_id: int,
    page_index: int | None = Query(default=None, ge=1),
    chunk_level: Literal["parent", "child"] | None = Query(default=None),
    chunk_type: Literal["section", "text", "formula", "table", "exercise", "figure"] | None = Query(
        default=None
    ),
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Inspect structure-aware chunks and attached bounding boxes for a book."""
    return await list_book_chunks(
        session,
        book_id=book_id,
        page_index=page_index,
        chunk_level=chunk_level,
        chunk_type=chunk_type,
        limit=limit,
    )


@router.post("/playground")
async def rag_playground_endpoint(
    body: RagPlaygroundBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """General-purpose RAG Query Playground across any textbook(s) with before/after rerank."""
    try:
        return await run_rag_playground(
            session,
            query=body.query,
            book_ids=body.book_ids,
            top_k=body.top_k,
            reranker_mode=body.reranker_mode,
            chapter_numbers=body.chapter_numbers,
            include_unapproved=body.include_unapproved,
            official_weight=body.official_weight,
            supplement_weight=body.supplement_weight,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/benchmarks")
async def list_benchmark_cases_endpoint(
    book_id: int | None = Query(default=None, ge=1),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """List persisted golden RAG benchmark cases."""
    q = (
        select(RagBenchmarkCase, Book.title)
        .join(Book, RagBenchmarkCase.book_id == Book.id)
        .order_by(RagBenchmarkCase.id.desc())
    )
    if book_id is not None:
        q = q.where(RagBenchmarkCase.book_id == book_id)
    rows = (await session.execute(q)).all()
    return {"items": [serialize_benchmark_case(case, title) for case, title in rows]}


@router.post("/benchmarks", status_code=201)
async def create_benchmark_case_endpoint(
    body: CreateBenchmarkCaseBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create a golden RAG benchmark question with expected PDF pages."""
    book = await session.get(Book, body.book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب یافت نشد.")
    pages = sorted({int(p) for p in body.expected_page_indices if int(p) >= 1})
    if not pages:
        raise HTTPException(status_code=422, detail="حداقل یک شماره صفحهٔ معتبر وارد کنید.")
    actor = await actor_for_request(request, session)
    now = datetime.now(timezone.utc)
    row = RagBenchmarkCase(
        book_id=book.id,
        question=body.question.strip(),
        expected_page_indices_json=pages,
        expected_printed_pages_json=sorted({int(p) for p in body.expected_printed_pages if int(p) >= 1}),
        expected_keywords_json=[kw.strip() for kw in body.expected_keywords if kw.strip()][:20],
        notes=body.notes.strip() if body.notes else None,
        is_active=True,
        created_by=actor.label,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    await log_admin_action(
        session,
        request,
        action="rag.benchmark.create",
        target=f"rag_benchmark:{row.id}",
        payload={"book_id": book.id, "expected_pages": pages},
    )
    return {"item": serialize_benchmark_case(row, book.title)}


@router.delete("/benchmarks/{case_id}")
async def delete_benchmark_case_endpoint(
    case_id: int,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Delete a golden RAG benchmark case."""
    row = await session.get(RagBenchmarkCase, case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="مورد تست طلایی یافت نشد.")
    book_id = row.book_id
    await session.delete(row)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="rag.benchmark.delete",
        target=f"rag_benchmark:{case_id}",
        payload={"book_id": book_id},
    )
    return {"deleted": True, "id": case_id}


@router.post("/benchmarks/run")
async def run_benchmark_endpoint(
    body: RunBenchmarkBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Execute golden benchmark cases and return baseline vs reranked Precision@k / MRR."""
    return await run_golden_benchmark(
        session,
        book_id=body.book_id,
        top_k=body.top_k,
        reranker_mode=body.reranker_mode,
        include_unapproved=body.include_unapproved,
    )
