"""Student answer feedback: per-answer votes and the admin review queue."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.seed import seed_billing_settings, seed_curriculum_taxonomy, seed_grades, seed_majors, seed_plans
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.models.governance import AiAuditLog, AnswerFeedback
from app.services import rate_limiter

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}


async def _build_env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'feedback.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        await seed_billing_settings(session)
        await session.commit()

    async def override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    from app.db import session as db_session_mod

    monkeypatch.setattr(db_session_mod, "async_session_factory", factory)
    for module_name in ("app.api.admin", "app.api.feedback", "app.api.auth"):
        module = __import__(module_name, fromlist=["async_session_factory"])
        if hasattr(module, "async_session_factory"):
            monkeypatch.setattr(module, "async_session_factory", factory)

    settings = SimpleNamespace(
        demo_mode=True,
        rate_limit_enabled=False,
        secret_key="unit-test-secret",
        auth_secret="unit-test-auth-secret",
        admin_username="admin",
        admin_password="123",
        admin_session_ttl_seconds=3600,
        admin_session_secret=None,
        otp_ttl_seconds=300,
        otp_resend_seconds=0,
        otp_max_attempts=5,
        user_session_ttl_seconds=86400,
        sms_provider="demo",
        payment_provider="demo",
        redis_url=None,
        llm_api_key="unit-test-key",
        llm_base_url="https://example.invalid/v1",
        tutor_model="unit-test-model",
        vision_model_primary="unit-test-visual",
        speech_to_text_model="unit-test-stt",
        embedding_model="unit-test-embed",
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    for module_name in ("app.api.auth", "app.services.rate_limiter"):
        module = __import__(module_name, fromlist=["get_settings"])
        if hasattr(module, "get_settings"):
            monkeypatch.setattr(module, "get_settings", lambda: settings)
    return engine, factory


async def _login_student(client: AsyncClient, phone: str) -> tuple[str, dict]:
    requested = await client.post("/api/v1/auth/request-otp", json={"phone_number": phone})
    assert requested.status_code == 200
    code = requested.json()["demo_code"]
    verified = await client.post(
        "/api/v1/auth/verify-otp", json={"phone_number": phone, "code": code}
    )
    assert verified.status_code == 200
    payload = verified.json()
    return payload["token"], payload["user"]


@pytest.mark.asyncio
async def test_student_feedback_is_scoped_edited_and_withdrawable(tmp_path, monkeypatch):
    engine, factory = await _build_env(tmp_path, monkeypatch)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            anonymous = await client.post(
                "/api/v1/feedback/answer", json={"verdict": "up"}
            )
            assert anonymous.status_code == 401

            token, user = await _login_student(client, "09120000021")
            headers = {"Authorization": f"Bearer {token}"}

            created = await client.post(
                "/api/v1/feedback/answer",
                json={
                    "verdict": "up",
                    "chat_session_id": "chat-feedback-1",
                    "feature_key": "chat",
                    "mode": "tutor",
                    "answer_preview": "پاسخ آزمایشی",
                },
                headers=headers,
            )
            assert created.status_code == 200, created.text
            first = created.json()
            assert first["verdict"] == "up"
            assert first["review_status"] == "open"

            # Same student, same answer: the vote is edited, not duplicated.
            edited = await client.post(
                "/api/v1/feedback/answer",
                json={
                    "verdict": "down",
                    "reason": "not_from_book",
                    "note": "صفحهٔ اشتباه",
                    "chat_session_id": "chat-feedback-1",
                    "feature_key": "chat",
                    "answer_preview": "پاسخ آزمایشی",
                },
                headers=headers,
            )
            assert edited.status_code == 200
            assert edited.json()["id"] == first["id"]
            assert edited.json()["verdict"] == "down"
            assert edited.json()["reason"] == "not_from_book"

            async with factory() as session:
                rows = (await session.execute(AnswerFeedback.__table__.select())).all()
                assert len(rows) == 1

            listed = await client.get(
                "/api/v1/feedback/answer/mine?chat_session_id=chat-feedback-1", headers=headers
            )
            assert listed.status_code == 200
            assert listed.json()["items"][0]["verdict"] == "down"

            invalid = await client.post(
                "/api/v1/feedback/answer",
                json={"verdict": "down", "reason": "definitely-not-a-reason"},
                headers=headers,
            )
            assert invalid.status_code == 422

            # Another student cannot withdraw someone else's vote.
            other_token, _other = await _login_student(client, "09120000022")
            forbidden = await client.delete(
                f"/api/v1/feedback/answer/{first['id']}",
                headers={"Authorization": f"Bearer {other_token}"},
            )
            assert forbidden.status_code == 403

            withdrawn = await client.delete(
                f"/api/v1/feedback/answer/{first['id']}", headers=headers
            )
            assert withdrawn.status_code == 204
    finally:
        app.dependency_overrides.clear()
        await rate_limiter.close_rate_limiter()
        await engine.dispose()


@pytest.mark.asyncio
async def test_thumbs_down_flags_the_audit_record_and_admin_can_triage(tmp_path, monkeypatch):
    engine, factory = await _build_env(tmp_path, monkeypatch)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            token, user = await _login_student(client, "09120000023")
            headers = {"Authorization": f"Bearer {token}"}

            async with factory() as session:
                audit = AiAuditLog(
                    user_id=user["id"],
                    feature_key="chat",
                    response_text="پاسخ مدل برای بازخورد",
                    rag_hit_count=2,
                )
                session.add(audit)
                await session.commit()
                await session.refresh(audit)
                audit_id = audit.id

            voted = await client.post(
                "/api/v1/feedback/answer",
                json={
                    "verdict": "down",
                    "reason": "wrong_answer",
                    "audit_id": audit_id,
                    "answer_preview": "پاسخ مدل",
                },
                headers=headers,
            )
            assert voted.status_code == 200, voted.text
            feedback_id = voted.json()["id"]

            async with factory() as session:
                row = await session.get(AiAuditLog, audit_id)
                assert row is not None
                assert row.status == "flagged"
                assert row.flag_reason is not None
                assert row.flag_reason.startswith("student_feedback:wrong_answer")

            # Students cannot read the admin queue.
            denied = await client.get("/api/v1/admin/feedback", headers=headers)
            assert denied.status_code in (401, 403)

            listing = await client.get(
                "/api/v1/admin/feedback?verdict=down", headers=ADMIN_HEADERS
            )
            assert listing.status_code == 200, listing.text
            body = listing.json()
            assert body["total"] == 1
            item = body["items"][0]
            assert item["audit_status"] == "flagged"
            assert item["rag_hit_count"] == 2

            summary = await client.get("/api/v1/admin/feedback/summary", headers=ADMIN_HEADERS)
            assert summary.status_code == 200
            totals = summary.json()["totals"]
            assert totals["down"] == 1
            assert totals["open"] == 1
            assert summary.json()["by_reason"]["wrong_answer"] == 1

            reviewed = await client.patch(
                f"/api/v1/admin/feedback/{feedback_id}",
                json={"review_status": "closed", "admin_note": "بررسی شد"},
                headers=ADMIN_HEADERS,
            )
            assert reviewed.status_code == 200, reviewed.text
            assert reviewed.json()["item"]["review_status"] == "closed"
            assert reviewed.json()["item"]["admin_note"] == "بررسی شد"

            closed_only = await client.get(
                "/api/v1/admin/feedback?review_status=closed", headers=ADMIN_HEADERS
            )
            assert closed_only.json()["total"] == 1
    finally:
        app.dependency_overrides.clear()
        await rate_limiter.close_rate_limiter()
        await engine.dispose()
