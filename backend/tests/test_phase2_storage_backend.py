"""Phase 2 (T2.2) tests: LocalStorageBackend, S3StorageBackend (SigV4), migration & API."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.auth import User, UserFile
from app.services.storage_backend import (
    InvalidStorageKeyError,
    LocalStorageBackend,
    S3StorageBackend,
    StorageObjectNotFound,
    get_storage_backend,
    normalize_storage_key,
)
from scripts.migrate_storage_to_s3 import plan_or_migrate_storage


def _make_mock_s3_transport():
    store: dict[str, tuple[bytes, str]] = {}
    seen_requests: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url), dict(request.headers)))
        # Every S3 call must carry valid AWS4-HMAC-SHA256 headers
        auth = request.headers.get("authorization", "")
        if not auth.startswith("AWS4-HMAC-SHA256 Credential="):
            return httpx.Response(403, text="Missing SigV4 authorization")
        if "x-amz-date" not in request.headers or "x-amz-content-sha256" not in request.headers:
            return httpx.Response(403, text="Missing SigV4 headers")

        path = request.url.path.lstrip("/")
        if request.method == "HEAD" and "/" not in path:
            # Bucket health check
            return httpx.Response(200 if path == "darsyar-bucket" else 404)

        if request.method == "PUT":
            store[path] = (request.content, request.headers.get("content-type", "application/octet-stream"))
            return httpx.Response(200)
        if request.method == "HEAD":
            return httpx.Response(200 if path in store else 404)
        if request.method == "GET":
            if path not in store:
                return httpx.Response(404)
            data, ctype = store[path]
            return httpx.Response(200, content=data, headers={"Content-Type": ctype})
        if request.method == "DELETE":
            if path not in store:
                return httpx.Response(404)
            del store[path]
            return httpx.Response(204)
        return httpx.Response(405)

    return httpx.MockTransport(handler), store, seen_requests


@pytest.mark.asyncio
async def test_local_storage_backend_crud_stream_and_traversal_guard(tmp_path):
    backend = LocalStorageBackend(root=tmp_path / "store")
    health = await backend.health_check()
    assert health["ok"] is True
    assert health["backend"] == "local"

    with pytest.raises(InvalidStorageKeyError):
        normalize_storage_key("../etc/passwd")
    with pytest.raises(InvalidStorageKeyError):
        normalize_storage_key("user_files/../../secret.txt")
    with pytest.raises(InvalidStorageKeyError):
        normalize_storage_key("bad\\windows\\path")

    saved = await backend.put_bytes("user_files/u1/sample.txt", b"salam darsyar", content_type="text/plain")
    assert saved.backend == "local"
    assert saved.size_bytes == 13
    assert await backend.exists("user_files/u1/sample.txt") is True
    assert await backend.get_bytes("user_files/u1/sample.txt") == b"salam darsyar"

    chunks = [chunk async for chunk in backend.open_stream("user_files/u1/sample.txt", chunk_size=5)]
    assert b"".join(chunks) == b"salam darsyar"

    assert await backend.delete("user_files/u1/sample.txt") is True
    assert await backend.delete("user_files/u1/sample.txt") is False
    with pytest.raises(StorageObjectNotFound):
        await backend.get_bytes("user_files/u1/sample.txt")


@pytest.mark.asyncio
async def test_s3_storage_backend_sigv4_crud_stream_and_health():
    transport, store, seen = _make_mock_s3_transport()
    backend = S3StorageBackend(
        endpoint_url="https://s3.example.test",
        bucket="darsyar-bucket",
        access_key_id="AKIA_TEST",
        secret_access_key="SUPER_SECRET_KEY_12345",
        region="ir-thr-at1",
        key_prefix="prod",
        force_path_style=True,
        transport=transport,
    )

    health = await backend.health_check()
    assert health["ok"] is True
    assert health["backend"] == "s3"
    assert health["bucket"] == "darsyar-bucket"

    payload = b"PDF-or-audio-bytes-0123456789"
    stored = await backend.put_bytes("podcast_audio/ep-1.mp3", payload, content_type="audio/mpeg")
    assert stored.backend == "s3"
    assert stored.uri == "s3://darsyar-bucket/prod/podcast_audio/ep-1.mp3"
    assert "darsyar-bucket/prod/podcast_audio/ep-1.mp3" in store

    assert await backend.exists("podcast_audio/ep-1.mp3") is True
    assert await backend.get_bytes("podcast_audio/ep-1.mp3") == payload

    streamed = b"".join([c async for c in backend.open_stream("podcast_audio/ep-1.mp3", chunk_size=8)])
    assert streamed == payload

    # Verify SigV4 authorization header includes credential scope with region
    assert any("ir-thr-at1/s3/aws4_request" in hdrs.get("authorization", "") for _, _, hdrs in seen)

    assert await backend.delete("podcast_audio/ep-1.mp3") is True
    assert await backend.exists("podcast_audio/ep-1.mp3") is False
    with pytest.raises(StorageObjectNotFound):
        await backend.get_bytes("podcast_audio/ep-1.mp3")

    # Factory rejects invalid endpoint scheme
    bad = SimpleNamespace(
        storage_backend="s3",
        s3_endpoint_url="ftp://invalid",
        s3_bucket="b",
        s3_access_key_id="k",
        s3_secret_access_key="s",
    )
    with pytest.raises(ValueError):
        get_storage_backend(bad)


@pytest.mark.asyncio
async def test_migrate_storage_to_s3_dry_run_and_execute_keeps_local_file(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'mig_s3.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    local_file = tmp_path / "legacy_note.txt"
    local_file.write_bytes(b"legacy content")

    async with factory() as session:
        session.add(User(id="u-mig", phone_number="09126660001"))
        await session.flush()
        session.add(
            UserFile(
                id="f-legacy",
                user_id="u-mig",
                original_filename="legacy_note.txt",
                storage_path=str(local_file),
                storage_backend=None,
                storage_key=None,
                mime_type="text/plain",
                category="file",
                size_bytes=14,
            )
        )
        await session.commit()

    transport, store, _ = _make_mock_s3_transport()
    s3 = S3StorageBackend(
        endpoint_url="https://s3.example.test",
        bucket="darsyar-bucket",
        access_key_id="AKIA",
        secret_access_key="SECRET_9999",
        transport=transport,
    )

    async with factory() as session:
        dry = await plan_or_migrate_storage(session, execute=False)
        assert dry["mode"] == "dry_run"
        assert dry["total_candidates"] == 1
        assert dry["migrated"] == 0
        assert store == {}

        real = await plan_or_migrate_storage(session, backend=s3, execute=True)
        assert real["mode"] == "execute"
        assert real["migrated"] == 1
        row = await session.get(UserFile, "f-legacy")
        assert row is not None
        assert row.storage_backend == "s3"
        assert row.storage_key == "user_files/f-legacy.txt"
        assert local_file.is_file()  # never deleted automatically
        assert store["darsyar-bucket/user_files/f-legacy.txt"][0] == b"legacy content"

    await engine.dispose()


def test_alembic_f7a8b9c0d1e2_adds_and_drops_storage_columns(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from app.core.config import get_settings

    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "mig_t22.sqlite3"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(cfg, "f7a8b9c0d1e2")
    sync_engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(sync_engine)
    for tbl in ("books", "user_files", "source_figures", "audio_cache", "podcast_episodes"):
        cols = {c["name"] for c in insp.get_columns(tbl)}
        assert "storage_backend" in cols and "storage_key" in cols
    sync_engine.dispose()

    command.downgrade(cfg, "e6f7a8b9c0d1")
    sync_engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(sync_engine)
    for tbl in ("books", "user_files", "source_figures", "audio_cache", "podcast_episodes"):
        cols = {c["name"] for c in insp.get_columns(tbl)}
        assert "storage_backend" not in cols and "storage_key" not in cols
    sync_engine.dispose()
    get_settings.cache_clear()
