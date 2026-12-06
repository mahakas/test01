"""Deterministic FSRS-4.5/5 spaced-repetition scheduler (Phase 9 — T9.1).

Runs alongside legacy ``sm2.py`` behind the ``flashcard_scheduler`` feature flag
(``"sm2"`` or ``"fsrs"``) with soft migration from existing SM-2 review rows via
:func:`estimate_fsrs_from_sm2`.

Ratings follow the existing Darsyar 4-point scale:
    1  فراموش کردم  (Again / lapse)
    2  سخت          (Hard)
    3  خوب          (Good)
    4  آسان         (Easy)

Mathematical properties (verified by property-based tests):
- Forgetting curve: ``R(t, S) = (1 + (19/81) * t / S) ** (-0.5)`` in ``[0, 1]``,
  with ``R(S, S) == 0.9`` exactly.
- ``difficulty`` is always clamped to ``[1.0, 10.0]`` and monotonically
  non-increasing in ``rating`` (``D(1) >= D(2) >= D(3) >= D(4)``).
- ``stability`` is always ``>= 0.1`` and monotonically non-decreasing in
  ``rating`` (``S(1) <= S(2) <= S(3) <= S(4)``).
- ``scheduled_days`` is always in ``[1, maximum_interval]`` and monotonically
  non-decreasing in ``rating`` (``I(1) <= I(2) <= I(3) <= I(4)``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence

VALID_RATINGS: tuple[int, ...] = (1, 2, 3, 4)
MIN_STABILITY = 0.1
MAX_STABILITY = 36500.0
MIN_DIFFICULTY = 1.0
MAX_DIFFICULTY = 10.0
DEFAULT_DESIRED_RETENTION = 0.9
DEFAULT_MAXIMUM_INTERVAL = 36500

# FSRS power-law forgetting curve constants such that R(S, S) == 0.9 exactly.
DECAY = -0.5
FACTOR = 19.0 / 81.0

# Standard FSRS-5 19-parameter default weight vector.
DEFAULT_W: tuple[float, ...] = (
    0.40255,   # w0: initial stability for Again (1)
    1.18385,   # w1: initial stability for Hard (2)
    3.173,     # w2: initial stability for Good (3)
    15.69105,  # w3: initial stability for Easy (4)
    7.1949,    # w4: initial difficulty anchor
    0.5345,    # w5: initial difficulty slope
    1.4604,    # w6: difficulty delta per rating step
    0.0046,    # w7: difficulty mean-reversion weight
    1.54575,   # w8: recall stability exp factor
    0.1192,    # w9: recall stability decay exponent
    1.01925,   # w10: recall retrievability gain
    1.9395,    # w11: lapse stability multiplier
    0.11,      # w12: lapse difficulty exponent
    0.29605,   # w13: lapse stability exponent
    2.2698,    # w14: lapse retrievability exponent
    0.2315,    # w15: hard penalty (< 1)
    2.9898,    # w16: easy bonus (> 1)
    0.51655,   # w17: same-day short-term slope
    0.6621,    # w18: same-day short-term offset
)


@dataclass(frozen=True)
class FsrsState:
    """FSRS memory state for one (card, user) pair."""

    stability: float | None = None
    difficulty: float | None = None
    elapsed_days: int = 0
    scheduled_days: int = 0
    repetitions: int = 0
    lapses: int = 0
    state: str = "new"  # new | learning | review | relearning
    last_reviewed_at: datetime | None = None


@dataclass(frozen=True)
class FsrsScheduleResult:
    """Updated FSRS state returned by :func:`schedule_fsrs_review`."""

    stability: float
    difficulty: float
    elapsed_days: int
    scheduled_days: int
    repetitions: int
    lapses: int
    state: str
    retrievability: float
    next_review_at: datetime
    last_rating: int


def _clamp(value: float, low: float, high: float) -> float:
    if math.isnan(value):
        return low
    return max(low, min(high, value))


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_rating(rating: int) -> int:
    if rating not in VALID_RATINGS:
        raise ValueError("rating must be one of 1, 2, 3, 4")
    return rating


def _validate_retention(desired_retention: float) -> float:
    return _clamp(float(desired_retention), 0.51, 0.99)


def forgetting_curve(elapsed_days: float, stability: float) -> float:
    """Return predicted recall probability ``R(t, S)`` clamped to ``[0.0, 1.0]``."""
    t = max(0.0, float(elapsed_days))
    s = max(MIN_STABILITY, float(stability))
    value = (1.0 + FACTOR * (t / s)) ** DECAY
    return round(_clamp(value, 0.0, 1.0), 6)


def next_interval(
    stability: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = DEFAULT_MAXIMUM_INTERVAL,
) -> int:
    """Compute next review interval in whole days for a target retention."""
    s = max(MIN_STABILITY, float(stability))
    r = _validate_retention(desired_retention)
    cap = max(1, int(maximum_interval))
    raw = (s / FACTOR) * ((r ** (1.0 / DECAY)) - 1.0)
    return max(1, min(cap, int(round(raw))))


def init_stability(rating: int, w: Sequence[float] = DEFAULT_W) -> float:
    """Initial stability ``S0(G)`` after the very first rating."""
    r = _validate_rating(rating)
    return round(_clamp(float(w[r - 1]), MIN_STABILITY, MAX_STABILITY), 4)


def init_difficulty(rating: int, w: Sequence[float] = DEFAULT_W) -> float:
    """Initial difficulty ``D0(G)`` clamped to ``[1.0, 10.0]``."""
    r = _validate_rating(rating)
    raw = float(w[4]) - math.exp(float(w[5]) * (r - 1)) + 1.0
    return round(_clamp(raw, MIN_DIFFICULTY, MAX_DIFFICULTY), 4)


def next_difficulty(
    difficulty: float,
    rating: int,
    w: Sequence[float] = DEFAULT_W,
) -> float:
    """Update difficulty with mean reversion toward ``D0(4)``."""
    r = _validate_rating(rating)
    d = _clamp(float(difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY)
    d0_easy = float(w[4]) - math.exp(float(w[5]) * 3.0) + 1.0
    d0_easy = _clamp(d0_easy, MIN_DIFFICULTY, MAX_DIFFICULTY)
    delta_d = -float(w[6]) * (r - 3)
    # Linear damping matches FSRS-5 specification and keeps D monotone in rating.
    linear_d = d + delta_d * ((10.0 - d) / 9.0)
    reverted = float(w[7]) * d0_easy + (1.0 - float(w[7])) * linear_d
    return round(_clamp(reverted, MIN_DIFFICULTY, MAX_DIFFICULTY), 4)


def short_term_stability(
    stability: float,
    rating: int,
    w: Sequence[float] = DEFAULT_W,
) -> float:
    """Same-day stability adjustment (FSRS-5 short-term rule)."""
    r = _validate_rating(rating)
    s = _clamp(float(stability), MIN_STABILITY, MAX_STABILITY)
    factor = math.exp(float(w[17]) * (r - 3 + float(w[18])))
    updated = s * factor
    if r >= 3:
        updated = max(s, updated)
    return round(_clamp(updated, MIN_STABILITY, MAX_STABILITY), 4)


def next_recall_stability(
    difficulty: float,
    stability: float,
    retrievability: float,
    rating: int,
    w: Sequence[float] = DEFAULT_W,
) -> float:
    """Stability update after a successful review (rating 2, 3, or 4)."""
    r = _validate_rating(rating)
    d = _clamp(float(difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY)
    s = _clamp(float(stability), MIN_STABILITY, MAX_STABILITY)
    ret = _clamp(float(retrievability), 0.0, 1.0)
    hard_penalty = float(w[15]) if r == 2 else 1.0
    easy_bonus = float(w[16]) if r == 4 else 1.0
    inc = (
        math.exp(float(w[8]))
        * (11.0 - d)
        * (s ** (-float(w[9])))
        * (math.exp((1.0 - ret) * float(w[10])) - 1.0)
        * hard_penalty
        * easy_bonus
    )
    updated = s * (1.0 + max(0.0, inc))
    return round(_clamp(updated, MIN_STABILITY, MAX_STABILITY), 4)


def next_forget_stability(
    difficulty: float,
    stability: float,
    retrievability: float,
    w: Sequence[float] = DEFAULT_W,
) -> float:
    """Post-lapse stability (rating 1), bounded above by prior stability."""
    d = _clamp(float(difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY)
    s = _clamp(float(stability), MIN_STABILITY, MAX_STABILITY)
    ret = _clamp(float(retrievability), 0.0, 1.0)
    raw = (
        float(w[11])
        * (d ** (-float(w[12])))
        * (((s + 1.0) ** float(w[13])) - 1.0)
        * math.exp((1.0 - ret) * float(w[14]))
    )
    return round(_clamp(min(s, raw), MIN_STABILITY, MAX_STABILITY), 4)


def schedule_fsrs_review(
    state: FsrsState,
    rating: int,
    now: datetime,
    *,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = DEFAULT_MAXIMUM_INTERVAL,
    w: Sequence[float] = DEFAULT_W,
) -> FsrsScheduleResult:
    """Apply one deterministic FSRS review and return the next scheduling state."""
    r = _validate_rating(rating)
    now_utc = _ensure_utc(now)
    target_r = _validate_retention(desired_retention)
    cap = max(1, int(maximum_interval))

    is_new = (
        state.stability is None
        or state.difficulty is None
        or state.state == "new"
    )
    if is_new:
        new_s = init_stability(r, w)
        new_d = init_difficulty(r, w)
        elapsed = 0
        retrievability = 1.0
        if r == 1:
            next_state = "learning"
            reps = 0
            lapses = state.lapses
            scheduled = 1
        elif r == 2:
            next_state = "learning"
            reps = 1
            lapses = state.lapses
            scheduled = next_interval(new_s, target_r, cap)
        else:
            next_state = "review"
            reps = 1
            lapses = state.lapses
            scheduled = next_interval(new_s, target_r, cap)
        return FsrsScheduleResult(
            stability=new_s,
            difficulty=new_d,
            elapsed_days=elapsed,
            scheduled_days=scheduled,
            repetitions=reps,
            lapses=lapses,
            state=next_state,
            retrievability=retrievability,
            next_review_at=now_utc + timedelta(days=scheduled),
            last_rating=r,
        )

    prior_s = _clamp(float(state.stability), MIN_STABILITY, MAX_STABILITY)
    prior_d = _clamp(float(state.difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY)
    if state.last_reviewed_at is not None:
        delta_days = (now_utc - _ensure_utc(state.last_reviewed_at)).total_seconds() / 86400.0
        elapsed = max(0, int(delta_days))
    else:
        elapsed = max(0, int(state.elapsed_days))

    retrievability = forgetting_curve(elapsed, prior_s)
    new_d = next_difficulty(prior_d, r, w)

    if elapsed == 0:
        # Same-day review uses FSRS-5 short-term stability (strictly monotone in rating).
        new_s = short_term_stability(prior_s, r, w)
        if r == 1:
            new_s = min(prior_s, new_s)
            next_state = "relearning" if state.state == "review" else "learning"
            lapses = state.lapses + (1 if state.state == "review" else 0)
            reps = 0
            scheduled = 1
        elif r == 2:
            next_state = "review" if state.state == "review" else "learning"
            lapses = state.lapses
            reps = state.repetitions + 1
            scheduled = next_interval(new_s, target_r, cap)
        else:
            next_state = "review"
            lapses = state.lapses
            reps = state.repetitions + 1
            scheduled = next_interval(new_s, target_r, cap)
    elif r == 1:
        new_s = next_forget_stability(prior_d, prior_s, retrievability, w)
        next_state = "relearning"
        lapses = state.lapses + 1
        reps = 0
        scheduled = 1
    else:
        new_s = next_recall_stability(prior_d, prior_s, retrievability, r, w)
        next_state = "review"
        lapses = state.lapses
        reps = state.repetitions + 1
        scheduled = next_interval(new_s, target_r, cap)

    return FsrsScheduleResult(
        stability=new_s,
        difficulty=new_d,
        elapsed_days=elapsed,
        scheduled_days=scheduled,
        repetitions=reps,
        lapses=lapses,
        state=next_state,
        retrievability=retrievability,
        next_review_at=now_utc + timedelta(days=scheduled),
        last_rating=r,
    )


def preview_fsrs_intervals(
    state: FsrsState,
    now: datetime,
    *,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = DEFAULT_MAXIMUM_INTERVAL,
) -> dict[int, int]:
    """Return ``{rating: scheduled_days}`` preview for ratings 1..4."""
    return {
        rating: schedule_fsrs_review(
            state,
            rating,
            now,
            desired_retention=desired_retention,
            maximum_interval=maximum_interval,
        ).scheduled_days
        for rating in VALID_RATINGS
    }


def estimate_fsrs_from_sm2(
    *,
    ease_factor: float,
    interval_days: int,
    repetitions: int,
    last_rating: int | None = None,
    last_reviewed_at: datetime | None = None,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
) -> FsrsState:
    """Soft-migrate an existing SM-2 review row into an equivalent FSRS state.

    - Maps ``ease_factor`` (1.3 hard .. 2.5 default .. 3.0+ easy) smoothly into
      FSRS ``difficulty`` in ``[1.0, 10.0]`` (lower ease => higher difficulty).
    - Maps ``interval_days`` to initial ``stability`` so ``next_interval(S, R)``
      closely preserves the learner's existing review schedule without sudden jumps.
    """
    ef = _clamp(float(ease_factor or 2.5), 1.3, 3.5)
    # ef=2.5 -> D≈5.0; ef=1.3 -> D≈8.8; ef=3.2 -> D≈2.8
    difficulty = round(_clamp(5.0 + (2.5 - ef) * 3.15, MIN_DIFFICULTY, MAX_DIFFICULTY), 4)

    ivl = max(0, int(interval_days or 0))
    reps = max(0, int(repetitions or 0))
    r = _validate_retention(desired_retention)
    denom = (r ** (1.0 / DECAY)) - 1.0
    if ivl <= 0 and reps <= 0:
        return FsrsState(
            stability=None,
            difficulty=None,
            elapsed_days=0,
            scheduled_days=0,
            repetitions=0,
            lapses=0,
            state="new",
            last_reviewed_at=last_reviewed_at,
        )

    effective_ivl = max(1.0, float(ivl))
    stability = effective_ivl * FACTOR / max(1e-6, denom)
    if reps == 0 and last_rating == 1:
        # Card recently lapsed in SM-2.
        stability = min(stability, 0.8)
        card_state = "relearning"
        lapses = 1
    elif reps <= 1:
        card_state = "learning"
        lapses = 0
    else:
        card_state = "review"
        lapses = 0

    return FsrsState(
        stability=round(_clamp(stability, MIN_STABILITY, MAX_STABILITY), 4),
        difficulty=difficulty,
        elapsed_days=0,
        scheduled_days=max(1, ivl),
        repetitions=reps,
        lapses=lapses,
        state=card_state,
        last_reviewed_at=last_reviewed_at,
    )


__all__ = [
    "DECAY",
    "DEFAULT_DESIRED_RETENTION",
    "DEFAULT_MAXIMUM_INTERVAL",
    "DEFAULT_W",
    "FACTOR",
    "FsrsScheduleResult",
    "FsrsState",
    "MAX_DIFFICULTY",
    "MAX_STABILITY",
    "MIN_DIFFICULTY",
    "MIN_STABILITY",
    "VALID_RATINGS",
    "estimate_fsrs_from_sm2",
    "forgetting_curve",
    "init_difficulty",
    "init_stability",
    "next_difficulty",
    "next_forget_stability",
    "next_interval",
    "next_recall_stability",
    "preview_fsrs_intervals",
    "schedule_fsrs_review",
    "short_term_stability",
]
