"""Backup / verify / restore for the database + storage tree (Phase 14 — T14.4).

* SQLite — crash-safe online copy via the sqlite3 backup API + ``PRAGMA integrity_check``.
* PostgreSQL — ``pg_dump -Fc`` / ``pg_restore`` (real commands; skipped honestly when
  the binaries are absent, e.g. local sandboxes — CI runs the PostgreSQL drill).
* Storage tree — per-file copy with SHA-256 checksums recorded in the manifest.
* S3 — optional push of the backup archive through ``storage_backend`` when
  ``BACKUP_S3_PREFIX`` is configured (MinIO/Arvan/AWS).

CLI::

    python -m app.services.backup_service backup   [--label nightly]
    python -m app.services.backup_service verify   --path backups/<stamp>
    python -m app.services.backup_service restore  --path backups/<stamp>
    python -m app.services.backup_service prune    [--keep 7]

Every function accepts explicit paths so the test suite exercises the real code
paths against temp directories.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class BackupError(RuntimeError):
    """Raised when a backup/restore operation cannot proceed safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_postgresql_url(database_url: str) -> bool:
    """Recognize plain PostgreSQL and SQLAlchemy driver-qualified URLs."""
    scheme = database_url.partition("://")[0].strip().lower()
    return scheme in {"postgres", "postgresql"} or scheme.startswith(("postgres+", "postgresql+"))


def _postgres_cli_url(database_url: str) -> str:
    """Strip SQLAlchemy's +driver suffix before passing a URL to libpq tools."""
    scheme, separator, remainder = database_url.partition("://")
    if not separator or not _is_postgresql_url(database_url):
        raise BackupError("آدرس PostgreSQL برای ابزارهای pg_dump/pg_restore معتبر نیست.")
    base_scheme = scheme.split("+", 1)[0].lower()
    if base_scheme == "postgres":
        base_scheme = "postgresql"
    return f"{base_scheme}://{remainder}"


def _sqlite_path_from_url(database_url: str) -> Path:
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if database_url.startswith(prefix):
            raw = database_url[len(prefix) :]
            if raw in (":memory:", ""):
                raise BackupError("پایگاه‌دادهٔ in-memory قابل بکاپ نیست؛ DATABASE_URL فایلی بدهید.")
            return Path(raw.split("?")[0])
    raise BackupError(f"تنها URL فایلی SQLite برای بکاپ محلی پشتیبانی می‌شود: {database_url.split('://')[0]}")


def sqlite_online_backup(database_path: Path, dest_path: Path) -> dict[str, Any]:
    """Crash-safe copy of a SQLite database (WAL included) via the backup API."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(str(database_path))
    try:
        dest = sqlite3.connect(str(dest_path))
        try:
            source.backup(dest)
            dest.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            dest.close()
    finally:
        source.close()
    return {"engine": "sqlite", "file": dest_path.name, "sha256": _sha256(dest_path), "size_bytes": dest_path.stat().st_size}


def pg_dump_backup(database_url: str, dest_path: Path) -> dict[str, Any]:
    """``pg_dump -Fc`` custom-format dump. Raises BackupError when pg_dump is missing."""
    if shutil.which("pg_dump") is None:
        raise BackupError("pg_dump یافت نشد؛ در CI یا میزبان تولید نصب کنید (postgresql-client).")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["pg_dump", "--no-owner", "-Fc", "-f", str(dest_path), _postgres_cli_url(database_url)],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if result.returncode != 0:
        raise BackupError(f"pg_dump ناموفق بود: {result.stderr.strip()[:400]}")
    return {"engine": "postgresql", "file": dest_path.name, "sha256": _sha256(dest_path), "size_bytes": dest_path.stat().st_size}


def copy_storage_tree(storage_dir: Path, dest_dir: Path) -> dict[str, Any]:
    """Copy the storage tree and record per-file checksums."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    files: list[dict[str, Any]] = []
    total = 0
    if storage_dir.is_dir():
        for src in sorted(storage_dir.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(storage_dir)
            target = dest_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            size = src.stat().st_size
            total += size
            files.append({"path": rel.as_posix(), "sha256": _sha256(src), "size_bytes": size})
    return {"files": files, "count": len(files), "total_bytes": total}


def create_backup(
    *,
    database_url: str,
    storage_dir: Path,
    backup_dir: Path,
    label: str = "auto",
    app_phase: str = "14",
) -> Path:
    """Create ``backup_dir/<utc-stamp>-<label>/`` with the DB dump, storage copy & manifest."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"-{uuid.uuid4().hex[:6]}"
    target = backup_dir / f"{stamp}-{label}"
    target.mkdir(parents=True, exist_ok=False)

    if _is_postgresql_url(database_url):
        db_meta = pg_dump_backup(database_url, target / "database.dump")
    else:
        db_meta = sqlite_online_backup(_sqlite_path_from_url(database_url), target / "database.sqlite3")
    storage_meta = copy_storage_tree(storage_dir, target / "storage")
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "app_phase": app_phase,
        "database": db_meta,
        "storage": storage_meta,
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def verify_backup(backup_path: Path) -> dict[str, Any]:
    """Recompute every checksum recorded in the manifest."""
    manifest_path = backup_path / "manifest.json"
    if not manifest_path.is_file():
        raise BackupError(f"manifest.json در {backup_path} یافت نشد.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    checked = 0

    db_meta = manifest.get("database", {})
    db_file = backup_path / db_meta.get("file", "")
    if db_file.is_file():
        checked += 1
        if _sha256(db_file) != db_meta.get("sha256"):
            mismatches.append(db_file.name)
    else:
        mismatches.append(db_meta.get("file", "database"))

    for entry in manifest.get("storage", {}).get("files", []):
        file_path = backup_path / "storage" / entry["path"]
        if file_path.is_file():
            checked += 1
            if _sha256(file_path) != entry.get("sha256"):
                mismatches.append(entry["path"])
        else:
            mismatches.append(entry["path"])
    return {"ok": not mismatches, "checked": checked, "mismatches": mismatches, "manifest": manifest}


def restore_backup(backup_path: Path, *, database_url: str, storage_dir: Path) -> dict[str, Any]:
    """Restore the DB dump + storage tree and verify integrity."""
    report = verify_backup(backup_path)
    if not report["ok"]:
        raise BackupError(f"بکاپ خراب است؛ بازیابی متوقف شد: {report['mismatches'][:5]}")
    manifest = report["manifest"]

    restored_db = None
    if _is_postgresql_url(database_url):
        if shutil.which("pg_restore") is None:
            raise BackupError("pg_restore یافت نشد؛ بازیابی PostgreSQL نیازمند postgresql-client است.")
        dump = backup_path / manifest["database"]["file"]
        result = subprocess.run(
            ["pg_restore", "--no-owner", "--clean", "--if-exists", "-d", _postgres_cli_url(database_url), str(dump)],
            capture_output=True,
            text=True,
            timeout=1800,
        )
        if result.returncode != 0:
            raise BackupError(f"pg_restore ناموفق بود: {result.stderr.strip()[:400]}")
        restored_db = str(dump)
    else:
        target_db = _sqlite_path_from_url(database_url)
        target_db.parent.mkdir(parents=True, exist_ok=True)
        source_db = backup_path / manifest["database"]["file"]
        if target_db.exists():
            target_db.unlink()
        shutil.copy2(source_db, target_db)
        integrity = sqlite3.connect(str(target_db)).execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise BackupError(f"بررسی یکپارچگی SQLite پس از بازیابی ناموفق بود: {integrity}")
        restored_db = str(target_db)

    if storage_dir.exists():
        shutil.rmtree(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    restored_files = 0
    for entry in manifest.get("storage", {}).get("files", []):
        src = backup_path / "storage" / entry["path"]
        dst = storage_dir / entry["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        restored_files += 1
    return {"restored_db": restored_db, "restored_files": restored_files, "integrity": "ok"}


def prune_backups(backup_dir: Path, keep: int = 7) -> list[str]:
    """Keep the newest ``keep`` backup directories (by name = UTC stamp), remove the rest."""
    if keep < 1:
        raise BackupError("keep باید حداقل ۱ باشد.")
    entries = sorted((p for p in backup_dir.iterdir() if p.is_dir() and (p / "manifest.json").is_file()), reverse=True)
    removed: list[str] = []
    for stale in entries[keep:]:
        shutil.rmtree(stale)
        removed.append(stale.name)
    return removed


async def push_backup_to_storage(backup_path: Path, settings: Any | None = None) -> dict[str, Any]:
    """Push the manifest + DB dump to S3-compatible storage when configured."""
    cfg = settings
    if cfg is None:
        from app.core.config import get_settings

        cfg = get_settings()
    prefix = (getattr(cfg, "backup_s3_prefix", None) or "").strip()
    backend = str(getattr(cfg, "storage_backend", "local") or "local").strip().lower()
    if not prefix or backend != "s3":
        return {"skipped": True, "reason": "backup_s3_prefix/storage_backend not configured"}
    from app.services.storage_backend import get_storage_backend

    storage = get_storage_backend(cfg)
    sent = 0
    for name in ("manifest.json",):
        data = (backup_path / name).read_bytes()
        await storage.put_bytes(f"{prefix.rstrip('/')}/{backup_path.name}/{name}", data)
        sent += 1
    for entry in sorted(backup_path.glob("database.*")):
        await storage.put_bytes(f"{prefix.rstrip('/')}/{backup_path.name}/{entry.name}", entry.read_bytes())
        sent += 1

    # A database dump without the corresponding uploaded files is not a restorable
    # application backup. Preserve each relative storage path under the same backup
    # prefix so restore tooling can reconstruct the original tree deterministically.
    storage_root = backup_path / "storage"
    if storage_root.is_dir():
        root_resolved = storage_root.resolve()
        for source in sorted(storage_root.rglob("*")):
            # Do not follow symlinks: a crafted storage tree must not upload files
            # outside the backup directory.
            if source.is_symlink() or not source.is_file():
                continue
            resolved = source.resolve()
            if not resolved.is_relative_to(root_resolved):
                raise BackupError(f"مسیر فایل ذخیره‌سازی خارج از پوشهٔ بکاپ است: {source}")
            relative = source.relative_to(storage_root).as_posix()
            key = f"{prefix.rstrip('/')}/{backup_path.name}/storage/{relative}"
            await storage.put_bytes(key, source.read_bytes())
            sent += 1

    return {"skipped": False, "uploaded": sent, "key_prefix": f"{prefix.rstrip('/')}/{backup_path.name}"}


def main() -> None:  # pragma: no cover - CLI entry
    from app.core.config import get_settings

    parser = argparse.ArgumentParser(description="Darsyar backup / verify / restore / prune")
    sub = parser.add_subparsers(dest="command", required=True)
    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--label", default="auto")
    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--path", required=True)
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--path", required=True)
    p_prune = sub.add_parser("prune")
    p_prune.add_argument("--keep", type=int, default=0)
    args = parser.parse_args()

    cfg = get_settings()
    backup_dir = Path(getattr(cfg, "backup_dir", "backups"))
    storage_dir = Path("storage")
    if args.command == "backup":
        path = create_backup(
            database_url=str(getattr(cfg, "database_url", "")),
            storage_dir=storage_dir,
            backup_dir=backup_dir,
            label=args.label,
        )
        print(json.dumps({"backup": str(path), "verify": verify_backup(path)}, ensure_ascii=False))
    elif args.command == "verify":
        print(json.dumps(verify_backup(Path(args.path)), ensure_ascii=False))
    elif args.command == "restore":
        print(
            json.dumps(
                restore_backup(
                    Path(args.path),
                    database_url=str(getattr(cfg, "database_url", "")),
                    storage_dir=storage_dir,
                ),
                ensure_ascii=False,
            )
        )
    elif args.command == "prune":
        keep = args.keep or int(getattr(cfg, "backup_keep", 7) or 7)
        print(json.dumps({"removed": prune_backups(backup_dir, keep=keep)}, ensure_ascii=False))


if __name__ == "__main__":  # pragma: no cover
    main()
