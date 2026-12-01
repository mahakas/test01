#!/usr/bin/env python3
"""Validate or import a prepared Darsyar RAG package.

Run from ``backend/``. Validation is the default and is read-only. ``--apply``
requires an existing curriculum Book row and imports pages as needs_review; it
does not call an AI provider or generate embeddings.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.rag_package_import import (  # noqa: E402
    PackageValidationError,
    import_into_book,
    validate_package,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Path to the prepared RAG ZIP archive")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Import into the specified existing Book (pages stay needs_review; no embeddings)",
    )
    parser.add_argument("--book-id", type=int, help="Existing Darsyar Book ID; required with --apply")
    parser.add_argument(
        "--overwrite-human",
        action="store_true",
        help="Allow replacing pages previously marked as human-edited",
    )
    parser.add_argument(
        "--allow-title-mismatch",
        action="store_true",
        help="Allow an exact title mismatch only after confirming this is the intended edition",
    )
    args = parser.parse_args()

    if args.apply != (args.book_id is not None):
        parser.error("--apply and --book-id must be supplied together")

    try:
        package = validate_package(args.package)
        print(json.dumps(package.summary, ensure_ascii=False, indent=2))
        if args.apply:
            result = asyncio.run(
                import_into_book(
                    package,
                    book_id=args.book_id,
                    overwrite_human=args.overwrite_human,
                    allow_title_mismatch=args.allow_title_mismatch,
                )
            )
            print("\nImport result:")
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (PackageValidationError, OSError, RuntimeError) as exc:
        print(f"Import stopped: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
