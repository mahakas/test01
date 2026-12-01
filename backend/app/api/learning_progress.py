"""Phase 13 student API — Personal Curriculum Evidence Coverage (read-only).

Routes (ADR §9, adapted to the repository's established prefix pattern like
``/api/v1/learning-analytics``):

- ``GET /api/v1/learning-progress/books/{book_id}`` — Book Evidence Overview
- ``GET /api/v1/learning-progress/books/{book_id}/chapters/{chapter_id}`` —
  Chapter Evidence Overview (paginated objectives)

Ownership: ``user_id`` always comes from the authenticated session
(``require_student``) — the API never accepts a user id from the client and
only the caller's own evidence rows are ever readable. Catalog structure is
public; evidence is private. No new roles or permissions.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_student
from app.db.session import get_session
from app.models.auth import User
from app.services import learning_progress_service as lps

router = APIRouter(prefix="/api/v1/learning-progress", tags=["learning-progress"])


@router.get("/books/{book_id}")
async def book_evidence_overview(
    book_id: int,
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Evidence coverage over the book's real curriculum structure."""
    return await lps.book_evidence_overview(session, user_id=current_user.id, book_id=book_id)


@router.get("/books/{book_id}/chapters/{chapter_id}")
async def chapter_evidence_overview(
    book_id: int,
    chapter_id: int,
    limit: int = Query(lps.DEFAULT_OBJECTIVES_LIMIT, ge=1, le=lps.MAX_OBJECTIVES_LIMIT),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Evidence status for every objective of one chapter (paginated)."""
    return await lps.chapter_evidence_overview(
        session,
        user_id=current_user.id,
        book_id=book_id,
        chapter_id=chapter_id,
        limit=limit,
        offset=offset,
    )
