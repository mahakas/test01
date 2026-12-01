"""Phase 08 PostgreSQL concurrency tests for the last-super-admin guard.

SQLite cannot prove row-locking behaviour, so these tests run against a REAL
PostgreSQL (the same isolation pattern as the Phase 7 concurrency tests):

    PHASE8_PG_URL=postgresql+asyncpg://postgres:@/darsyar_qa08?host=... pytest tests/test_phase08_postgres_concurrency.py

Covered acceptance criteria: two concurrent demotions of the last two super
admins cannot race down to zero super admins (transaction advisory lock
serializes the guard), and a single demotion of the last super admin still
returns 409.
"""

from __future__ import annotations

import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.passwords import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.services import admin_user_service

PG_URL = os.environ.get("PHASE8_PG_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL, reason="set PHASE8_PG_URL to run the PostgreSQL concurrency tests")


@pytest.fixture()
async def pg_env(tmp_path, monkeypatch):
    engine = create_async_engine(PG_URL, pool_pre_ping=True)
    # Isolated schema per run: drop & recreate through Alembic's model metadata.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    from types import SimpleNamespace

    cfg = SimpleNamespace(
        admin_username="admin",
        admin_password="123",
        password_min_length=8,
        otp_ttl_seconds=180,
        otp_resend_seconds=0,
        otp_max_attempts=3,
        user_session_ttl_seconds=3600,
        admin_session_ttl_seconds=3600,
        demo_mode=False,
        app_env="local",
        reauth_ttl_seconds=300,
    )
    for target in (
        "app.services.admin_user_service.get_settings",
        "app.services.auth_billing_service.get_settings",
    ):
        monkeypatch.setattr(target, lambda: cfg, raising=False)

    async with factory() as session:
        for index, phone in enumerate(("09120000001", "09120000002")):
            session.add(
                User(
                    phone_number=phone,
                    full_name=f"مدیر ارشد {index}",
                    role="super_admin",
                    is_active=True,
                    password_hash=hash_password("SuperAdmin123"),
                )
            )
        await session.commit()

    yield factory
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_two_concurrent_demotions_cannot_leave_zero_super_admins(pg_env):
    factory = pg_env
    async with factory() as session:
        admins = (await session.execute(admin_user_service.select(User))).scalars().all()
    first, second = admins

    async def demote(phone: str) -> int | None:
        async with factory() as session:
            user = (await session.execute(admin_user_service.select(User).where(User.phone_number == phone))).scalar_one()
            try:
                await admin_user_service._ensure_not_last_super_admin(  # noqa: SLF001 - the guarded path
                    session, user, action="تغییر نقش"
                )
                user.role = "admin"
                await session.commit()
                return None
            except Exception as error:  # noqa: BLE001 - the 409 guard is the expected outcome
                await session.rollback()
                return getattr(error, "status_code", None)

    first_error, second_error = await asyncio.gather(demote(first.phone_number), demote(second.phone_number))
    errors = [code for code in (first_error, second_error) if code is not None]
    # At least one demotion must be refused: the system can never end up with
    # zero active super admins, no matter the interleaving.
    assert 409 in errors, f"expected a 409 refusal, got {first_error}/{second_error}"

    async with factory() as session:
        remaining = await admin_user_service.count_active_super_admins(session)
    assert remaining >= 1


@pytest.mark.asyncio
async def test_demoting_the_only_super_admin_is_refused(pg_env):
    factory = pg_env
    async with factory() as session:
        await session.execute(
            admin_user_service.update(User).where(User.phone_number == "09120000002").values(role="admin")
        )
        await session.commit()
        last = (
            await session.execute(admin_user_service.select(User).where(User.phone_number == "09120000001"))
        ).scalar_one()
        with pytest.raises(Exception) as excinfo:
            await admin_user_service._ensure_not_last_super_admin(  # noqa: SLF001 - the guarded path
                session, last, action="تغییر نقش"
            )
        assert getattr(excinfo.value, "status_code", None) == 409
