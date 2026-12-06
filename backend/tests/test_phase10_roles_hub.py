"""Phase 10 integration tests: Teacher, Parent 2-way linking, Study Planner, Notifications & IDOR isolation."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import secrets

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import admin as admin_api
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User, UserSession
from app.models.curriculum import Book, Grade
from app.models.exam import ExamSession, ExamStatus
from app.models.flashcards import Flashcard, FlashcardDeck, FlashcardReview
from app.models.learning_sciences import BktSkillState
from app.models.phase5 import MistakeBankItem
from app.services import auth_billing_service, credit_ledger_service, notification_service


@pytest_asyncio.fixture()
async def p10_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase10_roles.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    engine = create_async_engine(db_url, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    admin_api._reset_rate_limiter_for_tests() if hasattr(admin_api, "_reset_rate_limiter_for_tests") else None

    async def _make_user(*, phone: str, role: str, name: str, email: str | None = None, grade: int | None = None):
        async with factory() as s:
            u = User(
                phone_number=phone,
                role=role,
                full_name=name,
                email=email,
                grade_level=grade,
                is_active=True,
            )
            s.add(u)
            await s.flush()
            nonce = secrets.token_hex(12)
            tok = auth_billing_service.create_user_session_token(u.id, nonce=nonce)
            s.add(
                UserSession(
                    user_id=u.id,
                    token_nonce=nonce,
                    expires_at=datetime.now(timezone.utc) + timedelta(days=2),
                )
            )
            await s.commit()
            return u, {"Authorization": f"Bearer {tok}"}

    teacher_a, teacher_a_h = await _make_user(phone="09120001001", role="teacher", name="استاد رضایی")
    teacher_b, teacher_b_h = await _make_user(phone="09120001002", role="teacher", name="استاد کریمی")
    student_1, student_1_h = await _make_user(
        phone="09120002001", role="student", name="سارا احمدی", email="sara@example.com", grade=10
    )
    student_2, student_2_h = await _make_user(
        phone="09120002002", role="student", name="امیر حسینی", email="amir@example.com", grade=10
    )
    guardian_a, guardian_a_h = await _make_user(
        phone="09120003001", role="guardian", name="مریم احمدی (والد)", email="parenta@example.com"
    )
    guardian_b, guardian_b_h = await _make_user(
        phone="09120003002", role="guardian", name="حسین حسینی (والد)", email="parentb@example.com"
    )

    async with factory() as s:
        g = Grade(number=10, title="پایه دهم", has_major=True)
        s.add(g)
        await s.flush()
        book = Book(
            grade_id=g.id,
            title="ریاضی ۱",
            pdf_file_path="/tmp/none-p10.pdf",
            status="ready",
            catalog_status="approved",
            total_pdf_pages=120,
        )
        s.add(book)
        await s.commit()
        book_id = book.id

    admin_h = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}

    try:
        yield {
            "factory": factory,
            "engine": engine,
            "book_id": book_id,
            "teacher_a": teacher_a,
            "teacher_a_h": teacher_a_h,
            "teacher_b": teacher_b,
            "teacher_b_h": teacher_b_h,
            "student_1": student_1,
            "student_1_h": student_1_h,
            "student_2": student_2,
            "student_2_h": student_2_h,
            "guardian_a": guardian_a,
            "guardian_a_h": guardian_a_h,
            "guardian_b": guardian_b,
            "guardian_b_h": guardian_b_h,
            "admin_h": admin_h,
        }
    finally:
        app.dependency_overrides.pop(get_session, None)
        await engine.dispose()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_role_portals_access_control(p10_env):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated rejected
        assert (await client.get("/api/v1/teacher/me")).status_code == 401
        assert (await client.get("/api/v1/parent/me")).status_code == 401
        assert (await client.get("/api/v1/planner/plans")).status_code == 401
        assert (await client.get("/api/v1/notifications")).status_code == 401

        # Each role enters its own portal with 200 OK
        assert (await client.get("/api/v1/teacher/me", headers=p10_env["teacher_a_h"])).status_code == 200
        assert (await client.get("/api/v1/parent/me", headers=p10_env["guardian_a_h"])).status_code == 200
        assert (await client.get("/api/v1/planner/plans", headers=p10_env["student_1_h"])).status_code == 200

        # Cross-role forbidden (403)
        assert (await client.get("/api/v1/teacher/me", headers=p10_env["student_1_h"])).status_code == 403
        assert (await client.get("/api/v1/teacher/me", headers=p10_env["guardian_a_h"])).status_code == 403
        assert (await client.get("/api/v1/parent/me", headers=p10_env["student_1_h"])).status_code == 403
        assert (await client.get("/api/v1/parent/me", headers=p10_env["teacher_a_h"])).status_code == 403
        assert (await client.get("/api/v1/planner/plans", headers=p10_env["guardian_a_h"])).status_code == 403
        assert (await client.get("/api/v1/classes", headers=p10_env["guardian_a_h"])).status_code == 403

        # Notification inbox works for ALL 3 roles with zero 403
        for key in ("student_1_h", "teacher_a_h", "guardian_a_h"):
            r = await client.get("/api/v1/notifications", headers=p10_env[key])
            assert r.status_code == 200
            assert r.json()["unread_count"] == 0

        # Admin oversight requires admin credentials
        assert (await client.get("/api/v1/admin/classrooms/overview", headers=p10_env["teacher_a_h"])).status_code in (401, 403)
        assert (await client.get("/api/v1/admin/classrooms/overview", headers=p10_env["admin_h"])).status_code == 200


@pytest.mark.asyncio
async def test_teacher_classroom_lifecycle_and_idor_isolation(p10_env):
    factory = p10_env["factory"]
    book_id = p10_env["book_id"]
    student_1 = p10_env["student_1"]

    # Seed BKT skill state for student_1 so collective report card exposes real mastery
    async with factory() as s:
        s.add(
            BktSkillState(
                user_id=student_1.id,
                book_id=book_id,
                skill_key="chapter:2",
                p_know=0.38,
                observations=4,
            )
        )
        await s.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Teacher A creates classroom
        c_res = await client.post(
            "/api/v1/teacher/classrooms",
            headers=p10_env["teacher_a_h"],
            json={
                "title": "ریاضی دهم — شعبه الف",
                "subject_title": "ریاضی ۱",
                "grade_number": 10,
                "book_id": book_id,
                "max_members": 30,
            },
        )
        assert c_res.status_code == 201
        room = c_res.json()["classroom"]
        room_id = room["id"]
        old_code = room["join_code"]
        assert old_code.startswith("DR-")

        # IDOR: Teacher B cannot view/patch/manage/report Teacher A's classroom
        assert (await client.patch(f"/api/v1/teacher/classrooms/{room_id}", headers=p10_env["teacher_b_h"], json={"title": "هک"})).status_code == 404
        assert (await client.get(f"/api/v1/teacher/classrooms/{room_id}/members", headers=p10_env["teacher_b_h"])).status_code == 404
        assert (await client.get(f"/api/v1/teacher/classrooms/{room_id}/assignments", headers=p10_env["teacher_b_h"])).status_code == 404
        assert (await client.get(f"/api/v1/teacher/classrooms/{room_id}/report", headers=p10_env["teacher_b_h"])).status_code == 404

        # Student 1 joins with code
        j_res = await client.post(
            "/api/v1/classes/join",
            headers=p10_env["student_1_h"],
            json={"join_code": old_code.lower()},
        )
        assert j_res.status_code == 200
        assert j_res.json()["joined"] is True
        assert j_res.json()["classroom"]["join_code"] is None  # hidden from students

        # Regenerate code invalidates old code
        regen = await client.patch(
            f"/api/v1/teacher/classrooms/{room_id}",
            headers=p10_env["teacher_a_h"],
            json={"regenerate_join_code": True},
        )
        assert regen.status_code == 200
        assert regen.json()["classroom"]["join_code"] != old_code
        assert (
            await client.post("/api/v1/classes/join", headers=p10_env["student_2_h"], json={"join_code": old_code})
        ).status_code == 404

        # Teacher A creates published assignment
        a_res = await client.post(
            f"/api/v1/teacher/classrooms/{room_id}/assignments",
            headers=p10_env["teacher_a_h"],
            json={
                "title": "تمرین مثلثات فصل ۲",
                "instructions_md": "مسائل صفحه ۴۲ را حل کنید.",
                "assignment_type": "homework",
                "chapter_number": 2,
                "max_score": 20,
            },
        )
        assert a_res.status_code == 201
        asgn_id = a_res.json()["assignment"]["id"]

        # IDOR: Student 2 (not a member) gets 404 reading assignments or submitting
        assert (await client.get(f"/api/v1/classes/{room_id}/assignments", headers=p10_env["student_2_h"])).status_code == 404
        assert (
            await client.post(
                f"/api/v1/classes/assignments/{asgn_id}/submit",
                headers=p10_env["student_2_h"],
                json={"content_md": "تقلب"},
            )
        ).status_code == 404

        # Student 1 submits
        sub_res = await client.post(
            f"/api/v1/classes/assignments/{asgn_id}/submit",
            headers=p10_env["student_1_h"],
            json={"content_md": "sin²x + cos²x = 1"},
        )
        assert sub_res.status_code == 200
        sub_id = sub_res.json()["submission"]["id"]

        # IDOR: Teacher B cannot view or grade Student 1's submission
        assert (await client.get(f"/api/v1/teacher/assignments/{asgn_id}/submissions", headers=p10_env["teacher_b_h"])).status_code == 404
        assert (
            await client.post(
                f"/api/v1/teacher/submissions/{sub_id}/grade",
                headers=p10_env["teacher_b_h"],
                json={"score": 5},
            )
        ).status_code == 404

        # Score above max_score rejected 422
        assert (
            await client.post(
                f"/api/v1/teacher/submissions/{sub_id}/grade",
                headers=p10_env["teacher_a_h"],
                json={"score": 25},
            )
        ).status_code == 422

        # Teacher A grades properly
        g_res = await client.post(
            f"/api/v1/teacher/submissions/{sub_id}/grade",
            headers=p10_env["teacher_a_h"],
            json={"score": 18.5, "feedback_fa": "عالی و دقیق"},
        )
        assert g_res.status_code == 200
        assert g_res.json()["submission"]["status"] == "graded"

        # Collective report aggregates real score + BKT skill
        rep = await client.get(f"/api/v1/teacher/classrooms/{room_id}/report", headers=p10_env["teacher_a_h"])
        assert rep.status_code == 200
        rdata = rep.json()
        assert rdata["summary"]["active_students"] == 1
        assert rdata["summary"]["class_avg_out_of_20"] == 18.5
        assert rdata["summary"]["submission_rate_pct"] == 100.0
        assert rdata["weak_skills"][0]["skill_key"] == "chapter:2"
        assert rdata["weak_skills"][0]["avg_p_know"] == 0.38

        # Student 1 received notifications (assignment published + graded)
        notifs = (await client.get("/api/v1/notifications", headers=p10_env["student_1_h"])).json()
        assert notifs["unread_count"] >= 2

        # Removing student revokes access
        assert (
            await client.delete(
                f"/api/v1/teacher/classrooms/{room_id}/members/{student_1.id}",
                headers=p10_env["teacher_a_h"],
            )
        ).status_code == 200
        assert (await client.get(f"/api/v1/classes/{room_id}/assignments", headers=p10_env["student_1_h"])).status_code == 404


@pytest.mark.asyncio
async def test_parent_two_way_link_idor_and_credit_cap_enforcement(p10_env):
    factory = p10_env["factory"]
    student_1 = p10_env["student_1"]
    book_id = p10_env["book_id"]

    # Seed real learning evidence + credit wallet for student_1
    async with factory() as s:
        s.add(
            ExamSession(
                user_id=student_1.id,
                title="آزمون فصل ۱ ریاضی",
                exam_type="mixed",
                book_id=book_id,
                grade_number=10,
                major_code="math",
                time_limit_seconds=600,
                status=ExamStatus.submitted,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                submitted_at=datetime.now(timezone.utc) - timedelta(hours=3),
                questions=[],
                report_card={"score": 10.5, "scale": "out_of_20"},
            )
        )
        s.add(
            BktSkillState(
                user_id=student_1.id,
                book_id=book_id,
                skill_key="chapter:1",
                p_know=0.42,
                observations=3,
            )
        )
        await credit_ledger_service.credit_wallet(
            s,
            user_id=student_1.id,
            amount_credits=500,
            idempotency_key="p10-seed-grant-500",
            entry_type="admin_grant",
            description="شارژ تست فاز ۱۰",
        )
        await s.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Guardian A initiates link
        req = await client.post(
            "/api/v1/parent/links",
            headers=p10_env["guardian_a_h"],
            json={"student_phone": "09120002001", "relationship_label": "مادر"},
        )
        assert req.status_code == 201
        req_json = req.json()
        link_id = req_json["link"]["link_id"]
        assert req_json["link"]["status"] == "pending_student"
        assert req_json["link"]["student_id"] is None  # zero student exposure while pending
        assert "verification_code" not in str(req_json)  # code never leaked to guardian

        # Before student approval: Guardian A gets 404 on report/limits/alerts
        assert (await client.get(f"/api/v1/parent/children/{student_1.id}/report", headers=p10_env["guardian_a_h"])).status_code == 404
        assert (await client.patch(f"/api/v1/parent/children/{student_1.id}/limits", headers=p10_env["guardian_a_h"], json={"daily_credit_limit": 10})).status_code == 404

        # Extract 6-digit code from Student 1's notification inbox
        st1_notifs = (await client.get("/api/v1/notifications", headers=p10_env["student_1_h"])).json()["items"]
        link_notif = next(n for n in st1_notifs if n["category"] == "parent_link")
        code = link_notif["metadata"]["verification_code"]
        assert len(code) == 6 and code.isdigit()

        # IDOR: Student 2 cannot approve Student 1's pending link
        assert (
            await client.post(
                f"/api/v1/parent/student/links/{link_id}/respond",
                headers=p10_env["student_2_h"],
                json={"action": "approve", "code": code},
            )
        ).status_code == 404

        # Wrong code fails 422
        assert (
            await client.post(
                f"/api/v1/parent/student/links/{link_id}/respond",
                headers=p10_env["student_1_h"],
                json={"action": "approve", "code": "000000" if code != "000000" else "999999"},
            )
        ).status_code == 422

        # Correct code activates two-way link
        ok = await client.post(
            f"/api/v1/parent/student/links/{link_id}/respond",
            headers=p10_env["student_1_h"],
            json={"action": "approve", "code": code},
        )
        assert ok.status_code == 200
        assert ok.json()["link"]["status"] == "active"

        # IDOR: Guardian B (different family) STILL gets 404 on everything for Student 1!
        assert (await client.get(f"/api/v1/parent/children/{student_1.id}/report", headers=p10_env["guardian_b_h"])).status_code == 404
        assert (await client.patch(f"/api/v1/parent/children/{student_1.id}/limits", headers=p10_env["guardian_b_h"], json={"daily_credit_limit": 1})).status_code == 404
        assert (await client.delete(f"/api/v1/parent/links/{link_id}", headers=p10_env["guardian_b_h"])).status_code == 404

        # Guardian A gets real weekly report + low-score alert (10.5 < 12.0)
        rep = (await client.get(f"/api/v1/parent/children/{student_1.id}/report?days=7", headers=p10_env["guardian_a_h"])).json()
        assert rep["kpis"]["exams_completed"] == 1
        assert rep["kpis"]["avg_exam_score_out_of_20"] == 10.5
        assert rep["weak_areas"][0]["skill_key"] == "chapter:1"
        assert rep["credits"]["balance_credits"] == 500
        assert any(a["code"] == "low_exam_score" for a in rep["alerts"])

        # Guardian A sets daily AI Credit spending cap = 50
        lim = await client.patch(
            f"/api/v1/parent/children/{student_1.id}/limits",
            headers=p10_env["guardian_a_h"],
            json={
                "daily_credit_limit": 50,
                "monthly_credit_limit": 200,
                "alert_on_low_score": 14.0,
                "alert_on_credit_pct": 80,
            },
        )
        assert lim.status_code == 200

        # Real credit_ledger_service enforcement!
        async with factory() as s:
            await credit_ledger_service.reserve_credits(
                s,
                user_id=student_1.id,
                estimated_credits=40,
                idempotency_key="p10-res-1",
                feature_key="tutor",
            )
            await s.commit()

            with pytest.raises(credit_ledger_service.ParentCreditLimitError):
                await credit_ledger_service.reserve_credits(
                    s,
                    user_id=student_1.id,
                    estimated_credits=20,
                    idempotency_key="p10-res-2",
                    feature_key="tutor",
                )

        # Threshold alert fires at 80% (40 / 50 == 80%)
        alerts = (await client.get(f"/api/v1/parent/children/{student_1.id}/alerts", headers=p10_env["guardian_a_h"])).json()["items"]
        assert any(a["code"] == "daily_credit_threshold" for a in alerts)

        # Student revokes link -> Guardian A immediately loses access (404)
        assert (await client.delete(f"/api/v1/parent/links/{link_id}", headers=p10_env["student_1_h"])).status_code == 200
        assert (await client.get(f"/api/v1/parent/children/{student_1.id}/report", headers=p10_env["guardian_a_h"])).status_code == 404


@pytest.mark.asyncio
async def test_study_planner_smart_generate_and_today_widget(p10_env):
    factory = p10_env["factory"]
    student_1 = p10_env["student_1"]
    book_id = p10_env["book_id"]
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()
    exam_iso = (now.date() + timedelta(days=10)).isoformat()

    async with factory() as s:
        deck = FlashcardDeck(user_id=student_1.id, title="فلش‌کارت ریاضی", book_id=book_id)
        s.add(deck)
        await s.flush()
        card = Flashcard(deck_id=deck.id, front_md="sin(30°)", back_md="1/2")
        s.add(card)
        await s.flush()
        s.add(
            FlashcardReview(
                card_id=card.id,
                user_id=student_1.id,
                next_review_at=now - timedelta(hours=2),
                reviewed_at=now - timedelta(days=2),
            )
        )
        s.add(
            MistakeBankItem(
                user_id=student_1.id,
                exam_id="ex-p10-seed",
                question_id="q1",
                book_id=book_id,
                prompt="مشتق x² چیست؟",
                correct_option="A",
                student_answer="B",
                status="unresolved",
            )
        )
        s.add(
            BktSkillState(
                user_id=student_1.id,
                book_id=book_id,
                skill_key="chapter:3",
                p_know=0.31,
                observations=5,
            )
        )
        await s.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Exam target
        et = await client.post(
            "/api/v1/planner/exam-targets",
            headers=p10_env["student_1_h"],
            json={"title": "امتحان میان‌ترم ریاضی", "exam_date": exam_iso, "book_id": book_id, "target_score": 19.5},
        )
        assert et.status_code == 201
        assert et.json()["target"]["days_left"] == 10

        # Smart generate 7-day plan
        gen = await client.post(
            "/api/v1/planner/plans/generate",
            headers=p10_env["student_1_h"],
            json={"week_start_date": today_iso, "daily_target_minutes": 90, "book_id": book_id},
        )
        assert gen.status_code == 201
        plan = gen.json()["plan"]
        assert plan["stats"]["total_tasks"] >= 14  # 7 days * >=2 tasks + mistake reviews
        assert any("chapter:3" in t["title"] for t in plan["tasks"])
        assert any(t["task_type"] == "mistakes" for t in plan["tasks"])

        today_tasks = [t for t in plan["tasks"] if t["task_date"] == today_iso]
        assert len(today_tasks) >= 2

        # IDOR: Student 2 cannot edit or delete Student 1's task or plan
        assert (
            await client.patch(
                f"/api/v1/planner/tasks/{today_tasks[0]['id']}",
                headers=p10_env["student_2_h"],
                json={"status": "done"},
            )
        ).status_code == 404
        assert (
            await client.delete(f"/api/v1/planner/plans/{plan['id']}", headers=p10_env["student_2_h"])
        ).status_code == 404

        # Mark first today task done
        done_res = await client.patch(
            f"/api/v1/planner/tasks/{today_tasks[0]['id']}",
            headers=p10_env["student_1_h"],
            json={"status": "done"},
        )
        assert done_res.status_code == 200
        assert done_res.json()["task"]["status"] == "done"

        # Verify /api/v1/dashboard/widgets today_plan reflects real planner tasks & next exam
        w_res = await client.get("/api/v1/dashboard/widgets", headers=p10_env["student_1_h"])
        assert w_res.status_code == 200
        w_payload = w_res.json()["widgets"]
        tp_widget = (
            w_payload["today_plan"]
            if isinstance(w_payload, dict)
            else next(
                w for w in w_payload if w.get("key") == "today_plan" or w.get("widget_key") == "today_plan"
            )
        )
        tp = tp_widget["data"]
        assert tp["planned_tasks_total"] == len(today_tasks)
        assert tp["planned_tasks_done"] == 1
        assert tp["planned_tasks_pending"] == len(today_tasks) - 1
        assert tp["next_exam"]["title"] == "امتحان میان‌ترم ریاضی"
        assert tp["next_exam"]["days_left"] == 10


@pytest.mark.asyncio
async def test_notification_preference_opt_out_stops_delivery(p10_env):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Turn OFF exam_reminders and email_updates
        pref_res = await client.put(
            "/api/v1/account/preferences",
            headers=p10_env["student_1_h"],
            json={"notifications": {"exam_reminders": False, "email_updates": False, "usage_alerts": True}},
        )
        assert pref_res.status_code == 200

        # Dispatch exam_reminders -> STRICTLY SUPPRESSED (0 inbox row created)
        sup = await client.post(
            "/api/v1/notifications/test-dispatch",
            headers=p10_env["student_1_h"],
            json={
                "category": "exam_reminders",
                "title": "یادآور آزمون",
                "body": "نباید ارسال شود",
                "channels": ["in_app", "email", "sms"],
            },
        )
        assert sup.status_code == 200
        sdata = sup.json()
        assert sdata["suppressed"] is True
        assert sdata["sent"] is False
        assert sdata["notification"] is None
        assert all(d["status"] == "skipped_preference" for d in sdata["deliveries"])
        assert (await client.get("/api/v1/notifications/unread-count", headers=p10_env["student_1_h"])).json()["unread_count"] == 0

        # Dispatch usage_alerts (ON) with email_updates (OFF) -> in_app & sms sent, email skipped_preference!
        ok = await client.post(
            "/api/v1/notifications/test-dispatch",
            headers=p10_env["student_1_h"],
            json={
                "category": "usage_alerts",
                "title": "هشدار مصرف",
                "body": "مصرف شما به ۸۰٪ رسید",
                "channels": ["in_app", "email", "sms"],
            },
        )
        assert ok.status_code == 200
        odata = ok.json()
        assert odata["sent"] is True
        by_ch = {d["channel"]: d["status"] for d in odata["deliveries"]}
        assert by_ch["in_app"] == "sent"
        assert by_ch["sms"] == "sent"
        assert by_ch["email"] == "skipped_preference"
        notif_id = odata["notification"]["id"]

        # IDOR: Student 2 cannot mark read or delete Student 1's notification
        assert (await client.post(f"/api/v1/notifications/{notif_id}/read", headers=p10_env["student_2_h"])).status_code == 404
        assert (await client.delete(f"/api/v1/notifications/{notif_id}", headers=p10_env["student_2_h"])).status_code == 404

        # Student 1 marks read & deletes
        assert (await client.post(f"/api/v1/notifications/{notif_id}/read", headers=p10_env["student_1_h"])).status_code == 200
        assert (await client.get("/api/v1/notifications/unread-count", headers=p10_env["student_1_h"])).json()["unread_count"] == 0
        assert (await client.delete(f"/api/v1/notifications/{notif_id}", headers=p10_env["student_1_h"])).status_code == 200

        # Admin broadcast respects student_1's exam_reminders=False while delivering to student_2
        bc = await client.post(
            "/api/v1/admin/classrooms/notifications/broadcast",
            headers=p10_env["admin_h"],
            json={
                "target_role": "student",
                "category": "exam_reminders",
                "title": "اطلاعیه آزمون سراسری",
                "body": "برنامه آزمون منتشر شد.",
                "channels": ["in_app"],
            },
        )
        assert bc.status_code == 200
        assert bc.json()["sent"] == 1
        assert bc.json()["suppressed"] == 1
