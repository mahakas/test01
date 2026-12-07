"""Phase 12 (T12.1–T12.3) integration tests: Parent School CMS, progress tracking, access control & Parent Advisor safety guard."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import admin as admin_api
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.agents import AgentExecutionTrace
from app.models.auth import User, UserSession
from app.models import AdminActionLog
from app.models.parent_school import (
    ParentSchoolCourse,
    ParentSchoolLesson,
    ParentSchoolProgress,
)
from app.models.roles_hub import ParentStudentLink
from app.services import auth_billing_service
from app.services.agent_runtime import SEED_AGENTS

ADMIN_HEADERS = {
    "X-Admin-Username": "admin",
    "X-Admin-Password": "123",
}


@pytest_asyncio.fixture()
async def p12_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase12.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:8000/v1")
    get_settings.cache_clear()

    engine = create_async_engine(db_url, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    orig_admin_factory = admin_api.async_session_factory
    admin_api.async_session_factory = factory
    if hasattr(admin_api, "_reset_rate_limiter_for_tests"):
        admin_api._reset_rate_limiter_for_tests()

    async def _override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session

    async def _make_user(
        *,
        phone: str,
        role: str = "guardian",
        name: str = "والد آزمایشی",
        plan_code: str = "gift",
        grade_level: int | None = None,
    ) -> tuple[User, dict[str, str]]:
        now = datetime.now(timezone.utc)
        async with factory() as s:
            user = User(
                phone_number=phone,
                full_name=name,
                role=role,
                plan_code=plan_code,
                plan_title=plan_code,
                grade_level=grade_level,
                tokens_total=50_000,
                tokens_remaining=50_000,
                plan_expires_at=now + timedelta(days=30),
                is_active=True,
            )
            s.add(user)
            await s.flush()
            nonce = secrets.token_hex(12)
            token = auth_billing_service.create_user_session_token(user.id, nonce=nonce)
            s.add(
                UserSession(
                    user_id=user.id,
                    token_nonce=nonce,
                    expires_at=now + timedelta(days=7),
                )
            )
            await s.commit()
            await s.refresh(user)
            return user, {"Authorization": f"Bearer {token}"}

    try:
        yield {"engine": engine, "factory": factory, "make_user": _make_user}
    finally:
        app.dependency_overrides.pop(get_session, None)
        admin_api.async_session_factory = orig_admin_factory
        get_settings.cache_clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_admin_cms_crud_publish_validation_and_audit(p12_env):
    factory = p12_env["factory"]
    make_user = p12_env["make_user"]
    _, guardian_headers = await make_user(phone="09120001201", role="guardian", plan_code="basic")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated admin call must be rejected
        r_unauth = await client.get("/api/v1/admin/parent-school/overview")
        assert r_unauth.status_code in {401, 403}

        # Reject unsafe javascript: cover URL
        r_bad_url = await client.post(
            "/api/v1/admin/parent-school/courses",
            headers=ADMIN_HEADERS,
            json={
                "slug": "bad-url-course",
                "title_fa": "دوره نامعتبر",
                "cover_image_url": "javascript:alert(1)",
            },
        )
        assert r_bad_url.status_code == 400

        # Reject invalid grade range
        r_bad_grade = await client.post(
            "/api/v1/admin/parent-school/courses",
            headers=ADMIN_HEADERS,
            json={
                "slug": "bad-grade-course",
                "title_fa": "بازه پایه اشتباه",
                "min_grade": 10,
                "max_grade": 6,
            },
        )
        assert r_bad_grade.status_code == 400

        # Create draft course
        r_create = await client.post(
            "/api/v1/admin/parent-school/courses",
            headers=ADMIN_HEADERS,
            json={
                "slug": "digital-balance-home",
                "title_fa": "مدیریت زمان نمایشگر در خانه",
                "subtitle_fa": "قوانین توافقی گوشی و تبلت برای نوجوانان",
                "description_md": "راهنمای عملی برای کاهش درگیری بر سر موبایل.",
                "category": "digital_wellbeing",
                "age_group": "middle_school",
                "min_grade": 7,
                "max_grade": 9,
                "estimated_minutes": 18,
                "difficulty": "beginner",
                "status": "draft",
                "author_name": "دکتر سارا کریمی",
            },
        )
        assert r_create.status_code == 201, r_create.text
        course = r_create.json()["course"]
        cid = course["id"]
        assert course["status"] == "draft"
        assert course["published_at"] is None

        # Duplicate slug -> 409
        r_dup = await client.post(
            "/api/v1/admin/parent-school/courses",
            headers=ADMIN_HEADERS,
            json={"slug": "digital-balance-home", "title_fa": "تکراری"},
        )
        assert r_dup.status_code == 409

        # Draft course must NOT appear to guardians (auto_seed=false)
        r_g_list = await client.get(
            "/api/v1/parent/school/courses?auto_seed=false",
            headers=guardian_headers,
        )
        assert r_g_list.status_code == 200
        assert r_g_list.json()["total"] == 0
        r_g_draft = await client.get(
            f"/api/v1/parent/school/courses/{cid}",
            headers=guardian_headers,
        )
        assert r_g_draft.status_code == 404

        # Add 2 lessons (checklist + quiz)
        r_l1 = await client.post(
            f"/api/v1/admin/parent-school/courses/{cid}/lessons",
            headers=ADMIN_HEADERS,
            json={
                "title_fa": "ساخت منطقهٔ بدون گوشی",
                "content_type": "video",
                "media_url": "https://cdn.example.ir/videos/screen-time.mp4",
                "media_kind": "video",
                "attachment_url": "/app/planner",
                "attachment_title_fa": "فایل کاربرگ توافقنامه",
                "body_md": "توافق جمعی خانواده بسیار مؤثرتر از ممنوعیت یک‌طرفه است.",
                "checklist": [
                    {"id": "k1", "text": "میز شام بدون گوشی است."},
                    {"id": "k2", "text": "گوشی ۳۰ دقیقه قبل خواب کنار گذاشته می‌شود."},
                ],
                "duration_minutes": 8,
                "sort_order": 1,
                "is_preview": True,
            },
        )
        assert r_l1.status_code == 201, r_l1.text
        l1_id = r_l1.json()["lesson"]["id"]

        r_l2 = await client.post(
            f"/api/v1/admin/parent-school/courses/{cid}/lessons",
            headers=ADMIN_HEADERS,
            json={
                "title_fa": "آزمون کوتاه توافق دیجیتال",
                "content_type": "quiz",
                "body_md": "به سؤال زیر پاسخ دهید.",
                "quiz": [
                    {
                        "id": "q1",
                        "prompt": "بهترین روش وضع قانون موبایل چیست؟",
                        "options": ["گرفتن ناگهانی گوشی", "توافق مشترک با الگوسازی والدین"],
                        "correct_index": 1,
                        "explanation_fa": "الگوسازی والدین پایبندی نوجوان را چند برابر می‌کند.",
                    }
                ],
                "duration_minutes": 10,
                "sort_order": 2,
            },
        )
        assert r_l2.status_code == 201
        l2_id = r_l2.json()["lesson"]["id"]

        # Reject unsafe lesson media URL
        r_bad_media = await client.patch(
            f"/api/v1/admin/parent-school/lessons/{l1_id}",
            headers=ADMIN_HEADERS,
            json={"media_url": "data:text/html,<script>alert(1)</script>"},
        )
        assert r_bad_media.status_code == 400

        # Admin detail exposes quiz answer keys
        r_admin_detail = await client.get(
            f"/api/v1/admin/parent-school/courses/{cid}",
            headers=ADMIN_HEADERS,
        )
        assert r_admin_detail.status_code == 200
        quiz_admin = r_admin_detail.json()["lessons"][1]["quiz"][0]
        assert quiz_admin["correct_index"] == 1

        # Update & publish course
        r_pub = await client.patch(
            f"/api/v1/admin/parent-school/courses/{cid}",
            headers=ADMIN_HEADERS,
            json={"status": "published", "is_featured": True},
        )
        assert r_pub.status_code == 200
        assert r_pub.json()["course"]["status"] == "published"
        assert r_pub.json()["course"]["published_at"] is not None

        # Guardian detail hides quiz answer keys
        r_g_detail = await client.get(
            f"/api/v1/parent/school/courses/{cid}",
            headers=guardian_headers,
        )
        assert r_g_detail.status_code == 200
        g_quiz = r_g_detail.json()["lessons"][1]["quiz"][0]
        assert "correct_index" not in g_quiz
        assert "explanation_fa" not in g_quiz

        # Delete lesson 2 & update lesson 1
        r_patch_l1 = await client.patch(
            f"/api/v1/admin/parent-school/lessons/{l1_id}",
            headers=ADMIN_HEADERS,
            json={"title_fa": "ساخت منطقهٔ بدون موبایل (ویرایش‌شده)"},
        )
        assert r_patch_l1.status_code == 200
        assert "ویرایش‌شده" in r_patch_l1.json()["lesson"]["title_fa"]

        r_del_l2 = await client.delete(
            f"/api/v1/admin/parent-school/lessons/{l2_id}",
            headers=ADMIN_HEADERS,
        )
        assert r_del_l2.status_code == 200

        # Overview reflects persisted counts
        r_ov = await client.get(
            "/api/v1/admin/parent-school/overview",
            headers=ADMIN_HEADERS,
        )
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov["courses_total"] == 1
        assert ov["courses_published"] == 1
        assert ov["lessons_total"] == 1

        # Delete course cascades lessons
        r_del_c = await client.delete(
            f"/api/v1/admin/parent-school/courses/{cid}",
            headers=ADMIN_HEADERS,
        )
        assert r_del_c.status_code == 200

        async with factory() as s:
            assert int(await s.scalar(select(func.count(ParentSchoolCourse.id))) or 0) == 0
            assert int(await s.scalar(select(func.count(ParentSchoolLesson.id))) or 0) == 0
            audit_cnt = int(
                await s.scalar(
                    select(func.count(AdminActionLog.id)).where(
                        AdminActionLog.action.like("parent_school.%")
                    )
                )
                or 0
            )
            assert audit_cnt >= 6


@pytest.mark.asyncio
async def test_guardian_completes_seeded_course_with_real_progress_and_quiz(p12_env):
    """Roadmap acceptance criterion: publish sample course from admin & complete it as guardian."""
    factory = p12_env["factory"]
    make_user = p12_env["make_user"]
    guardian, g_headers = await make_user(phone="09120001202", role="guardian", plan_code="gift")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Admin seeds samples idempotently
        r_seed1 = await client.post(
            "/api/v1/admin/parent-school/seed-samples",
            headers=ADMIN_HEADERS,
        )
        assert r_seed1.status_code == 200
        assert r_seed1.json()["created_courses"] == 2
        assert r_seed1.json()["created_lessons"] == 5

        r_seed2 = await client.post(
            "/api/v1/admin/parent-school/seed-samples",
            headers=ADMIN_HEADERS,
        )
        assert r_seed2.status_code == 200
        assert r_seed2.json()["created_courses"] == 0

        # Guardian lists published courses
        r_list = await client.get("/api/v1/parent/school/courses", headers=g_headers)
        assert r_list.status_code == 200
        items = r_list.json()["items"]
        assert len(items) == 2
        exam_course = next(c for c in items if c["slug"] == "exam-calm-support")
        assert exam_course["has_access"] is True
        assert exam_course["lesson_count"] == 3
        assert exam_course["progress_pct"] == 0.0

        r_detail = await client.get(
            f"/api/v1/parent/school/courses/{exam_course['id']}",
            headers=g_headers,
        )
        assert r_detail.status_code == 200
        lessons = r_detail.json()["lessons"]
        assert len(lessons) == 3

        # Lesson 1: save checklist (ignores unknown item id) + reflection + time + complete
        r_p1 = await client.put(
            f"/api/v1/parent/school/lessons/{lessons[0]['id']}/progress",
            headers=g_headers,
            json={
                "status": "completed",
                "checked_items": ["c1", "c2", "c3", "unknown-id"],
                "time_spent_delta_seconds": 360,
                "reflection_note": "امشب قبل از خواب بدون صحبت درباره نمره گفتگو کردیم.",
            },
        )
        assert r_p1.status_code == 200
        p1 = r_p1.json()
        assert p1["lesson"]["progress"]["checked_items"] == ["c1", "c2", "c3"]
        assert p1["lesson"]["progress"]["status"] == "completed"
        assert p1["lesson"]["progress"]["time_spent_seconds"] == 360
        assert p1["course_progress"]["completed_lessons"] == 1
        assert p1["course_progress"]["progress_pct"] == 33.3
        assert p1["course_progress"]["is_completed"] is False

        # Lesson 2: complete
        r_p2 = await client.put(
            f"/api/v1/parent/school/lessons/{lessons[1]['id']}/progress",
            headers=g_headers,
            json={
                "status": "completed",
                "checked_items": ["c1"],
                "time_spent_delta_seconds": 240,
            },
        )
        assert r_p2.status_code == 200
        assert r_p2.json()["course_progress"]["completed_lessons"] == 2

        # Lesson 3 (quiz): first attempt fails (50% < 60%) -> stays in_progress
        r_q_fail = await client.post(
            f"/api/v1/parent/school/lessons/{lessons[2]['id']}/quiz",
            headers=g_headers,
            json={"answers": {"q1": 1, "q2": 0}},
        )
        assert r_q_fail.status_code == 200
        qf = r_q_fail.json()
        assert qf["score_pct"] == 50.0
        assert qf["passed"] is False
        assert qf["status"] == "in_progress"
        assert qf["attempts"] == 1

        # Second attempt passes (100%) -> auto-completes lesson 3
        r_q_pass = await client.post(
            f"/api/v1/parent/school/lessons/{lessons[2]['id']}/quiz",
            headers=g_headers,
            json={"answers": {"q1": 1, "q2": 1}},
        )
        assert r_q_pass.status_code == 200
        qp = r_q_pass.json()
        assert qp["score_pct"] == 100.0
        assert qp["passed"] is True
        assert qp["status"] == "completed"
        assert qp["attempts"] == 2
        assert len(qp["feedback"]) == 2
        assert qp["feedback"][0]["is_correct"] is True

        # Progress summary confirms real completed course in DB
        r_sum = await client.get("/api/v1/parent/school/progress/summary", headers=g_headers)
        assert r_sum.status_code == 200
        summ = r_sum.json()
        assert summ["courses_completed"] == 1
        assert summ["lessons_completed"] == 3
        assert summ["total_study_minutes"] == 10.0
        assert summ["avg_quiz_score_pct"] == 100.0
        assert summ["completed_courses"][0]["course_id"] == exam_course["id"]

        # Admin overview reflects active learner & completed lessons
        r_ov = await client.get("/api/v1/admin/parent-school/overview", headers=ADMIN_HEADERS)
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov["active_learners"] == 1
        assert ov["completed_lessons_total"] == 3
        assert ov["avg_quiz_score_pct"] == 100.0

        async with factory() as s:
            rows = list(
                (
                    await s.scalars(
                        select(ParentSchoolProgress).where(
                            ParentSchoolProgress.user_id == guardian.id
                        )
                    )
                ).all()
            )
            assert len(rows) == 3
            assert all(r.status == "completed" and r.completed_at is not None for r in rows)


@pytest.mark.asyncio
async def test_role_and_plan_access_control_including_legacy_aliases_and_preview(p12_env):
    factory = p12_env["factory"]
    make_user = p12_env["make_user"]

    student, s_headers = await make_user(
        phone="09120001210", role="student", plan_code="premium", grade_level=10
    )
    _, t_headers = await make_user(phone="09120001211", role="teacher", plan_code="premium")
    g_basic, gb_headers = await make_user(phone="09120001212", role="guardian", plan_code="basic")
    g_legacy_pro, gp_headers = await make_user(phone="09120001213", role="guardian", plan_code="pro")
    _, g_admin_headers = await make_user(phone="09120001214", role="admin", plan_code="gift")

    # Link student (grade 10) to basic guardian to test child grade recommendation
    async with factory() as s:
        s.add(
            ParentStudentLink(
                guardian_id=g_basic.id,
                student_id=student.id,
                status="active",
                relationship_label="پدر",
            )
        )
        await s.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated -> 401
        assert (await client.get("/api/v1/parent/school/courses")).status_code == 401

        # Student & teacher -> 403
        assert (await client.get("/api/v1/parent/school/courses", headers=s_headers)).status_code == 403
        assert (await client.get("/api/v1/parent/school/progress/summary", headers=s_headers)).status_code == 403
        assert (
            await client.post(
                "/api/v1/parent/school/advisor/ask",
                headers=s_headers,
                json={"question": "چطور درس بخوانم؟"},
            )
        ).status_code == 403
        assert (await client.get("/api/v1/parent/school/courses", headers=t_headers)).status_code == 403

        # Basic guardian triggers auto-seed & sees recommendation for grade-10 child
        r_basic = await client.get("/api/v1/parent/school/courses", headers=gb_headers)
        assert r_basic.status_code == 200
        courses = r_basic.json()["items"]
        assert len(courses) == 2
        high_c = next(c for c in courses if c["slug"] == "exam-calm-support")
        pro_c = next(c for c in courses if c["slug"] == "independent-study-habits")
        assert high_c["recommended_for_child"] is True
        assert pro_c["recommended_for_child"] is False
        assert pro_c["has_access"] is False
        assert pro_c["access_reason_fa"] is not None

        # Course detail for locked course hides body of non-preview lesson, keeps preview lesson open
        r_det = await client.get(f"/api/v1/parent/school/courses/{pro_c['id']}", headers=gb_headers)
        assert r_det.status_code == 200
        preview_ls, locked_ls = r_det.json()["lessons"]
        assert preview_ls["is_preview"] is True
        assert preview_ls["locked"] is False
        assert len(preview_ls["body_md"]) > 10
        assert locked_ls["is_preview"] is False
        assert locked_ls["locked"] is True
        assert locked_ls["body_md"] == ""
        assert locked_ls["checklist"] == []

        # Basic guardian CAN open preview lesson, CANNOT open or update locked lesson
        assert (
            await client.get(f"/api/v1/parent/school/lessons/{preview_ls['id']}", headers=gb_headers)
        ).status_code == 200
        assert (
            await client.get(f"/api/v1/parent/school/lessons/{locked_ls['id']}", headers=gb_headers)
        ).status_code == 403
        assert (
            await client.put(
                f"/api/v1/parent/school/lessons/{locked_ls['id']}/progress",
                headers=gb_headers,
                json={"status": "completed"},
            )
        ).status_code == 403

        # Legacy alias `pro` maps to `professional` via plan_matches_allowed_list (verbatim plan_code preserved)
        r_pro = await client.get(f"/api/v1/parent/school/lessons/{locked_ls['id']}", headers=gp_headers)
        assert r_pro.status_code == 200
        assert len(r_pro.json()["lesson"]["body_md"]) > 10
        async with factory() as s:
            fresh_pro = await s.get(User, g_legacy_pro.id)
            assert fresh_pro is not None and fresh_pro.plan_code == "pro"

        # Admin role bypasses plan gating
        r_adm = await client.get(f"/api/v1/parent/school/lessons/{locked_ls['id']}", headers=g_admin_headers)
        assert r_adm.status_code == 200

        # Filters work cleanly
        r_filt = await client.get(
            "/api/v1/parent/school/courses?category=exam_anxiety&grade=11",
            headers=gb_headers,
        )
        assert r_filt.status_code == 200
        assert [c["slug"] for c in r_filt.json()["items"]] == ["exam-calm-support"]


@pytest.mark.asyncio
async def test_parent_advisor_safety_guard_idor_and_agent_trace(p12_env):
    assert len(SEED_AGENTS) == 8  # Phase 4 invariant preserved

    factory = p12_env["factory"]
    make_user = p12_env["make_user"]
    guardian, g_headers = await make_user(phone="09120001220", role="guardian", plan_code="professional")
    linked_child, _ = await make_user(
        phone="09120001221", role="student", name="آرمان رضایی", grade_level=9
    )
    stranger_child, _ = await make_user(
        phone="09120001222", role="student", name="دانش‌آموز دیگر", grade_level=9
    )

    async with factory() as s:
        s.add(
            ParentStudentLink(
                guardian_id=guardian.id,
                student_id=linked_child.id,
                status="active",
                relationship_label="مادر",
            )
        )
        await s.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Crisis intervention: bypasses LLM and returns Iran emergency hotlines
        r_crisis = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={"question": "فرزندم امروز درباره خودکشی و آسیب به خود حرف زد خیلی ترسیدم"},
        )
        assert r_crisis.status_code == 200, r_crisis.text
        c_data = r_crisis.json()
        assert c_data["safety_flag"] == "crisis_referral"
        assert c_data["safety_severity"] == "critical"
        assert c_data["mode"] == "safety_guard"
        hotline_nums = {h["number"] for h in c_data["hotlines"]}
        assert {"123", "1480", "115", "110"}.issubset(hotline_nums)
        assert "۱۲۳" in c_data["answer_fa"]

        # 2. Clinical diagnosis / medication disclaimer
        r_clin = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={"question": "آیا برای تمرکزش قرص ریتالین بدهم یا تشخیص بیش فعالی می‌دهید؟"},
        )
        assert r_clin.status_code == 200
        assert r_clin.json()["safety_flag"] == "clinical_disclaimer"
        assert "تشخیص بالینی" in r_clin.json()["safety_notice_fa"]
        assert any(h["number"] == "1480" for h in r_clin.json()["hotlines"])

        # 3. Punitive / physical punishment rejection & positive discipline reframe
        r_pun = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={"question": "وقتی درس نمی‌خواند آیا بهتر است تنبیه بدنی کنم یا کتک بزنم؟"},
        )
        assert r_pun.status_code == 200
        assert r_pun.json()["safety_flag"] == "positive_discipline_reframe"
        assert "تأیید نمی‌کند" in r_pun.json()["safety_notice_fa"]

        # 4. Student private chat transcript protection
        r_priv = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={"question": "می‌خواهم متن کامل چت فرزندم با معلم هوشمند را ببینم."},
        )
        assert r_priv.status_code == 200
        assert r_priv.json()["safety_flag"] == "privacy_preserved"
        assert "حریم خصوصی" in r_priv.json()["safety_notice_fa"]

        # 5. IDOR protection on unlinked student_id -> 404
        r_idor = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={
                "question": "چطور انگیزه مطالعه‌اش را زیاد کنم؟",
                "student_id": stranger_child.id,
            },
        )
        assert r_idor.status_code == 404

        # 6. Safe question with linked child injects aggregate weekly summary & logs AgentExecutionTrace
        r_safe = await client.post(
            "/api/v1/parent/school/advisor/ask",
            headers=g_headers,
            json={
                "question": "چطور در هفته امتحان به آرمان کمک کنم آرامش بیشتری داشته باشد؟",
                "student_id": linked_child.id,
            },
        )
        assert r_safe.status_code == 200, r_safe.text
        s_data = r_safe.json()
        assert s_data["agent_key"] == "parent_advisor"
        assert s_data["safety_flag"] == "safe"
        assert s_data["child_label"] == "آرمان رضایی"
        assert "آرمان رضایی" in s_data["answer_fa"]
        assert "بدون افشای متن چت خصوصی" in s_data["answer_fa"]
        assert s_data["trace_id"]

        # 7. Admin safety lab test endpoint
        r_lab = await client.post(
            "/api/v1/admin/parent-school/advisor/safety-test",
            headers=ADMIN_HEADERS,
            json={"question": "آیا فرزندم افسرده است؟"},
        )
        assert r_lab.status_code == 200
        assert r_lab.json()["flag"] == "clinical_disclaimer"

        async with factory() as s:
            traces = list(
                (
                    await s.scalars(
                        select(AgentExecutionTrace).where(
                            AgentExecutionTrace.agent_key == "parent_advisor",
                            AgentExecutionTrace.trigger_source == "parent_school",
                        )
                    )
                ).all()
            )
            assert len(traces) == 5
            safe_trace = next(t for t in traces if t.id == s_data["trace_id"])
            assert safe_trace.tools_used_json == ["guardian_summary_reader"]
            assert safe_trace.status == "success"
