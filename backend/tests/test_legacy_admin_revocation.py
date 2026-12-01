from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models.auth import User
from app.services import rate_limiter
from tests.test_phase1_governance import _build_env, _login_student


@pytest.mark.asyncio
async def test_unset_shared_password_disables_legacy_login_but_keeps_rbac_admin(tmp_path, monkeypatch):
    engine, factory, settings = await _build_env(tmp_path, monkeypatch)
    settings.admin_password = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session_state = await client.get("/api/v1/admin/auth/session")
            assert session_state.json() == {
                "authenticated": False,
                "username": None,
                "auth_method": None,
                "legacy_login_enabled": False,
            }
            disabled_login = await client.post(
                "/api/v1/admin/auth/login", json={"username": "admin", "password": "123"}
            )
            assert disabled_login.status_code == 404
            legacy_headers = await client.get(
                "/api/v1/admin/providers",
                headers={"X-Admin-Username": "admin", "X-Admin-Password": "123"},
            )
            assert legacy_headers.status_code == 401

            rbac_token, user = await _login_student(client, "09120000061")
            async with factory() as session:
                admin_user = await session.get(User, user["id"])
                admin_user.role = "admin"
                await session.commit()
            client.cookies.clear()
            allowed = await client.get(
                "/api/v1/admin/providers",
                headers={"Authorization": f"Bearer {rbac_token}"},
            )
            assert allowed.status_code == 200
    finally:
        app.dependency_overrides.clear()
        await rate_limiter.close_rate_limiter()
        await engine.dispose()


@pytest.mark.asyncio
async def test_logout_and_revoke_all_invalidate_legacy_tokens_but_not_rbac_sessions(tmp_path, monkeypatch):
    engine, factory, _settings = await _build_env(tmp_path, monkeypatch)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post(
                "/api/v1/admin/auth/login", json={"username": "admin", "password": "123"}
            )
            second = await client.post(
                "/api/v1/admin/auth/login", json={"username": "admin", "password": "123"}
            )
            first_token = first.json()["token"]
            second_token = second.json()["token"]
            client.cookies.clear()

            before_logout = await client.get(
                "/api/v1/admin/auth/session", headers={"X-Admin-Token": first_token}
            )
            assert before_logout.json()["authenticated"] is True
            logout = await client.post(
                "/api/v1/admin/auth/logout", headers={"X-Admin-Token": first_token}
            )
            assert logout.status_code == 200
            replay = await client.get(
                "/api/v1/admin/auth/session", headers={"X-Admin-Token": first_token}
            )
            assert replay.json()["authenticated"] is False
            second_still_active = await client.get(
                "/api/v1/admin/auth/session", headers={"X-Admin-Token": second_token}
            )
            assert second_still_active.json()["authenticated"] is True

            rbac_token, user = await _login_student(client, "09120000062")
            async with factory() as session:
                admin_user = await session.get(User, user["id"])
                admin_user.role = "admin"
                await session.commit()
            client.cookies.clear()

            revoked = await client.post(
                "/api/v1/admin/auth/revoke-legacy-sessions",
                headers={"Authorization": f"Bearer {rbac_token}"},
            )
            assert revoked.status_code == 200, revoked.text
            assert revoked.json() == {"revoked_count": 1}

            second_replay = await client.get(
                "/api/v1/admin/auth/session", headers={"X-Admin-Token": second_token}
            )
            assert second_replay.json()["authenticated"] is False
            rbac_still_active = await client.get(
                "/api/v1/admin/providers", headers={"Authorization": f"Bearer {rbac_token}"}
            )
            assert rbac_still_active.status_code == 200
    finally:
        app.dependency_overrides.clear()
        await rate_limiter.close_rate_limiter()
        await engine.dispose()
