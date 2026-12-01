"""Phase 11 personal learning analytics: DB-side aggregation over the ledger.

Read-only analytics over the Phase 10 ``learning_events`` ledger. The service
never writes to the ledger, never loads full history into Python for totals,
and never returns private payloads (provenance, idempotency keys, internal
source references).

Timezone contract (§4.2 of the phase spec): the backend stores UTC instants;
there is no per-user timezone preference in the data model, so day bucketing
uses the project's established display timezone — ``Asia/Tehran``, the default
of the frontend ``formatDateTime`` helper in ``frontend/lib/i18n.ts``. Iran has
no DST since 2022 (fixed +03:30); PostgreSQL buckets with the IANA zone name,
SQLite with the equivalent fixed ``+210 minutes`` modifier (3 h 30 m; SQLite
stores UTC wall-clock without an offset suffix) — both are pinned
to identical boundary behavior by tests.

Range contract: only 7/30/90 days are allowed (validated server-side), the
window is ``[Tehran midnight of (today - (days-1)), Tehran midnight of
tomorrow)`` — bounded, timezone-safe, never full history.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase10 import LearningEvent

DISPLAY_TIMEZONE = "Asia/Tehran"
_TEHRAN = ZoneInfo(DISPLAY_TIMEZONE)
ALLOWED_RANGE_DAYS: tuple[int, ...] = (7, 30, 90)
DEFAULT_RANGE_DAYS = 30
DEFAULT_TIMELINE_LIMIT = 20
MAX_TIMELINE_LIMIT = 50

# Persian labels for the event types currently produced by the app. Phase 12
# adds four classified types (exercise answers, mistake creation/resolution,
# learning evidence). Anything else is displayed with the generic fallback
# label — unknown event types are never misclassified.
EVENT_LABELS: dict[str, str] = {
    "flashcard_reviewed": "مرور فلش‌کارت",
    "exam_submitted": "ثبت آزمون",
    "exercise_answered": "پاسخ تمرین",
    "mistake_created": "ایجاد اشتباه",
    "mistake_resolved": "رفع اشتباه",
    "learning_evidence_recorded": "ثبت شاهد یادگیری",
}
GENERIC_EVENT_LABEL = "فعالیت یادگیری"

# Daily-series categories (Phase 12 §7): the three learning activities keep
# their own series; mistake/evidence bookkeeping events form a clearly labeled
# separate category so practice attempts are never confused with them.
OTHER_ACTIVITY_TYPES: frozenset[str] = frozenset({
    "mistake_created",
    "mistake_resolved",
    "learning_evidence_recorded",
})


def _tehran_day_expr(dialect_name: str):
    """SQL expression mapping an event instant to its Asia/Tehran calendar day.

    PostgreSQL uses the IANA zone name; SQLite has no timezone database, so the
    equivalent fixed offset (+03:30 = +210 minutes) is applied to the stored
    UTC value. Both produce a ``date`` value.
    """
    if dialect_name == "postgresql":
        return func.date(func.timezone(DISPLAY_TIMEZONE, LearningEvent.occurred_at))
    return func.date(LearningEvent.occurred_at, "+210 minutes")


def compute_window(days: int, *, now: datetime | None = None) -> dict[str, Any]:
    """Bounded [start, end) UTC window covering the last ``days`` Tehran days.

    ``now`` is injectable for tests. The window starts at Tehran midnight of
    ``today - (days - 1)`` and ends at Tehran midnight of tomorrow (exclusive),
    so "today" is always included and boundaries stay timezone-safe.
    """
    now_tehran = (now or datetime.now(timezone.utc)).astimezone(_TEHRAN)
    today = now_tehran.date()
    start_tehran = datetime(
        (today - timedelta(days=days - 1)).year,
        (today - timedelta(days=days - 1)).month,
        (today - timedelta(days=days - 1)).day,
        tzinfo=_TEHRAN,
    )
    end_tehran = datetime(
        today.year, today.month, today.day, tzinfo=_TEHRAN
    ) + timedelta(days=1)
    start_utc = start_tehran.astimezone(timezone.utc)
    end_utc = end_tehran.astimezone(timezone.utc)
    return {
        "days": days,
        "start": start_utc,
        "end": end_utc,
        "start_iso": start_utc.isoformat(),
        "end_iso": end_utc.isoformat(),
        "timezone": DISPLAY_TIMEZONE,
    }


def _user_window_filters(user_id: str, window: dict[str, Any]) -> list:
    return [
        LearningEvent.user_id == user_id,
        LearningEvent.occurred_at >= window["start"],
        LearningEvent.occurred_at < window["end"],
    ]


async def activity_summary(
    db: AsyncSession, user_id: str, window: dict[str, Any]
) -> dict[str, int | None]:
    """One aggregate query: totals, distinct Tehran days, distinct reviewed cards.

    ``distinct_reviewed_cards`` is only computed over rows with
    ``entity_type == "flashcard"`` — the verified producer contract. If an
    event type ever stops filling entity references the metric degrades to the
    counted subset; it is reported as-is, never guessed.
    """
    day_expr = _tehran_day_expr(db.bind.dialect.name)
    from sqlalchemy import case

    stmt = select(
        func.count(LearningEvent.id).label("total_events"),
        func.sum(
            case((LearningEvent.event_type == "flashcard_reviewed", 1), else_=0)
        ).label("flashcard_reviews"),
        func.sum(
            case((LearningEvent.event_type == "exam_submitted", 1), else_=0)
        ).label("exam_submissions"),
        func.sum(
            case((LearningEvent.event_type == "exercise_answered", 1), else_=0)
        ).label("exercise_answers"),
        func.count(func.distinct(day_expr)).label("active_days"),
        func.count(
            func.distinct(
                case(
                    (
                        (LearningEvent.event_type == "flashcard_reviewed")
                        & (LearningEvent.entity_type == "flashcard"),
                        LearningEvent.entity_id,
                    ),
                    else_=None,
                )
            )
        ).label("distinct_reviewed_cards"),
    ).where(*_user_window_filters(user_id, window))
    row = (await db.execute(stmt)).one()
    return {
        "total_events": int(row.total_events or 0),
        "flashcard_reviews": int(row.flashcard_reviews or 0),
        "exam_submissions": int(row.exam_submissions or 0),
        # Phase 12 (additive): practice-question answers from the mistake-bank
        # practice flow.
        "exercise_answers": int(row.exercise_answers or 0),
        "active_days": int(row.active_days or 0),
        # None ⇒ "not reliably computable" per §5; the API renders "—".
        "distinct_reviewed_cards": (
            int(row.distinct_reviewed_cards) if row.distinct_reviewed_cards is not None else None
        ),
    }


async def daily_series(
    db: AsyncSession, user_id: str, window: dict[str, Any]
) -> list[dict[str, Any]]:
    """Per-Tehran-day activity counts, zero-filled across the window.

    Phase 12 (additive): ``exercise_answers`` is its own series; the mistake /
    evidence bookkeeping events form a separate ``other_activities`` category
    (never mixed into the practice/exam/review series). Unrecognized event
    types stay out of all series. Aggregation happens in SQL (GROUP BY the
    Tehran-day expression); Python only fills the (bounded, ≤ 90) missing days
    with zeros so days without events appear on the chart.
    """
    dialect = db.bind.dialect.name
    day_expr = _tehran_day_expr(dialect).label("day")
    from sqlalchemy import case

    stmt = (
        select(
            day_expr,
            func.sum(
                case((LearningEvent.event_type == "flashcard_reviewed", 1), else_=0)
            ).label("flashcard_reviews"),
            func.sum(
                case((LearningEvent.event_type == "exam_submitted", 1), else_=0)
            ).label("exam_submissions"),
            func.sum(
                case((LearningEvent.event_type == "exercise_answered", 1), else_=0)
            ).label("exercise_answers"),
            func.sum(
                case((LearningEvent.event_type.in_(OTHER_ACTIVITY_TYPES), 1), else_=0)
            ).label("other_activities"),
        )
        .where(*_user_window_filters(user_id, window))
        .group_by(day_expr)
        .order_by(day_expr)
    )
    rows = {
        str(day): (int(rv or 0), int(ex or 0), int(ea or 0), int(oa or 0))
        for day, rv, ex, ea, oa in (await db.execute(stmt)).all()
    }

    start_tehran = window["start"].astimezone(_TEHRAN).date()
    series: list[dict[str, Any]] = []
    for offset in range(window["days"]):
        day = start_tehran + timedelta(days=offset)
        key = day.isoformat()
        reviews, exams, exercises, other = rows.get(key, (0, 0, 0, 0))
        series.append({
            "date": key,
            "flashcard_reviews": reviews,
            "exam_submissions": exams,
            "exercise_answers": exercises,
            "other_activities": other,
            "total": reviews + exams + exercises + other,
        })
    return series


def event_description(event_type: str) -> str:
    return EVENT_LABELS.get(event_type, GENERIC_EVENT_LABEL)


async def recent_events(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int = DEFAULT_TIMELINE_LIMIT,
    before: datetime | None = None,
    before_id: str | None = None,
) -> dict[str, Any]:
    """Keyset-paginated timeline (occurred_at DESC, id DESC), private fields stripped.

    Keyset pagination on ``(occurred_at, id)`` keeps ordering stable for events
    with identical timestamps and never uses OFFSET.
    """
    stmt: Select = select(LearningEvent).where(LearningEvent.user_id == user_id)
    if before is not None and before_id:
        stmt = stmt.where(
            (LearningEvent.occurred_at < before)
            | ((LearningEvent.occurred_at == before) & (LearningEvent.id < before_id))
        )
    stmt = stmt.order_by(LearningEvent.occurred_at.desc(), LearningEvent.id.desc()).limit(limit + 1)
    rows = (await db.scalars(stmt)).all()

    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "event_id": r.event_id,
            "event_type": r.event_type,
            "event_label": event_description(r.event_type),
            "occurred_at": r.occurred_at.isoformat(),
            "source": r.source,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
        }
        for r in rows
    ]
    next_before = rows[-1].occurred_at.isoformat() if has_more and rows else None
    next_before_id = rows[-1].id if has_more and rows else None
    return {
        "items": items,
        "has_more": has_more,
        "next_before": next_before,
        "next_before_id": next_before_id,
    }
