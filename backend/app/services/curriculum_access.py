"""Student-facing access policy for the textbook catalogue (fail-closed Human QA gate).

Policy decision #2 (supersedes the legacy auto-publish hotfix):
Ingestion pipelines MUST leave processed books unpublished (`status=created`,
`catalog_status="pending_review"`). A textbook edition becomes student-visible
(catalogue lists, tutor RAG, exams, flashcards, living book, podcasts, dashboard
widgets, vector indexing) ONLY when:

1. `book.status == BookStatus.ready`, AND
2. `book.catalog_status in ("approved", "demo")`.

All grade/branch/field/subject curriculum filters, `BookCurriculumLink` mappings,
and per-page `PageStatus.done` guards remain strictly enforced alongside this gate.
"""

from __future__ import annotations

from sqlalchemy import and_
from sqlalchemy.sql.elements import ColumnElement

from app.models.curriculum import Book, BookStatus

QA_STATUS_PENDING = "pending_review"
QA_STATUS_APPROVED = "approved"
QA_STATUS_REJECTED = "rejected"
QA_STATUS_LEGACY = "legacy_unverified"
QA_STATUS_DEMO = "demo"

PUBLISHED_CATALOG_STATUSES: frozenset[str] = frozenset({QA_STATUS_APPROVED, QA_STATUS_DEMO})


def is_student_visible_book(book: Book | None) -> bool:
    """Return True iff the edition passed both processing (`ready`) and human QA approval."""
    if book is None:
        return False
    status_val = book.status.value if hasattr(book.status, "value") else str(book.status)
    if status_val != BookStatus.ready.value:
        return False
    catalog_status = getattr(book, "catalog_status", None)
    return catalog_status in PUBLISHED_CATALOG_STATUSES


def student_visible_book_clause() -> ColumnElement[bool]:
    """Reusable SQLAlchemy predicate enforcing both `ready` status and QA approval."""
    return and_(
        Book.status == BookStatus.ready,
        Book.catalog_status.in_(tuple(sorted(PUBLISHED_CATALOG_STATUSES))),
    )
