"""Threshold alert evaluation & webhook dispatch (Phase 14 — T14.4).

Built-in rules (see ``docs/OPERATIONS_RUNBOOK.md`` for the alert matrix):

* ``error_rate_high``   — 5xx share of recent traffic above ``alert_error_rate_threshold``.
* ``latency_p95_high``  — global p95 above ``alert_p95_ms_threshold`` milliseconds.
* ``stuck_ingest``      — a book stuck in ``ingesting`` for over an hour.
* ``backup_stale``      — newest backup manifest older than 26 hours (or none).
* ``book_failures``     — at least one book in ``failed`` state.

Evaluation never raises; dispatch is best-effort and reports what happened.
``python -m app.services.alerting`` runs one evaluation cycle (cron-friendly).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.observability import metrics
from app.models.curriculum import Book, BookStatus

logger = logging.getLogger("app.ops.alerting")

BACKUP_STALE_HOURS = 26
STUCK_INGEST_MINUTES = 60


@dataclass(frozen=True)
class Alert:
    rule: str
    severity: str  # "warning" | "critical"
    message: str
    value: float
    threshold: float
    at: str


async def evaluate_alerts(
    session: AsyncSession | None = None,
    *,
    metrics_snapshot: dict[str, Any] | None = None,
    backup_dir: str | Path | None = None,
    now: datetime | None = None,
    settings: Any | None = None,
) -> list[Alert]:
    cfg = settings if settings is not None else get_settings()
    moment = now or datetime.now(timezone.utc)
    snap = metrics_snapshot if metrics_snapshot is not None else metrics.snapshot()
    alerts: list[Alert] = []

    min_sample = int(getattr(cfg, "alert_min_sample", 20) or 20)
    if int(snap.get("requests_total", 0)) >= min_sample:
        error_rate = float(snap.get("error_rate", 0.0))
        threshold = float(getattr(cfg, "alert_error_rate_threshold", 0.05) or 0.05)
        if error_rate >= threshold:
            alerts.append(
                Alert(
                    rule="error_rate_high",
                    severity="critical",
                    message=f"نرخ خطای ۵xx به {error_rate:.2%} رسیده است (آستانه {threshold:.0%}).",
                    value=error_rate,
                    threshold=threshold,
                    at=moment.isoformat(),
                )
            )
        p95 = float(snap.get("p95_ms", 0.0))
        p95_threshold = float(getattr(cfg, "alert_p95_ms_threshold", 300) or 300)
        if p95 >= p95_threshold:
            alerts.append(
                Alert(
                    rule="latency_p95_high",
                    severity="warning",
                    message=f"p95 پاسخ API به {p95:.0f}ms رسیده است (آستانه {p95_threshold:.0f}ms).",
                    value=p95,
                    threshold=p95_threshold,
                    at=moment.isoformat(),
                )
            )

    if session is not None:
        cutoff = moment - timedelta(minutes=STUCK_INGEST_MINUTES)
        stuck = int(
            await session.scalar(
                select(func.count())
                .select_from(Book)
                .where(Book.status == BookStatus.ingesting, Book.created_at < cutoff)
            )
            or 0
        )
        if stuck > 0:
            alerts.append(
                Alert(
                    rule="stuck_ingest",
                    severity="warning",
                    message=f"{stuck} کتاب بیش از {STUCK_INGEST_MINUTES} دقیقه در وضعیت اینجست گیر کرده‌اند.",
                    value=float(stuck),
                    threshold=0.0,
                    at=moment.isoformat(),
                )
            )
        failed = int(
            await session.scalar(
                select(func.count()).select_from(Book).where(Book.status == BookStatus.failed)
            )
            or 0
        )
        if failed > 0:
            alerts.append(
                Alert(
                    rule="book_failures",
                    severity="warning",
                    message=f"{failed} کتاب در وضعیت failed هستند و نیازمند بازپردازش‌اند.",
                    value=float(failed),
                    threshold=0.0,
                    at=moment.isoformat(),
                )
            )

    directory = Path(backup_dir if backup_dir is not None else getattr(cfg, "backup_dir", "backups"))
    newest_age_hours = _newest_backup_age_hours(directory)
    if newest_age_hours is None or newest_age_hours > BACKUP_STALE_HOURS:
        alerts.append(
            Alert(
                rule="backup_stale",
                severity="critical",
                message=(
                    "بکاپ تازه‌ای در مسیر بکاپ یافت نشد؛ زمان‌بندی بکاپ را بررسی کنید."
                    if newest_age_hours is None
                    else f"تازه‌ترین بکاپ {newest_age_hours:.1f} ساعت قدمت دارد (آستانه {BACKUP_STALE_HOURS}h)."
                ),
                value=float(newest_age_hours if newest_age_hours is not None else -1),
                threshold=float(BACKUP_STALE_HOURS),
                at=moment.isoformat(),
            )
        )
    return alerts


def _newest_backup_age_hours(directory: Path) -> float | None:
    if not directory.is_dir():
        return None
    manifests = sorted(directory.glob("*/manifest.json"))
    if not manifests:
        return None
    newest = max(manifests, key=lambda p: p.stat().st_mtime)
    age = datetime.now(timezone.utc).timestamp() - newest.stat().st_mtime
    return max(0.0, age / 3600.0)


async def dispatch_alerts(
    webhook_url: str | None,
    alerts: list[Alert],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """POST alerts to the configured webhook. Best-effort; never raises."""
    if not alerts:
        return {"sent": 0, "skipped": "no_alerts"}
    if not (webhook_url or "").strip():
        logger.warning("alert_dispatch_skipped: %d alert(s) but ALERT_WEBHOOK_URL is unset", len(alerts))
        return {"sent": 0, "skipped": "no_webhook", "count": len(alerts)}
    payload = {
        "source": "darsyar",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "alerts": [asdict(a) for a in alerts],
    }
    try:
        async with httpx.AsyncClient(transport=transport, timeout=10.0) as client:
            response = await client.post(webhook_url.strip(), json=payload)
        return {"sent": len(alerts), "status_code": response.status_code}
    except httpx.HTTPError as exc:  # network failure → log, don't crash ops tooling
        logger.error("alert_dispatch_failed: %s", exc)
        return {"sent": 0, "error": str(exc), "count": len(alerts)}


async def run_alert_cycle(settings: Any | None = None) -> dict[str, Any]:
    cfg = settings if settings is not None else get_settings()
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        alerts = await evaluate_alerts(session, settings=cfg)
    dispatch = await dispatch_alerts(getattr(cfg, "alert_webhook_url", None), alerts)
    return {"alerts": [asdict(a) for a in alerts], "dispatch": dispatch}


def main() -> None:  # pragma: no cover - CLI entry
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Evaluate Darsyar ops alerts and dispatch to the webhook.")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON only")
    args = parser.parse_args()
    result = asyncio.run(run_alert_cycle())
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        for alert in result["alerts"]:
            print(f"[{alert['severity']}] {alert['rule']}: {alert['message']}")
        print(f"dispatch: {result['dispatch']}")


if __name__ == "__main__":  # pragma: no cover
    main()
