"""Admin textbook metadata patch, reindex, reprocess & delete routes (Phase 1 — T1.3)."""

from __future__ import annotations

import logging
import shutil

from datetime import datetime, timezone

from app.models.chat import ChatSession
from app.models.curriculum import (
    Book,
    BookPage,
    BookStatus,
    Grade,
    IngestionReviewDecision,
    Major,
)
from app.models.exam import ExamSession
from app.services.admin_action_log import actor_from_request, log_admin_action
from app.services.book_qa_service import (
    BookQaDecisionAction,
    QA_STATUS_APPROVED,
    QA_STATUS_PENDING,
    QaQueueScope,
    apply_book_qa_decision,
    book_qa_summary_fields,
    ensure_all_pages_done_for_publish,
    get_book_page_counts,
    list_book_qa_history,
    list_qa_queue,
)
from app.services.ingestion_service import pdf_page_count
from app.services.validation import validate_major_code
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pathlib import Path
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from typing import Literal
from app.api import admin as _admin

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(_admin.require_admin)])


class AdminBookQaDecisionBody(BaseModel):
    decision: BookQaDecisionAction
    note: str | None = Field(default=None, max_length=2000)


@router.get("/books/qa-queue")
async def get_admin_books_qa_queue(
    scope: QaQueueScope = Query(default="pending"),
) -> dict[str, object]:
    """List textbooks requiring or processed by the human QA publishing gate."""
    async with _admin.async_session_factory() as session:
        return await list_qa_queue(session, scope=scope)


@router.get("/books/{book_id}/qa-history")
async def get_admin_book_qa_history(
    book_id: int,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
    """Return immutable human QA decisions logged for a textbook edition."""
    async with _admin.async_session_factory() as session:
        return await list_book_qa_history(session, book_id=book_id, limit=limit)


@router.post("/books/{book_id}/qa-decision")
async def post_admin_book_qa_decision(
    book_id: int,
    request: Request,
    body: AdminBookQaDecisionBody,
) -> dict[str, object]:
    """Approve & publish, reject, or unpull a textbook edition via the human QA gate."""
    async with _admin.async_session_factory() as session:
        return await apply_book_qa_decision(
            session,
            request,
            book_id=book_id,
            decision=body.decision,
            note=body.note,
        )


class AdminBookPatchBody(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    grade_number: int | None = Field(default=None, ge=1, le=12)
    major_code: str | None = Field(default=None, max_length=64)
    status: Literal["created", "ingesting", "ready", "failed"] | None = None
    source_type: Literal["official", "supplement"] | None = None


@router.patch("/books/{book_id}")
async def update_admin_book(book_id: int, request: Request, body: AdminBookPatchBody) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")

        fields = body.model_fields_set
        if "title" in fields and body.title is not None:
            cleaned_title = body.title.strip()
            if not cleaned_title:
                raise HTTPException(status_code=422, detail="عنوان کتاب نمی‌تواند خالی باشد.")
            book.title = cleaned_title

        current_grade = await session.get(Grade, book.grade_id)
        if current_grade is None:
            raise HTTPException(status_code=404, detail="پایهٔ کتاب یافت نشد.")

        target_grade = current_grade
        if "grade_number" in fields and body.grade_number is not None:
            found_grade = await session.scalar(select(Grade).where(Grade.number == body.grade_number))
            if found_grade is None:
                raise HTTPException(status_code=404, detail=f"پایهٔ {body.grade_number} یافت نشد.")
            target_grade = found_grade
            book.grade_id = target_grade.id

        if "major_code" in fields or target_grade.id != current_grade.id:
            if "major_code" in fields:
                candidate_major = body.major_code.strip() if body.major_code and body.major_code.strip() else None
            else:
                existing_major = await session.get(Major, book.major_id) if book.major_id else None
                candidate_major = existing_major.code if existing_major else None

            if not target_grade.has_major:
                candidate_major = None
            major_err = validate_major_code(target_grade.has_major, candidate_major)
            if major_err:
                raise HTTPException(status_code=422, detail=major_err)
            if target_grade.has_major and candidate_major:
                major_obj = await session.scalar(select(Major).where(Major.code == candidate_major))
                if major_obj is None:
                    raise HTTPException(status_code=404, detail=f"رشتهٔ «{candidate_major}» یافت نشد.")
                book.major_id = major_obj.id
            else:
                book.major_id = None

        if "status" in fields and body.status is not None:
            requested_status = BookStatus(body.status)
            prev_status_val = book.status.value if hasattr(book.status, "value") else str(book.status)
            prev_catalog_val = book.catalog_status
            if requested_status == BookStatus.ready and (
                book.status != BookStatus.ready or book.catalog_status not in ("approved", "demo")
            ):
                page_counts = await get_book_page_counts(session, book.id)
                ensure_all_pages_done_for_publish(page_counts)
                book.status = BookStatus.ready
                book.catalog_status = QA_STATUS_APPROVED
                book.approved_at = datetime.now(timezone.utc)
                book.qa_reviewed_by = actor_from_request(request)
                session.add(
                    IngestionReviewDecision(
                        book_id=book.id,
                        decision="approved",
                        previous_status=prev_status_val,
                        new_status=BookStatus.ready.value,
                        previous_catalog_status=prev_catalog_val,
                        new_catalog_status=QA_STATUS_APPROVED,
                        reviewer_actor=actor_from_request(request),
                        pages_done_count=int(page_counts.get("done", 0)),
                        pages_needs_review_count=int(page_counts.get("needs_review", 0)),
                        pages_failed_count=int(page_counts.get("failed", 0)),
                    )
                )
            else:
                book.status = requested_status
                if requested_status == BookStatus.created:
                    book.catalog_status = QA_STATUS_PENDING
                    book.approved_at = None

        if "source_type" in fields and body.source_type is not None:
            book.source_type = body.source_type
            from sqlalchemy import update as sa_update
            from app.models.rag import DocumentChunk

            await session.execute(
                sa_update(DocumentChunk)
                .where(DocumentChunk.book_id == book.id)
                .values(source_type=body.source_type)
            )

        await session.commit()
        await session.refresh(book)

        await log_admin_action(
            session,
            request,
            action="book.update",
            target=f"book:{book.id}",
            payload={
                "changed_fields": sorted(fields),
                "title": book.title,
                "status_after": book.status.value if hasattr(book.status, "value") else str(book.status),
                "catalog_status_after": book.catalog_status,
            },
        )

        grade_obj = await session.get(Grade, book.grade_id)
        major_obj = await session.get(Major, book.major_id) if book.major_id else None
        counts = await get_book_page_counts(session, book.id)
        return {
            "book": {
                "id": book.id,
                "title": book.title,
                "grade_id": book.grade_id,
                "grade_number": grade_obj.number if grade_obj else None,
                "major_id": book.major_id,
                "major_code": major_obj.code if major_obj else None,
                "total_pdf_pages": book.total_pdf_pages,
                "source_type": getattr(book, "source_type", "official") or "official",
                "status": book.status.value if hasattr(book.status, "value") else str(book.status),
                "pages": counts,
                **book_qa_summary_fields(book, counts),
            }
        }


@router.post("/books/{book_id}/reindex")
async def reindex_admin_book(book_id: int) -> dict[str, object]:
    settings = _admin.get_settings()
    if settings.demo_mode:
        raise HTTPException(
            status_code=400,
            detail="در حالت نمایشی (Demo Mode) ایندکس برداری غیرفعال است. برای ایندکس‌سازی برداری، در بخش تنظیمات API حالت اجرا را به تولید واقعی تغییر دهید.",
        )
    try:
        result = await _admin.index_book(book_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Vector reindex failed for book %s", book_id)
        raise HTTPException(
            status_code=503,
            detail=f"ایندکس برداری کتاب با خطا مواجه شد: {str(exc)[:220]}",
        ) from exc
    return {
        "ok": True,
        "vector_backend": settings.vector_backend,
        "embedding_model": settings.embedding_model,
        **result,
    }


@router.post("/books/{book_id}/reprocess")
async def reprocess_admin_book(
    book_id: int,
    request: Request,
) -> dict[str, object]:
    settings = _admin.get_settings()
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")
        pdf_path = Path(book.pdf_file_path)
        if pdf_path.suffix.lower() != ".pdf" or not pdf_path.is_file():
            raise HTTPException(
                status_code=422,
                detail="فایل PDF اصلی این کتاب برای پردازش مجدد در دسترس نیست (یا کتاب از نوع متنی ساختاریافته است).",
            )
        grade = await session.get(Grade, book.grade_id)
        if grade is None:
            raise HTTPException(status_code=404, detail="پایهٔ کتاب یافت نشد.")
        major = await session.get(Major, book.major_id) if book.major_id else None
        existing_indices = list(
            (
                await session.scalars(
                    select(BookPage.pdf_page_index)
                    .where(BookPage.book_id == book_id)
                    .order_by(BookPage.pdf_page_index.asc())
                )
            ).all()
        )
        try:
            page_count = pdf_page_count(pdf_path)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="فایل PDF کتاب معتبر نیست.") from exc

        start_page = min(existing_indices) if existing_indices else 1
        end_page = max(existing_indices) if existing_indices else min(page_count, max(1, book.total_pdf_pages))
        end_page = min(end_page, page_count)
        start_page = min(start_page, end_page)

        book.status = BookStatus.ingesting
        book.catalog_status = QA_STATUS_PENDING
        book.approved_at = None
        await session.commit()

        await log_admin_action(
            session,
            request,
            action="book.reprocess",
            target=f"book:{book.id}",
            payload={"title": book.title, "start_page": start_page, "end_page": end_page},
        )

        from app.services import kb_ingestion_service

        # Phase 07: the job row is the durable record — it stays queued for the
        # standalone worker (scripts/ingestion_worker.py) instead of being
        # dispatched into this API process, so restarts never lose the job.
        job, _created = await kb_ingestion_service.create_ingestion_job(
            session, book_id=book.id, start_page=start_page, end_page=end_page
        )
        return {
            "book_id": book.id,
            "status": "ingesting",
            "start_page": start_page,
            "end_page": end_page,
            "job_id": job.id,
            "total_pages": end_page - start_page + 1,
        }


@router.delete("/books/{book_id}")
async def delete_admin_book(
    book_id: int,
    request: Request,
    force: bool = Query(default=False),
) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")

        chat_count = int(
            await session.scalar(
                select(func.count()).select_from(ChatSession).where(ChatSession.book_id == book_id)
            )
            or 0
        )
        exam_count = int(
            await session.scalar(
                select(func.count()).select_from(ExamSession).where(ExamSession.book_id == book_id)
            )
            or 0
        )
        if (chat_count > 0 or exam_count > 0) and not force:
            raise HTTPException(
                status_code=409,
                detail=f"این کتاب دارای {chat_count} گفت‌وگو و {exam_count} آزمون ثبت‌شده است. برای حذف کامل همراه با سوابق وابسته، تأیید حذف اجباری را بزنید.",
            )

        pdf_file_path = book.pdf_file_path
        if chat_count > 0:
            await session.execute(delete(ChatSession).where(ChatSession.book_id == book_id))
        if exam_count > 0:
            await session.execute(delete(ExamSession).where(ExamSession.book_id == book_id))
        await session.execute(
            delete(IngestionReviewDecision).where(IngestionReviewDecision.book_id == book_id)
        )
        await session.execute(delete(BookPage).where(BookPage.book_id == book_id))
        await session.delete(book)
        await session.commit()

        await log_admin_action(
            session,
            request,
            action="book.delete",
            target=f"book:{book_id}",
            payload={"title": book.title, "force": force, "chats_removed": chat_count, "exams_removed": exam_count},
        )

    # Clean up storage & vector records best-effort
    try:
        storage_book_dir = _admin.STORAGE_DIR / "books" / str(book_id)
        if storage_book_dir.exists():
            shutil.rmtree(storage_book_dir, ignore_errors=True)
        if pdf_file_path:
            pdf_candidate = Path(pdf_file_path)
            if pdf_candidate.is_file() and pdf_candidate.parent != _admin.STORAGE_DIR / "demo":
                pdf_candidate.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        logger.warning("Cleanup of deleted book %s files partially failed", book_id)

    return {
        "deleted": True,
        "book_id": book_id,
        "deleted_chats": chat_count,
        "deleted_exams": exam_count,
    }


