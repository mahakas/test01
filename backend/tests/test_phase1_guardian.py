"""Phase 1 (T1.2) tests: unblock `guardian` role with isolated `/api/v1/parent/me`,
self-service `/api/v1/account/me` + `/profile` + `/preferences` + `/sessions`, assignable
in admin user roles, while staying strictly 403 on student-only and admin endpoints.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.passwords import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User, UserSession
from app.services import auth_billing_service, permissions, rbac_matrix_service


@pytest.fixture
async def guardian_env(tmp_path, monkeypatch):
    rbac_matrix_service.invalidate_rbac_cache()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'guardian_p1.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session

    settings = SimpleNamespace(
        demo_mode=True,
        app_env="local",
        admin_username="admin",
        admin_password="123",
        admin_session_ttl_seconds=3600,
        admin_session_secret=None,
        secret_key="guardian-test-secret-key-guardian-test-secret",
        auth_secret="guardian-test-auth-secret-guardian-test-auth",
        user_session_ttl_seconds=3600,
        rate_limit_enabled=False,
        redis_url=None,
        csrf_enforcement="off",
        allowed_hosts="*",
        trusted_proxy_hops=0,
        csrf_allowed_origins="",
        password_min_length=8,
    )
    for mod in (
        "app.api.admin",
        "app.api.dependencies",
        "app.core.config",
        "app.services.auth_billing_service",
        "app.services.admin_user_service",
        "app.services.rate_limiter",
    ):
        monkeypatch.setattr(f"{mod}.get_settings", lambda: settings, raising=False)

    async def make_headers(user_id: str, phone: str, role: str) -> dict[str, str]:
        nonce = f"nonce-{user_id}"
        async with factory() as session:
            session.add(
                User(
                    id=user_id,
                    phone_number=phone,
                    full_name=f"کاربر {role}",
                    role=role,
                    password_hash=hash_password("Pass12345!"),
                    is_active=True,
                )
            )
            session.add(
                UserSession(
                    user_id=user_id,
                    token_nonce=nonce,
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                )
            )
            await session.commit()
        token = auth_billing_service.create_user_session_token(user_id, nonce=nonce)
        return {"Authorization": f"Bearer {token}", "X-User-Token": token}

    try:
        yield make_headers
    finally:
        rbac_matrix_service.invalidate_rbac_cache()
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_guardian_can_use_parent_and_self_service_account_but_not_student_or_admin(guardian_env):
    make_headers = guardian_env
    guardian_h = await make_headers("g-1", "09121112201", "guardian")
    student_h = await make_headers("s-1", "09121112202", "student")
    teacher_h = await make_headers("t-1", "09121112203", "teacher")
    admin_h = await make_headers("a-1", "09121112204", "admin")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Anonymous blocked
        assert (await client.get("/api/v1/parent/me")).status_code == 401
        assert (await client.get("/api/v1/account/me")).status_code == 401

        # Student & teacher rejected from /parent/me
        assert (await client.get("/api/v1/parent/me", headers=student_h)).status_code == 403
        assert (await client.get("/api/v1/parent/me", headers=teacher_h)).status_code == 403

        # Guardian succeeds on /parent/me and self-service /account/* + /auth/me
        parent_res = await client.get("/api/v1/parent/me", headers=guardian_h)
        assert parent_res.status_code == 200
        pdata = parent_res.json()
        assert pdata["user"]["role"] == "guardian"
        assert pdata["linked_students"] == []
        assert pdata["linking"]["enabled"] is False
        assert "parent.portal" in pdata["permissions"]

        assert (await client.get("/api/v1/account/me", headers=guardian_h)).status_code == 200
        assert (await client.get("/api/v1/account/profile", headers=guardian_h)).status_code == 200
        assert (await client.get("/api/v1/account/preferences", headers=guardian_h)).status_code == 200
        assert (await client.get("/api/v1/account/sessions", headers=guardian_h)).status_code == 200
        assert (await client.get("/api/v1/auth/me", headers=guardian_h)).json()["user"]["role"] == "guardian"

        # Guardian stays strictly 403 on student-only routes & admin routes
        assert (await client.get("/api/v1/account/storage", headers=guardian_h)).status_code == 403
        assert (await client.get("/api/v1/account/search?q=math", headers=guardian_h)).status_code == 403
        assert (await client.get("/api/v1/admin/users", headers=guardian_h)).status_code == 403
        assert (await client.get("/api/v1/admin/roles/matrix", headers=guardian_h)).status_code == 403

        # Admin sees guardian in assignable roles metadata
        assert "guardian" in permissions.ASSIGNABLE_ROLES
        roles_res = await client.get("/api/v1/admin/users/roles", headers=admin_h)
        assert roles_res.status_code == 200
        guardian_meta = next(r for r in roles_res.json()["roles"] if r["code"] == "guardian")
        assert guardian_meta["assignable"] is True
