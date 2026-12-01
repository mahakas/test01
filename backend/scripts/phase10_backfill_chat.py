"""Phase 10 CLI: restartable idempotent backfill of chat messages.

Mirrors the legacy ``chat_sessions.messages`` JSON into the relational tables
(ADR-PHASE-10 §9). The JSON column is NOT modified or removed — it stays the
source of truth until the Contract step is approved by the project owner.

Run:
    cd backend && python scripts/phase10_backfill_chat.py [--batch-size 25] [--reset]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not os.environ.get("DATABASE_URL"):
    from dotenv import load_dotenv  # noqa: E402

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from app.db.session import async_session_factory  # noqa: E402
from app.services.chat_backfill import run_chat_backfill  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--job", default="chat_messages_backfill")
    parser.add_argument("--reset", action="store_true", help="re-verify from the first session")
    args = parser.parse_args()

    async with async_session_factory() as db:
        report = await run_chat_backfill(
            db, batch_size=args.batch_size, job_name=args.job, reset=args.reset
        )
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
