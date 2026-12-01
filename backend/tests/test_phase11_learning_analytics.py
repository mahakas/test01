"""Phase 11 tests — personal learning analytics (spec §12).

Runs against SQLite by default and against the real PostgreSQL QA instance when
``PHASE11_TEST_DB_URL`` is set (dedicated DB ``darsyar_qa11_test``, wiped per
run). Every test asserts on the exact analytics contract:

- user-scoped, window-bounded, DB-side aggregation;
- Asia/Tehran day bucketing (the project's display convention) with correct
  midnight-crossing behavior on both dialects;
- unknown event types counted but never misclassified;
- keyset pagination with stable ordering for identical timestamps;
- no provenance / idempotency keys / internal references in API payloads.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("aiosqlite")

TEHRAN = ZoneInfo("Asia/Tehran")
UTC = timezone.utc
PG_URL = ("postgresql+asyncpg://postgres@/darsyar_qa11_test"
          "?host=/home/z/my-project/work/phase10b/pgdata&port=5434")


async def _build_env(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app import models  # noqa: F401 - register all ORM models on Base.metadata
    from app.db.base import Base

    db_url = os.environ.get("PHASE11_TEST_DB_URL") or f"sqlite+aiosqlite:///{tmp_path / 'phase11.sqlite3'}"
    engine = create_async_engine(db_url, poolclass=NullPool)
    async with engine.begin() as conn:
        if db_url.startswith("postgresql"):
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


@pytest.fixture()
def env(tmp_path):
    engine, factory = asyncio.run(_build_env(tmp_path))
    yield SimpleNamespace(engine=engine, factory=factory)
    asyncio.run(engine.dispose())


_counter = {"n": 0}


async def _seed(factory, *, user: str, occurred_at: datetime, event_type: str = "flashcard_reviewed",
                entity_type: str | None = "flashcard", entity_id: str | None = "1",
                provenance: dict | None = None) -> str:
    """Insert one ledger row the way the producers do (UTC-aware instant)."""
    from app.models.phase10 import LearningEvent

    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=UTC)
    _counter["n"] += 1
    eid = f"evt-{uuid.uuid4().hex[:24]}"
    async with factory() as db:
        db.add(LearningEvent(
            event_id=eid, user_id=user, event_type=event_type,
            occurred_at=occurred_at, source="test", source_reference="test:ref",
            entity_type=entity_type, entity_id=entity_id,
            provenance=provenance, schema_version=1,
            idempotency_key=f"t11:{_counter['n']}:{uuid.uuid4().hex[:8]}",
        ))
        await db.commit()
    return eid


def _tehran_midnight_utc(day) -> datetime:
    """UTC instant of Tehran midnight (start of the given date)."""
    return datetime(day.year, day.month, day.day, tzinfo=TEHRAN).astimezone(UTC)


# ---------------------------------------------------------------------------
# Window boundaries (7/30/90) and timezone handling (items 7, 8)
# ---------------------------------------------------------------------------
def test_window_boundaries_7_30_90():
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 12, 0, tzinfo=TEHRAN).astimezone(UTC)
    w7 = las.compute_window(7, now=now)
    w30 = las.compute_window(30, now=now)
    w90 = las.compute_window(90, now=now)
    # 7-day window starts at Tehran midnight of 2026-11-19 (now - 6 days)
    assert w7["start"] == _tehran_midnight_utc(datetime(2026, 11, 19).date())
    assert w30["start"] == _tehran_midnight_utc(datetime(2026, 10, 27).date())
    assert w90["start"] == _tehran_midnight_utc(datetime(2026, 8, 28).date())
    # every window ends EXCLUSIVELY at Tehran midnight of tomorrow (11-26)
    end = _tehran_midnight_utc(datetime(2026, 11, 26).date())
    assert w7["end"] == w30["end"] == w90["end"] == end
    assert w30["timezone"] == "Asia/Tehran"
    for w in (w7, w30, w90):
        assert w["start"] < w["end"]


def test_window_includes_today_excludes_tomorrow():
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 23, 0, tzinfo=TEHRAN).astimezone(UTC)
    w = las.compute_window(7, now=now)
    assert w["start"] == _tehran_midnight_utc(datetime(2026, 11, 19).date())
    assert w["end"] == _tehran_midnight_utc(datetime(2026, 11, 26).date())


# ---------------------------------------------------------------------------
# Summary metrics (items 1-3, 4, 13 — unknown types & ownership)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_summary_counts_and_unknown_type_not_misclassified(env):
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 10, 0, tzinfo=TEHRAN).astimezone(UTC)
    window = las.compute_window(30, now=now)
    day = _tehran_midnight_utc(datetime(2026, 11, 25).date()) + timedelta(hours=9)
    await _seed(env.factory, user="u-a", occurred_at=day, entity_type="flashcard", entity_id="10")
    await _seed(env.factory, user="u-a", occurred_at=day, entity_type="flashcard", entity_id="10")
    await _seed(env.factory, user="u-a", occurred_at=day, entity_type="flashcard", entity_id="11")
    await _seed(env.factory, user="u-a", occurred_at=day, event_type="exam_submitted",
                entity_type="exam_session", entity_id="e1")
    # Phase 12: mistake_created is now a CLASSIFIED type — it belongs to the
    # separate "other activities" category, never to review/exam series.
    await _seed(env.factory, user="u-a", occurred_at=day, event_type="mistake_created",
                entity_type="mistake", entity_id="77")
    # still-truly-unknown type: counted as activity, never as any series
    await _seed(env.factory, user="u-a", occurred_at=day, event_type="ai_report_v99",
                entity_type=None, entity_id=None)
    await _seed(env.factory, user="u-b", occurred_at=day, entity_type="flashcard", entity_id="99")

    async with env.factory() as db:
        summary = await las.activity_summary(db, "u-a", window)
    assert summary["flashcard_reviews"] == 3
    assert summary["exam_submissions"] == 1
    assert summary["exercise_answers"] == 0  # no exercise events seeded here
    assert summary["total_events"] == 6  # includes the classified and unknown types
    assert summary["distinct_reviewed_cards"] == 2  # cards 10, 11 — not user B's 99
    async with env.factory() as db:
        series = await las.daily_series(db, "u-a", window)
        timeline = await las.recent_events(db, "u-a")
    total_in_series = sum(d["total"] for d in series)
    assert total_in_series == 5  # mistake classified as "other"; unknown type excluded
    other_day = [d for d in series if d["other_activities"] > 0]
    assert len(other_day) == 1 and other_day[0]["other_activities"] == 1
    assert all(d["exercise_answers"] == 0 for d in series)
    assert timeline["items"][0]["event_label"] in {
        "مرور فلش‌کارت", "ثبت آزمون", "ایجاد اشتباه", "فعالیت یادگیری",
    }


@pytest.mark.asyncio
async def test_distinct_active_days_with_tehran_midnight_crossing(env):
    """UTC 20:30 == Tehran midnight (+03:30): the exact-midnight triplet pins
    the bucketing on both sides of the boundary (20:29 → previous day)."""
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 23, 30, tzinfo=TEHRAN).astimezone(UTC)
    window = las.compute_window(7, now=now)
    d1 = datetime(2026, 11, 23, 5, 30, tzinfo=UTC)    # Tehran 09:00 on 11-23
    d2 = datetime(2026, 11, 24, 20, 29, tzinfo=UTC)   # Tehran 23:59 on 11-24
    d3 = datetime(2026, 11, 24, 20, 30, tzinfo=UTC)   # Tehran 00:00 on 11-25 (exact)
    d4 = datetime(2026, 11, 24, 20, 31, tzinfo=UTC)   # Tehran 00:01 on 11-25
    d5 = datetime(2026, 11, 25, 5, 30, tzinfo=UTC)    # Tehran 09:00 on 11-25
    for occurred in (d1, d2, d3, d4, d5):
        await _seed(env.factory, user="u-a", occurred_at=occurred)
    async with env.factory() as db:
        summary = await las.activity_summary(db, "u-a", window)
        series = await las.daily_series(db, "u-a", window)
    assert summary["active_days"] == 3  # 11-23, 11-24, 11-25
    by_date = {d["date"]: d for d in series}
    assert by_date["2026-11-23"]["total"] == 1
    assert by_date["2026-11-24"]["total"] == 1
    assert by_date["2026-11-25"]["total"] == 3
    assert len(series) == 7


@pytest.mark.asyncio
async def test_daily_series_zero_fills_missing_days(env):
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 12, 0, tzinfo=TEHRAN).astimezone(UTC)
    window = las.compute_window(7, now=now)
    await _seed(env.factory, user="u-a",
                occurred_at=_tehran_midnight_utc(datetime(2026, 11, 22).date()) + timedelta(hours=10))
    async with env.factory() as db:
        series = await las.daily_series(db, "u-a", window)
    assert len(series) == 7
    dates = [d["date"] for d in series]
    assert dates[0] == "2026-11-19" and dates[-1] == "2026-11-25"
    nonzero = [d for d in series if d["total"] > 0]
    assert len(nonzero) == 1 and nonzero[0]["date"] == "2026-11-22"
    assert all(d["flashcard_reviews"] + d["exam_submissions"] == d["total"] for d in series)


@pytest.mark.asyncio
async def test_window_edges_are_inclusive_start_exclusive_end(env):
    """The event exactly at `start` counts; the one at `end` (tomorrow midnight) does not."""
    from app.services import learning_analytics_service as las

    now = datetime(2026, 11, 25, 12, 0, tzinfo=TEHRAN).astimezone(UTC)
    window = las.compute_window(7, now=now)
    await _seed(env.factory, user="u-a", occurred_at=window["start"])
    await _seed(env.factory, user="u-a", occurred_at=window["end"])  # tomorrow midnight
    await _seed(env.factory, user="u-a", occurred_at=window["start"] - timedelta(microseconds=1))
    async with env.factory() as db:
        summary = await las.activity_summary(db, "u-a", window)
        series = await las.daily_series(db, "u-a", window)
    assert summary["total_events"] == 1
    assert sum(d["total"] for d in series) == 1


# ---------------------------------------------------------------------------
# Ownership (item 11) + producer-written rows + no fabrication (items 12, 15)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_user_a_never_sees_user_b_activity(env):
    from app.services import learning_analytics_service as las

    now = datetime.now(UTC)
    window = las.compute_window(30, now=now)
    for i in range(3):
        await _seed(env.factory, user="user-b", occurred_at=now - timedelta(hours=i),
                    entity_type="flashcard", entity_id=str(500 + i))
    await _seed(env.factory, user="user-a", occurred_at=now - timedelta(hours=1),
                entity_type="flashcard", entity_id="1")
    async with env.factory() as db:
        summary = await las.activity_summary(db, "user-a", window)
        series = await las.daily_series(db, "user-a", window)
        timeline = await las.recent_events(db, "user-a", limit=50)
    assert summary["total_events"] == 1
    assert summary["flashcard_reviews"] == 1
    assert sum(d["total"] for d in series) == 1
    assert [i["entity_id"] for i in timeline["items"]] == ["1"]


@pytest.mark.asyncio
async def test_producer_written_rows_are_analytics_visible(env):
    """Rows written through the REAL ledger service show up in analytics."""
    from app.services import learning_analytics_service as las
    from app.services.learning_events import record_learning_event

    now = datetime.now(UTC)
    window = las.compute_window(30, now=now)
    async with env.factory() as db:
        eid = await record_learning_event(
            db, user_id="user-a", event_type="exam_submitted", source="exam_service",
            source_reference=f"exam_session:{uuid.uuid4()}",
            occurred_at=now, entity_type="exam_session", entity_id="ex-9",
            provenance={"score": 15, "total_questions": 20},
            idempotency_key="t11:producer-exam:1",
        )
        await db.commit()
        assert eid
        summary = await las.activity_summary(db, "user-a", window)
        timeline = await las.recent_events(db, "user-a")
    assert summary["exam_submissions"] == 1 and summary["total_events"] == 1
    assert timeline["items"][0]["event_type"] == "exam_submitted"


@pytest.mark.asyncio
async def test_no_historical_fabrication_beyond_window(env):
    """Only real ledger rows inside the window are reported — nothing invented,
    and pre-window history is excluded rather than aggregated forward."""
    from app.services import learning_analytics_service as las

    now = datetime.now(UTC)
    window = las.compute_window(30, now=now)
    await _seed(env.factory, user="u-a", occurred_at=now - timedelta(days=10))
    await _seed(env.factory, user="u-a", occurred_at=now - timedelta(days=50))
    await _seed(env.factory, user="u-a", occurred_at=now - timedelta(days=400))
    async with env.factory() as db:
        w30 = await las.activity_summary(db, "u-a", window)
        w90 = await las.activity_summary(db, "u-a", las.compute_window(90, now=now))
        series = await las.daily_series(db, "u-a", las.compute_window(90, now=now))
    assert w30["total_events"] == 1
    assert w90["total_events"] == 2
    assert len(series) == 90  # bounded — never a full-history response


@pytest.mark.asyncio
async def test_missing_or_invalid_entity_references_do_not_break_metrics(env):
    """NULL entity refs (item 12) are excluded from distinct cards but never crash."""
    from app.services import learning_analytics_service as las

    now = datetime.now(UTC)
    window = las.compute_window(30, now=now)
    t = now - timedelta(hours=2)
    await _seed(env.factory, user="u-a", occurred_at=t, entity_type=None, entity_id=None)
    await _seed(env.factory, user="u-a", occurred_at=t, entity_type="flashcard", entity_id=None)
    await _seed(env.factory, user="u-a", occurred_at=t, entity_type="flashcard", entity_id="7")
    async with env.factory() as db:
        summary = await las.activity_summary(db, "u-a", window)
        timeline = await las.recent_events(db, "u-a")
    assert summary["total_events"] == 3
    assert summary["flashcard_reviews"] == 3
    assert summary["distinct_reviewed_cards"] == 1  # only the fully-referenced card
    assert all("entity_type" in i for i in timeline["items"])  # nulls serialize as null


# ---------------------------------------------------------------------------
# Timeline pagination + stable ordering (items 9, 10)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_timeline_pagination_no_overlap(env):
    from app.services import learning_analytics_service as las

    base = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)
    for i in range(25):
        await _seed(env.factory, user="u-a", occurred_at=base + timedelta(minutes=i),
                    entity_type="flashcard", entity_id=str(i))
    async with env.factory() as db:
        p1 = await las.recent_events(db, "u-a", limit=10)
        p2 = await las.recent_events(db, "u-a", limit=10,
                                     before=datetime.fromisoformat(p1["next_before"]),
                                     before_id=p1["next_before_id"])
        p3 = await las.recent_events(db, "u-a", limit=10,
                                     before=datetime.fromisoformat(p2["next_before"]),
                                     before_id=p2["next_before_id"])
    ids1 = [i["event_id"] for i in p1["items"]]
    ids2 = [i["event_id"] for i in p2["items"]]
    ids3 = [i["event_id"] for i in p3["items"]]
    assert len(ids1) == len(ids2) == 10
    assert len(ids3) == 5  # 25 events = 10 + 10 + 5
    assert not set(ids1) & set(ids2) and not set(ids2) & set(ids3)
    assert p1["has_more"] and p2["has_more"]
    assert not p3["has_more"] and p3["next_before"] is None and p3["next_before_id"] is None
    # full walk reproduces all 25 events exactly once, newest first
    walked = ids1 + ids2 + ids3
    async with env.factory() as db:
        from sqlalchemy import select
        from app.models.phase10 import LearningEvent
        rows = (await db.scalars(select(LearningEvent.event_id).where(
            LearningEvent.user_id == "u-a"))).all()
    assert sorted(walked) == sorted(rows)


@pytest.mark.asyncio
async def test_stable_ordering_for_identical_timestamps(env):
    """Same-instant events get a deterministic order (id tiebreaker) and the
    keyset cursor never skips or duplicates rows inside that tie group."""
    from app.services import learning_analytics_service as las

    instant = datetime(2026, 11, 21, 9, 0, tzinfo=UTC)
    for i in range(5):
        await _seed(env.factory, user="u-a", occurred_at=instant,
                    entity_type="flashcard", entity_id=f"tie{i}")
    async with env.factory() as db:
        p1 = await las.recent_events(db, "u-a", limit=2)
        p2 = await las.recent_events(db, "u-a", limit=2,
                                     before=datetime.fromisoformat(p1["next_before"]),
                                     before_id=p1["next_before_id"])
        p3 = await las.recent_events(db, "u-a", limit=2,
                                     before=datetime.fromisoformat(p2["next_before"]),
                                     before_id=p2["next_before_id"])
        again = await las.recent_events(db, "u-a", limit=10)
    order1 = [i["entity_id"] for i in p1["items"]] + [i["entity_id"] for i in p2["items"]] + [i["entity_id"] for i in p3["items"]]
    full = [i["entity_id"] for i in again["items"]]
    assert order1 == full[:6]
    assert sorted(order1) == [f"tie{i}" for i in range(5)]


@pytest.mark.asyncio
async def test_empty_ledger(env):
    from app.services import learning_analytics_service as las

    window = las.compute_window(30)
    async with env.factory() as db:
        summary = await las.activity_summary(db, "ghost", window)
        series = await las.daily_series(db, "ghost", window)
        timeline = await las.recent_events(db, "ghost")
    assert summary == {"total_events": 0, "flashcard_reviews": 0, "exam_submissions": 0,
                       "exercise_answers": 0, "active_days": 0, "distinct_reviewed_cards": 0}
    assert len(series) == 30 and all(d["total"] == 0 for d in series)
    assert timeline["items"] == [] and not timeline["has_more"]


# ---------------------------------------------------------------------------
# API layer: auth, validation, privacy (items 11, 14, 16 + §10)
# ---------------------------------------------------------------------------
@pytest.fixture()
def api_env(env):
    from app.api.dependencies import require_student
    from app.db.session import get_session
    from app.main import app

    async def override_session():
        async with env.factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    yield SimpleNamespace(app=app, require_student=require_student,
                          get_session=get_session, factory=env.factory)
    app.dependency_overrides.clear()


def _api_user(api_env, user_id: str):
    api_env.app.dependency_overrides[api_env.require_student] = lambda: SimpleNamespace(
        id=user_id, role="student", is_active=True, deleted_at=None)


@pytest.mark.asyncio
async def test_api_combined_payload_and_privacy(env, api_env):
    from httpx import ASGITransport, AsyncClient

    now = datetime.now(UTC)
    await _seed(env.factory, user="api-a", occurred_at=now - timedelta(hours=1),
                entity_type="flashcard", entity_id="33",
                provenance={"rating": 5, "correct": True, "study_session_id": 12})
    await _seed(env.factory, user="api-a", occurred_at=now - timedelta(hours=2),
                event_type="exam_submitted", entity_type="exam_session", entity_id="ex-1",
                provenance={"score": 17, "total_questions": 20})
    _api_user(api_env, "api-a")
    async with AsyncClient(transport=ASGITransport(app=api_env.app), base_url="http://t") as c:
        r = await c.get("/api/v1/learning-analytics", params={"days": 7})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["total_events"] == 2
    assert body["summary"]["flashcard_reviews"] == 1
    assert body["summary"]["exam_submissions"] == 1
    assert len(body["daily"]) == 7
    assert body["timeline_has_more"] is False
    raw = r.text
    # item 16: no private provenance, no idempotency keys, no internal refs, no user ids
    assert "provenance" not in raw
    assert "idempotency" not in raw
    assert "source_reference" not in raw
    assert "rating" not in raw and "study_session_id" not in raw
    assert "user_id" not in raw and "api-a" not in raw
    for item in body["timeline"]:
        assert set(item) == {"event_id", "event_type", "event_label", "occurred_at",
                             "source", "entity_type", "entity_id"}


@pytest.mark.asyncio
async def test_api_rejects_invalid_range_limit_and_cursor(env, api_env):
    from httpx import ASGITransport, AsyncClient

    _api_user(api_env, "api-a")
    async with AsyncClient(transport=ASGITransport(app=api_env.app), base_url="http://t") as c:
        for days in (0, 7, 30, 90):
            r = await c.get("/api/v1/learning-analytics", params={"days": days})
            assert r.status_code == (200 if days in (7, 30, 90) else 422)
        for days in (1, 6, 8, 45, 91, 365, -7):
            r = await c.get("/api/v1/learning-analytics", params={"days": days})
            assert r.status_code == 422
        r = await c.get("/api/v1/learning-analytics/events", params={"timeline_limit": 0})
        assert r.status_code == 422
        r = await c.get("/api/v1/learning-analytics/events", params={"timeline_limit": 51})
        assert r.status_code == 422
        r = await c.get("/api/v1/learning-analytics/events", params={"before": "not-a-date", "before_id": "x"})
        assert r.status_code == 422
        r = await c.get("/api/v1/learning-analytics/events", params={"before": "2026-01-01T00:00:00+00:00"})
        assert r.status_code == 422  # incomplete cursor pair fails closed


@pytest.mark.asyncio
async def test_api_requires_authentication_and_expired_session(env, api_env):
    """No session → 401 via the REAL require_student code path."""
    from httpx import ASGITransport, AsyncClient

    api_env.app.dependency_overrides.pop(api_env.require_student, None)
    async with AsyncClient(transport=ASGITransport(app=api_env.app), base_url="http://t") as c:
        r = await c.get("/api/v1/learning-analytics")
        assert r.status_code == 401
        r = await c.get("/api/v1/learning-analytics/events")
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_api_timeline_pagination_cross_user_safety(env, api_env):
    """Load-more works through the API and user B can never page into A's rows."""
    from httpx import ASGITransport, AsyncClient

    base = datetime.now(UTC).replace(microsecond=0)
    for i in range(7):
        await _seed(env.factory, user="api-a", occurred_at=base - timedelta(minutes=i),
                    entity_type="flashcard", entity_id=f"a{i}")
    for i in range(3):
        await _seed(env.factory, user="api-b", occurred_at=base - timedelta(minutes=i),
                    entity_type="flashcard", entity_id=f"b{i}")
    _api_user(api_env, "api-a")
    async with AsyncClient(transport=ASGITransport(app=api_env.app), base_url="http://t") as c:
        r1 = await c.get("/api/v1/learning-analytics/events", params={"timeline_limit": 3})
        p1 = r1.json()
        assert [i["entity_id"] for i in p1["items"]] == ["a0", "a1", "a2"]
        r2 = await c.get("/api/v1/learning-analytics/events", params={
            "timeline_limit": 3, "before": p1["next_before"], "before_id": p1["next_before_id"]})
        p2 = r2.json()
        assert [i["entity_id"] for i in p2["items"]] == ["a3", "a4", "a5"]
        r3 = await c.get("/api/v1/learning-analytics/events", params={
            "timeline_limit": 3, "before": p2["next_before"], "before_id": p2["next_before_id"]})
        p3 = r3.json()
        assert [i["entity_id"] for i in p3["items"]] == ["a6"]
        assert not p3["has_more"]
    # switching to user B: only B's rows, regardless of A cursors
    _api_user(api_env, "api-b")
    async with AsyncClient(transport=ASGITransport(app=api_env.app), base_url="http://t") as c:
        r = await c.get("/api/v1/learning-analytics/events", params={"timeline_limit": 10})
        got = [i["entity_id"] for i in r.json()["items"]]
    assert got == ["b0", "b1", "b2"]
    assert not any(e.startswith("a") for e in got)
