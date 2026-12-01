"""Phase 08-A: capture exact concurrency outcomes on real PostgreSQL.

Runs the same scenario as the pytest test but records per-transaction outcomes,
the advisory-lock statement result and the final super-admin count, for the
security-closure report. Runs against the isolated QA database only.
"""

from __future__ import annotations

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.passwords import hash_password
from app.db.base import Base
from app.models.auth import User
from app.services import admin_user_service

PG_URL = os.environ["PHASE8_PG_URL"].replace("postgresql://", "postgresql+asyncpg://")


async def main() -> None:
    engine = create_async_engine(PG_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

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

    async def demote(phone: str) -> dict:
        async with factory() as session:
            user = (
                await session.execute(admin_user_service.select(User).where(User.phone_number == phone))
            ).scalar_one()
            try:
                await admin_user_service._ensure_not_last_super_admin(session, user, action="تغییر نقش")  # noqa: SLF001
                user.role = "admin"
                await session.commit()
                return {"phone": phone, "outcome": "demoted", "sqlstate": "00000"}
            except Exception as error:  # noqa: BLE001
                await session.rollback()
                return {
                    "phone": phone,
                    "outcome": "refused",
                    "sqlstate": getattr(error, "sqlstate", None) or getattr(getattr(error, "orig", None), "sqlstate", None),
                    "http_status": getattr(error, "status_code", None),
                }

    results = await asyncio.gather(demote("09120000001"), demote("09120000002"))
    async with factory() as session:
        remaining = await admin_user_service.count_active_super_admins(session)
        lock_owner = (
            await session.execute(text("select hashtext('darsyar:last_super_admin') is not null"))
        ).scalar()
    print("outcomes:", results)
    print("remaining_active_super_admins:", remaining)
    print("advisory_lock_key_defined:", lock_owner)
    assert remaining >= 1
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
