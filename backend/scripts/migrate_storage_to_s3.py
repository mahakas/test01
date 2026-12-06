"""Dry-run-by-default CLI to migrate legacy local files to S3-compatible storage (Phase 2 — T2.2).

Never deletes local files: uploads existing local copies referenced by rows where
``storage_backend IS NULL OR storage_backend = 'local'`` to the configured
``S3StorageBackend``, and when ``--execute`` is passed, records
``storage_backend = 's3'`` and ``storage_key`` on each row.

Usage:
    python -m scripts.migrate_storage_to_s3 [--database-url URL] [--limit N] [--execute] [--json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import mimetypes
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.services.storage_backend import S3StorageBackend, StorageBackend, get_storage_backend

_TARGETS: tuple[tuple[str, str, str, str], ...] = (
    ("books", "id", "pdf_file_path", "books"),
    ("user_files", "id", "storage_path", "user_files"),
    ("source_figures", "id", "image_path", "source_figures"),
    ("audio_cache", "id", "file_path", "tts_cache"),
    ("podcast_episodes", "id", "audio_file_path", "podcast_audio"),
)


async def plan_or_migrate_storage(
    session: AsyncSession,
    *,
    backend: StorageBackend | None = None,
    execute: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    if execute and backend is None:
        raise ValueError("An initialized S3StorageBackend is required when execute=True.")

    summary: dict[str, Any] = {
        "mode": "execute" if execute else "dry_run",
        "total_candidates": 0,
        "total_bytes": 0,
        "migrated": 0,
        "missing_local": 0,
        "tables": {},
    }

    remaining = limit
    for table, pk_col, path_col, prefix in _TARGETS:
        lim_clause = f" LIMIT {int(remaining)}" if remaining is not None else ""
        sql = (
            f"SELECT {pk_col}, {path_col}, storage_key FROM {table} "
            f"WHERE {path_col} IS NOT NULL "
            f"AND (storage_backend IS NULL OR storage_backend = 'local'){lim_clause}"
        )
        rows = (await session.execute(text(sql))).all()
        t_stats = {"candidates": 0, "bytes": 0, "migrated": 0, "missing_local": 0}
        for row_id, raw_path, existing_key in rows:
            p = Path(str(raw_path))
            if not p.is_file():
                t_stats["missing_local"] += 1
                summary["missing_local"] += 1
                continue
            size = p.stat().st_size
            t_stats["candidates"] += 1
            t_stats["bytes"] += size
            summary["total_candidates"] += 1
            summary["total_bytes"] += size
            key = str(existing_key) if existing_key else f"{prefix}/{row_id}{p.suffix.lower() or '.bin'}"
            if execute and backend is not None:
                ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                await backend.put_bytes(key, p.read_bytes(), content_type=ctype)
                await session.execute(
                    text(
                        f"UPDATE {table} SET storage_backend = 's3', storage_key = :k "
                        f"WHERE {pk_col} = :rid"
                    ),
                    {"k": key, "rid": row_id},
                )
                t_stats["migrated"] += 1
                summary["migrated"] += 1
        summary["tables"][table] = t_stats
        if remaining is not None:
            remaining = max(0, remaining - len(rows))
            if remaining == 0:
                break

    if execute:
        await session.commit()
    return summary


async def _run_cli(database_url: str, execute: bool, limit: int | None, as_json: bool) -> int:
    backend: StorageBackend | None = None
    if execute:
        settings = get_settings()
        candidate = get_storage_backend(settings)
        if not isinstance(candidate, S3StorageBackend):
            print("Error: STORAGE_BACKEND must be 's3' with valid S3_* credentials for --execute.", file=sys.stderr)
            return 1
        backend = candidate

    engine = create_async_engine(database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with factory() as session:
            report = await plan_or_migrate_storage(
                session, backend=backend, execute=execute, limit=limit
            )
    finally:
        await engine.dispose()

    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Storage migration ({report['mode']}): candidates={report['total_candidates']} "
            f"bytes={report['total_bytes']} migrated={report['migrated']} "
            f"missing_local={report['missing_local']}"
        )
        for tbl, st in report["tables"].items():
            print(f"  - {tbl:18s}: {st}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate Darsyar local files to S3-compatible storage.")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--execute", action="store_true", help="Upload files and update DB rows (default: dry-run).")
    parser.add_argument("--limit", type=int, default=None, help="Maximum rows to inspect across tables.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = parser.parse_args(argv)
    if not args.database_url:
        print("Error: --database-url or DATABASE_URL is required.", file=sys.stderr)
        return 1
    return asyncio.run(_run_cli(args.database_url, args.execute, args.limit, args.json))


if __name__ == "__main__":
    raise SystemExit(main())
