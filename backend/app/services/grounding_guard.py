"""Shared text-to-book grounding guard for every textbook-bound capability call.

Runs inside `capability_runtime` after a call that is scoped to one book. It checks
the citations that will be shown to the student against the database truth:

* the book exists and is `ready`;
* each citation names that same `book_id` (no cross-book references);
* each `pdf_page_index` exists in that book **and** has status `done`
  (`needs_review`/`failed` pages are never acceptable evidence);
* the citation's `printed_page_number` equals the stored printed page;
* duplicate citations of the same (book, page) are reported and the returned
  `deduped_citations` list carries exactly one entry per page.

Enforcement policy (Phase 09): the guard itself never raises — it returns
`{checked, ok, issues, deduped_citations}` and flags `ai_audit_logs`. Callers
decide what to do: in **strict book-grounded mode** (Phase 09) the caller must
NOT deliver an answer when non-duplicate issues exist; outside strict mode the
answer keeps the legacy flag-only behaviour. `validate_answer_citations_strict`
additionally verifies that page numbers the model *wrote into the answer text*
refer only to delivered citations, so a fabricated «صفحهٔ ۹۹» can never ship.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.curriculum import Book, BookPage, BookStatus, PageStatus

logger = logging.getLogger(__name__)

FLAG_REASON = "grounding_mismatch"
MAX_REPORTED_ISSUES = 20
# Honest refusal used by strict callers when grounding fails; shown instead of a guess.
STRICT_REFUSAL_DETAIL = (
    "برای پاسخ دقیق به این سؤال، منبع معتبر و تأییدشده‌ای در کتاب انتخاب‌شده پیدا نکردم."
)

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
# «صفحهٔ ۳۰»، «صفحه چاپی 30»، «صفحه PDF: 8» — printed and PDF page references.
_PAGE_REF_RE = re.compile(r"صفحهٔ?\s*(?:چاپی|PDF)\s*:?\s*([0-9]{1,4})|صفحهٔ?\s+([0-9]{1,4})")


async def check_textbook_grounding(
    session: AsyncSession | None,
    *,
    capability_key: str,
    feature_key: str,
    book_id: int | None,
    citations: list[dict[str, Any]] | None,
    user_id: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Return `{checked, ok, issues, deduped_citations}`; flags `ai_audit_logs` on issues."""
    if book_id is None or session is None:
        return {"checked": False, "ok": True, "issues": [], "deduped_citations": list(citations or [])}
    issues: list[dict[str, Any]] = []
    deduped: list[dict[str, Any]] = []
    seen_pages: set[tuple[Any, Any]] = set()
    try:
        book = await session.get(Book, book_id)
        if book is None:
            issues.append({"code": "book_missing", "book_id": book_id})
        elif book.status != BookStatus.ready:
            issues.append({"code": "book_not_ready", "book_id": book_id})
        else:
            from app.services.curriculum_access import is_student_visible_book

            if not is_student_visible_book(book):
                issues.append({"code": "book_not_qa_approved", "book_id": book_id})

        pages: dict[int, BookPage] = {}
        if book is not None:
            rows = (
                await session.scalars(select(BookPage).where(BookPage.book_id == book_id))
            ).all()
            pages = {row.pdf_page_index: row for row in rows}

        for index, citation in enumerate(citations or []):
            if not isinstance(citation, dict):
                issues.append({"code": "malformed", "index": index})
                continue
            identity = (citation.get("book_id"), citation.get("pdf_page_index"))
            if identity in seen_pages:
                # The duplicate citation itself is rejected; one entry per page survives.
                issues.append(
                    {"code": "duplicate_citation", "index": index, "pdf_page_index": citation.get("pdf_page_index")}
                )
                continue
            seen_pages.add(identity)
            deduped.append(citation)
            if citation.get("book_id") != book_id:
                issues.append(
                    {"code": "cross_book", "index": index, "book_id": citation.get("book_id")}
                )
                continue
            page = pages.get(citation.get("pdf_page_index"))
            if page is None:
                issues.append(
                    {"code": "page_missing", "index": index, "pdf_page_index": citation.get("pdf_page_index")}
                )
                continue
            if page.status != PageStatus.done:
                issues.append(
                    {
                        "code": "page_not_done",
                        "index": index,
                        "pdf_page_index": page.pdf_page_index,
                        "status": str(page.status),
                    }
                )
                continue
            if citation.get("printed_page_number") != page.printed_page_number:
                issues.append(
                    {
                        "code": "printed_page_mismatch",
                        "index": index,
                        "pdf_page_index": page.pdf_page_index,
                        "claimed": citation.get("printed_page_number"),
                        "stored": page.printed_page_number,
                    }
                )
    except Exception:  # noqa: BLE001 - the guard must never break an answer
        logger.exception("grounding_guard.check_failed capability=%s", capability_key)
        return {"checked": False, "ok": True, "issues": [], "deduped_citations": list(citations or []), "error": "check_failed"}

    result = {
        "checked": True,
        "ok": not issues,
        "issues": issues[:MAX_REPORTED_ISSUES],
        "deduped_citations": deduped,
    }
    if issues:
        await _flag(
            capability_key=capability_key,
            feature_key=feature_key,
            book_id=book_id,
            user_id=user_id,
            session_id=session_id,
            citations_checked=len(citations or []),
            issues=result["issues"],
        )
    return result


def validate_answer_citations_strict(
    answer: str,
    citations: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Verify every page number written into the answer text refers to a delivered citation.

    Normalizes Persian digits. A reference to a page that is not among the delivered
    sources (neither its printed number nor its PDF index) is a fabricated citation.
    """
    normalized = (answer or "").translate(_PERSIAN_DIGITS)
    refs: set[int] = set()
    for printed_ref, pdf_ref in _PAGE_REF_RE.findall(normalized):
        value = printed_ref or pdf_ref
        if value:
            try:
                refs.add(int(value))
            except ValueError:  # pragma: no cover - regex guarantees digits
                continue
    known: set[int] = set()
    for citation in citations or []:
        for key in ("printed_page_number", "pdf_page_index"):
            value = citation.get(key) if isinstance(citation, dict) else None
            if isinstance(value, int):
                known.add(value)
    invalid = sorted(refs - known)
    return {"ok": not invalid, "invalid_page_refs": invalid, "checked_refs": len(refs)}


async def _flag(
    *,
    capability_key: str,
    feature_key: str,
    book_id: int,
    user_id: str | None,
    session_id: str | None,
    citations_checked: int,
    issues: list[dict[str, Any]],
) -> None:
    from app.services.ai_gateway import STATUS_FLAGGED, record_decision_audit

    try:
        await record_decision_audit(
            feature_key=feature_key,
            user_id=user_id,
            session_id=session_id,
            request_text=f"grounding check: capability={capability_key} book_id={book_id}",
            decision={
                "guard": "textbook_grounding",
                "capability_key": capability_key,
                "book_id": book_id,
                "citations_checked": citations_checked,
                "issues": issues,
            },
            flag_reason=FLAG_REASON,
            status=STATUS_FLAGGED,
        )
    except Exception:  # noqa: BLE001
        logger.exception("grounding_guard.flag_failed capability=%s", capability_key)
