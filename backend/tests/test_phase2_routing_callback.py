"""Phase 2 (T2.1) backend regression: payment checkout callback_url targets /app/account/upgrade."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import plans as plans_api
from app.core.passwords import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.services.auth_billing_service import get_or_init_plans


@pytest.mark.asyncio
async def test_checkout_callback_url_uses_app_account_upgrade(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'plans_cb.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as seed_sess:
        plans = await get_or_init_plans(seed_sess)
        active_plan = next(p for p in plans if p.is_active and p.price_toman > 0)
        student = User(
            phone_number="09120001122",
            full_name="دانش‌آموز تست",
            role="student",
            password_hash=hash_password("TestPass123!"),
            is_active=True,
        )
        seed_sess.add(student)
        await seed_sess.commit()
        await seed_sess.refresh(student)

    captured: dict[str, str] = {}

    class _SpyProvider:
        provider_name = "demo"

        async def create_payment(self, *, transaction_id, amount_toman, description, callback_url, mobile=None):
            captured["callback_url"] = callback_url
            captured["tx_id"] = transaction_id
            return SimpleNamespace(
                authority="AUTH-TEST-1",
                ref_id=None,
                status="redirect",
                payment_url=f"https://pay.example.test/{transaction_id}",
                is_demo=True,
                raw_response={"ok": True},
            )

    monkeypatch.setattr(plans_api, "get_payment_provider", lambda _s: _SpyProvider())
    monkeypatch.setattr(
        plans_api,
        "get_settings",
        lambda: SimpleNamespace(
            public_app_url="https://darsyar.example.ir",
            demo_mode=True,
            payment_provider="demo",
        ),
    )

    async def override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[plans_api.require_student] = lambda: student
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.post("/api/v1/plans/checkout", json={"plan_code": active_plan.code})
            assert res.status_code == 200, res.text
            assert captured["callback_url"] == (
                f"https://darsyar.example.ir/app/account/upgrade?payment_tx={captured['tx_id']}"
            )
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(plans_api.require_student, None)
        await engine.dispose()
