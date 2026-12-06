"""Phase 1 (T1.1) tests: dynamic RBAC matrix (DB tables, seed idempotency,
super_admin-only mutation with reauth, lock protection, cache invalidation & audit log).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.passwords import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User, UserSession
from app.models.phase5 import AdminActionLog
from app.models.rbac import Permission, Role, RolePermission
from app.services import auth_billing_service, rbac_matrix_service


@pytest.fixture
async def rbac_env(tmp_path, monkeypatch):
    rbac_matrix_service.invalidate_rbac_cache()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'rbac_p1.sqlite3'}")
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
        secret_key="rbac-test-secret-key-rbac-test-secret-key",
        auth_secret="rbac-test-auth-secret-rbac-test-auth-secret",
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
        "app.api.admin_roles",
        "app.api.dependencies",
        "app.core.config",
        "app.services.auth_billing_service",
        "app.services.admin_user_service",
        "app.services.rate_limiter",
    ):
        monkeypatch.setattr(f"{mod}.get_settings", lambda: settings, raising=False)

    async def make_user_headers(user_id: str, phone: str, role: str, password: str) -> dict[str, str]:
        nonce = f"nonce-{user_id}"
        async with factory() as session:
            session.add(
                User(
                    id=user_id,
                    phone_number=phone,
                    full_name=f"کاربر {role}",
                    role=role,
                    password_hash=hash_password(password),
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
        yield factory, make_user_headers
    finally:
        rbac_matrix_service.invalidate_rbac_cache()
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_seed_rbac_is_idempotent_and_preserves_custom_edits(rbac_env):
    factory, _ = rbac_env
    async with factory() as session:
        await rbac_matrix_service.seed_rbac(session)
        await session.commit()
        roles = list((await session.scalars(select(Role))).all())
        perms = list((await session.scalars(select(Permission))).all())
        assert len(roles) == 6
        assert len(perms) == len(rbac_matrix_service.SEED_PERMISSIONS)

        # Remove one permission from moderator and re-run seed_rbac
        row = await session.get(RolePermission, ("moderator", "learning.tutor"))
        assert row is not None
        await session.delete(row)
        await session.commit()

        await rbac_matrix_service.seed_rbac(session)
        await session.commit()
        still_missing = await session.get(RolePermission, ("moderator", "learning.tutor"))
        assert still_missing is None
        assert await rbac_matrix_service.has_permission(session, "moderator", "learning.tutor") is False
        assert await rbac_matrix_service.has_permission(session, "super_admin", "admin.rbac.manage") is True


@pytest.mark.asyncio
async def test_rbac_matrix_api_enforces_super_admin_reauth_locks_and_audit(rbac_env):
    factory, make_user_headers = rbac_env
    super_headers = await make_user_headers("sa-1", "09120001001", "super_admin", "SuperPass123!")
    admin_headers = await make_user_headers("ad-1", "09120001002", "admin", "AdminPass123!")
    student_headers = await make_user_headers("st-1", "09120001003", "student", "StudentPass123!")
    legacy_headers = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Anonymous & student blocked
        assert (await client.get("/api/v1/admin/roles/matrix")).status_code == 401
        assert (await client.get("/api/v1/admin/roles/matrix", headers=student_headers)).status_code == 403

        # Regular admin & legacy session can read (can_edit=False), never mutate (403)
        admin_read = await client.get("/api/v1/admin/roles/matrix", headers=admin_headers)
        assert admin_read.status_code == 200
        assert admin_read.json()["actor"]["can_edit"] is False

        assert (
            await client.put(
                "/api/v1/admin/roles/teacher/permissions",
                headers={**admin_headers, "X-Reauth-Password": "AdminPass123!"},
                json={"permissions": ["account.self"]},
            )
        ).status_code == 403
        assert (
            await client.put(
                "/api/v1/admin/roles/teacher/permissions",
                headers={**legacy_headers, "X-Reauth-Password": "123"},
                json={"permissions": ["account.self"]},
            )
        ).status_code == 403

        # super_admin sees can_edit=True, requires reauth password
        sa_read = await client.get("/api/v1/admin/roles/matrix", headers=super_headers)
        assert sa_read.status_code == 200
        assert sa_read.json()["actor"]["can_edit"] is True

        no_reauth = await client.put(
            "/api/v1/admin/roles/moderator/permissions",
            headers=super_headers,
            json={"permissions": ["account.self", "admin.users.read"]},
        )
        assert no_reauth.status_code in (401, 403, 428)

        # Locked super_admin role cannot be altered
        locked = await client.put(
            "/api/v1/admin/roles/super_admin/permissions",
            headers={**super_headers, "X-Reauth-Password": "SuperPass123!"},
            json={"permissions": ["account.self"]},
        )
        assert locked.status_code == 409

        # Exclusive permission admin.rbac.manage cannot be delegated to non-super_admin
        deleg = await client.put(
            "/api/v1/admin/roles/admin/permissions",
            headers={**super_headers, "X-Reauth-Password": "SuperPass123!"},
            json={"permissions": ["account.self", "admin.rbac.manage"]},
        )
        assert deleg.status_code == 422

        # Unknown permission rejected
        unknown = await client.put(
            "/api/v1/admin/roles/moderator/permissions",
            headers={**super_headers, "X-Reauth-Password": "SuperPass123!"},
            json={"permissions": ["does.not.exist"]},
        )
        assert unknown.status_code == 422

        # Valid update by super_admin with reauth succeeds & invalidates cache & audits
        ok = await client.put(
            "/api/v1/admin/roles/moderator/permissions",
            headers={**super_headers, "X-Reauth-Password": "SuperPass123!"},
            json={"permissions": ["account.self", "admin.users.read", "admin.audit.read"]},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["permissions"] == ["account.self", "admin.audit.read", "admin.users.read"]
        assert "learning.tutor" in body["removed"]

    async with factory() as session:
        assert await rbac_matrix_service.has_permission(session, "moderator", "learning.tutor") is False
        assert await rbac_matrix_service.has_permission(session, "moderator", "admin.audit.read") is True
        logs = list(
            (
                await session.scalars(
                    select(AdminActionLog).where(AdminActionLog.action == "rbac.permissions.update")
                )
            ).all()
        )
        assert len(logs) == 1
        assert logs[0].target == "role:moderator"
        assert "before" in (logs[0].payload_json or {})
        assert "after" in (logs[0].payload_json or {})


@pytest.mark.asyncio
async def test_require_permission_dependency_reads_db_grants(rbac_env):
    from fastapi import HTTPException
    from starlette.requests import Request as StarletteRequest

    from app.api.rbac_deps import require_permission

    factory, make_user_headers = rbac_env
    headers = await make_user_headers("gd-1", "09120001009", "guardian", "GuardPass123!")
    dep_allow = require_permission("parent.portal")
    dep_deny = require_permission("admin.users.manage")

    def _req() -> StarletteRequest:
        raw_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        return StarletteRequest({"type": "http", "method": "GET", "path": "/", "headers": raw_headers})

    async with factory() as session:
        user = await dep_allow(_req(), session)
        assert user.id == "gd-1"
        with pytest.raises(HTTPException) as exc:
            await dep_deny(_req(), session)
        assert exc.value.status_code == 403

