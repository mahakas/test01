"""Bayesian Knowledge Tracing (BKT) mastery engine (Phase 9 — T9.2).

Implements standard Corbett & Anderson (1995) BKT with partial-credit
soft-likelihood support for descriptive/essay questions:

    Given prior P(L_n) = p_know:
    - Binary correct:   P(L_n | obs=1) = p*(1-s) / (p*(1-s) + (1-p)*g)
    - Binary incorrect: P(L_n | obs=0) = p*s     / (p*s     + (1-p)*(1-g))
    - Partial credit c in [0, 1]:
        L_know    = c*(1-s) + (1-c)*s
        L_notknow = c*g     + (1-c)*(1-g)
        P(L_n | c) = p*L_know / (p*L_know + (1-p)*L_notknow)
      (reduces identically to binary at c=1 and c=0).
    - Learning transition:
        P(L_{n+1}) = P(L_n | obs) + (1 - P(L_n | obs)) * p_transit

Non-degeneracy constraint ``p_slip + p_guess < 1`` guarantees:
- ``P(L_n | obs=1) >= P(L_n)`` and ``P(L_n | obs=0) <= P(L_n)``
- ``0.0 <= P(L_{n+1}) <= 1.0`` always
- Monotonicity in prior ``p_know``, binary outcome, and partial credit ``c``.

Runs in ``shadow`` mode by default alongside ``mastery_service``'s legacy
weighted mean, and can be switched to ``blend``, ``bkt_only``, or ``off``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.learning_sciences import BktSkillState
from app.models.phase5 import MasteryChapterProgress

MAX_BATCH_STEPS = 200


@dataclass(frozen=True)
class BktParams:
    p_init: float = 0.20
    p_transit: float = 0.15
    p_slip: float = 0.10
    p_guess: float = 0.20

    def __post_init__(self) -> None:
        for name, val in (
            ("p_init", self.p_init),
            ("p_transit", self.p_transit),
            ("p_slip", self.p_slip),
            ("p_guess", self.p_guess),
        ):
            if math.isnan(val) or not (0.0 <= val <= 1.0):
                raise ValueError(f"{name} must be within [0.0, 1.0]")
        if self.p_slip + self.p_guess >= 1.0:
            raise ValueError("BKT non-degeneracy requires p_slip + p_guess < 1.0")


DEFAULT_BKT_PARAMS = BktParams()

COMPONENT_BKT_PARAMS: dict[str, BktParams] = {
    "exam": BktParams(p_init=0.20, p_transit=0.12, p_slip=0.08, p_guess=0.22),
    "flash": BktParams(p_init=0.20, p_transit=0.18, p_slip=0.10, p_guess=0.15),
    "solve": BktParams(p_init=0.20, p_transit=0.22, p_slip=0.10, p_guess=0.08),
    "essay": BktParams(p_init=0.20, p_transit=0.20, p_slip=0.08, p_guess=0.05),
    "objective": BktParams(p_init=0.20, p_transit=0.16, p_slip=0.09, p_guess=0.15),
}


def _clamp01(value: float) -> float:
    if math.isnan(value):
        return 0.0
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return float(value)


def params_for_component(component: str | None) -> BktParams:
    if component and component in COMPONENT_BKT_PARAMS:
        return COMPONENT_BKT_PARAMS[component]
    return DEFAULT_BKT_PARAMS


def bkt_posterior(
    p_know: float,
    is_correct: bool,
    *,
    p_slip: float = DEFAULT_BKT_PARAMS.p_slip,
    p_guess: float = DEFAULT_BKT_PARAMS.p_guess,
    credit_ratio: float | None = None,
) -> float:
    """Compute posterior ``P(L_n | obs)`` clamped strictly to ``[0.0, 1.0]``."""
    p = _clamp01(float(p_know))
    s = _clamp01(float(p_slip))
    g = _clamp01(float(p_guess))
    if s + g >= 1.0:
        raise ValueError("p_slip + p_guess must be < 1.0")

    c = _clamp01(float(credit_ratio)) if credit_ratio is not None else (1.0 if is_correct else 0.0)
    like_know = c * (1.0 - s) + (1.0 - c) * s
    like_not = c * g + (1.0 - c) * (1.0 - g)
    num = p * like_know
    den = num + (1.0 - p) * like_not
    if den <= 0.0:
        return p
    return _clamp01(num / den)


def bkt_update(
    p_know: float,
    is_correct: bool,
    params: BktParams | None = None,
    *,
    credit_ratio: float | None = None,
) -> float:
    """Apply posterior inference + learning transition, returning ``P(L_{n+1})``."""
    cfg = params or DEFAULT_BKT_PARAMS
    post = bkt_posterior(
        p_know,
        is_correct,
        p_slip=cfg.p_slip,
        p_guess=cfg.p_guess,
        credit_ratio=credit_ratio,
    )
    updated = post + (1.0 - post) * cfg.p_transit
    return round(_clamp01(updated), 6)


def bkt_update_batch(
    p_know: float,
    *,
    correct: int,
    total: int,
    params: BktParams | None = None,
) -> float:
    """Update ``p_know`` with a batch of ``correct`` successes out of ``total``.

    Interleaves successes and failures evenly using a Bresenham-like schedule so
    the posterior is not skewed by putting all misses at the end or beginning.
    """
    if total <= 0:
        return round(_clamp01(float(p_know)), 6)
    cfg = params or DEFAULT_BKT_PARAMS
    c = max(0, min(int(correct), int(total)))
    n = int(total)
    if n > MAX_BATCH_STEPS:
        c = round(c * (MAX_BATCH_STEPS / n))
        n = MAX_BATCH_STEPS

    p = _clamp01(float(p_know))
    acc = 0
    for _ in range(n):
        acc += c
        if acc >= n:
            acc -= n
            p = bkt_update(p, True, cfg)
        else:
            p = bkt_update(p, False, cfg)
    return round(_clamp01(p), 6)


def bkt_predict_correct(p_know: float, params: BktParams | None = None) -> float:
    """Predicted probability of answering the next item correctly."""
    cfg = params or DEFAULT_BKT_PARAMS
    p = _clamp01(float(p_know))
    pred = p * (1.0 - cfg.p_slip) + (1.0 - p) * cfg.p_guess
    return round(_clamp01(pred), 6)


def combine_mastery_score(
    weighted_score: float | None,
    bkt_p_know: float | None,
    *,
    mode: str = "shadow",
    blend_weight: float = 0.5,
) -> float | None:
    """Compute effective chapter mastery score for the configured BKT mode."""
    if mode == "bkt_only":
        if bkt_p_know is not None:
            return round(_clamp01(bkt_p_know), 4)
        return weighted_score
    if mode == "blend":
        if weighted_score is not None and bkt_p_know is not None:
            w = _clamp01(float(blend_weight))
            return round(_clamp01(w * bkt_p_know + (1.0 - w) * weighted_score), 4)
        return round(_clamp01(bkt_p_know), 4) if bkt_p_know is not None else weighted_score
    # "shadow" or "off": preserve exact legacy weighted mean.
    return weighted_score


def chapter_skill_key(chapter_number: int) -> str:
    return f"chapter:{int(chapter_number)}"


def objective_skill_key(objective_id: int) -> str:
    return f"objective:{int(objective_id)}"


def serialize_bkt_state(row: BktSkillState) -> dict[str, Any]:
    params = BktParams(
        p_init=float(row.p_init),
        p_transit=float(row.p_transit),
        p_slip=float(row.p_slip),
        p_guess=float(row.p_guess),
    )
    return {
        "id": row.id,
        "user_id": row.user_id,
        "book_id": row.book_id,
        "skill_key": row.skill_key,
        "chapter_number": row.chapter_number,
        "objective_id": row.objective_id,
        "p_know": round(_clamp01(float(row.p_know)), 4),
        "predicted_correct": round(bkt_predict_correct(float(row.p_know), params), 4),
        "params": {
            "p_init": float(row.p_init),
            "p_transit": float(row.p_transit),
            "p_slip": float(row.p_slip),
            "p_guess": float(row.p_guess),
        },
        "observations": int(row.observations or 0),
        "correct_count": int(row.correct_count or 0),
        "last_component": row.last_component,
        "last_observed_at": row.last_observed_at.isoformat() if row.last_observed_at else None,
    }


async def upsert_bkt_observation(
    session: AsyncSession,
    *,
    user_id: str,
    book_id: int,
    skill_key: str,
    chapter_number: int | None = None,
    objective_id: int | None = None,
    component: str = "exam",
    correct: int = 0,
    total: int = 0,
    credit_ratio: float | None = None,
    now: datetime | None = None,
) -> BktSkillState | None:
    """Record one (or a batch of) BKT observation(s) with race-safe upsert."""
    if credit_ratio is None and total <= 0:
        return None
    params = params_for_component(component)
    observed_at = now or datetime.now(timezone.utc)

    row = await session.scalar(
        select(BktSkillState).where(
            BktSkillState.user_id == user_id,
            BktSkillState.book_id == book_id,
            BktSkillState.skill_key == skill_key,
        )
    )
    if row is None:
        dialect_name = session.bind.dialect.name if session.bind is not None else ""
        if dialect_name in ("postgresql", "sqlite"):
            from sqlalchemy.dialects import postgresql as pgdialect
            from sqlalchemy.dialects import sqlite as sqlitedialect

            dialect_insert = pgdialect.insert if dialect_name == "postgresql" else sqlitedialect.insert
            await session.execute(
                dialect_insert(BktSkillState)
                .values(
                    user_id=user_id,
                    book_id=book_id,
                    skill_key=skill_key,
                    chapter_number=chapter_number,
                    objective_id=objective_id,
                    p_know=params.p_init,
                    p_init=params.p_init,
                    p_transit=params.p_transit,
                    p_slip=params.p_slip,
                    p_guess=params.p_guess,
                    observations=0,
                    correct_count=0,
                    last_component=component,
                    last_observed_at=observed_at,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        BktSkillState.user_id,
                        BktSkillState.book_id,
                        BktSkillState.skill_key,
                    ]
                )
            )
            reselect = select(BktSkillState).where(
                BktSkillState.user_id == user_id,
                BktSkillState.book_id == book_id,
                BktSkillState.skill_key == skill_key,
            )
            if dialect_name == "postgresql":
                reselect = reselect.with_for_update().execution_options(populate_existing=True)
            row = (await session.execute(reselect)).scalar_one()
        else:
            row = BktSkillState(
                user_id=user_id,
                book_id=book_id,
                skill_key=skill_key,
                chapter_number=chapter_number,
                objective_id=objective_id,
                p_know=params.p_init,
                p_init=params.p_init,
                p_transit=params.p_transit,
                p_slip=params.p_slip,
                p_guess=params.p_guess,
                observations=0,
                correct_count=0,
                last_component=component,
                last_observed_at=observed_at,
            )
            session.add(row)

    if credit_ratio is not None:
        c_clamped = _clamp01(float(credit_ratio))
        row.p_know = bkt_update(float(row.p_know), c_clamped >= 0.5, params, credit_ratio=c_clamped)
        row.observations = int(row.observations or 0) + 1
        if c_clamped >= 0.7:
            row.correct_count = int(row.correct_count or 0) + 1
    else:
        clamped_correct = max(0, min(int(correct), int(total)))
        row.p_know = bkt_update_batch(
            float(row.p_know),
            correct=clamped_correct,
            total=int(total),
            params=params,
        )
        row.observations = int(row.observations or 0) + int(total)
        row.correct_count = int(row.correct_count or 0) + clamped_correct

    row.last_component = component
    row.last_observed_at = observed_at
    row.updated_at = observed_at
    await session.flush()
    return row


async def backfill_bkt_from_mastery(
    session: AsyncSession,
    *,
    book_id: int | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Initialize missing ``bkt_skill_states`` rows from ``mastery_chapter_progress``."""
    stmt = select(MasteryChapterProgress)
    if book_id is not None:
        stmt = stmt.where(MasteryChapterProgress.book_id == book_id)
    rows = list((await session.scalars(stmt)).all())

    scanned = 0
    created = 0
    skipped = 0
    for row in rows:
        scanned += 1
        skill_key = chapter_skill_key(row.chapter_number)
        existing = await session.scalar(
            select(BktSkillState).where(
                BktSkillState.user_id == row.user_id,
                BktSkillState.book_id == row.book_id,
                BktSkillState.skill_key == skill_key,
            )
        )
        if existing is not None:
            skipped += 1
            continue
        created += 1
        if dry_run:
            continue
        p = DEFAULT_BKT_PARAMS.p_init
        total_obs = 0
        total_correct = 0
        last_comp = "exam"
        for comp in ("flash", "solve", "exam"):
            tot = int(getattr(row, f"{comp}_total") or 0)
            cor = int(getattr(row, f"{comp}_correct") or 0)
            if tot > 0:
                p = bkt_update_batch(p, correct=cor, total=tot, params=params_for_component(comp))
                total_obs += tot
                total_correct += max(0, min(cor, tot))
                last_comp = comp
        if total_obs == 0:
            created -= 1
            skipped += 1
            continue
        session.add(
            BktSkillState(
                user_id=row.user_id,
                book_id=row.book_id,
                skill_key=skill_key,
                chapter_number=row.chapter_number,
                p_know=p,
                p_init=DEFAULT_BKT_PARAMS.p_init,
                p_transit=DEFAULT_BKT_PARAMS.p_transit,
                p_slip=DEFAULT_BKT_PARAMS.p_slip,
                p_guess=DEFAULT_BKT_PARAMS.p_guess,
                observations=total_obs,
                correct_count=total_correct,
                last_component=last_comp,
                last_observed_at=row.updated_at or datetime.now(timezone.utc),
            )
        )
    if not dry_run:
        await session.flush()
    return {"scanned": scanned, "created": created, "skipped": skipped, "dry_run": int(dry_run)}


__all__ = [
    "BktParams",
    "COMPONENT_BKT_PARAMS",
    "DEFAULT_BKT_PARAMS",
    "backfill_bkt_from_mastery",
    "bkt_posterior",
    "bkt_predict_correct",
    "bkt_update",
    "bkt_update_batch",
    "chapter_skill_key",
    "combine_mastery_score",
    "objective_skill_key",
    "params_for_component",
    "serialize_bkt_state",
    "upsert_bkt_observation",
]
