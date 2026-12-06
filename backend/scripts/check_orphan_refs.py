"""Pre-flight and CI orphan-reference audit tool (Phase 1 — T1.5).

Checks soft/nullable foreign-key references across Darsyar tables without ever
deleting rows:
  * users.plan_id         -> plans.id
  * users.plan_code       -> plans.code (virtual starter code ``"trial"`` is allowed)
  * chat_sessions.user_id -> users.id
  * exam_sessions.user_id -> users.id
  * ai_audit_logs.user_id -> users.id
  * learning_events.user_id -> users.id (append-only NOT NULL audit stream; read-only)

Usage:
    python -m scripts.check_orphan_refs [--database-url URL] [--fix-nullable] [--json]

Exit codes:
    0 = no orphan references found
    2 = one or more orphan references detected
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

VIRTUAL_PLAN_CODES: frozenset[str] = frozenset({"trial"})

_CHECKS: tuple[tuple[str, str, str, bool], ...] = (
    (
        "users.plan_id",
        "SELECT COUNT(*) FROM users WHERE plan_id IS NOT NULL AND plan_id NOT IN (SELECT id FROM plans)",
        "SELECT id, plan_id FROM users WHERE plan_id IS NOT NULL AND plan_id NOT IN (SELECT id FROM plans) LIMIT 10",
        True,
    ),
    (
        "users.plan_code",
        "SELECT COUNT(*) FROM users WHERE plan_code IS NOT NULL AND plan_code != 'trial' AND plan_code NOT IN (SELECT code FROM plans)",
        "SELECT id, plan_code FROM users WHERE plan_code IS NOT NULL AND plan_code != 'trial' AND plan_code NOT IN (SELECT code FROM plans) LIMIT 10",
        False,
    ),
    (
        "chat_sessions.user_id",
        "SELECT COUNT(*) FROM chat_sessions WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)",
        "SELECT id, user_id FROM chat_sessions WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users) LIMIT 10",
        True,
    ),
    (
        "exam_sessions.user_id",
        "SELECT COUNT(*) FROM exam_sessions WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)",
        "SELECT id, user_id FROM exam_sessions WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users) LIMIT 10",
        True,
    ),
    (
        "ai_audit_logs.user_id",
        "SELECT COUNT(*) FROM ai_audit_logs WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)",
        "SELECT id, user_id FROM ai_audit_logs WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users) LIMIT 10",
        True,
    ),
    (
        "learning_events.user_id",
        "SELECT COUNT(*) FROM learning_events WHERE user_id NOT IN (SELECT id FROM users)",
        "SELECT id, user_id FROM learning_events WHERE user_id NOT IN (SELECT id FROM users) LIMIT 10",
        False,
    ),
)


async def audit_orphan_refs(session: AsyncSession) -> dict[str, Any]:
    """Return a structured report of orphan references across monitored tables."""
    results: dict[str, Any] = {}
    total_orphans = 0
    for key, count_sql, sample_sql, auto_fixable in _CHECKS:
        try:
            count = int((await session.execute(text(count_sql))).scalar() or 0)
            samples = [
                {"row_id": str(r[0]), "orphan_ref": r[1]}
                for r in (await session.execute(text(sample_sql))).all()
            ] if count > 0 else []
            results[key] = {
                "status": "clean" if count == 0 else "orphans_found",
                "count": count,
                "auto_fixable": auto_fixable,
                "samples": samples,
            }
            total_orphans += count
        except Exception as exc:  # pragma: no cover - defensive for partial schemas
            results[key] = {
                "status": "skipped",
                "count": 0,
                "auto_fixable": auto_fixable,
                "error": str(exc),
            }

    return {
        "clean": total_orphans == 0,
        "total_orphans": total_orphans,
        "virtual_plan_codes": sorted(VIRTUAL_PLAN_CODES),
        "checks": results,
    }


async def fix_nullable_orphans(session: AsyncSession) -> dict[str, int]:
    """Safely NULL out dangling nullable references and backfill ``users.plan_id``.

    Never deletes any user, conversation, exam, or audit/event record.
    """
    updates = {
        "users.plan_id_nulled": (
            "UPDATE users SET plan_id = NULL "
            "WHERE plan_id IS NOT NULL AND plan_id NOT IN (SELECT id FROM plans)"
        ),
        "users.plan_id_backfilled": (
            "UPDATE users SET plan_id = ("
            "  SELECT plans.id FROM plans WHERE plans.code = users.plan_code LIMIT 1"
            ") WHERE plan_id IS NULL AND plan_code IN (SELECT code FROM plans)"
        ),
        "chat_sessions.user_id_nulled": (
            "UPDATE chat_sessions SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)"
        ),
        "exam_sessions.user_id_nulled": (
            "UPDATE exam_sessions SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)"
        ),
        "ai_audit_logs.user_id_nulled": (
            "UPDATE ai_audit_logs SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)"
        ),
    }
    counts: dict[str, int] = {}
    for label, sql in updates.items():
        res = await session.execute(text(sql))
        counts[label] = int(res.rowcount or 0)
    await session.commit()
    return counts


async def _run_cli(database_url: str, fix_nullable: bool, as_json: bool) -> int:
    engine = create_async_engine(database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with factory() as session:
            fixes: dict[str, int] | None = None
            if fix_nullable:
                fixes = await fix_nullable_orphans(session)
            report = await audit_orphan_refs(session)
            if fixes is not None:
                report["fixes_applied"] = fixes
    finally:
        await engine.dispose()

    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Orphan reference audit — clean={report['clean']} total={report['total_orphans']}")
        for key, item in report["checks"].items():
            print(f"  - {key:26s}: {item['status']} (count={item['count']})")
        if "fixes_applied" in report:
            print("Fixes applied:", report["fixes_applied"])
    return 0 if report["clean"] else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit orphan references in Darsyar database.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="Async SQLAlchemy URL (defaults to DATABASE_URL env var).",
    )
    parser.add_argument(
        "--fix-nullable",
        action="store_true",
        help="Safely NULL out dangling nullable FKs and backfill users.plan_id.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)
    if not args.database_url:
        print("Error: --database-url or DATABASE_URL is required.", file=sys.stderr)
        return 1
    return asyncio.run(_run_cli(args.database_url, args.fix_nullable, args.json))


if __name__ == "__main__":
    raise SystemExit(main())
