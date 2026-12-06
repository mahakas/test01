"""Phase 3 (T3.1 & T3.4) backend tests: widget registry, batch aggregator, filtering,
layout validation/reset, admin CRUD + AdminActionLog, and Alembic migration up/down/up.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import admin as admin_api
from app.api import widgets as widgets_api
from app.core.passwords import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import Plan, TokenUsageLog, User
from app.models.capabilities import Capability
from app.models.catalog import StudentAcademicProfile
from app.models.chat import ChatSession
from app.models.curriculum import (
    AcademicYear,
    Book,
    BookStatus,
    EducationBranch,
    FieldOfStudy,
    Grade,
    Major,
)
from app.models.exam import ExamSession
from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview
from app.models.phase10 import LearningEvent
from app.models.phase5 import AdminActionLog, MasteryChapterProgress, MistakeBankItem
from app.models.phase6 import Notebook, NotebookBlock
from app.models.podcast import PodcastEpisode
from app.services.widget_service import SEED_WIDGETS, seed_widgets

BACKEND_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
async def widget_env(tmp_path):
    db_path = tmp_path / "widgets_p3.sqlite3"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    now = datetime.now(timezone.utc)
    try:
        async with factory() as s:
            plan = Plan(
                code="pro",
                name="طلایی",
                description="پلن حرفه‌ای",
                price_toman=199000,
                token_quota=50000,
                storage_quota_bytes=524288000,
                duration_days=30,
                is_active=True,
                sort_order=2,
            )
            s.add(plan)
            await s.flush()

            student = User(
                phone_number="09121112233",
                full_name="سارا محمدی",
                role="student",
                password_hash=hash_password("Pass1234!"),
                is_active=True,
                grade_level=10,
                major="riazi",
                plan_id=plan.id,
                plan_code="pro",
                plan_title="طلایی",
                tokens_total=50000,
                tokens_remaining=35000,
                tokens_used_total=15000,
                plan_expires_at=now + timedelta(days=12),
            )
            trial_student = User(
                phone_number="09121112244",
                full_name="امیر رضایی",
                role="student",
                password_hash=hash_password("Pass1234!"),
                is_active=True,
                plan_code="trial",
                plan_title="آزمایشی",
                tokens_total=5000,
                tokens_remaining=5000,
            )
            guardian = User(
                phone_number="09121112255",
                full_name="ولی تست",
                role="guardian",
                password_hash=hash_password("Pass1234!"),
                is_active=True,
            )
            s.add_all([student, trial_student, guardian])
            await s.flush()

            grade = Grade(number=10, title="پایهٔ دهم", has_major=True, is_active=True)
            major = Major(code="riazi", title="ریاضی و فیزیک")
            branch = EducationBranch(code="nazari", title="نظری", min_grade=10, max_grade=12, sort_order=1, is_active=True)
            year = AcademicYear(
                code="1405-1406",
                title="۱۴۰۵-۱۴۰۶",
                start_date=date(2026, 9, 23),
                end_date=date(2027, 6, 21),
                is_active=True,
            )
            s.add_all([grade, major, branch, year])
            await s.flush()

            field = FieldOfStudy(branch_id=branch.id, code="riazi", title="ریاضی و فیزیک", sort_order=1, is_active=True)
            s.add(field)
            await s.flush()

            s.add(
                StudentAcademicProfile(
                    user_id=student.id,
                    grade_id=grade.id,
                    branch_id=branch.id,
                    field_of_study_id=field.id,
                    academic_year_id=year.id,
                )
            )

            book_ready = Book(
                title="فیزیک ۱",
                grade_id=grade.id,
                major_id=major.id,
                academic_year_id=year.id,
                pdf_file_path="/tmp/phys1.pdf",
                total_pdf_pages=128,
                status=BookStatus.ready,
                catalog_status="approved",
            )
            book_draft = Book(
                title="کتاب در حال پردازش",
                grade_id=grade.id,
                major_id=major.id,
                pdf_file_path="/tmp/draft.pdf",
                total_pdf_pages=50,
                status=BookStatus.ingesting,
            )
            s.add_all([book_ready, book_draft])
            await s.flush()

            chat = ChatSession(
                user_id=student.id,
                book_id=book_ready.id,
                grade_number=10,
                major_code="riazi",
                mode="tutor",
                title="کار و انرژی",
                messages=[],
            )
            exam_done = ExamSession(
                user_id=student.id,
                book_id=book_ready.id,
                grade_number=10,
                major_code="riazi",
                title="آزمون فصل ۱",
                exam_type="final",
                time_limit_seconds=600,
                status="submitted",
                questions=[],
                submitted_answers={},
                report_card={"score": 16},
                expires_at=now + timedelta(hours=1),
                submitted_at=now - timedelta(hours=2),
            )
            s.add_all([chat, exam_done])
            await s.flush()

            s.add(
                MasteryChapterProgress(
                    user_id=student.id,
                    book_id=book_ready.id,
                    chapter_number=1,
                    exam_correct=8,
                    exam_total=10,
                    flash_correct=4,
                    flash_total=5,
                    solve_correct=0,
                    solve_total=0,
                )
            )

            deck = FlashcardDeck(user_id=student.id, title="دسته فیزیک فصل ۱", book_id=book_ready.id)
            s.add(deck)
            await s.flush()
            c1 = Flashcard(deck_id=deck.id, front_md="قانون دوم نیوتن؟", back_md="F=ma")
            c2 = Flashcard(deck_id=deck.id, front_md="واحد کار؟", back_md="ژول")
            c3 = Flashcard(deck_id=deck.id, front_md="واحد توان؟", back_md="وات")
            s.add_all([c1, c2, c3])
            await s.flush()
            # c1: unreviewed (due), c2: overdue (due), c3: future mastered (not due)
            s.add_all(
                [
                    FlashcardReview(
                        card_id=c2.id,
                        user_id=student.id,
                        ease_factor=2.5,
                        interval_days=1,
                        repetitions=1,
                        next_review_at=now - timedelta(hours=3),
                        last_rating=3,
                        review_count=1,
                        reviewed_at=now - timedelta(days=1),
                    ),
                    FlashcardReview(
                        card_id=c3.id,
                        user_id=student.id,
                        ease_factor=2.6,
                        interval_days=25,
                        repetitions=4,
                        next_review_at=now + timedelta(days=20),
                        last_rating=4,
                        review_count=4,
                        reviewed_at=now - timedelta(days=5),
                    ),
                ]
            )

            s.add_all(
                [
                    MistakeBankItem(
                        user_id=student.id,
                        exam_id=exam_done.id,
                        question_id="q1",
                        book_id=book_ready.id,
                        chapter_number=1,
                        chapter_title="فیزیک و اندازه‌گیری",
                        topic_tag="تبدیل یکا",
                        error_tag="calculation",
                        prompt="سوال ۱",
                        choices_json=["a", "b", "c", "d"],
                        correct_option="a",
                        student_answer="b",
                        explanation="توضیح",
                        status="open",
                    ),
                    MistakeBankItem(
                        user_id=student.id,
                        exam_id=exam_done.id,
                        question_id="q2",
                        book_id=book_ready.id,
                        chapter_number=1,
                        chapter_title="فیزیک و اندازه‌گیری",
                        topic_tag="چگالی",
                        error_tag="concept",
                        prompt="سوال ۲",
                        choices_json=["a", "b", "c", "d"],
                        correct_option="c",
                        student_answer="c",
                        explanation="توضیح",
                        status="mastered",
                    ),
                ]
            )

            nb = Notebook(user_id=student.id, title="جزوه فیزیک ۱", book_id=book_ready.id)
            s.add(nb)
            await s.flush()
            s.add_all(
                [
                    NotebookBlock(notebook_id=nb.id, position=0, block_type="note", content="نکته ۱"),
                    NotebookBlock(notebook_id=nb.id, position=1, block_type="note", content="نکته ۲"),
                ]
            )

            s.add(
                TokenUsageLog(
                    user_id=student.id,
                    action="tutor",
                    prompt_tokens=100,
                    completion_tokens=200,
                    total_tokens=300,
                    created_at=now,
                )
            )

            s.add(
                PodcastEpisode(
                    user_id=student.id,
                    book_id=book_ready.id,
                    title="اپیزود کار و انرژی",
                    status="ready",
                    duration_seconds=310.0,
                )
            )

            # 3-day consecutive streak: today, yesterday, 2 days ago
            for delta in (0, 1, 2):
                ts = now - timedelta(days=delta)
                s.add(
                    LearningEvent(
                        event_id=f"ev-{delta}",
                        user_id=student.id,
                        event_type="chat_turn",
                        occurred_at=ts,
                        source="tutor",
                        source_reference=f"chat:{chat.id}",
                        idempotency_key=f"idem-p3-{delta}",
                    )
                )

            await s.commit()

        yield factory, student, trial_student, guardian
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_seed_widgets_is_idempotent(widget_env):
    factory, _, _, _ = widget_env
    async with factory() as s:
        await seed_widgets(s)
        await s.commit()
        await seed_widgets(s)
        await s.commit()
        from app.models.widgets import WidgetDefinition

        rows = list((await s.scalars(select(WidgetDefinition))).all())
        assert len(rows) == len(SEED_WIDGETS) == 11


@pytest.mark.asyncio
async def test_dashboard_widgets_aggregates_all_11_widgets_real_data(widget_env):
    factory, student, _, _ = widget_env

    async def override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[widgets_api.require_student] = lambda: student
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/v1/dashboard/widgets")
            assert res.status_code == 200, res.text
            body = res.json()
            assert body["role"] == "student"
            assert body["plan_code"] == "pro"
            assert body["customized"] is False
            widgets = {w["key"]: w for w in body["widgets"]}
            assert len(widgets) == 11

            # 1) Identity
            assert widgets["academic_identity"]["data"]["grade_number"] == 10
            assert widgets["academic_identity"]["data"]["field_code"] == "riazi"
            assert widgets["academic_identity"]["data"]["academic_year_title"] == "۱۴۰۵-۱۴۰۶"
            # 2) Continue
            assert widgets["continue_learning"]["data"]["target"]["kind"] == "chat"
            assert widgets["continue_learning"]["data"]["target"]["title"] == "کار و انرژی"
            # 3) Today
            assert widgets["today_plan"]["data"]["due_flashcards"] == 2
            assert widgets["today_plan"]["data"]["unresolved_mistakes"] == 1
            assert widgets["today_plan"]["data"]["active_exams"] == 0
            # 4) My books (only ready book, never processing draft!)
            assert widgets["my_books"]["data"]["count"] == 1
            assert widgets["my_books"]["data"]["items"][0]["title"] == "فیزیک ۱"
            # 5) Mastery (12 / 15 = 80.0%)
            assert widgets["mastery_summary"]["data"]["overall_pct"] == 80.0
            assert widgets["mastery_summary"]["data"]["chapters_tracked"] == 1
            # 6) Due flashcards (c1 unreviewed + c2 overdue = 2; c3 mastered = 1)
            assert widgets["due_flashcards"]["data"]["due_count"] == 2
            assert widgets["due_flashcards"]["data"]["total_cards"] == 3
            assert widgets["due_flashcards"]["data"]["mastered_cards"] == 1
            # 7) Recent exams (16 / 20 = 80.0%)
            assert widgets["recent_exams"]["data"]["submitted_count"] == 1
            assert widgets["recent_exams"]["data"]["avg_readiness_pct"] == 80.0
            # 8) Mistakes (1 open, 1 mastered -> 1 unresolved)
            assert widgets["unresolved_mistakes"]["data"]["unresolved_count"] == 1
            assert widgets["unresolved_mistakes"]["data"]["mastered_count"] == 1
            # 9) Notebook (1 notebook, 2 blocks)
            assert widgets["saved_notebook"]["data"]["notebook_count"] == 1
            assert widgets["saved_notebook"]["data"]["items"][0]["block_count"] == 2
            # 10) Plan quota
            assert widgets["plan_quota"]["data"]["tokens_remaining"] == 35000
            assert widgets["plan_quota"]["data"]["tokens_used_today"] == 300
            assert widgets["plan_quota"]["data"]["remaining_pct"] == 70.0
            # 11) Smart suggestions + real 3-day streak + ready podcast
            ss = widgets["smart_suggestions"]["data"]
            assert ss["streak"]["current_days"] == 3
            assert ss["streak"]["active_today"] is True
            assert ss["podcast_enabled"] is True
            assert len(ss["recent_podcasts"]) == 1
            assert len(ss["suggestions"]) >= 2
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(widgets_api.require_student, None)


@pytest.mark.asyncio
async def test_filtering_capability_role_plan_and_layout_validation_and_admin_audit(widget_env, monkeypatch):
    factory, student, trial_student, _ = widget_env

    async def override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    monkeypatch.setattr(
        widgets_api,
        "actor_for_request",
        lambda _req, _sess: _async_return(SimpleNamespace(role="super_admin", user_id="adm-1", label="admin:adm-1")),
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Unauthenticated user & admin blocked
            assert (await client.get("/api/v1/dashboard/widgets")).status_code == 401
            assert (await client.get("/api/v1/admin/widgets")).status_code in {401, 403}
            assert (await client.put("/api/v1/admin/widgets/my_books", json={"is_enabled": False})).status_code in {401, 403}

            # Admin restricts `saved_notebook` to `pro` plan, disables `my_books`, and fetches preview
            app.dependency_overrides[admin_api.require_admin] = lambda: None
            adm_list = await client.get("/api/v1/admin/widgets?preview_role=student&preview_plan=trial")
            assert adm_list.status_code == 200
            assert len(adm_list.json()["widgets"]) == 11
            assert len(adm_list.json()["preview"]) == 11

            upd1 = await client.put(
                "/api/v1/admin/widgets/my_books",
                json={"is_enabled": False},
            )
            assert upd1.status_code == 200
            assert upd1.json()["widget"]["is_enabled"] is False

            upd2 = await client.put(
                "/api/v1/admin/widgets/saved_notebook",
                json={"allowed_plans": ["pro"], "default_order": 5},
            )
            assert upd2.status_code == 200
            assert upd2.json()["widget"]["allowed_plans"] == ["pro"]

            upd3 = await client.put(
                "/api/v1/admin/widgets/mastery_summary",
                json={"allowed_roles": ["teacher"]},
            )
            assert upd3.status_code == 200

            # Role override for student on today_plan -> pinned
            upd4 = await client.put(
                "/api/v1/admin/widgets/today_plan",
                json={
                    "role_override": {
                        "role_code": "student",
                        "is_enabled": True,
                        "is_pinned": True,
                        "column_index": 1,
                        "sort_order": 15,
                    }
                },
            )
            assert upd4.status_code == 200

            # Disable `flashcards` and `audio_podcast` capabilities -> auto-hide reflected immediately
            async with factory() as s:
                fc_cap = await s.get(Capability, "flashcards")
                pod_cap = await s.get(Capability, "audio_podcast")
                assert fc_cap is not None and pod_cap is not None
                fc_cap.is_enabled = False
                pod_cap.is_enabled = False
                await s.commit()

            # Verify trial student sees neither disabled my_books, nor pro-only saved_notebook,
            # nor teacher-only mastery_summary, nor disabled-capability due_flashcards
            app.dependency_overrides[widgets_api.require_student] = lambda: trial_student
            t_res = await client.get("/api/v1/dashboard/widgets")
            assert t_res.status_code == 200
            t_keys = {w["key"] for w in t_res.json()["widgets"]}
            assert "my_books" not in t_keys
            assert "saved_notebook" not in t_keys
            assert "mastery_summary" not in t_keys
            assert "due_flashcards" not in t_keys
            # Podcast disabled -> smart_suggestions reports podcast_enabled=False and empty podcasts
            ss = next(w for w in t_res.json()["widgets"] if w["key"] == "smart_suggestions")
            assert ss["data"]["podcast_enabled"] is False
            assert ss["data"]["recent_podcasts"] == []

            # Reject saving disallowed widget in user layout -> 422
            bad_layout = await client.put(
                "/api/v1/dashboard/layout",
                json={"items": [{"key": "saved_notebook", "visible": True, "column": 1, "order": 10}]},
            )
            assert bad_layout.status_code == 422

            # Reject hiding a pinned widget (academic_identity is globally pinned, today_plan is role-pinned) -> 422
            bad_pin = await client.put(
                "/api/v1/dashboard/layout",
                json={"items": [{"key": "academic_identity", "visible": False, "column": 1, "order": 10}]},
            )
            assert bad_pin.status_code == 422

            bad_role_pin = await client.put(
                "/api/v1/dashboard/layout",
                json={"items": [{"key": "today_plan", "visible": False, "column": 1, "order": 15}]},
            )
            assert bad_role_pin.status_code == 422

            # Pro student CAN see saved_notebook and save valid custom layout + reset
            app.dependency_overrides[widgets_api.require_student] = lambda: student
            p_res = await client.get("/api/v1/dashboard/widgets")
            assert "saved_notebook" in {w["key"] for w in p_res.json()["widgets"]}

            saved = await client.put(
                "/api/v1/dashboard/layout",
                json={
                    "items": [
                        {"key": "plan_quota", "visible": True, "column": 3, "order": 1},
                        {"key": "recent_exams", "visible": False, "column": 2, "order": 99},
                    ]
                },
            )
            assert saved.status_code == 200
            s_body = saved.json()
            assert s_body["customized"] is True
            assert "recent_exams" in s_body["hidden_keys"]
            assert s_body["widgets"][0]["key"] == "plan_quota"

            reset = await client.post("/api/v1/dashboard/layout/reset")
            assert reset.status_code == 200
            r_body = reset.json()
            assert r_body["customized"] is False
            assert r_body["hidden_keys"] == []

            # Verify AdminActionLog entries were recorded
            async with factory() as s:
                logs = list(
                    (
                        await s.scalars(
                            select(AdminActionLog).where(AdminActionLog.action == "widget.update")
                        )
                    ).all()
                )
                assert len(logs) == 4
                assert {l.target for l in logs} == {
                    "my_books",
                    "saved_notebook",
                    "mastery_summary",
                    "today_plan",
                }
                assert all(l.actor == "admin:adm-1" for l in logs)
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(widgets_api.require_student, None)
        app.dependency_overrides.pop(admin_api.require_admin, None)


async def _async_return(value):
    return value


def test_alembic_a8b9c0d1e2f3_creates_and_drops_widget_tables(tmp_path):
    db_file = tmp_path / "alembic_p3.sqlite3"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_file}",
    }
    alembic_bin = str(Path(sys.executable).parent / "alembic")
    up = subprocess.run(
        [alembic_bin, "upgrade", "head"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert up.returncode == 0, up.stderr + up.stdout

    sync_eng = create_engine(f"sqlite:///{db_file}")
    try:
        tables = set(inspect(sync_eng).get_table_names())
        assert {"widget_definitions", "role_default_widget_configs", "user_dashboard_layouts"} <= tables
    finally:
        sync_eng.dispose()

    down = subprocess.run(
        [alembic_bin, "downgrade", "f7a8b9c0d1e2"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr + down.stdout

    sync_eng2 = create_engine(f"sqlite:///{db_file}")
    try:
        tables2 = set(inspect(sync_eng2).get_table_names())
        assert not ({"widget_definitions", "role_default_widget_configs", "user_dashboard_layouts"} & tables2)
    finally:
        sync_eng2.dispose()

    reup = subprocess.run(
        [alembic_bin, "upgrade", "head"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert reup.returncode == 0, reup.stderr + reup.stdout


@pytest.mark.asyncio
async def test_fresh_user_has_no_fabricated_metrics_and_bounded_queries(widget_env):
    from sqlalchemy import event

    factory, student, trial_student, guardian = widget_env
    # Count queries on the real sync engine backing factory for the richly populated student
    sync_engine = factory.kw["bind"].sync_engine
    sql_count = 0

    def _count(_conn, _cursor, _stmt, _params, _ctx, _execmany):
        nonlocal sql_count
        sql_count += 1

    async def override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[widgets_api.require_student] = lambda: trial_student
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get("/api/v1/dashboard/widgets")
            assert res.status_code == 200
            widgets = {w["key"]: w for w in res.json()["widgets"]}
            assert widgets["continue_learning"]["data"]["target"] is None
            assert widgets["mastery_summary"]["data"]["overall_pct"] is None
            assert widgets["recent_exams"]["data"]["avg_readiness_pct"] is None
            assert widgets["due_flashcards"]["data"]["due_count"] == 0
            assert widgets["unresolved_mistakes"]["data"]["unresolved_count"] == 0
            assert widgets["smart_suggestions"]["data"]["streak"]["current_days"] == 0
            assert widgets["smart_suggestions"]["data"]["suggestions"] == []

            # Second call with warm seed: bounded batch queries (zero N+1)
            app.dependency_overrides[widgets_api.require_student] = lambda: student
            sql_count = 0
            event.listen(sync_engine, "before_cursor_execute", _count)
            try:
                res2 = await client.get("/api/v1/dashboard/widgets")
            finally:
                event.remove(sync_engine, "before_cursor_execute", _count)
            assert res2.status_code == 200
            assert sql_count <= 24, f"Expected batched queries without N+1, got {sql_count}"

            # Real `require_student` rejects guardian with 403
            app.dependency_overrides.pop(widgets_api.require_student, None)
            from app.api import dependencies as deps_mod

            orig_resolve = deps_mod._resolve_user_from_request

            async def _as_guardian(_req, _sess):
                return guardian

            deps_mod._resolve_user_from_request = _as_guardian
            try:
                g_res = await client.get("/api/v1/dashboard/widgets")
                assert g_res.status_code == 403
            finally:
                deps_mod._resolve_user_from_request = orig_resolve
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(widgets_api.require_student, None)

