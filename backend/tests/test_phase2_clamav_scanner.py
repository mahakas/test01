"""Phase 2 (T2.3) tests: ClamAV INSTREAM scanner, EICAR blocking, fail-closed strict mode & admin endpoints."""

from __future__ import annotations

import asyncio
import socket
import struct
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.production_guard import production_warnings
from app.services.upload_guard import (
    enforce_file_malware_scan,
    enforce_upload_malware_scan,
    ping_clamav,
    scan_bytes_clamav,
)

# Standard EICAR antivirus test string assembled dynamically to avoid false-positive AV triggers.
_EICAR = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$"
    b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!"
    b"$H+H*"
)


async def _start_mock_clamd(*, stall_seconds: float = 0.0):
    async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            cmd = await reader.readuntil(b"\x00")
            if stall_seconds > 0:
                await asyncio.sleep(stall_seconds)
            if cmd == b"zPING\x00":
                writer.write(b"PONG\x00")
                await writer.drain()
                return
            if cmd == b"zINSTREAM\x00":
                buf = bytearray()
                while True:
                    hdr = await reader.readexactly(4)
                    (chunk_len,) = struct.unpack("!I", hdr)
                    if chunk_len == 0:
                        break
                    buf.extend(await reader.readexactly(chunk_len))
                if _EICAR in buf:
                    writer.write(b"stream: Eicar-Signature FOUND\x00")
                else:
                    writer.write(b"stream: OK\x00")
                await writer.drain()
                return
            writer.write(b"UNKNOWN COMMAND\x00")
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, port


def _unused_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.asyncio
async def test_clamav_off_mode_skips_without_network():
    cfg = SimpleNamespace(
        clamav_mode="off",
        clamav_host="127.0.0.1",
        clamav_port=_unused_local_port(),
        clamav_socket_path=None,
        clamav_timeout_seconds=1.0,
    )
    res = await enforce_upload_malware_scan(_EICAR, filename="eicar.txt", settings=cfg)
    assert res.status == "skipped"
    assert res.mode == "off"


@pytest.mark.asyncio
async def test_clamav_ping_clean_and_eicar_rejected_with_log(tmp_path):
    server, port = await _start_mock_clamd()
    try:
        cfg_strict = SimpleNamespace(
            clamav_mode="strict",
            clamav_host="127.0.0.1",
            clamav_port=port,
            clamav_socket_path=None,
            clamav_timeout_seconds=3.0,
            clamav_max_stream_bytes=10 * 1024 * 1024,
        )
        pong = await ping_clamav(cfg_strict)
        assert pong["ok"] is True
        assert pong["target"] == f"127.0.0.1:{port}"

        clean = await enforce_upload_malware_scan(b"%PDF-1.7\nclean content", filename="book.pdf", settings=cfg_strict)
        assert clean.status == "clean"

        # EICAR blocked in strict mode AND emits security log (unaffected by alembic fileConfig disabling loggers)
        from app.services import upload_guard as _ug

        captured_messages: list[str] = []
        orig_warning = _ug._scan_logger.warning

        def _spy_warning(msg, *args, **kwargs):
            captured_messages.append(msg % args if args else str(msg))
            return orig_warning(msg, *args, **kwargs)

        _ug._scan_logger.warning = _spy_warning
        try:
            with pytest.raises(HTTPException) as exc_info:
                await enforce_upload_malware_scan(
                    _EICAR,
                    filename="virus.txt",
                    context="account_personal_upload",
                    actor_label="user-42",
                    settings=cfg_strict,
                )
        finally:
            _ug._scan_logger.warning = orig_warning
        assert exc_info.value.status_code == 422
        assert any("security.upload_malware_blocked" in msg for msg in captured_messages)

        # EICAR also blocked in warn mode (warn only relaxes daemon outages, never confirmed malware)
        cfg_warn = SimpleNamespace(**{**cfg_strict.__dict__, "clamav_mode": "warn"})
        with pytest.raises(HTTPException) as warn_exc:
            await enforce_upload_malware_scan(_EICAR, filename="virus.txt", settings=cfg_warn)
        assert warn_exc.value.status_code == 422

        # Streamed file scan blocks on-disk EICAR file
        infected_file = tmp_path / "sample.pdf"
        infected_file.write_bytes(b"%PDF-1.7\n" + _EICAR)
        with pytest.raises(HTTPException) as file_exc:
            await enforce_file_malware_scan(infected_file, filename="sample.pdf", settings=cfg_strict)
        assert file_exc.value.status_code == 422
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_clamav_unreachable_and_timeout_policies():
    dead_port = _unused_local_port()
    cfg_strict = SimpleNamespace(
        clamav_mode="strict",
        clamav_host="127.0.0.1",
        clamav_port=dead_port,
        clamav_socket_path=None,
        clamav_timeout_seconds=1.0,
        clamav_max_stream_bytes=1024 * 1024,
    )
    with pytest.raises(HTTPException) as exc_info:
        await enforce_upload_malware_scan(b"hello", filename="a.txt", settings=cfg_strict)
    assert exc_info.value.status_code == 503

    cfg_warn = SimpleNamespace(**{**cfg_strict.__dict__, "clamav_mode": "warn"})
    res_warn = await enforce_upload_malware_scan(b"hello", filename="a.txt", settings=cfg_warn)
    assert res_warn.status == "error"

    # Slow daemon triggers timeout -> strict returns 503
    slow_server, slow_port = await _start_mock_clamd(stall_seconds=0.6)
    try:
        cfg_slow = SimpleNamespace(**{**cfg_strict.__dict__, "clamav_port": slow_port, "clamav_timeout_seconds": 0.08})
        res = await scan_bytes_clamav(b"hello", settings=cfg_slow)
        assert res.status == "error"
        with pytest.raises(HTTPException) as slow_exc:
            await enforce_upload_malware_scan(b"hello", filename="a.txt", settings=cfg_slow)
        assert slow_exc.value.status_code == 503
    finally:
        slow_server.close()
        await slow_server.wait_closed()


def test_production_warnings_flags_local_storage_and_disabled_clamav():
    w_default = production_warnings(SimpleNamespace(storage_backend="local", clamav_mode="off"))
    assert len(w_default) == 2
    assert production_warnings(SimpleNamespace(storage_backend="s3", clamav_mode="strict")) == []


@pytest.mark.asyncio
async def test_admin_infrastructure_and_test_endpoints(tmp_path):
    from httpx import ASGITransport, AsyncClient
    from app.api import admin as admin_api
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated blocked
        assert (await client.get("/api/v1/admin/settings/infrastructure")).status_code in {401, 403}
        assert (await client.post("/api/v1/admin/settings/test-storage", json={})).status_code in {401, 403}
        assert (await client.post("/api/v1/admin/settings/test-clamav", json={})).status_code in {401, 403}

        app.dependency_overrides[admin_api.require_admin] = lambda: None
        try:
            info = await client.get("/api/v1/admin/settings/infrastructure")
            assert info.status_code == 200
            body = info.json()
            assert body["storage"]["backend"] == "local"
            assert "s3_secret_access_key" not in body["storage"]
            assert body["upload_scanner"]["mode"] == "off"

            # Local storage probe passes against isolated tmp directory
            st = await client.post(
                "/api/v1/admin/settings/test-storage",
                json={"storage_backend": "local", "storage_local_root": str(tmp_path / "st")},
            )
            assert st.status_code == 200
            assert st.json()["ok"] is True

            # Invalid S3 endpoint rejected cleanly with 422
            bad_s3 = await client.post(
                "/api/v1/admin/settings/test-storage",
                json={
                    "storage_backend": "s3",
                    "s3_endpoint_url": "ftp://bad",
                    "s3_bucket": "b",
                    "s3_access_key_id": "k",
                    "s3_secret_access_key": "s",
                },
            )
            assert bad_s3.status_code == 422

            # ClamAV probe against unreachable port reports ok=False cleanly (never 500)
            cl = await client.post(
                "/api/v1/admin/settings/test-clamav",
                json={
                    "clamav_host": "127.0.0.1",
                    "clamav_port": _unused_local_port(),
                    "clamav_timeout_seconds": 0.5,
                },
            )
            assert cl.status_code == 200
            assert cl.json()["ok"] is False
        finally:
            app.dependency_overrides.pop(admin_api.require_admin, None)
