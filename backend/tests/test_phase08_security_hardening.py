"""Phase 08 security hardening tests.

Covers the acceptance criteria of the identity/session security phase:

* Redis-backed rate limiting: window expiry, shared counter across workers
  (fake Redis), fail-closed policy on Redis outage for sensitive auth endpoints,
  the documented fail_open escape hatch, and recovery after the cooldown.
* CSRF origin validation: exact explicit public-origin allowlist, XFH spoof resistance,
  strict double-submit enforcement, and the Host allowlist middleware.
* Production guard: AUTH_SECRET strength, CSRF mode, Redis presence,
  ALLOWED_HOSTS wildcard, RATE_LIMIT_ENABLED.
* Security audit trail: login/logout/admin-login events are recorded with
  secret-free payloads (masked phone, safe failure codes).
* Phone change: rate limits and session revocation of the other device.
* demo_code is never disclosed in production responses even when the runtime
  override flips demo_mode (a runtime-overridable field).
"""

from __future__ import annotations

import asyncio
import math
import os
import time as _time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import config as config_mod
from app.core.passwords import hash_password
from app.core.production_guard import production_violations
from app.db.base import Base
from app.db.seed import seed_billing_settings, seed_grades, seed_majors, seed_plans
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.models.phase5 import AdminActionLog
from app.services import rate_limiter, sms_provider

# ---------------------------------------------------------------------------
# Fixtures (same island pattern as test_user_auth_admin.py)
# ---------------------------------------------------------------------------


def _settings(**overrides):
    base = SimpleNamespace(
        demo_mode=True,
        dev_seed_enabled=False,
        dev_seed_allow_weak_password=False,
        dev_seed_apply_env="local",
        app_env="local",
        dev_seed_password="",
        dev_seed_phone="09134303348",
        dev_seed_name="mahdi",
        dev_seed_role="user",
        password_min_length=8,
        otp_ttl_seconds=180,
        otp_resend_seconds=0,
        otp_max_attempts=3,
        user_session_ttl_seconds=3600,
        auth_handshake_ttl_seconds=900,
        admin_username="admin",
        admin_password="123",
        admin_session_ttl_seconds=3600,
        secret_key="unit-test-secret-key-unit-test-secret-key",
        auth_secret="unit-test-secret-key-unit-test-secret-key",
        rate_limit_enabled=False,
        redis_url=None,
        rate_limit_failure_mode="fail_closed",
        allowed_hosts="*",
        csrf_enforcement="off",
        trusted_proxy_hops=0,
        csrf_allowed_origins="",
        login_ip_limit=20,
        login_ip_window_seconds=900,
        login_phone_limit=8,
        login_phone_window_seconds=900,
        otp_phone_limit=100,
        otp_phone_window_seconds=3600,
        reauth_ttl_seconds=300,
    )
    base.__dict__.update(overrides)
    return base


class _Env:
    def __init__(self, engine, factory, settings, monkeypatch):
        self.engine = engine
        self.factory = factory
        self.settings = settings
        self.monkeypatch = monkeypatch

    async def close(self):
        app.dependency_overrides.clear()
        await self.engine.dispose()
        await rate_limiter.close_rate_limiter()


async def build_env(tmp_path, monkeypatch, *, settings=None):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'phase08.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    cfg = settings or _settings()

    # Every module resolves settings through these, so patch them together.
    monkeypatch.setattr(config_mod, "get_settings", lambda: cfg)
    for target in (
        "app.services.auth_service.get_settings",
        "app.services.admin_user_service.get_settings",
        "app.services.auth_billing_service.get_settings",
        "app.services.security_audit.get_settings",
        "app.core.csrf.get_settings",
        "app.core.client_ip.get_settings",
        "app.core.passwords.get_settings",
        "app.api.auth.get_settings",
        "app.api.admin.get_settings",
        "app.api.account.get_settings",
        "app.main.get_settings",
        "app.services.rate_limiter.get_settings",
    ):
        monkeypatch.setattr(target, lambda: cfg, raising=False)

    class _NoopSms(sms_provider.SmsProvider):
        provider_name = "demo"

        async def send_otp(self, *, phone_number: str, code: str):
            return sms_provider.SmsDeliveryResult(provider="demo", delivered=True, message_id="t")

    from app.db import session as db_session_mod

    monkeypatch.setattr(db_session_mod, "async_session_factory", factory)
    for module_name in ("app.api.admin", "app.api.admin_users", "app.db.seed"):
        module = __import__(module_name, fromlist=["async_session_factory"])
        if hasattr(module, "async_session_factory"):
            monkeypatch.setattr(module, "async_session_factory", factory)

    monkeypatch.setattr(sms_provider, "get_sms_provider", lambda *a, **k: _NoopSms())
    monkeypatch.setattr("app.services.auth_service.get_sms_provider", lambda *a, **k: _NoopSms())
    monkeypatch.setattr("app.api.account.get_sms_provider", lambda *a, **k: _NoopSms())

    # Isolate the process-global limiter state per test island.
    rate_limiter._local_windows.clear()  # noqa: SLF001 - test isolation
    await rate_limiter.close_rate_limiter()

    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_plans(session)
        await seed_billing_settings(session)
        await session.commit()

    return _Env(engine, factory, cfg, monkeypatch)


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _otp_login(cl: AsyncClient, phone: str) -> dict:
    request = await cl.post("/api/v1/auth/request-otp", json={"phone_number": phone, "purpose": "login"})
    assert request.status_code == 200, request.text
    code = request.json()["demo_code"]
    verify = await cl.post("/api/v1/auth/verify-otp", json={"phone_number": phone, "code": code})
    assert verify.status_code == 200, verify.text
    return verify.json()


# ---------------------------------------------------------------------------
# Rate limiter: window expiry, sharing, failure policy, recovery
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_window_expires(monkeypatch):
    cfg = _settings(rate_limit_enabled=True)
    monkeypatch.setattr("app.services.rate_limiter.get_settings", lambda: cfg)
    rate_limiter._local_windows.clear()
    try:
        clock = {"now": 1000.0}
        monkeypatch.setattr(rate_limiter.time, "monotonic", lambda: clock["now"])

        for _ in range(3):
            decision = await rate_limiter.check_rate_limit(
                identity="p", bucket="b", limit=3, window_seconds=60
            )
            assert decision.allowed
        denied = await rate_limiter.check_rate_limit(identity="p", bucket="b", limit=3, window_seconds=60)
        assert not denied.allowed

        clock["now"] += 61  # window fully elapsed
        renewed = await rate_limiter.check_rate_limit(identity="p", bucket="b", limit=3, window_seconds=60)
        assert renewed.allowed
    finally:
        rate_limiter._local_windows.clear()


class _FakeRedis:
    """Small shared sorted-set fake for the atomic Redis sliding-window script."""

    def __init__(self):
        self.zsets: dict[str, dict[str, float]] = {}
        self.now = 1000.0

    async def eval(self, script, numkeys, key, window, limit, member):  # noqa: ARG002
        window = float(window)
        limit = int(limit)
        entries = self.zsets.setdefault(key, {})
        cutoff = self.now - window
        entries = {item: score for item, score in entries.items() if score > cutoff}
        self.zsets[key] = entries
        count = len(entries)
        if count >= limit:
            oldest = min(entries.values())
            retry_after = max(1, math.ceil(window - (self.now - oldest)))
            return [0, count, retry_after]
        entries[member] = self.now
        return [1, count + 1, 0]

    async def aclose(self):
        return None


@pytest.mark.asyncio
async def test_redis_counter_is_shared_between_workers(monkeypatch):
    cfg = _settings(rate_limit_enabled=True, redis_url="redis://unit-test/0")
    monkeypatch.setattr("app.services.rate_limiter.get_settings", lambda: cfg)
    fake = _FakeRedis()
    monkeypatch.setattr(rate_limiter, "_redis_client", fake)
    monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
    try:
        # "Worker A" burns the whole budget…
        for _ in range(3):
            decision = await rate_limiter.check_rate_limit(
                identity="phone", bucket="password_login_phone", limit=3, window_seconds=900, fail_closed=True
            )
            assert decision.allowed
        # …"worker B" shares the same counter and is denied: per-process fallback
        # would have allowed it.
        other_worker = await rate_limiter.check_rate_limit(
            identity="phone", bucket="password_login_phone", limit=3, window_seconds=900, fail_closed=True
        )
        assert not other_worker.allowed
    finally:
        await rate_limiter.close_rate_limiter()


@pytest.mark.asyncio
async def test_redis_outage_fails_closed_for_auth(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(rate_limit_enabled=True, redis_url="redis://127.0.0.1:1/0"))
    try:
        async with client() as cl:
            response = await cl.post(
                "/api/v1/auth/login",
                json={"phone_number": "09121112222", "password": "Whatever1"},
            )
        # Redis configured but down: refuse (503) instead of silently per-process limiting.
        assert response.status_code == 503, response.text
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_redis_outage_fail_open_escape_hatch(tmp_path, monkeypatch):
    env = await build_env(
        tmp_path,
        monkeypatch,
        settings=_settings(
            rate_limit_enabled=True,
            redis_url="redis://127.0.0.1:1/0",
            rate_limit_failure_mode="fail_open",
        ),
    )
    try:
        async with client() as cl:
            response = await cl.post(
                "/api/v1/auth/login",
                json={"phone_number": "09121112222", "password": "Whatever1"},
            )
        # Documented ops escape hatch: the legacy per-process fallback is allowed
        # and the request reaches the (failed) credential check instead of 503.
        assert response.status_code == 401, response.text
    finally:
        await env.close()


def test_unknown_rate_limit_failure_mode_does_not_fail_open(monkeypatch):
    cfg = _settings(rate_limit_failure_mode="fail_clsoed_typo")
    monkeypatch.setattr("app.services.rate_limiter.get_settings", lambda: cfg)

    assert rate_limiter._failure_is_closed(True) is True
    assert rate_limiter._failure_is_closed(False) is False


@pytest.mark.asyncio
async def test_limiter_recovers_after_cooldown(monkeypatch):
    cfg = _settings(rate_limit_enabled=True, redis_url="redis://unit-test/0")
    monkeypatch.setattr("app.services.rate_limiter.get_settings", lambda: cfg)
    try:
        # Simulate a recent outage: the limiter is inside its reconnect cooldown.
        monkeypatch.setattr(rate_limiter, "_redis_client", None)
        monkeypatch.setattr(rate_limiter, "_redis_retry_after", _time.monotonic() + 30)
        with pytest.raises(HTTPException) as excinfo:
            await rate_limiter.check_rate_limit(
                identity="p", bucket="otp_request", limit=5, window_seconds=60, fail_closed=True
            )
        assert excinfo.value.status_code == 503

        # Cooldown elapsed and Redis is back: the SAME call path recovers.
        monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
        monkeypatch.setattr(rate_limiter, "_redis_client", _FakeRedis())
        recovered = await rate_limiter.check_rate_limit(
            identity="p", bucket="otp_request", limit=5, window_seconds=60, fail_closed=True
        )
        assert recovered.allowed
    finally:
        await rate_limiter.close_rate_limiter()


# ---------------------------------------------------------------------------
# CSRF host validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_spoofed_forwarded_host_cannot_pass_origin_check(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(csrf_enforcement="on", trusted_proxy_hops=0))
    try:
        async with client() as cl:
            await _otp_login(cl, "09122233444")
            # Cookie-only browser session (no auth headers) is the CSRF-protected case.
            forged = await cl.put(
                "/api/v1/auth/me",
                json={"full_name": "تست"},
                headers={"Origin": "https://evil.example", "X-Forwarded-Host": "evil.example"},
            )
            assert forged.status_code == 403, forged.text
            assert forged.json()["code"] == "csrf_failed"
            same_origin = await cl.put(
                "/api/v1/auth/me",
                json={"full_name": "تست"},
                headers={"Origin": "http://test"},
            )
            assert same_origin.status_code == 200, same_origin.text
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_trusted_proxy_hop_matches_public_origin(tmp_path, monkeypatch):
    env = await build_env(
        tmp_path, monkeypatch,
        settings=_settings(csrf_enforcement="on", trusted_proxy_hops=1,
                          csrf_allowed_origins="https://public.example"),
    )
    try:
        async with client() as cl:
            await _otp_login(cl, "09122233555")
            # Public origin is authorized only by explicit exact-origin configuration.
            response = await cl.put(
                "/api/v1/auth/me", json={"full_name": "تست"},
                headers={"Origin": "https://public.example", "X-Forwarded-Host": "forged.example"},
            )
            assert response.status_code == 200, response.text

            # A forged XFH cannot authorize an otherwise disallowed origin.
            forged = await cl.put(
                "/api/v1/auth/me", json={"full_name": "تست"},
                headers={"Origin": "https://evil.example", "X-Forwarded-Host": "public.example"},
            )
            assert forged.status_code == 403, forged.text
            assert forged.json()["code"] == "csrf_failed"

            # Matching host is insufficient when scheme or port differs.
            for origin in ("http://public.example", "https://public.example:444"):
                mismatch = await cl.put("/api/v1/auth/me", json={"full_name": "تست"}, headers={"Origin": origin})
                assert mismatch.status_code == 403, (origin, mismatch.text)
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_strict_csrf_requires_matching_double_submit_even_with_allowed_origin(tmp_path, monkeypatch):
    env = await build_env(
        tmp_path, monkeypatch,
        settings=_settings(csrf_enforcement="strict", csrf_allowed_origins="https://public.example"),
    )
    try:
        async with client() as cl:
            await _otp_login(cl, "09122233666")
            headers = {"Origin": "https://public.example", "X-Forwarded-Host": "attacker.example"}
            missing = await cl.put("/api/v1/auth/me", json={"full_name": "تست"}, headers=headers)
            assert missing.status_code == 403
            assert missing.json()["code"] == "csrf_failed"
            cl.cookies.set("iran_tutor_csrf", "c" * 32)
            invalid = await cl.put(
                "/api/v1/auth/me", json={"full_name": "تست"},
                headers={**headers, "X-CSRF-Token": "x" * 32},
            )
            assert invalid.status_code == 403
            valid = await cl.put(
                "/api/v1/auth/me", json={"full_name": "تست"},
                headers={**headers, "X-CSRF-Token": "c" * 32},
            )
            assert valid.status_code == 200, valid.text
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_allowed_hosts_rejects_forged_host(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(allowed_hosts="test"))
    try:
        async with client() as cl:
            ok = await cl.get("/health")
            assert ok.status_code == 200
            forged = await cl.get("/health", headers={"Host": "evil.example"})
            assert forged.status_code == 400
    finally:
        await env.close()


# ---------------------------------------------------------------------------
# Production guard
# ---------------------------------------------------------------------------


def test_production_guard_flags_new_insecure_settings():
    good = _settings(
        app_env="production",
        demo_mode=False,
        admin_password="ProdAdminPass123",
        csrf_enforcement="on",
        rate_limit_enabled=True,
        redis_url="redis://prod/0",
        allowed_hosts="api.example.com",
    )
    assert production_violations(good) == []

    weak_auth_secret = _settings(
        app_env="production",
        auth_secret="short",
        redis_url="redis://prod/0",
        allowed_hosts="api.example.com",
    )
    assert any("AUTH_SECRET" in problem for problem in production_violations(weak_auth_secret))

    csrf_off = _settings(
        app_env="production", csrf_enforcement="off", redis_url="redis://prod/0", allowed_hosts="api.example.com"
    )
    assert any("CSRF_ENFORCEMENT" in problem for problem in production_violations(csrf_off))

    no_redis = _settings(app_env="production", allowed_hosts="api.example.com")
    assert any("REDIS_URL" in problem for problem in production_violations(no_redis))

    wildcard_hosts = _settings(app_env="production", redis_url="redis://prod/0", allowed_hosts="*")
    assert any("ALLOWED_HOSTS" in problem for problem in production_violations(wildcard_hosts))

    no_rate_limit = _settings(
        app_env="production",
        rate_limit_enabled=False,
        redis_url="redis://prod/0",
        allowed_hosts="api.example.com",
    )
    assert any("RATE_LIMIT_ENABLED" in problem for problem in production_violations(no_rate_limit))

    fail_open = _settings(
        app_env="production",
        rate_limit_failure_mode="fail_open",
        redis_url="redis://prod/0",
        allowed_hosts="api.example.com",
    )
    assert any("RATE_LIMIT_FAILURE_MODE" in problem for problem in production_violations(fail_open))


# ---------------------------------------------------------------------------
# Security audit trail
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_events_are_audited_without_secrets(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch)
    try:
        async with client() as cl:
            # Seed a registrable user via the full registration flow.
            req = await cl.post("/api/v1/auth/register/request-otp", json={"phone_number": "09123334455"})
            code = req.json()["demo_code"]
            ver = await cl.post("/api/v1/auth/register/verify-otp", json={"phone_number": "09123334455", "code": code})
            token = ver.json()["otp_token"]
            done = await cl.post(
                "/api/v1/auth/register/complete",
                json={
                    "phone_number": "09123334455",
                    "otp_token": token,
                    "password": "Str0ngPass!",
                    "password_confirm": "Str0ngPass!",
                },
            )
            assert done.status_code == 200, done.text

            failed = await cl.post(
                "/api/v1/auth/login", json={"phone_number": "09123334455", "password": "WrongPass1"}
            )
            assert failed.status_code == 401
            ok = await cl.post(
                "/api/v1/auth/login", json={"phone_number": "09123334455", "password": "Str0ngPass!"}
            )
            assert ok.status_code == 200
            logout = await cl.post("/api/v1/auth/logout", headers={"X-User-Token": ok.json()["token"]})
            assert logout.status_code == 200

        async with env.factory() as session:
            rows = (await session.execute(select(AdminActionLog).order_by(AdminActionLog.id))).scalars().all()
        actions = {row.action for row in rows}
        assert {"auth.register", "auth.login_failed", "auth.login", "auth.logout"} <= actions

        for row in rows:
            if not row.action.startswith(("auth.", "admin.")):
                continue
            payload = row.payload_json or {}
            blob = repr(payload) + repr(row.target)
            assert "Str0ngPass" not in blob
            assert "WrongPass" not in blob
            assert "demo_code" not in blob
            if "phone_masked" in payload:
                assert payload["phone_masked"].startswith("***")

        failed_rows = [row for row in rows if row.action == "auth.login_failed"]
        assert failed_rows and failed_rows[-1].payload_json.get("detail") == "invalid_credentials"
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_admin_login_failure_is_audited(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch)
    try:
        async with client() as cl:
            denied = await cl.post(
                "/api/v1/admin/auth/login", json={"username": "admin", "password": "nope"}
            )
            assert denied.status_code == 401
            granted = await cl.post("/api/v1/admin/auth/login", json={"username": "admin", "password": "123"})
            assert granted.status_code == 200

        async with env.factory() as session:
            rows = (
                (await session.execute(select(AdminActionLog).where(AdminActionLog.action.like("admin.%"))))
                .scalars()
                .all()
            )
        actions = {row.action for row in rows}
        assert "admin.login_failed" in actions
        assert "admin.login" in actions
        for row in rows:
            assert "nope" not in repr(row.payload_json)
    finally:
        await env.close()


# ---------------------------------------------------------------------------
# Phone change: rate limits + session revocation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phone_change_otp_is_rate_limited_per_ip(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(rate_limit_enabled=True))
    try:
        async with client() as cl:
            login = await _otp_login(cl, "09124445566")
            token = login["token"]
            statuses = []
            for index in range(11):
                response = await cl.post(
                    "/api/v1/account/profile/phone/request-otp",
                    json={"new_phone_number": f"091500{index:05d}"},
                    headers={"X-User-Token": token},
                )
                statuses.append(response.status_code)
        assert statuses[-1] == 429
        assert set(statuses[:-1]) == {200}
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_phone_change_revokes_other_sessions(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(rate_limit_enabled=False))
    try:
        async with client() as cl:
            first = await _otp_login(cl, "09125556677")
            second = await _otp_login(cl, "09125556677")
            token_old, token_current = first["token"], second["token"]

            req = await cl.post(
                "/api/v1/account/profile/phone/request-otp",
                json={"new_phone_number": "09125556699"},
                headers={"X-User-Token": token_current},
            )
            assert req.status_code == 200, req.text
            code = req.json()["demo_code"]
            verify = await cl.post(
                "/api/v1/account/profile/phone/verify",
                json={"new_phone_number": "09125556699", "code": code},
                headers={"X-User-Token": token_current},
            )
            assert verify.status_code == 200, verify.text

            async with env.factory() as session:
                user = await session.scalar(select(User).where(User.phone_number == "09125556699"))
                assert user is not None

            old_me = await cl.get("/api/v1/auth/me", headers={"X-User-Token": token_old})
            assert old_me.json()["authenticated"] is False
            current_me = await cl.get("/api/v1/auth/me", headers={"X-User-Token": token_current})
            assert current_me.json()["authenticated"] is True
    finally:
        await env.close()


# ---------------------------------------------------------------------------
# per-IP budget on register/recover verify + demo_code production guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_verify_otp_is_ip_limited(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(rate_limit_enabled=True))
    try:
        async with client() as cl:
            statuses = []
            for index in range(31):
                response = await cl.post(
                    "/api/v1/auth/register/verify-otp",
                    json={"phone_number": f"091610{index:05d}", "code": "000000"},
                )
                statuses.append(response.status_code)
        assert statuses[-1] == 429
        assert set(statuses[:-1]) == {401}
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_demo_code_never_disclosed_in_production(tmp_path, monkeypatch):
    env = await build_env(
        tmp_path,
        monkeypatch,
        settings=_settings(app_env="production", demo_mode=True),
    )
    try:
        async with client() as cl:
            response = await cl.post(
                "/api/v1/auth/request-otp", json={"phone_number": "09126667788", "purpose": "login"}
            )
        assert response.status_code == 200, response.text
        assert "demo_code" not in response.json()
    finally:
        await env.close()


# ---------------------------------------------------------------------------
# Redis protocol conformance (real Redis service in CI)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_redis_sliding_window_resists_fixed_window_boundary_burst(monkeypatch):
    redis_url = os.getenv("REDIS_URL")
    if not redis_url:
        pytest.skip("REDIS_URL is not configured")
    from redis.asyncio import Redis

    cfg = _settings(rate_limit_enabled=True, redis_url=redis_url)
    monkeypatch.setattr("app.services.rate_limiter.get_settings", lambda: cfg)
    real = Redis.from_url(redis_url, decode_responses=True)
    await real.ping()
    identity = f"sliding-window-{_time.time_ns()}"
    bucket = "test_sliding_window"
    key = rate_limiter._bucket_key(identity, bucket)
    monkeypatch.setattr(rate_limiter, "_redis_client", real)
    monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
    try:
        first = await rate_limiter.check_rate_limit(
            identity=identity, bucket=bucket, limit=2, window_seconds=2, fail_closed=True
        )
        assert first.allowed

        # Put the second hit near the end of the first hit's nominal fixed TTL.
        await asyncio.sleep(1.5)
        second = await rate_limiter.check_rate_limit(
            identity=identity, bucket=bucket, limit=2, window_seconds=2, fail_closed=True
        )
        assert second.allowed

        # A fixed-window INCR/EXPIRE counter would have reset at this point and
        # allowed both requests. A true sliding window still counts the second hit.
        await asyncio.sleep(0.6)
        third = await rate_limiter.check_rate_limit(
            identity=identity, bucket=bucket, limit=2, window_seconds=2, fail_closed=True
        )
        assert third.allowed
        fourth = await rate_limiter.check_rate_limit(
            identity=identity, bucket=bucket, limit=2, window_seconds=2, fail_closed=True
        )
        assert not fourth.allowed
        assert 1 <= fourth.retry_after_seconds <= 2

        await asyncio.sleep(1.5)
        renewed = await rate_limiter.check_rate_limit(
            identity=identity, bucket=bucket, limit=2, window_seconds=2, fail_closed=True
        )
        assert renewed.allowed
    finally:
        await real.delete(key)
        await rate_limiter.close_rate_limiter()


async def test_dev_seed_defaults_contain_no_hardcoded_phone_or_name(tmp_path, monkeypatch):
    from app.core.config import Settings
    from app.db.dev_seed import seed_development_account

    assert Settings.model_fields["dev_seed_phone"].default == ""
    assert Settings.model_fields["dev_seed_name"].default == ""
    assert Settings.model_fields["dev_seed_password"].default == ""

    cfg = _settings(
        dev_seed_enabled=True,
        dev_seed_phone="",
        dev_seed_password="StrongDevPassword1!",
    )
    env = await build_env(tmp_path, monkeypatch, settings=cfg)
    try:
        async with env.factory() as session:
            result = await seed_development_account(session, settings=cfg)
        assert result == {"seeded": False, "reason": "invalid_phone"}
    finally:
        await env.close()
