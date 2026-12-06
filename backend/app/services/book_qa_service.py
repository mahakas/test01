"""Human QA publishing gate service for textbook editions and pages (Policy decision #2)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import HTTPException, Request
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.curriculum import (
    Book,
    BookPage,
    BookStatus,
    Grade,
    IngestionReviewDecision,
    Major,
    PageStatus,
)
from app.services.admin_action_log import actor_from_request, log_admin_action
from app.services.curriculum_access import (
    PUBLISHED_CATALOG_STATUSES,
    QA_STATUS_APPROVED,
    QA_STATUS_DEMO,
    QA_STATUS_LEGACY,
    QA_STATUS_PENDING,
    QA_STATUS_REJECTED,
    is_student_visible_book,
)
from app.services.ingestion_checks import detect_visual_or_math_qa_reasons

QaQueueScope = Literal["pending", "ready_to_approve", "rejected", "approved", "all"]
BookQaDecisionAction = Literal["approve", "reject", "unpull"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _status_str(val: Any) -> str:
    return val.value if hasattr(val, "value") else str(val)


def _reviewer_user_id(request: Request | None) -> str | None:
    identity = getattr(request.state, "admin_identity", None) if request is not None else None
    if isinstance(identity, dict) and identity.get("kind") == "user_session":
        uid = identity.get("user_id")
        return str(uid) if uid else None
    return None


async def get_book_page_counts(session: AsyncSession, book_id: int) -> dict[str, int]:
    rows = (
        await session.execute(
            select(BookPage.status, func.count())
            .where(BookPage.book_id == book_id)
            .group_by(BookPage.status)
        )
    ).all()
    return {_status_str(status): int(count) for status, count in rows}


def is_qa_ready_to_approve(book_status: Any, page_counts: dict[str, int]) -> bool:
    """True when the book is not actively ingesting/failed, has >=1 done page, and 0 non-done pages."""
    status_val = _status_str(book_status)
    if status_val in (BookStatus.ingesting.value, BookStatus.failed.value):
        return False
    done_count = int(page_counts.get(PageStatus.done.value, 0))
    if done_count <= 0:
        return False
    non_done = sum(
        int(cnt) for key, cnt in page_counts.items() if key != PageStatus.done.value and int(cnt) > 0
    )
    return non_done == 0


def ensure_all_pages_done_for_publish(page_counts: dict[str, int]) -> None:
    """Raise HTTP 409 unless every page of the edition is `done` and at least one page exists."""
    non_done = {
        status: int(count)
        for status, count in page_counts.items()
        if status != PageStatus.done.value and int(count) > 0
    }
    if not int(page_counts.get(PageStatus.done.value, 0)) or non_done:
        summary = (
            ", ".join(f"{status}: {count}" for status, count in sorted(page_counts.items()))
            or "بدون صفحه"
        )
        raise HTTPException(
            status_code=409,
            detail=(
                "کتاب فقط پس از بررسی انسانی همهٔ صفحات قابل انتشار است. "
                f"وضعیت صفحات: {summary}."
            ),
        )


def book_qa_summary_fields(
    book: Book,
    page_counts: dict[str, int],
    *,
    visual_pages_count: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "catalog_status": book.catalog_status,
        "approved_at": _iso(book.approved_at),
        "qa_reviewed_by": getattr(book, "qa_reviewed_by", None),
        "qa_note": getattr(book, "qa_note", None),
        "is_published": is_student_visible_book(book),
        "qa_ready_to_approve": is_qa_ready_to_approve(book.status, page_counts),
    }
    if visual_pages_count is not None:
        payload["visual_pages_count"] = visual_pages_count
    return payload


def serialize_decision(row: IngestionReviewDecision) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "pdf_page_index": row.pdf_page_index,
        "decision": row.decision,
        "previous_status": row.previous_status,
        "new_status": row.new_status,
        "previous_catalog_status": row.previous_catalog_status,
        "new_catalog_status": row.new_catalog_status,
        "note": row.note,
        "reviewer_actor": row.reviewer_actor,
        "reviewer_user_id": row.reviewer_user_id,
        "pages_done_count": row.pages_done_count,
        "pages_needs_review_count": row.pages_needs_review_count,
        "pages_failed_count": row.pages_failed_count,
        "created_at": _iso(row.created_at),
    }


def _record_decision(
    session: AsyncSession,
    *,
    book_id: int,
    request: Request | None,
    decision: str,
    previous_status: str | None,
    new_status: str | None,
    previous_catalog_status: str | None,
    new_catalog_status: str | None,
    page_counts: dict[str, int],
    pdf_page_index: int | None = None,
    note: str | None = None,
) -> IngestionReviewDecision:
    row = IngestionReviewDecision(
        book_id=book_id,
        pdf_page_index=pdf_page_index,
        decision=decision,
        previous_status=previous_status,
        new_status=new_status,
        previous_catalog_status=previous_catalog_status,
        new_catalog_status=new_catalog_status,
        note=note.strip() if note and note.strip() else None,
        reviewer_actor=actor_from_request(request),
        reviewer_user_id=_reviewer_user_id(request),
        pages_done_count=int(page_counts.get("done", 0)),
        pages_needs_review_count=int(page_counts.get("needs_review", 0)),
        pages_failed_count=int(page_counts.get("failed", 0)),
    )
    session.add(row)
    return row


async def apply_book_qa_decision(
    session: AsyncSession,
    request: Request | None,
    *,
    book_id: int,
    decision: BookQaDecisionAction,
    note: str | None = None,
) -> dict[str, Any]:
    """Approve & publish, reject, or unpull a textbook edition with full audit trail."""
    book = await session.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")

    prev_status = _status_str(book.status)
    prev_catalog_status = book.catalog_status
    page_counts = await get_book_page_counts(session, book_id)
    cleaned_note = note.strip() if note and note.strip() else None
    actor = actor_from_request(request)

    if decision == "approve":
        if prev_status == BookStatus.ingesting.value:
            raise HTTPException(
                status_code=409,
                detail="پردازش کتاب هنوز در حال اجراست و قابل تأیید QA نیست.",
            )
        ensure_all_pages_done_for_publish(page_counts)
        book.status = BookStatus.ready
        book.catalog_status = QA_STATUS_APPROVED
        book.approved_at = _utc_now()
        book.qa_reviewed_by = actor
        book.qa_note = cleaned_note
        stored_decision = "approved"
        audit_action = "book.qa_approve"
    elif decision == "reject":
        if prev_status == BookStatus.ingesting.value:
            raise HTTPException(
                status_code=409,
                detail="برای رد QA ابتدا باید پردازش کتاب به پایان برسد یا لغو شود.",
            )
        book.status = BookStatus.created
        book.catalog_status = QA_STATUS_REJECTED
        book.approved_at = None
        book.qa_reviewed_by = actor
        book.qa_note = cleaned_note
        stored_decision = "rejected"
        audit_action = "book.qa_reject"
    elif decision == "unpull":
        book.status = BookStatus.created
        book.catalog_status = QA_STATUS_PENDING
        book.approved_at = None
        book.qa_reviewed_by = actor
        book.qa_note = cleaned_note
        stored_decision = "unpulled"
        audit_action = "book.qa_unpull"
    else:
        raise HTTPException(status_code=422, detail="تصمیم QA نامعتبر است.")

    review_row = _record_decision(
        session,
        book_id=book.id,
        request=request,
        decision=stored_decision,
        previous_status=prev_status,
        new_status=_status_str(book.status),
        previous_catalog_status=prev_catalog_status,
        new_catalog_status=book.catalog_status,
        page_counts=page_counts,
        note=cleaned_note,
    )
    await session.commit()
    await session.refresh(book)
    await session.refresh(review_row)

    await log_admin_action(
        session,
        request,
        action=audit_action,
        target=f"book:{book.id}",
        payload={
            "title": book.title,
            "decision": stored_decision,
            "previous_status": prev_status,
            "status_after": _status_str(book.status),
            "previous_catalog_status": prev_catalog_status,
            "catalog_status_after": book.catalog_status,
            "note": cleaned_note,
            "pages": page_counts,
        },
    )

    grade_obj = await session.get(Grade, book.grade_id)
    major_obj = await session.get(Major, book.major_id) if book.major_id else None
    return {
        "book": {
            "id": book.id,
            "title": book.title,
            "grade_id": book.grade_id,
            "grade_number": grade_obj.number if grade_obj else None,
            "major_id": book.major_id,
            "major_code": major_obj.code if major_obj else None,
            "total_pdf_pages": book.total_pdf_pages,
            "status": _status_str(book.status),
            "pages": page_counts,
            **book_qa_summary_fields(book, page_counts),
        },
        "decision": serialize_decision(review_row),
    }


async def record_page_qa_approval(
    session: AsyncSession,
    request: Request | None,
    *,
    book: Book,
    pdf_page_index: int,
    previous_page_status: str,
    note: str | None = None,
) -> IngestionReviewDecision:
    page_counts = await get_book_page_counts(session, book.id)
    row = _record_decision(
        session,
        book_id=book.id,
        request=request,
        decision="page_approved",
        previous_status=previous_page_status,
        new_status=PageStatus.done.value,
        previous_catalog_status=book.catalog_status,
        new_catalog_status=book.catalog_status,
        page_counts=page_counts,
        pdf_page_index=pdf_page_index,
        note=note,
    )
    await session.commit()
    await session.refresh(row)
    await log_admin_action(
        session,
        request,
        action="book.page_approve",
        target=f"book:{book.id}:page:{pdf_page_index}",
        payload={
            "book_id": book.id,
            "pdf_page_index": pdf_page_index,
            "previous_page_status": previous_page_status,
            "pages": page_counts,
        },
    )
    return row


async def flag_page_for_qa_review(
    session: AsyncSession,
    request: Request | None,
    *,
    book_id: int,
    pdf_page_index: int,
    reason: str | None = None,
    unpublish_if_ready: bool = False,
) -> dict[str, Any]:
    """Return a textbook page to `needs_review`, optionally unpublishing a live edition."""
    book = await session.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")
    page = await session.scalar(
        select(BookPage).where(
            BookPage.book_id == book_id,
            BookPage.pdf_page_index == pdf_page_index,
        )
    )
    if page is None:
        raise HTTPException(status_code=404, detail="صفحهٔ مورد نظر یافت نشد.")

    prev_page_status = _status_str(page.status)
    prev_book_status = _status_str(book.status)
    prev_catalog_status = book.catalog_status
    cleaned_reason = (reason or "").strip() or "نیازمند بازبینی مجدد انسانی (QA)"

    warnings = list(page.warnings or [])
    warning_entry = f"qa_flagged: {cleaned_reason}"
    if warning_entry not in warnings:
        warnings.append(warning_entry)
    page.status = PageStatus.needs_review
    page.warnings = warnings

    unpublished = False
    if unpublish_if_ready and book.status == BookStatus.ready:
        book.status = BookStatus.created
        book.catalog_status = QA_STATUS_PENDING
        book.approved_at = None
        book.qa_reviewed_by = actor_from_request(request)
        book.qa_note = f"بازگشت خودکار به QA به‌دلیل پرچم‌گذاری صفحه {pdf_page_index}: {cleaned_reason}"
        unpublished = True

    await session.flush()
    page_counts = await get_book_page_counts(session, book_id)
    review_row = _record_decision(
        session,
        book_id=book_id,
        request=request,
        decision="page_flagged",
        previous_status=prev_page_status,
        new_status=PageStatus.needs_review.value,
        previous_catalog_status=prev_catalog_status,
        new_catalog_status=book.catalog_status,
        page_counts=page_counts,
        pdf_page_index=pdf_page_index,
        note=cleaned_reason,
    )
    await session.commit()
    await session.refresh(review_row)

    await log_admin_action(
        session,
        request,
        action="book.page_flag",
        target=f"book:{book_id}:page:{pdf_page_index}",
        payload={
            "book_id": book_id,
            "pdf_page_index": pdf_page_index,
            "reason": cleaned_reason,
            "unpublished_book": unpublished,
            "previous_book_status": prev_book_status,
            "book_status_after": _status_str(book.status),
        },
    )
    return {
        "book_id": book_id,
        "pdf_page_index": pdf_page_index,
        "page_status": PageStatus.needs_review.value,
        "warnings": warnings,
        "book_status": _status_str(book.status),
        "catalog_status": book.catalog_status,
        "unpublished": unpublished,
        "pages": page_counts,
        "decision": serialize_decision(review_row),
    }


async def count_visual_pages_by_book(session: AsyncSession, book_ids: list[int] | None = None) -> dict[int, int]:
    """Count pages that have figures, markdown tables, or display math per book."""
    stmt = select(BookPage.book_id, BookPage.markdown_content, BookPage.visual_elements)
    if book_ids is not None:
        if not book_ids:
            return {}
        stmt = stmt.where(BookPage.book_id.in_(book_ids))
    rows = (await session.execute(stmt)).all()
    counts: dict[int, int] = {}
    for bid, md, visuals in rows:
        if not isinstance(bid, int):
            continue
        if detect_visual_or_math_qa_reasons(md if isinstance(md, str) else "", visuals):
            counts[bid] = counts.get(bid, 0) + 1
    return counts


async def list_qa_queue(
    session: AsyncSession,
    *,
    scope: QaQueueScope = "pending",
) -> dict[str, Any]:
    """Return the human QA queue with live bucket counts and latest decision per edition."""
    book_rows = (
        await session.execute(
            select(Book, Grade.number, Major.code)
            .join(Grade, Book.grade_id == Grade.id)
            .outerjoin(Major, Book.major_id == Major.id)
            .order_by(Book.id.desc())
        )
    ).all()
    page_rows = (
        await session.execute(
            select(BookPage.book_id, BookPage.status, func.count()).group_by(
                BookPage.book_id, BookPage.status
            )
        )
    ).all()
    counts_by_book: dict[int, dict[str, int]] = {}
    for bid, st, cnt in page_rows:
        counts_by_book.setdefault(bid, {})[_status_str(st)] = int(cnt)

    visual_by_book = await count_visual_pages_by_book(
        session, [book.id for book, _, _ in book_rows]
    )

    latest_decision_by_book: dict[int, IngestionReviewDecision] = {}
    dec_rows = (
        await session.scalars(
            select(IngestionReviewDecision).order_by(desc(IngestionReviewDecision.id))
        )
    ).all()
    for dec in dec_rows:
        if dec.book_id not in latest_decision_by_book:
            latest_decision_by_book[dec.book_id] = dec

    summary = {
        "total": len(book_rows),
        "pending": 0,
        "ready_to_approve": 0,
        "rejected": 0,
        "approved": 0,
        "ingesting": 0,
        "failed": 0,
    }
    items: list[dict[str, Any]] = []

    for book, grade_number, major_code in book_rows:
        pcounts = counts_by_book.get(book.id, {})
        st_val = _status_str(book.status)
        published = is_student_visible_book(book)
        ready_to_approve = (not published) and is_qa_ready_to_approve(book.status, pcounts)
        is_rejected = book.catalog_status == QA_STATUS_REJECTED
        is_pending = (
            not published
            and not is_rejected
            and st_val != BookStatus.failed.value
            and book.catalog_status in (QA_STATUS_PENDING, QA_STATUS_LEGACY)
        )
        # Books marked `ready` while still `pending_review`/`legacy_unverified` are pending QA!
        if not published and not is_rejected and st_val == BookStatus.ready.value:
            is_pending = True

        if st_val == BookStatus.ingesting.value:
            summary["ingesting"] += 1
        elif st_val == BookStatus.failed.value:
            summary["failed"] += 1
        if published:
            summary["approved"] += 1
        elif is_rejected:
            summary["rejected"] += 1
        elif is_pending:
            summary["pending"] += 1
        if ready_to_approve:
            summary["ready_to_approve"] += 1

        include = (
            scope == "all"
            or (scope == "pending" and is_pending)
            or (scope == "ready_to_approve" and ready_to_approve)
            or (scope == "rejected" and is_rejected)
            or (scope == "approved" and published)
        )
        if not include:
            continue

        last_dec = latest_decision_by_book.get(book.id)
        items.append(
            {
                "id": book.id,
                "title": book.title,
                "grade_id": book.grade_id,
                "grade_number": grade_number,
                "major_id": book.major_id,
                "major_code": major_code,
                "edition_label": book.edition_label,
                "print_year": book.print_year,
                "publisher": book.publisher,
                "total_pdf_pages": book.total_pdf_pages,
                "status": st_val,
                "pages": pcounts,
                **book_qa_summary_fields(
                    book,
                    pcounts,
                    visual_pages_count=visual_by_book.get(book.id, 0),
                ),
                "last_decision": serialize_decision(last_dec) if last_dec else None,
            }
        )

    return {
        "scope": scope,
        "policy": "human_qa_required",
        "published_catalog_statuses": sorted(PUBLISHED_CATALOG_STATUSES),
        "summary": summary,
        "items": items,
    }


async def list_book_qa_history(
    session: AsyncSession,
    *,
    book_id: int,
    limit: int = 50,
) -> dict[str, Any]:
    book = await session.get(Book, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="کتاب مورد نظر یافت نشد.")
    page_counts = await get_book_page_counts(session, book_id)
    rows = (
        await session.scalars(
            select(IngestionReviewDecision)
            .where(IngestionReviewDecision.book_id == book_id)
            .order_by(desc(IngestionReviewDecision.id))
            .limit(max(1, min(limit, 200)))
        )
    ).all()
    return {
        "book_id": book.id,
        "title": book.title,
        "status": _status_str(book.status),
        "pages": page_counts,
        **book_qa_summary_fields(book, page_counts),
        "decisions": [serialize_decision(r) for r in rows],
    }


__all__ = [
    "BookQaDecisionAction",
    "PUBLISHED_CATALOG_STATUSES",
    "QA_STATUS_APPROVED",
    "QA_STATUS_DEMO",
    "QA_STATUS_LEGACY",
    "QA_STATUS_PENDING",
    "QA_STATUS_REJECTED",
    "QaQueueScope",
    "apply_book_qa_decision",
    "book_qa_summary_fields",
    "count_visual_pages_by_book",
    "ensure_all_pages_done_for_publish",
    "flag_page_for_qa_review",
    "get_book_page_counts",
    "is_qa_ready_to_approve",
    "list_book_qa_history",
    "list_qa_queue",
    "record_page_qa_approval",
    "serialize_decision",
]
