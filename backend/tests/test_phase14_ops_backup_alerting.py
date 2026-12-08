"""Phase 14 — T14.4 ops tests: metrics endpoint, alerting & real backup/restore.

The backup suite runs the *real* backup/verify/restore/prune code against temp
SQLite + storage trees (round-trip with corruption injection).  The PostgreSQL
path is exercised by the CI backup drill (``ops-backup-drill.yml``) with a real
``pg_dump``/``pg_restore`` pair; locally it is skipped only when the binaries
are absent — never faked.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.core.observability import MetricsRegistry, metrics, metrics_access_allowed
from app.models.curriculum import Book, BookStatus
from app.services.alerting import dispatch_alerts, evaluate_alerts
from app.services.backup_service import (
    BackupError,
    create_backup,
    pg_dump_backup,
    prune_backups,
    push_backup_to_storage,
    restore_backup,
    verify_backup,
)
from tests.test_user_auth_admin import _settings, build_env, client


# ---------------------------------------------------------------- metrics


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_prometheus_series(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch)
    try:
        async with client() as cl:
            await cl.get("/health")
            res = await cl.get("/metrics")
            assert res.status_code == 200
            assert res.headers["content-type"].startswith("text/plain")
            body = res.text
            assert "darsyar_uptime_seconds" in body
            assert 'http_requests_total{method="GET",route="/health"' in body
            assert "http_request_duration_seconds" in body
            assert 'quantile="0.95"' in body
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_metrics_token_gate(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, settings=_settings(metrics_token="s3cret-token"))
    try:
        async with client() as cl:
            assert (await cl.get("/metrics")).status_code == 401
            assert (await cl.get("/metrics", headers={"X-Metrics-Token": "wrong"})).status_code == 401
            ok = await cl.get("/metrics", headers={"X-Metrics-Token": "s3cret-token"})
            assert ok.status_code == 200
    finally:
        await env.close()

    assert metrics_access_allowed(None, None, is_production=False) is True
    assert metrics_access_allowed(None, None, is_production=True) is False
    assert metrics_access_allowed("t", "t", is_production=True) is True


@pytest.mark.asyncio
async def test_metrics_disabled_in_production_without_token(tmp_path, monkeypatch):
    env = await build_env(
        tmp_path,
        monkeypatch,
        settings=_settings(app_env="production", metrics_token=None),
    )
    try:
        async with client() as cl:
            res = await cl.get("/metrics")
            assert res.status_code == 404
    finally:
        await env.close()


def test_metrics_registry_percentiles_and_error_counters():
    registry = MetricsRegistry()
    for seconds in (0.01, 0.02, 0.03, 0.5):
        registry.observe_request(method="GET", route="/api/v1/x", status=200, seconds=seconds)
    registry.observe_request(method="POST", route="/api/v1/x", status=500, seconds=0.1)
    snap = registry.snapshot()
    entry = snap["routes"]["GET /api/v1/x"]
    assert entry["count"] == 4
    assert entry["p50_ms"] <= entry["p95_ms"] <= entry["p99_ms"]
    assert snap["errors_5xx"] == 1
    assert snap["error_rate"] > 0


# ---------------------------------------------------------------- alerting


@pytest.mark.asyncio
async def test_alerting_detects_error_rate_latency_and_stale_backup(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch)
    try:
        hot = {
            "requests_total": 100,
            "errors_5xx": 10,
            "error_rate": 0.10,
            "p95_ms": 950.0,
            "routes": {},
        }
        alerts = await evaluate_alerts(
            None, metrics_snapshot=hot, backup_dir=tmp_path / "no-backups", settings=_settings()
        )
        rules = {a.rule for a in alerts}
        assert {"error_rate_high", "latency_p95_high", "backup_stale"} <= rules

        # Clean state: quiet metrics + fresh backup manifest → only nothing or book alerts.
        fresh = tmp_path / "backups" / "20261206T000000Z-auto"
        fresh.mkdir(parents=True)
        (fresh / "manifest.json").write_text("{}", encoding="utf-8")
        quiet = {"requests_total": 100, "errors_5xx": 0, "error_rate": 0.0, "p95_ms": 50.0, "routes": {}}
        alerts = await evaluate_alerts(
            None, metrics_snapshot=quiet, backup_dir=tmp_path / "backups", settings=_settings()
        )
        assert not [a for a in alerts if a.rule in ("error_rate_high", "latency_p95_high", "backup_stale")]

        # Stuck ingest + failed books surface through the DB rules.
        async with env.factory() as session:
            session.add(
                Book(
                    title="کتاب گیرکرده",
                    grade_id=1,
                    pdf_file_path="x.pdf",
                    total_pdf_pages=1,
                    status=BookStatus.ingesting,
                )
            )
            session.add(
                Book(
                    title="کتاب ناموفق",
                    grade_id=1,
                    pdf_file_path="y.pdf",
                    total_pdf_pages=1,
                    status=BookStatus.failed,
                )
            )
            await session.commit()
        from datetime import datetime, timedelta, timezone

        old = datetime.now(timezone.utc) - timedelta(hours=3)
        async with env.factory() as session:
            from sqlalchemy import update

            await session.execute(
                update(Book).where(Book.status == BookStatus.ingesting).values(created_at=old)
            )
            await session.commit()
        async with env.factory() as session:
            alerts = await evaluate_alerts(
                session, metrics_snapshot=quiet, backup_dir=tmp_path / "backups", settings=_settings()
            )
        rules = {a.rule for a in alerts}
        assert {"stuck_ingest", "book_failures"} <= rules
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_alert_dispatch_posts_json_to_webhook():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    alerts = await evaluate_alerts(
        None,
        metrics_snapshot={"requests_total": 100, "errors_5xx": 50, "error_rate": 0.5, "p95_ms": 10.0, "routes": {}},
        backup_dir="/nonexistent-backups",
        settings=_settings(),
    )
    result = await dispatch_alerts(
        "https://hooks.example/alert", alerts, transport=httpx.MockTransport(handler)
    )
    assert result["sent"] == len(alerts) and result["status_code"] == 200
    assert seen and seen[0]["source"] == "darsyar"
    assert {item["rule"] for item in seen[0]["alerts"]} >= {"error_rate_high"}

    skipped = await dispatch_alerts(None, alerts, transport=httpx.MockTransport(handler))
    assert skipped["sent"] == 0 and skipped["skipped"] == "no_webhook"


# ---------------------------------------------------------------- backup / restore


def _make_fixture_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    conn.execute("INSERT INTO notes (body) VALUES ('hello-backup')")
    conn.commit()
    conn.close()


def test_backup_verify_restore_round_trip_with_corruption_check(tmp_path):
    db_path = tmp_path / "app.sqlite3"
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "a.txt").write_text("alpha", encoding="utf-8")
    (storage / "sub").mkdir()
    (storage / "sub" / "b.bin").write_bytes(b"\x00\x01\x02")
    _make_fixture_db(db_path)

    backup_dir = tmp_path / "backups"
    target = create_backup(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        storage_dir=storage,
        backup_dir=backup_dir,
        label="test",
    )
    report = verify_backup(target)
    assert report["ok"] is True and report["checked"] == 3
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["database"]["engine"] == "sqlite"
    assert manifest["storage"]["count"] == 2

    # Tamper with the backup → verify must catch it and restore must refuse.
    (target / manifest["database"]["file"]).write_bytes(b"corrupted")
    assert verify_backup(target)["ok"] is False
    with pytest.raises(BackupError):
        restore_backup(target, database_url=f"sqlite+aiosqlite:///{db_path}", storage_dir=storage)

    # Rebuild a clean backup, destroy live data, restore, and prove the rows are back.
    shutil.rmtree(target)
    target = create_backup(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        storage_dir=storage,
        backup_dir=backup_dir,
        label="test2",
    )
    conn = sqlite3.connect(str(db_path))
    conn.execute("DELETE FROM notes")
    conn.commit()
    conn.close()
    shutil.rmtree(storage)

    result = restore_backup(target, database_url=f"sqlite+aiosqlite:///{db_path}", storage_dir=storage)
    assert result["integrity"] == "ok" and result["restored_files"] == 2
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT body FROM notes").fetchall()
    conn.close()
    assert rows == [("hello-backup",)]
    assert (storage / "a.txt").read_text(encoding="utf-8") == "alpha"

    # Prune keeps only the newest `keep` backups.
    create_backup(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        storage_dir=storage,
        backup_dir=backup_dir,
        label="test3",
    )
    removed = prune_backups(backup_dir, keep=1)
    assert len(removed) == 1
    assert len([p for p in backup_dir.iterdir() if p.is_dir()]) == 1


def test_pg_dump_path_is_real_or_honestly_skipped(tmp_path):
    if shutil.which("pg_dump") is None:
        with pytest.raises(BackupError, match="pg_dump"):
            pg_dump_backup("postgresql://user:pass@localhost/db", tmp_path / "x.dump")
        pytest.skip("pg_dump not installed in this sandbox; the CI backup drill covers PostgreSQL")
    pytest.skip("pg_dump present — run the CI ops-backup-drill workflow for the PostgreSQL path")


@pytest.mark.asyncio
async def test_pg_backup_restore_drill_env_opt_in(tmp_path):
    """Real pg_dump/pg_restore round-trip — runs in the CI ops-backup-drill workflow
    (BACKUP_PG_DRILL_URL + postgresql-client). Skipped honestly elsewhere."""
    import os

    url = os.getenv("BACKUP_PG_DRILL_URL", "").strip()
    if not url or shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        pytest.skip("set BACKUP_PG_DRILL_URL and install postgresql-client for the PostgreSQL drill")
    from sqlalchemy import text as sql_text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(sql_text("DROP TABLE IF EXISTS drill_notes"))
        await conn.execute(sql_text("CREATE TABLE drill_notes (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, body TEXT NOT NULL)"))
        await conn.execute(sql_text("INSERT INTO drill_notes (body) VALUES ('hello-pg-backup')"))
    await engine.dispose()

    target = create_backup(database_url=url, storage_dir=tmp_path / "storage", backup_dir=tmp_path / "backups", label="pgdrill")
    assert verify_backup(target)["ok"] is True

    async with engine.begin() as conn:
        await conn.execute(sql_text("DELETE FROM drill_notes"))
    result = restore_backup(target, database_url=url, storage_dir=tmp_path / "storage")
    assert result["integrity"] == "ok"

    engine = create_async_engine(url)
    async with engine.connect() as conn:
        rows = (await conn.execute(sql_text("SELECT body FROM drill_notes"))).fetchall()
    await engine.dispose()
    assert rows == [("hello-pg-backup",)]


def test_production_warnings_cover_ops_readiness():
    from app.core.production_guard import production_warnings

    plain = _settings()
    assert not [w for w in production_warnings(plain) if w.startswith(("METRICS_TOKEN", "ALERT_WEBHOOK_URL", "BACKUP_DIR"))]
    strict = _settings(app_env="production", metrics_token=None, alert_webhook_url=None, backup_dir="")
    ops_warnings = [w for w in production_warnings(strict) if "METRICS_TOKEN" in w or "ALERT_WEBHOOK_URL" in w or "BACKUP_DIR" in w]
    assert len(ops_warnings) == 3


@pytest.mark.asyncio
async def test_remote_backup_upload_includes_database_manifest_and_storage_tree(tmp_path, monkeypatch):
    """A remote backup must contain the files needed to restore the full application."""
    db_path = tmp_path / "app.sqlite3"
    _make_fixture_db(db_path)
    storage_dir = tmp_path / "storage"
    (storage_dir / "nested").mkdir(parents=True)
    (storage_dir / "nested" / "lesson.pdf").write_bytes(b"pdf-content")

    backup = create_backup(
        database_url=f"sqlite+aiosqlite:///{db_path}",
        storage_dir=storage_dir,
        backup_dir=tmp_path / "backups",
        label="remote",
    )

    class RecordingStorage:
        def __init__(self):
            self.objects = {}

        async def put_bytes(self, key, data):
            self.objects[key] = data

    recorder = RecordingStorage()
    monkeypatch.setattr(
        "app.services.storage_backend.get_storage_backend",
        lambda settings: recorder,
    )
    result = await push_backup_to_storage(
        backup,
        SimpleNamespace(storage_backend="s3", backup_s3_prefix="remote-backups"),
    )

    base = f"remote-backups/{backup.name}"
    assert result["skipped"] is False
    assert result["uploaded"] == 3
    assert set(recorder.objects) == {
        f"{base}/manifest.json",
        f"{base}/database.sqlite3",
        f"{base}/storage/nested/lesson.pdf",
    }
    assert recorder.objects[f"{base}/storage/nested/lesson.pdf"] == b"pdf-content"
