"""End-to-end tests for the Human QA Textbook Publishing Gate (Policy decision #2).

Verifies:
1. Reversible Alembic migration `b9c0d1e2f3a4` (up -> down -> up).
2. Visual/math/table QA detector flags figures, tables, and display KaTeX.
3. Structured upload with display math/table starts unpublished (`created` + `pending_review`)
   with `needs_review` pages, hidden from students/RAG/widgets.
4. Attempting to approve with `needs_review` pages returns HTTP 409 Conflict.
5. Page approval (`PUT /pages/{idx}`) records `page_approved` in `ingestion_review_decisions`
   and unblocks book approval (`POST /qa-decision` `approve`), which publishes the edition,
   records `approved_at`, `qa_reviewed_by`, `qa_note`, `ingestion_review_decisions`, and
   `admin_action_logs`.
6. Flagging an approved page (`POST /pages/{idx}/flag` with `unpublish_if_ready=True`)
   returns both page (`needs_review`) and book (`created` + `pending_review`) out of student view.
7. Reject (`reject`) and unpull (`unpull`) transitions, QA queue filtering (`GET /books/qa-queue`),
   history endpoint (`GET /books/{id}/qa-history`), overview `books_pending_qa`, and `require_admin`.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import require_student
from app.core.config import get_settings
from app.db.base import Base
from app.db.seed import seed_curriculum_taxonomy, seed_grades, seed_majors, seed_plans
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.models.curriculum import (
    Book,
    BookPage,
    BookStatus,
    Grade,
    IngestionReviewDecision,
    PageStatus,
)
from app.models.phase5 import AdminActionLog
from app.services.curriculum_access import is_student_visible_book
from app.services.ingestion_checks import detect_visual_or_math_qa_reasons
from app.services.retrieval_service import index_book

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}


def test_detect_visual_or_math_qa_reasons_flags_figures_tables_and_display_math():
    assert detect_visual_or_math_qa_reasons("متن ساده با فرمول خطی $E=mc^2$.", []) == []

    reasons_vis = detect_visual_or_math_qa_reasons("توضیح شکل ۱", [{"type": "diagram", "label": "شکل ۱"}])
    assert len(reasons_vis) == 1 and "visual_qa_required" in reasons_vis[0]

    table_md = "| کمیت | یکا |\n| --- | --- |\n| نیرو | نیوتن |"
    reasons_tbl = detect_visual_or_math_qa_reasons(table_md, [])
    assert any("جدول" in r for r in reasons_tbl)

    math_md = "رابطهٔ اصلی:\n$$F = m \\cdot a$$"
    reasons_math = detect_visual_or_math_qa_reasons(math_md, [])
    assert any("فرمول" in r for r in reasons_math)


def test_alembic_b9c0d1e2f3a4_up_down_up(tmp_path, monkeypatch):
    import sqlite3

    db_file = tmp_path / "qa_mig.sqlite3"
    url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)

    def _inspect_sqlite() -> tuple[set[str], set[str]]:
        conn = sqlite3.connect(db_file)
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            book_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(books)").fetchall()
            }
            return tables, book_cols
        finally:
            conn.close()

    try:
        command.upgrade(cfg, "a8b9c0d1e2f3")
        command.upgrade(cfg, "b9c0d1e2f3a4")
        tables, book_cols = _inspect_sqlite()
        assert "ingestion_review_decisions" in tables
        assert {"qa_reviewed_by", "qa_note"}.issubset(book_cols)

        command.downgrade(cfg, "a8b9c0d1e2f3")
        tables, book_cols = _inspect_sqlite()
        assert "ingestion_review_decisions" not in tables
        assert "qa_reviewed_by" not in book_cols
        assert "qa_note" not in book_cols

        command.upgrade(cfg, "b9c0d1e2f3a4")
        tables, _ = _inspect_sqlite()
        assert "ingestion_review_decisions" in tables
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_human_qa_full_lifecycle_upload_review_approve_flag_reject_unpull(tmp_path, monkeypatch):
    db_file = tmp_path / "qa_lifecycle.sqlite3"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        student = User(
            id="qa-student-1",
            phone_number="09128880001",
            full_name="دانش‌آموز تست QA",
            role="student",
            grade_level=12,
            tokens_remaining=50_000,
            is_active=True,
        )
        session.add(student)
        await session.commit()

    async def override_session():
        async with factory() as session:
            yield session

    async def override_student():
        async with factory() as session:
            return await session.get(User, "qa-student-1")

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_student] = override_student
    monkeypatch.setattr("app.db.session.async_session_factory", factory)
    monkeypatch.setattr("app.api.admin.async_session_factory", factory)
    monkeypatch.setattr("app.api.admin.UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr("app.services.ingestion_service.STORAGE_DIR", tmp_path / "storage")
    monkeypatch.setattr("app.services.retrieval_service.async_session_factory", factory)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 0. Unauthenticated callers cannot access QA queue or decisions
            assert (await client.get("/api/v1/admin/books/qa-queue")).status_code == 401
            assert (
                await client.post("/api/v1/admin/books/1/qa-decision", json={"decision": "approve"})
            ).status_code == 401

            # 1. Upload markdown containing display math (flagged automatically for visual QA)
            md_content = (
                "<!-- page: 1 -->\n# فصل ۱: دینامیک\n\n"
                "قانون دوم نیوتن:\n$$\\vec{F} = m \\vec{a}$$\n"
            ).encode("utf-8")
            up = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                data={
                    "grade_number": "12",
                    "major_code": "math_physics",
                    "book_title": "فیزیک دینامیک QA",
                },
                files={"file": ("dynamics.md", md_content, "text/markdown")},
            )
            assert up.status_code == 200, up.text
            up_body = up.json()
            book_id = up_body["book_id"]
            assert up_body["status"] == "created"
            assert up_body["catalog_status"] == "pending_review"
            assert up_body["requires_qa"] is True
            assert up_body["pages"].get("needs_review") == 1

            # 2. Hidden from students, dashboard widgets, and vector indexing
            cur_list = await client.get(
                "/api/v1/curriculum/books",
                params={"grade_number": "12", "major_code": "math_physics"},
            )
            assert cur_list.status_code == 200
            assert book_id not in {b["id"] for b in cur_list.json()}

            dash = await client.get("/api/v1/dashboard/widgets")
            assert dash.status_code == 200
            my_books_widget = next(w for w in dash.json()["widgets"] if w["key"] == "my_books")
            assert book_id not in {b["id"] for b in my_books_widget["data"]["items"]}

            with pytest.raises(ValueError, match="approved ready textbook"):
                await index_book(book_id)

            # 3. Appears in QA queue as pending (NOT ready_to_approve yet)
            q_pending = await client.get("/api/v1/admin/books/qa-queue?scope=pending", headers=ADMIN_HEADERS)
            assert q_pending.status_code == 200, q_pending.text
            q_data = q_pending.json()
            assert q_data["summary"]["pending"] >= 1
            entry = next(it for it in q_data["items"] if it["id"] == book_id)
            assert entry["qa_ready_to_approve"] is False
            assert entry["visual_pages_count"] == 1

            # 4. Approving before reviewing page fails with 409 Conflict
            blocked = await client.post(
                f"/api/v1/admin/books/{book_id}/qa-decision",
                headers=ADMIN_HEADERS,
                json={"decision": "approve", "note": "تلاش زودهنگام"},
            )
            assert blocked.status_code == 409
            assert "needs_review: 1" in blocked.json()["detail"]

            # 5. Human reviewer verifies & saves the flagged page
            fix = await client.put(
                f"/api/v1/admin/books/{book_id}/pages/1",
                headers=ADMIN_HEADERS,
                json={"markdown_content": "قانون دوم نیوتن:\n$$\\vec{F} = m \\vec{a}$$"},
            )
            assert fix.status_code == 200, fix.text

            # Now appears in ready_to_approve queue
            q_ready = await client.get(
                "/api/v1/admin/books/qa-queue?scope=ready_to_approve", headers=ADMIN_HEADERS
            )
            assert book_id in {it["id"] for it in q_ready.json()["items"]}

            # 6. Human reviewer approves & publishes the textbook
            approved = await client.post(
                f"/api/v1/admin/books/{book_id}/qa-decision",
                headers=ADMIN_HEADERS,
                json={"decision": "approve", "note": "فرمول‌ها با نسخه چاپی بررسی شد"},
            )
            assert approved.status_code == 200, approved.text
            app_book = approved.json()["book"]
            assert app_book["status"] == "ready"
            assert app_book["catalog_status"] == "approved"
            assert app_book["is_published"] is True
            assert app_book["approved_at"] is not None
            assert app_book["qa_note"] == "فرمول‌ها با نسخه چاپی بررسی شد"

            # Visible to students now
            cur_after = await client.get(
                "/api/v1/curriculum/books",
                params={"grade_number": "12", "major_code": "math_physics"},
            )
            assert book_id in {b["id"] for b in cur_after.json()}

            # 7. Flagging an approved page with unpublish_if_ready pulls the book back into QA
            flagged = await client.post(
                f"/api/v1/admin/books/{book_id}/pages/1/flag",
                headers=ADMIN_HEADERS,
                json={"reason": "خطای تایپی در بردار نیرو", "unpublish_if_ready": True},
            )
            assert flagged.status_code == 200, flagged.text
            assert flagged.json()["page_status"] == "needs_review"
            assert flagged.json()["unpublished"] is True
            assert flagged.json()["book_status"] == "created"
            assert flagged.json()["catalog_status"] == "pending_review"

            cur_flagged = await client.get(
                "/api/v1/curriculum/books",
                params={"grade_number": "12", "major_code": "math_physics"},
            )
            assert book_id not in {b["id"] for b in cur_flagged.json()}

            # 8. Reject book -> lands in rejected bucket
            rej = await client.post(
                f"/api/v1/admin/books/{book_id}/qa-decision",
                headers=ADMIN_HEADERS,
                json={"decision": "reject", "note": "نیازمند اسکن باکیفیت‌تر"},
            )
            assert rej.status_code == 200
            assert rej.json()["book"]["catalog_status"] == "rejected"
            assert rej.json()["book"]["is_published"] is False

            q_rej = await client.get("/api/v1/admin/books/qa-queue?scope=rejected", headers=ADMIN_HEADERS)
            assert book_id in {it["id"] for it in q_rej.json()["items"]}

            # 9. Re-approve page & book, then unpull back to pending_review
            assert (
                await client.put(
                    f"/api/v1/admin/books/{book_id}/pages/1",
                    headers=ADMIN_HEADERS,
                    json={"markdown_content": "متن نهایی تاییدشده"},
                )
            ).status_code == 200
            assert (
                await client.post(
                    f"/api/v1/admin/books/{book_id}/qa-decision",
                    headers=ADMIN_HEADERS,
                    json={"decision": "approve"},
                )
            ).status_code == 200
            unpull = await client.post(
                f"/api/v1/admin/books/{book_id}/qa-decision",
                headers=ADMIN_HEADERS,
                json={"decision": "unpull", "note": "بروزرسانی چاپ جدید"},
            )
            assert unpull.status_code == 200
            assert unpull.json()["book"]["status"] == "created"
            assert unpull.json()["book"]["catalog_status"] == "pending_review"

            # 10. History endpoint & AdminActionLog reflect full immutable trail
            hist = await client.get(f"/api/v1/admin/books/{book_id}/qa-history", headers=ADMIN_HEADERS)
            assert hist.status_code == 200
            decisions = [d["decision"] for d in hist.json()["decisions"]]
            assert decisions == [
                "unpulled",
                "approved",
                "page_approved",
                "rejected",
                "page_flagged",
                "approved",
                "page_approved",
            ]

            ov = await client.get("/api/v1/admin/overview", headers=ADMIN_HEADERS)
            assert ov.status_code == 200
            assert ov.json()["counts"]["books_pending_qa"] >= 1

        async with factory() as session:
            db_book = await session.get(Book, book_id)
            assert not is_student_visible_book(db_book)
            audit_actions = list(
                (
                    await session.scalars(
                        select(AdminActionLog.action).where(
                            AdminActionLog.action.like("book.%")
                        )
                    )
                ).all()
            )
            assert {"book.page_approve", "book.qa_approve", "book.page_flag", "book.qa_reject", "book.qa_unpull"}.issubset(
                set(audit_actions)
            )
            row_count = len(
                (
                    await session.scalars(
                        select(IngestionReviewDecision).where(
                            IngestionReviewDecision.book_id == book_id
                        )
                    )
                ).all()
            )
            assert row_count == 7
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(require_student, None)
        await engine.dispose()
