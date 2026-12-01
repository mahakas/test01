"""Standalone KB ingestion worker — poll the DB and process queued book jobs.

Run alongside (or instead of) the API process so long book-ingestion jobs
survive API restarts and never block an HTTP request:

    python -m scripts.ingestion_worker            # from backend/
    python backend/scripts/ingestion_worker.py    # direct

Phase 07 durable contract (same approved pattern as the podcast worker — the
database is the source of truth; no Redis, no scheduler, no cron):

* Startup sweep: running jobs with a dead heartbeat are moved to ``retrying``
  (or a final ``failed`` after the attempt budget is exhausted) — a restarted
  worker recovers abandoned work instead of leaking it.
* Claiming is atomic (queued/retrying → running via a guarded UPDATE), so
  running several workers, or a worker next to the API, is safe: every job is
  processed exactly once at a time.
* Progress/stage/heartbeat are committed per page by ``run_ingestion_job``,
  so a crash leaves an honest checkpoint (finished pages are skipped on
  resume — no duplicate OCR/model cost).

Configuration (env): ``INGESTION_WORKER_POLL_SECONDS`` (default 5),
``INGESTION_WORKER_CONCURRENCY`` (default 1 — deliberately conservative to
protect RAM/CPU/DB/provider; raising it is an operator decision).
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logging.basicConfig(level=os.environ.get("INGESTION_WORKER_LOGLEVEL", "INFO"))
logger = logging.getLogger("ingestion.worker")

POLL_SECONDS = float(os.environ.get("INGESTION_WORKER_POLL_SECONDS", "5"))
CONCURRENCY = int(os.environ.get("INGESTION_WORKER_CONCURRENCY", "1"))


def _worker_id() -> str:
    host = socket.gethostname()[:60]
    return f"ingestion-worker@{host}:{os.getpid()}"


async def _startup_recover() -> int:
    from app.db.session import async_session_factory
    from app.services.kb_ingestion_service import recover_stale_ingestion_jobs

    async with async_session_factory() as session:
        recovered = await recover_stale_ingestion_jobs(session)
    if recovered:
        logger.warning("stale recovery moved %s abandoned job(s) back to the queue", recovered)
    return recovered


async def _claim_one() -> str | None:
    from app.services.kb_ingestion_service import claim_next_ingestion_job

    job = await claim_next_ingestion_job(_worker_id())
    return job.id if job is not None else None


async def main() -> None:
    from app.core.llm_client import close_llm_clients
    from app.services.kb_ingestion_service import run_ingestion_job

    await _startup_recover()
    worker_id = _worker_id()
    logger.info(
        "ingestion worker started (poll=%ss concurrency=%s id=%s)", POLL_SECONDS, CONCURRENCY, worker_id
    )
    active: set[asyncio.Task] = set()
    try:
        while True:
            while len(active) < CONCURRENCY:
                job_id = await _claim_one()
                if job_id is None:
                    break
                logger.info("claimed job=%s", job_id)
                task = asyncio.get_running_loop().create_task(run_ingestion_job(job_id, worker_id))
                active.add(task)
                task.add_done_callback(active.discard)
            if active:
                done, _ = await asyncio.wait(active, timeout=POLL_SECONDS)
                for task in done:
                    if task.exception():
                        logger.error("ingestion job crashed", exc_info=task.exception())
            else:
                await asyncio.sleep(POLL_SECONDS)
    except (KeyboardInterrupt, asyncio.CancelledError):  # pragma: no cover
        logger.info("ingestion worker stopped")
    finally:
        for task in list(active):
            task.cancel()
        await close_llm_clients()


if __name__ == "__main__":
    asyncio.run(main())
