"""Seed a QA/preview SQLite database for visual QA (CI) and local previews.

Uses the product's real seed paths (``seed_database`` + the official 1405–1406
catalog seed), then adds deterministic QA fixture accounts (documented test
fixtures — not production data):

* student  ``09120000002`` / ``QaVisualPass1``
* one ready book (grade 6) with two verified-text pages (id 1 → ``/app/study/1``)

The admin account is provisioned by the app itself from the ``ADMIN_PASSWORD``
environment variable on startup (same recipe as the load-test server).

Usage:
    DATABASE_URL=sqlite+aiosqlite:////tmp/qa_preview.sqlite3 \
    LLM_BASE_URL=http://127.0.0.1:9 LLM_API_KEY=qa \
    VISION_MODEL_A=a VISION_MODEL_B=b VISION_MODEL_PRIMARY=a \
    SECRET_KEY=qa-preview-secret-key-32-chars-minimum \
    .venv/bin/python scripts/seed_preview_db.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

# Allow `python scripts/seed_preview_db.py` from any cwd (sys.path bootstrap).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main() -> None:
    from app.core.passwords import hash_password
    from app.db.base import Base
    from app.db.catalog_seed import seed_education_catalog_1405_1406
    from app.db.seed import seed_database
    from app.db.session import async_session_factory, engine
    from app.models.auth import User
    from app.models.curriculum import Book, BookPage, BookStatus, Grade, PageStatus
    from app.services.ingestion_service import page_image_path
    from sqlalchemy import select, update

    import app.models  # noqa: F401  (register mappers)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await seed_database()

    async with async_session_factory() as session:
        await seed_education_catalog_1405_1406(session)

        expires = datetime.now(timezone.utc) + timedelta(days=30)
        student = await session.scalar(select(User).where(User.phone_number == "09120000002"))
        if student is None:
            session.add(
                User(
                    phone_number="09120000002",
                    role="student",
                    is_active=True,
                    full_name="دانش‌آموز آزمون",
                    password_hash=hash_password("QaVisualPass1"),
                    tokens_total=1_000_000,
                    tokens_remaining=1_000_000,
                    plan_expires_at=expires,
                )
            )
            await session.flush()
        else:
            await session.execute(
                update(User)
                .where(User.phone_number == "09120000002")
                .values(
                    password_hash=hash_password("QaVisualPass1"),
                    tokens_total=1_000_000,
                    tokens_remaining=1_000_000,
                    plan_expires_at=expires,
                    is_active=True,
                )
            )

        # Visual-QA role accounts (teacher + guardian) for the parent/teacher
        # screenshot sweeps. Idempotent like the student account above.
        for phone, role, name, password in (
            ("09120000003", "teacher", "معلم آزمون", "QaTeacherPass1"),
            ("09120000004", "guardian", "والد آزمون", "QaGuardianPass1"),
        ):
            existing = await session.scalar(select(User).where(User.phone_number == phone))
            if existing is None:
                session.add(
                    User(
                        phone_number=phone,
                        role=role,
                        is_active=True,
                        full_name=name,
                        password_hash=hash_password(password),
                        tokens_total=1_000_000,
                        tokens_remaining=1_000_000,
                        plan_expires_at=expires,
                    )
                )
                await session.flush()
            else:
                await session.execute(
                    update(User)
                    .where(User.phone_number == phone)
                    .values(
                        password_hash=hash_password(password),
                        tokens_total=1_000_000,
                        tokens_remaining=1_000_000,
                        plan_expires_at=expires,
                        is_active=True,
                    )
                )

        grade6 = await session.scalar(select(Grade).where(Grade.number == 6))
        assert grade6 is not None, "seed_database must provide grades"
        book = await session.scalar(select(Book).where(Book.pdf_file_path == "qa-preview-book.pdf"))
        if book is None:
            book = Book(
                title="کتاب آزمون بصری (پایهٔ ششم)",
                grade_id=grade6.id,
                pdf_file_path="qa-preview-book.pdf",
                total_pdf_pages=2,
                status=BookStatus.ready,
                catalog_status="approved",
            )
            session.add(book)
            await session.flush()
            session.add(
                BookPage(
                    book_id=book.id,
                    pdf_page_index=1,
                    printed_page_number=1,
                    chapter_number=1,
                    chapter_title="فصل اول",
                    markdown_content="# فصل اول\n\nمتن آزمایشی برای راستی‌آزمایی بصری.",
                    page_image_path="qa-p1.png",
                    status=PageStatus.done,
                )
            )
            session.add(
                BookPage(
                    book_id=book.id,
                    pdf_page_index=2,
                    printed_page_number=2,
                    chapter_number=1,
                    chapter_title="فصل اول",
                    markdown_content="ادامهٔ متن آزمایشی.",
                    page_image_path="qa-p2.png",
                    status=PageStatus.done,
                )
            )
        # The admin page-image endpoint serves the exact persisted path. Keep
        # visual-QA fixtures self-contained instead of pointing at absent files.
        qa_png = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082"
        )
        for page_index in (1, 2):
            image_path = page_image_path(book.id, page_index)
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(qa_png)
            page = await session.scalar(
                select(BookPage).where(
                    BookPage.book_id == book.id,
                    BookPage.pdf_page_index == page_index,
                )
            )
            if page is not None:
                page.page_image_path = str(image_path)

        await session.commit()
        print(f"SEED OK — book id={book.id} (use /app/study/{book.id})")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
