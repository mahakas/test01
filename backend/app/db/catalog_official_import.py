"""CLI runner for importing verified official Iranian education-catalog packs.

Usage:
    backend/.venv/bin/python -m app.db.catalog_official_import --file pack.json --dry-run
    backend/.venv/bin/python -m app.db.catalog_official_import --file pack.json
    backend/.venv/bin/python -m app.db.catalog_official_import --file textbooks.csv --dataset textbooks --year 1405-1406
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from fastapi import HTTPException

from app.db.session import async_session_factory
from app.services.catalog_verification_service import (
    DEFAULT_ACADEMIC_YEAR_CODE,
    import_official_catalog,
    parse_official_csv,
)


async def _run(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"File not found: {path}", file=sys.stderr)
        return 2

    raw_text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".csv":
        if not args.dataset:
            print("--dataset (textbooks|programs) is required for CSV files.", file=sys.stderr)
            return 2
        payload = parse_official_csv(
            raw_text,
            dataset=args.dataset,
            academic_year_code=args.year,
            dry_run=args.dry_run,
            strict_official_domain=args.strict_official_domain,
            notes=args.notes or f"CLI CSV import: {path.name}",
        )
        fmt = "csv"
    else:
        payload = json.loads(raw_text)
        if args.year:
            payload.setdefault("academic_year_code", args.year)
        if args.dry_run:
            payload["dry_run"] = True
        if args.strict_official_domain:
            payload["strict_official_domain"] = True
        if args.notes:
            payload["notes"] = args.notes
        fmt = "json"

    async with async_session_factory() as session:
        try:
            result = await import_official_catalog(
                session, actor=None, payload=payload, source_format=fmt
            )
        except HTTPException as exc:
            print(json.dumps(exc.detail, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("valid") else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Import verified official education catalog data.")
    parser.add_argument("--file", required=True, help="Path to .json or .csv manifest")
    parser.add_argument("--dataset", choices=("textbooks", "programs"), help="Required when --file is .csv")
    parser.add_argument("--year", default=DEFAULT_ACADEMIC_YEAR_CODE, help="Academic year code (default 1405-1406)")
    parser.add_argument("--dry-run", action="store_true", help="Validate without modifying the database")
    parser.add_argument(
        "--strict-official-domain",
        action="store_true",
        help="Reject source_url hosts outside official Ministry domains",
    )
    parser.add_argument("--notes", default=None, help="Audit note stored in catalog_import_runs")
    sys.exit(asyncio.run(_run(parser.parse_args())))


if __name__ == "__main__":
    main()
