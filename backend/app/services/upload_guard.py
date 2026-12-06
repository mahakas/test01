"""Content verification for user and admin uploads.

Declared MIME types and file extensions are client-controlled, so every upload is
checked against its real leading bytes (magic numbers) before it is stored or
parsed. Text formats must be valid UTF-8 with no NUL bytes (binary disguised as text
is rejected). Stored filenames never reuse the client name; see `safe_suffix`.
"""

from __future__ import annotations

from fastapi import HTTPException

# Magic-number signatures per kind. A kind matches when any signature matches.
_SIGNATURES: dict[str, tuple[tuple[int, bytes], ...]] = {
    "pdf": ((0, b"%PDF-"),),
    "png": ((0, b"\x89PNG\r\n\x1a\n"),),
    "jpeg": ((0, b"\xff\xd8\xff"),),
    "webp": ((0, b"RIFF"),),  # refined below: bytes 8..12 == WEBP
    "wav": ((0, b"RIFF"),),  # refined below: bytes 8..12 == WAVE
    "mp3": ((0, b"ID3"), (0, b"\xff\xfb"), (0, b"\xff\xf3"), (0, b"\xff\xf2")),
    "ogg": ((0, b"OggS"),),
    "webm": ((0, b"\x1a\x45\xdf\xa3"),),
    "m4a": ((4, b"ftyp"),),
}

# Declared extension -> acceptable kinds.
EXTENSION_KINDS: dict[str, tuple[str, ...]] = {
    ".pdf": ("pdf",),
    ".png": ("png",),
    ".jpg": ("jpeg",),
    ".jpeg": ("jpeg",),
    ".webp": ("webp",),
    ".mp3": ("mp3",),
    ".wav": ("wav",),
    ".m4a": ("m4a",),
    ".webm": ("webm",),
    ".ogg": ("ogg",),
    ".md": ("text",),
    ".markdown": ("text",),
    ".txt": ("text",),
    ".json": ("text",),
    ".html": ("text",),
    ".htm": ("text",),
}

# Declared MIME type (audio uploads in chat) -> acceptable kinds.
MIME_KINDS: dict[str, tuple[str, ...]] = {
    "audio/mpeg": ("mp3",),
    "audio/mp3": ("mp3",),
    "audio/wav": ("wav",),
    "audio/x-wav": ("wav",),
    "audio/ogg": ("ogg",),
    "audio/webm": ("webm",),
    "audio/mp4": ("m4a",),
    "audio/x-m4a": ("m4a",),
}

# Extension used for stored copies. Client suffixes are never trusted.
KIND_SUFFIX: dict[str, str] = {
    "pdf": ".pdf",
    "text": ".txt",
    "png": ".png",
    "jpeg": ".jpg",
    "webp": ".webp",
    "mp3": ".mp3",
    "wav": ".wav",
    "ogg": ".ogg",
    "webm": ".webm",
    "m4a": ".m4a",
}


def _matches_signature(data: bytes, kind: str) -> bool:
    head = data[:64]
    for offset, magic in _SIGNATURES[kind]:
        if head[offset : offset + len(magic)] == magic:
            if kind == "webp":
                return data[8:12] == b"WEBP"
            if kind == "wav":
                return data[8:12] == b"WAVE"
            return True
    return False


def _is_text(data: bytes) -> bool:
    """Valid UTF-8 without NUL bytes. Only the sample tail may be cut mid-character."""
    if b"\x00" in data[:4096]:
        return False
    sample = data[:200_000]
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as error:
        return len(data) > len(sample) and error.start >= len(sample) - 4
    return True


def detect_kinds(data: bytes) -> set[str]:
    """Every kind whose signature matches the leading bytes (empty set = unknown)."""
    kinds = {kind for kind in _SIGNATURES if _matches_signature(data, kind)}
    if _is_text(data):
        kinds.add("text")
    return kinds


def verify_extension(filename: str, data: bytes) -> str:
    """Return the verified kind for a file whose extension is in `EXTENSION_KINDS`.

    Raises 415 when the content does not match the extension, or the extension is unknown.
    """
    import os

    ext = os.path.splitext(filename or "")[1].lower()
    allowed = EXTENSION_KINDS.get(ext)
    if not allowed:
        raise HTTPException(status_code=415, detail="فرمت فایل پشتیبانی نمی‌شود.")
    found = detect_kinds(data)
    for kind in allowed:
        if kind in found:
            return kind
    raise HTTPException(status_code=415, detail="محتوای فایل با پسوند آن هم‌خوان نیست.")


def verify_audio(declared_mime: str, data: bytes) -> str:
    """Verify chat audio against its declared MIME type; returns the verified kind."""
    allowed = MIME_KINDS.get((declared_mime or "").lower())
    if not allowed:
        raise HTTPException(status_code=415, detail="فرمت صوت پشتیبانی نمی‌شود.")
    found = detect_kinds(data)
    for kind in allowed:
        if kind in found:
            return kind
    raise HTTPException(status_code=415, detail="محتوای صوتی با فرمت اعلام‌شده هم‌خوان نیست.")


def verify_pdf(data: bytes) -> None:
    """Admin book upload: same 422 contract the PDF parser uses (message keeps 'not a valid PDF')."""
    if not _matches_signature(data, "pdf"):
        raise HTTPException(status_code=422, detail="not a valid PDF file (missing %PDF header)")


def safe_suffix(kind: str) -> str:
    """Server-chosen stored suffix for a verified kind (never the client's suffix)."""
    return KIND_SUFFIX.get(kind, ".bin")


# ---------------------------------------------------------------------------
# Phase 2 (T2.3): Lightweight ClamAV (clamd) INSTREAM client — stdlib only
# ---------------------------------------------------------------------------

import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import struct
import time
from typing import Any

_scan_logger = logging.getLogger("app.security.upload_guard")
_CLAMAV_CHUNK_SIZE = 65_536


@dataclass(frozen=True, slots=True)
class ClamAvScanResult:
    status: str  # "skipped" | "clean" | "infected" | "error"
    mode: str  # "off" | "warn" | "strict"
    signature: str | None = None
    latency_ms: float = 0.0
    detail: str = ""


def _resolve_clamav_settings(settings: Any | None) -> Any:
    if settings is not None:
        return settings
    from app.core.config import get_settings

    return get_settings()


async def _open_clamav_connection(
    *,
    host: str,
    port: int,
    socket_path: str | None,
    timeout: float,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    if socket_path and socket_path.strip():
        return await asyncio.wait_for(
            asyncio.open_unix_connection(socket_path.strip()),
            timeout=timeout,
        )
    return await asyncio.wait_for(
        asyncio.open_connection(host.strip() or "127.0.0.1", int(port)),
        timeout=timeout,
    )


def _parse_clamav_reply(raw: bytes, *, mode: str, latency_ms: float) -> ClamAvScanResult:
    reply = raw.rstrip(b"\x00\r\n").decode("utf-8", errors="replace").strip()
    if reply.endswith(" OK"):
        return ClamAvScanResult(
            status="clean",
            mode=mode,
            latency_ms=latency_ms,
            detail="فایل پاک است.",
        )
    if reply.endswith(" FOUND"):
        # Format: "stream: <SIGNATURE> FOUND"
        body = reply[:-6].strip()
        signature = body.split(":", 1)[1].strip() if ":" in body else body
        return ClamAvScanResult(
            status="infected",
            mode=mode,
            signature=signature or "unknown",
            latency_ms=latency_ms,
            detail=f"بدافزار یا الگوی مخرب شناسایی شد ({signature or 'unknown'}).",
        )
    return ClamAvScanResult(
        status="error",
        mode=mode,
        latency_ms=latency_ms,
        detail=f"پاسخ غیرمنتظره از ClamAV: {reply[:160]}",
    )


async def ping_clamav(settings: Any | None = None) -> dict[str, Any]:
    """Send ``zPING\\0`` to ``clamd`` and return a safe diagnostic dictionary."""
    cfg = _resolve_clamav_settings(settings)
    mode = str(getattr(cfg, "clamav_mode", "off") or "off").strip().lower()
    host = str(getattr(cfg, "clamav_host", "127.0.0.1") or "127.0.0.1").strip()
    port = int(getattr(cfg, "clamav_port", 3310) or 3310)
    socket_path = (getattr(cfg, "clamav_socket_path", None) or "").strip() or None
    timeout = float(getattr(cfg, "clamav_timeout_seconds", 5.0) or 5.0)
    target = socket_path if socket_path else f"{host}:{port}"

    started = time.perf_counter()
    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer = await _open_clamav_connection(
            host=host, port=port, socket_path=socket_path, timeout=timeout
        )
        writer.write(b"zPING\x00")
        await asyncio.wait_for(writer.drain(), timeout=timeout)
        raw = await asyncio.wait_for(reader.read(128), timeout=timeout)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        reply = raw.rstrip(b"\x00\r\n").decode("utf-8", errors="replace").strip()
        if reply == "PONG":
            return {
                "ok": True,
                "mode": mode,
                "target": target,
                "latency_ms": latency_ms,
                "detail": f"سرویس ClamAV پاسخ PONG داد ({latency_ms}ms).",
            }
        return {
            "ok": False,
            "mode": mode,
            "target": target,
            "latency_ms": latency_ms,
            "detail": f"پاسخ نامعتبر از ClamAV: {reply[:120]}",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "mode": mode,
            "target": target,
            "detail": f"اتصال به ClamAV ({target}) برقرار نشد: {str(exc)[:180]}",
        }
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass


async def _instream_scan(
    chunks: list[bytes] | Path,
    *,
    total_size: int,
    cfg: Any,
) -> ClamAvScanResult:
    mode = str(getattr(cfg, "clamav_mode", "off") or "off").strip().lower()
    if mode == "off":
        return ClamAvScanResult(status="skipped", mode="off", detail="اسکنر ClamAV غیرفعال است.")

    max_bytes = int(getattr(cfg, "clamav_max_stream_bytes", 104_857_600) or 104_857_600)
    if total_size > max_bytes:
        return ClamAvScanResult(
            status="error",
            mode=mode,
            detail=f"حجم فایل ({total_size}) از سقف مجاز اسکن ClamAV ({max_bytes}) بیشتر است.",
        )

    host = str(getattr(cfg, "clamav_host", "127.0.0.1") or "127.0.0.1").strip()
    port = int(getattr(cfg, "clamav_port", 3310) or 3310)
    socket_path = (getattr(cfg, "clamav_socket_path", None) or "").strip() or None
    timeout = float(getattr(cfg, "clamav_timeout_seconds", 5.0) or 5.0)

    started = time.perf_counter()
    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer = await _open_clamav_connection(
            host=host, port=port, socket_path=socket_path, timeout=timeout
        )
        writer.write(b"zINSTREAM\x00")
        if isinstance(chunks, Path):
            with chunks.open("rb") as fh:
                while True:
                    block = await asyncio.to_thread(fh.read, _CLAMAV_CHUNK_SIZE)
                    if not block:
                        break
                    writer.write(struct.pack("!I", len(block)))
                    writer.write(block)
                    await asyncio.wait_for(writer.drain(), timeout=timeout)
        else:
            for block in chunks:
                if not block:
                    continue
                for offset in range(0, len(block), _CLAMAV_CHUNK_SIZE):
                    part = block[offset : offset + _CLAMAV_CHUNK_SIZE]
                    writer.write(struct.pack("!I", len(part)))
                    writer.write(part)
            await asyncio.wait_for(writer.drain(), timeout=timeout)

        # Terminate INSTREAM with a 0-length big-endian uint32
        writer.write(struct.pack("!I", 0))
        await asyncio.wait_for(writer.drain(), timeout=timeout)
        raw_reply = await asyncio.wait_for(reader.read(512), timeout=timeout)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return _parse_clamav_reply(raw_reply, mode=mode, latency_ms=latency_ms)
    except Exception as exc:  # noqa: BLE001
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return ClamAvScanResult(
            status="error",
            mode=mode,
            latency_ms=latency_ms,
            detail=f"خطا در اسکن بدافزار ClamAV: {str(exc)[:180]}",
        )
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass


async def scan_bytes_clamav(data: bytes, *, settings: Any | None = None) -> ClamAvScanResult:
    cfg = _resolve_clamav_settings(settings)
    return await _instream_scan([data], total_size=len(data), cfg=cfg)


async def scan_file_clamav(path: Path, *, settings: Any | None = None) -> ClamAvScanResult:
    cfg = _resolve_clamav_settings(settings)
    size = path.stat().st_size if path.is_file() else 0
    return await _instream_scan(path, total_size=size, cfg=cfg)


def _apply_scan_policy(
    result: ClamAvScanResult,
    *,
    filename: str,
    context: str,
    actor_label: str | None,
) -> ClamAvScanResult:
    if result.status in {"skipped", "clean"}:
        return result
    if result.status == "infected":
        _scan_logger.warning(
            "security.upload_malware_blocked context=%s actor=%s filename=%s signature=%s",
            context,
            actor_label or "unknown",
            Path(filename or "upload").name[:120],
            result.signature or "unknown",
        )
        raise HTTPException(
            status_code=422,
            detail="فایل ارسالی توسط اسکنر امنیتی آلوده تشخیص داده شد و مسدود گردید.",
        )
    # Scanner unreachable / timeout / protocol error
    if result.mode == "strict":
        _scan_logger.error(
            "security.upload_malware_scanner_unavailable mode=strict context=%s actor=%s detail=%s",
            context,
            actor_label or "unknown",
            result.detail,
        )
        raise HTTPException(
            status_code=503,
            detail="سرویس اسکن امنیتی فایل در دسترس نیست؛ آپلود در حالت سخت‌گیرانه (strict) متوقف شد.",
        )
    _scan_logger.warning(
        "security.upload_malware_scanner_unavailable mode=warn context=%s actor=%s detail=%s",
        context,
        actor_label or "unknown",
        result.detail,
    )
    return result


async def enforce_upload_malware_scan(
    data: bytes,
    *,
    filename: str = "",
    context: str = "upload",
    actor_label: str | None = None,
    settings: Any | None = None,
) -> ClamAvScanResult:
    """Scan in-memory upload bytes with ClamAV according to ``clamav_mode``."""
    result = await scan_bytes_clamav(data, settings=settings)
    return _apply_scan_policy(result, filename=filename, context=context, actor_label=actor_label)


async def enforce_file_malware_scan(
    path: Path,
    *,
    filename: str = "",
    context: str = "upload",
    actor_label: str | None = None,
    settings: Any | None = None,
) -> ClamAvScanResult:
    """Stream an on-disk upload file to ClamAV according to ``clamav_mode``."""
    result = await scan_file_clamav(path, settings=settings)
    return _apply_scan_policy(result, filename=filename, context=context, actor_label=actor_label)


def summarize_clamav_config(settings: Any) -> dict[str, Any]:
    """Safe, non-secret status summary of the upload malware scanner for admin UI."""
    mode = str(getattr(settings, "clamav_mode", "off") or "off").strip().lower()
    host = str(getattr(settings, "clamav_host", "127.0.0.1") or "127.0.0.1").strip()
    port = int(getattr(settings, "clamav_port", 3310) or 3310)
    socket_path = (getattr(settings, "clamav_socket_path", None) or "").strip() or None
    return {
        "mode": mode,
        "enabled": mode != "off",
        "host": host,
        "port": port,
        "socket_path": socket_path,
        "target": socket_path if socket_path else f"{host}:{port}",
        "timeout_seconds": float(getattr(settings, "clamav_timeout_seconds", 5.0) or 5.0),
    }
