"""The command-line bootstrap for the first administrator.

The demo has no built-in administrator and the legacy shared-password console is
off by default, so `/admin` can only be entered with a user session that carries
the ``admin``/``super_admin`` role. `scripts/create_admin.py` is the supported way
to mint that first account; these tests pin its contract.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.passwords import hash_password, verify_password
from app.db.base import Base
from app.models.auth import User
from scripts import create_admin


def _settings(**overrides) -> SimpleNamespace:
    base = dict(
        app_env="local",
        password_min_length=8,
        starter_tokens=15_000,
        starter_duration_days=7,
        demo_mode=True,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture()
async def factory(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(create_admin, "get_settings", lambda: _settings())
    monkeypatch.setattr(create_admin, "async_session_factory", maker)
    monkeypatch.setattr(
        create_admin,
        "get_or_init_billing_settings",
        lambda *_args, **_kwargs: _async_value(_settings()),
    )
    try:
        yield maker
    finally:
        await engine.dispose()


async def _async_value(value):
    return value


def test_parse_args_defaults_to_super_admin():
    args = create_admin.parse_args(["--phone", "09350000001"])
    assert args.role == "super_admin"
    assert args.password is None
    assert args.reset_password is False
    assert args.allow_production is False


@pytest.mark.asyncio
async def test_creates_super_admin_with_hashed_password(factory):
    async with factory() as session:
        user, plaintext, created = await create_admin.ensure_admin(
            session,
            phone="09350000001",
            password="Darsyar-Admin-2026",
            role="super_admin",
            name="مدیر سامانه",
            reset_password=False,
        )

    assert created is True
    assert user.role == "super_admin"
    assert user.is_active is True
    assert user.full_name == "مدیر سامانه"
    assert plaintext == "Darsyar-Admin-2026"
    # Only the digest is stored; the plaintext never reaches the column.
    assert user.password_hash and user.password_hash != plaintext
    assert verify_password(plaintext, user.password_hash) is True
    assert user.phone_verified_at is not None


@pytest.mark.asyncio
async def test_promotes_existing_student_without_resetting_the_password(factory):
    async with factory() as session:
        existing = User(
            phone_number="09392406947",
            full_name="دانش‌آموز",
            role="student",
            password_hash=hash_password("Student-Pass-123"),
            is_active=True,
        )
        session.add(existing)
        await session.commit()
        student_id = existing.id

    async with factory() as session:
        user, plaintext, created = await create_admin.ensure_admin(
            session,
            phone="09392406947",
            password=None,
            role="admin",
            name="مدیر",
            reset_password=False,
        )

    assert created is False
    assert user.id == student_id
    assert user.role == "admin"
    # A generated password was produced but not applied: the old one still works.
    assert plaintext is None
    assert verify_password("Student-Pass-123", user.password_hash) is True


@pytest.mark.asyncio
async def test_reset_password_flag_rewrites_the_digest(factory):
    async with factory() as session:
        session.add(
            User(
                phone_number="09392406947",
                role="student",
                password_hash=hash_password("Student-Pass-123"),
                is_active=True,
            )
        )
        await session.commit()

    async with factory() as session:
        user, plaintext, _ = await create_admin.ensure_admin(
            session,
            phone="09392406947",
            password="Brand-New-Pass-987",
            role="super_admin",
            name="مدیر",
            reset_password=True,
        )

    assert plaintext == "Brand-New-Pass-987"
    assert verify_password("Brand-New-Pass-987", user.password_hash) is True
    assert verify_password("Student-Pass-123", user.password_hash) is False


@pytest.mark.asyncio
async def test_generates_a_password_that_passes_the_policy(factory):
    async with factory() as session:
        user, plaintext, created = await create_admin.ensure_admin(
            session,
            phone="09350000003",
            password=None,
            role="admin",
            name="مدیر",
            reset_password=False,
        )

    assert created is True
    assert plaintext and len(plaintext) >= 12
    assert verify_password(plaintext, user.password_hash) is True


@pytest.mark.asyncio
async def test_rejects_weak_passwords(factory):
    async with factory() as session:
        with pytest.raises(ValueError):
            await create_admin.ensure_admin(
                session,
                phone="09350000004",
                password="short",
                role="admin",
                name="مدیر",
                reset_password=False,
            )


@pytest.mark.asyncio
async def test_refuses_soft_deleted_accounts(factory):
    from datetime import datetime, timezone

    async with factory() as session:
        session.add(
            User(
                phone_number="09350000005",
                role="student",
                is_active=False,
                deleted_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()

    async with factory() as session:
        with pytest.raises(ValueError):
            await create_admin.ensure_admin(
                session,
                phone="09350000005",
                password="Darsyar-Admin-2026",
                role="admin",
                name="مدیر",
                reset_password=True,
            )


@pytest.mark.asyncio
async def test_main_refuses_production_without_the_opt_in(monkeypatch):
    monkeypatch.setattr(create_admin, "get_settings", lambda: _settings(app_env="production"))
    code = await create_admin.main(["--phone", "09350000001"])
    assert code == 2


@pytest.mark.asyncio
async def test_main_creates_the_account_and_reports_it(factory, capsys):
    code = await create_admin.main(
        ["--phone", "09350000001", "--password", "Darsyar-Admin-2026", "--role", "super_admin"]
    )
    out = capsys.readouterr().out

    assert code == 0
    assert "09350000001" in out
    assert "super_admin" in out
    assert "Darsyar-Admin-2026" in out
    assert "/admin" in out

    async with factory() as session:
        user = await session.scalar(select(User).where(User.phone_number == "09350000001"))
    assert user is not None and user.role == "super_admin"
