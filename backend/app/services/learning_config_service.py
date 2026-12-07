"""DB-backed per-environment learning sciences config (Phase 9 — T9.1–T9.3).

Stores admin overrides inside the existing ``capabilities.config_json`` column
(``flashcards``, ``mastery_path``, ``quiz``) and falls back cleanly to
:func:`app.core.config.get_settings`. Keeping overrides in the database makes
changes visible across backend workers while staying completely isolated inside
each SQLite test database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.capabilities import Capability
from app.models.learning_sciences import BKT_MASTERY_MODES, SCHEDULER_ALGOS


@dataclass(frozen=True)
class LearningScienceConfig:
    flashcard_scheduler: str
    fsrs_desired_retention: float
    fsrs_maximum_interval_days: int
    bkt_mastery_mode: str
    bkt_blend_weight: float
    exam_enable_llm_grader: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "flashcard_scheduler": self.flashcard_scheduler,
            "fsrs_desired_retention": round(float(self.fsrs_desired_retention), 3),
            "fsrs_maximum_interval_days": int(self.fsrs_maximum_interval_days),
            "bkt_mastery_mode": self.bkt_mastery_mode,
            "bkt_blend_weight": round(float(self.bkt_blend_weight), 3),
            "exam_enable_llm_grader": bool(self.exam_enable_llm_grader),
        }


async def get_learning_science_config(session: AsyncSession) -> LearningScienceConfig:
    settings = get_settings()
    scheduler = settings.flashcard_scheduler
    retention = float(settings.fsrs_desired_retention)
    max_interval = int(settings.fsrs_maximum_interval_days)
    bkt_mode = settings.bkt_mastery_mode
    bkt_weight = float(settings.bkt_blend_weight)
    llm_grader = bool(settings.exam_enable_llm_grader)

    fc_cap = await session.get(Capability, "flashcards")
    if fc_cap is not None and isinstance(fc_cap.config_json, dict):
        ov_sched = fc_cap.config_json.get("flashcard_scheduler")
        if ov_sched in SCHEDULER_ALGOS:
            scheduler = ov_sched
        ov_ret = fc_cap.config_json.get("fsrs_desired_retention")
        if isinstance(ov_ret, (int, float)) and 0.5 < float(ov_ret) < 0.99:
            retention = float(ov_ret)
        ov_max = fc_cap.config_json.get("fsrs_maximum_interval_days")
        if isinstance(ov_max, int) and 30 <= ov_max <= 36500:
            max_interval = ov_max

    m_cap = await session.get(Capability, "mastery_path")
    if m_cap is not None and isinstance(m_cap.config_json, dict):
        ov_mode = m_cap.config_json.get("bkt_mastery_mode")
        if ov_mode in BKT_MASTERY_MODES:
            bkt_mode = ov_mode
        ov_w = m_cap.config_json.get("bkt_blend_weight")
        if isinstance(ov_w, (int, float)) and 0.0 <= float(ov_w) <= 1.0:
            bkt_weight = float(ov_w)

    q_cap = await session.get(Capability, "quiz")
    if q_cap is not None and isinstance(q_cap.config_json, dict):
        ov_lg = q_cap.config_json.get("exam_enable_llm_grader")
        if isinstance(ov_lg, bool):
            llm_grader = ov_lg

    return LearningScienceConfig(
        flashcard_scheduler=scheduler,
        fsrs_desired_retention=retention,
        fsrs_maximum_interval_days=max_interval,
        bkt_mastery_mode=bkt_mode,
        bkt_blend_weight=bkt_weight,
        exam_enable_llm_grader=llm_grader,
    )


async def update_learning_science_config(
    session: AsyncSession,
    *,
    flashcard_scheduler: str | None = None,
    fsrs_desired_retention: float | None = None,
    fsrs_maximum_interval_days: int | None = None,
    bkt_mastery_mode: str | None = None,
    bkt_blend_weight: float | None = None,
    exam_enable_llm_grader: bool | None = None,
) -> LearningScienceConfig:
    from app.services.capability_service import seed_capabilities

    await seed_capabilities(session)

    if (
        flashcard_scheduler is not None
        or fsrs_desired_retention is not None
        or fsrs_maximum_interval_days is not None
    ):
        fc_cap = await session.get(Capability, "flashcards")
        if fc_cap is not None:
            cfg = dict(fc_cap.config_json or {})
            if flashcard_scheduler is not None:
                if flashcard_scheduler not in SCHEDULER_ALGOS:
                    raise ValueError("الگوریتم زمان‌بندی باید sm2 یا fsrs باشد.")
                cfg["flashcard_scheduler"] = flashcard_scheduler
            if fsrs_desired_retention is not None:
                if not (0.51 <= float(fsrs_desired_retention) <= 0.98):
                    raise ValueError("نرخ یادآوری هدف باید بین ۰٫۵۱ و ۰٫۹۸ باشد.")
                cfg["fsrs_desired_retention"] = round(float(fsrs_desired_retention), 3)
            if fsrs_maximum_interval_days is not None:
                if not (30 <= int(fsrs_maximum_interval_days) <= 36500):
                    raise ValueError("حداکثر بازه مرور باید بین ۳۰ و ۳۶۵۰۰ روز باشد.")
                cfg["fsrs_maximum_interval_days"] = int(fsrs_maximum_interval_days)
            fc_cap.config_json = cfg

    if bkt_mastery_mode is not None or bkt_blend_weight is not None:
        m_cap = await session.get(Capability, "mastery_path")
        if m_cap is not None:
            cfg = dict(m_cap.config_json or {})
            if bkt_mastery_mode is not None:
                if bkt_mastery_mode not in BKT_MASTERY_MODES:
                    raise ValueError("حالت BKT نامعتبر است.")
                cfg["bkt_mastery_mode"] = bkt_mastery_mode
            if bkt_blend_weight is not None:
                if not (0.0 <= float(bkt_blend_weight) <= 1.0):
                    raise ValueError("وزن ترکیب BKT باید بین ۰ و ۱ باشد.")
                cfg["bkt_blend_weight"] = round(float(bkt_blend_weight), 3)
            m_cap.config_json = cfg

    if exam_enable_llm_grader is not None:
        q_cap = await session.get(Capability, "quiz")
        if q_cap is not None:
            cfg = dict(q_cap.config_json or {})
            cfg["exam_enable_llm_grader"] = bool(exam_enable_llm_grader)
            q_cap.config_json = cfg

    await session.flush()
    return await get_learning_science_config(session)


__all__ = [
    "LearningScienceConfig",
    "get_learning_science_config",
    "update_learning_science_config",
]
