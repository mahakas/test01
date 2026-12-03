"""`GET /api/v1/curriculum/books/{id}/chapters` — the real chapter index.

The Living Book picker needs to know which chapters a book actually has. These
tests pin the two rules that matter: the list is derived from processed pages
only (no fabricated range) and an unknown book is a 404 rather than an empty
list that looks like "no chapters".
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.curriculum import list_book_chapters
from app.models.curriculum import PageStatus


class FakeSession:
    def __init__(self, book, rows):
        self.book = book
        self.rows = rows
        self.statements = []

    async def get(self, model, key):  # noqa: ANN001 - mirrors AsyncSession.get
        return self.book

    async def execute(self, statement):  # noqa: ANN001 - mirrors AsyncSession.execute
        self.statements.append(statement)
        rows = self.rows
        return SimpleNamespace(all=lambda: rows)


@pytest.mark.asyncio
async def test_chapters_are_distinct_and_ordered_from_processed_pages():
    book = SimpleNamespace(id=7, status="ready")
    session = FakeSession(
        book,
        [
            (1, "عددهای صحیح"),
            (2, "کسری‌ها"),
            (5, None),
        ],
    )

    response = await list_book_chapters(7, session, only_ready=True)

    assert response == [
        {"chapter_number": 1, "chapter_title": "عددهای صحیح"},
        {"chapter_number": 2, "chapter_title": "کسری‌ها"},
        # A chapter without a title falls back to its number instead of an empty cell.
        {"chapter_number": 5, "chapter_title": "فصل 5"},
    ]


@pytest.mark.asyncio
async def test_one_row_per_chapter_even_when_page_titles_disagree():
    """A stray page with a different title must not list the chapter twice.

    Grouping by (chapter_number, chapter_title) would return two rows for chapter 3
    and the picker would render two identical options with duplicate React keys.
    """
    book = SimpleNamespace(id=7, status="ready")
    session = FakeSession(book, [(3, "عددهای صحیح")])

    await list_book_chapters(7, session, only_ready=True)

    sql = str(session.statements[-1])
    assert "GROUP BY book_pages.chapter_number" in sql
    # The title is picked inside the aggregate, so the group key is the chapter alone.
    assert "min(book_pages.chapter_title)" in sql


@pytest.mark.asyncio
async def test_unknown_book_is_not_found():
    session = FakeSession(None, [])
    with pytest.raises(HTTPException) as error:
        await list_book_chapters(404, session, only_ready=True)
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_only_ready_flag_is_carried_into_the_query():
    book = SimpleNamespace(id=7, status="ready")
    session = FakeSession(book, [(1, "فصل یک")])

    await list_book_chapters(7, session, only_ready=True)
    ready = session.statements[-1]
    assert "book_pages.status" in str(ready)
    # The bound value is the enum, not a string: assert on the compiled parameter.
    assert PageStatus.done in ready.compile().params.values()

    await list_book_chapters(7, session, only_ready=False)
    assert "book_pages.status" not in str(session.statements[-1])