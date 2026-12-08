"""Phase 08-A1: admin_reauth must be fail-closed during a Redis outage.

The Phase 08-A security closure found that ``require_reauth`` — the gate in
front of destructive/privileged admin mutations — called ``check_rate_limit``
without ``fail_closed=True``. During a Redis outage that path silently degraded
to a per-process counter (every worker its own budget) instead of refusing with
503 like every other sensitive auth path. These tests pin the corrected
behaviour:

* Redis healthy: current rate-limit behaviour is preserved (shared Redis
  counter, 429 beyond ``SENSITIVE_ACTION_LIMIT``, credentials flow unchanged).
* Redis unreachable: the sensitive path goes through the REAL fail-closed
  branch of the limiter — the connection to a dead port actually fails, no
  503 is mocked — and answers 503 + Retry-After; the per-process fallback
  window must stay empty.
* Recovery after the reconnect cooldown, and the AI-quota limiter staying
  fail-open (explicitly unchanged by this sub-phase).
"""

from __future__ import annotations

import asyncio
import inspect
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

from app.db.base import Base
from app.services import admin_user_service, rate_limiter
from app.services.permissions import AdminActor

DEAD_REDIS_URL = "redis://127.0.0.1:6391/0"  # nothing listens here → real outage
REAL_REDIS_URL = os.environ.get("QA08A_REDIS_URL", "redis://127.0.0.1:6390/0")


def _redis_alive(url: str) -> bool:
    try:
        import redis as redis_sync

        redis_sync.Redis.from_url(url, socket_connect_timeout=1.0).ping()
        return True
    except Exception:  # noqa: BLE001 - probe
        return False


REDIS_UP = _redis_alive(REAL_REDIS_URL)
requires_real_redis = pytest.mark.skipif(not REDIS_UP, reason="real QA Redis (QA08A_REDIS_URL) is not reachable")


def _cfg(**overrides) -> SimpleNamespace:
    base: dict = {
        "admin_username": "admin",
        "admin_password": "SuperAdmin123",
        "rate_limit_enabled": True,
        "rate_limit_failure_mode": "fail_closed",
        "redis_url": None,
        "trusted_proxy_hops": 0,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _request() -> Request:
    return Request(
        scope={
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "path": "/",
            "query_string": b"",
            "headers": [],
            "client": ("198.51.100.7", 443),
        }
    )


@pytest.fixture()
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _isolate_limiter(monkeypatch):
    """Each test starts with a cold limiter, a compressed reconnect cooldown and
    a clean shared-Redis budget (the real Redis persists keys across tests)."""
    monkeypatch.setattr(rate_limiter, "REDIS_RETRY_COOLDOWN_SECONDS", 0.5)
    await rate_limiter.close_rate_limiter()
    rate_limiter._local_windows.clear()
    if REDIS_UP:
        import redis as redis_sync

        client = redis_sync.Redis.from_url(REAL_REDIS_URL, decode_responses=True)
        for stale in await asyncio.to_thread(client.keys, "iran-tutor:rl:admin_reauth:*"):
            await asyncio.to_thread(client.delete, stale)
    yield
    await rate_limiter.close_rate_limiter()
    rate_limiter._local_windows.clear()
    if REDIS_UP:
        import redis as redis_sync

        client = redis_sync.Redis.from_url(REAL_REDIS_URL, decode_responses=True)
        for stale in await asyncio.to_thread(client.keys, "iran-tutor:rl:admin_reauth:*"):
            await asyncio.to_thread(client.delete, stale)


async def _attempt_reauth(session: AsyncSession, password: str | None) -> HTTPException | None:
    try:
        await admin_user_service.require_reauth(
            _request(), session, actor=AdminActor(role="super_admin", legacy=True), password=password, action="حذف کاربر"
        )
        return None
    except HTTPException as error:
        return error


# ---------------------------------------------------------------------------
# Healthy-Redis scenarios: behaviour preserved (unchanged by this sub-phase)
# ---------------------------------------------------------------------------


@requires_real_redis
@pytest.mark.asyncio
async def test_healthy_redis_valid_reauth_keeps_current_behaviour(monkeypatch, db_session):
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    error = await _attempt_reauth(db_session, "SuperAdmin123")
    assert error is None  # valid re-auth passes exactly as before the change


@requires_real_redis
@pytest.mark.asyncio
async def test_healthy_redis_wrong_password_still_401_and_limited(monkeypatch, db_session):
    import redis as redis_sync

    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    client = redis_sync.Redis.from_url(REAL_REDIS_URL, decode_responses=True)
    key = "iran-tutor:rl:admin_reauth:admin_reauth:198.51.100.7"  # production identity embeds the bucket name
    await asyncio.to_thread(client.delete, key)  # fresh budget for a deterministic run
    # limit = SENSITIVE_ACTION_LIMIT (20): the first 20 attempts pass the limiter
    # and fail credential validation (401); the 21st crosses the shared budget.
    for _ in range(admin_user_service.SENSITIVE_ACTION_LIMIT):
        error = await _attempt_reauth(db_session, "WrongPassword1")
        assert error is not None and error.status_code == 401
    error = await _attempt_reauth(db_session, "WrongPassword1")
    assert error is not None and error.status_code == 429
    assert error.headers.get("Retry-After") is not None
    # The sliding-window budget lives in a Redis sorted set with a TTL.
    # Inspect its cardinality rather than GET (which only works for string keys).
    count = await asyncio.to_thread(client.zcard, key)
    ttl = await asyncio.to_thread(client.ttl, key)
    assert count == admin_user_service.SENSITIVE_ACTION_LIMIT
    assert 0 < ttl <= admin_user_service.SENSITIVE_ACTION_WINDOW_SECONDS
    await asyncio.to_thread(client.delete, key)


# ---------------------------------------------------------------------------
# Outage scenarios: the sensitive path must take the REAL fail-closed branch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_redis_outage_returns_503_with_retry_after(monkeypatch, db_session):
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    error = await _attempt_reauth(db_session, "SuperAdmin123")
    assert error is not None and error.status_code == 503
    assert error.headers.get("Retry-After") == "5"
    # No per-process fallback window may have been created for this sensitive path.
    assert not rate_limiter._local_windows


@pytest.mark.asyncio
async def test_redis_outage_concurrent_reauth_never_passes(monkeypatch, db_session):
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    outcomes = await asyncio.gather(*(_attempt_reauth(db_session, "SuperAdmin123") for _ in range(50)))
    assert all(error is not None and error.status_code == 503 for error in outcomes)
    # Not one of the concurrent sensitive requests slipped through to the
    # credential check (401) or the per-process limiter.
    assert not rate_limiter._local_windows


@pytest.mark.asyncio
async def test_redis_outage_no_per_process_escape_beyond_limit(monkeypatch, db_session):
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    # Far beyond SENSITIVE_ACTION_LIMIT: with the old per-process fallback every
    # call would have been counted locally (401); fail-closed keeps answering 503.
    for _ in range(admin_user_service.SENSITIVE_ACTION_LIMIT + 5):
        error = await _attempt_reauth(db_session, "SuperAdmin123")
        assert error is not None and error.status_code == 503
    assert not rate_limiter._local_windows


@requires_real_redis
@pytest.mark.asyncio
async def test_recovery_after_cooldown(monkeypatch, db_session):
    # Start against the dead port (outage → cooldown recorded).
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    error = await _attempt_reauth(db_session, "SuperAdmin123")
    assert error is not None and error.status_code == 503
    # Redis comes back: point the same process at the live server and wait out
    # the (test-compressed) reconnect cooldown.
    monkeypatch.setattr(admin_user_service, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=REAL_REDIS_URL))
    await asyncio.sleep(0.6)
    error = await _attempt_reauth(db_session, "WrongPassword1")
    # 401 = the limiter gate passed and the credential check rejected: recovery done.
    assert error is not None and error.status_code == 401
    error = await _attempt_reauth(db_session, "SuperAdmin123")
    assert error is None
    import redis as redis_sync

    client = redis_sync.Redis.from_url(REAL_REDIS_URL, decode_responses=True)
    key = "iran-tutor:rl:admin_reauth:admin_reauth:198.51.100.7"  # production identity embeds the bucket name
    ttl = await asyncio.to_thread(client.ttl, key)
    assert 0 < ttl <= admin_user_service.SENSITIVE_ACTION_WINDOW_SECONDS
    await asyncio.to_thread(client.delete, key)


# ---------------------------------------------------------------------------
# Explicitly unchanged behaviour
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ai_quota_stays_fail_open_during_outage(monkeypatch):
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    first = await rate_limiter.check_rate_limit(identity="user-1", bucket="ai:chat", limit=1, window_seconds=60)
    assert first.allowed  # legacy per-process fallback, NOT a 503
    second = await rate_limiter.check_rate_limit(identity="user-1", bucket="ai:chat", limit=1, window_seconds=60)
    assert not second.allowed  # local window enforces the budget while Redis is down


@pytest.mark.asyncio
async def test_other_sensitive_call_sites_keep_their_policy(monkeypatch):
    monkeypatch.setattr(rate_limiter, "get_settings", lambda: _cfg(redis_url=DEAD_REDIS_URL))
    # Sensitive auth callers keep failing closed (contract from Phase 08).
    with pytest.raises(HTTPException) as excinfo:
        await rate_limiter.check_rate_limit(identity="p", bucket="password_login_phone", limit=8, window_seconds=900, fail_closed=True)
    assert excinfo.value.status_code == 503
    # And the corrected re-auth call site is pinned at source level.
    source = inspect.getsource(admin_user_service.require_reauth)
    assert "fail_closed=True" in source
