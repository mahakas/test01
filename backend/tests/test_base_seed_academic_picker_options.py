"""Base seed alone must make every track selectable in the academic picker.

Regression: choosing «فنی‌وحرفه‌ای» or «کاردانش» left «زمینه» empty and «رشته»
permanently disabled, because grounds/programs only existed after the separate
1405–1406 catalog import. The base seed now creates them from the same owner
reference list (same codes), and the import must reuse — not duplicate — them.
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.academic_profile import _picker_options
from app.db.base import Base
from app.db.catalog_seed import program_specs, seed_education_catalog_1405_1406
from app.db.seed import seed_curriculum_taxonomy, seed_grades, seed_majors
from app.models.catalog import EducationGround
from app.models.curriculum import EducationBranch, FieldOfStudy

EXPECTED_GROUNDS = {"industry", "services", "art", "agriculture"}


@pytest.fixture
async def base_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await session.commit()
        yield session
    await engine.dispose()


async def test_base_seed_creates_grounds_and_programs_for_every_track(base_session: AsyncSession):
    session = base_session
    for branch_code in ("technical_vocational", "kar_danesh"):
        branch = await session.scalar(
            select(EducationBranch).where(EducationBranch.code == branch_code)
        )
        grounds = (
            await session.scalars(select(EducationGround).where(EducationGround.branch_id == branch.id))
        ).all()
        assert {g.code for g in grounds} == EXPECTED_GROUNDS
        assert all(g.is_active for g in grounds)
        ground_ids = {g.id for g in grounds}
        programs = (
            await session.scalars(select(FieldOfStudy).where(FieldOfStudy.branch_id == branch.id))
        ).all()
        assert programs
        # every program hangs off one of the branch's grounds (Track -> Ground -> Program)
        assert all(p.ground_id in ground_ids and p.is_active for p in programs)

    vocational_total = await session.scalar(
        select(func.count(FieldOfStudy.id)).where(FieldOfStudy.ground_id.is_not(None))
    )
    assert vocational_total == len(program_specs())
    ground_total = await session.scalar(select(func.count(EducationGround.id)))
    assert ground_total == 8  # 2 tracks × 4 grounds


async def test_picker_options_expose_a_selectable_ground_and_program_per_track(
    base_session: AsyncSession,
):
    options = await _picker_options(base_session)
    branches = {b["code"]: b for b in options["branches"]}

    assert branches["theoretical"]["uses_grounds"] is False
    assert [g for g in options["grounds"] if g["branch_code"] == "theoretical"] == []

    for branch_code in ("technical_vocational", "kar_danesh"):
        assert branches[branch_code]["uses_grounds"] is True
        grounds = [g for g in options["grounds"] if g["branch_code"] == branch_code]
        assert {g["code"] for g in grounds} == EXPECTED_GROUNDS
        for ground in grounds:
            programs = [
                p
                for p in options["programs"]
                if p["branch_code"] == branch_code and p["ground_code"] == ground["code"]
            ]
            assert programs, f"{branch_code}/{ground['code']} exposes no program to pick"
            assert all(p["is_theoretical"] is False for p in programs)


async def test_base_seed_is_idempotent_and_catalog_import_reuses_its_codes(
    base_session: AsyncSession,
):
    session = base_session
    await seed_curriculum_taxonomy(session)
    await session.commit()
    field_count = await session.scalar(select(func.count(FieldOfStudy.id)))
    ground_count = await session.scalar(select(func.count(EducationGround.id)))
    assert field_count == 4 + len(program_specs())
    assert ground_count == 8

    stats = await seed_education_catalog_1405_1406(session)
    assert stats.counts.get("programs_created", 0) == 0
    assert stats.counts.get("grounds_created", 0) == 0
    assert await session.scalar(select(func.count(FieldOfStudy.id))) == field_count
    assert await session.scalar(select(func.count(EducationGround.id))) == ground_count
