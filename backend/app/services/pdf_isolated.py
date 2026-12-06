"""Production isolated PDF decode supervisor (Phase 5 — T5.1).

Promotes the Phase 07 ``pdf_supervisor_prototype.py`` spike into a real service:
- launches ``backend/scripts/pdf_decode_worker.py`` with ``python -I``
- strips the entire parent environment (zero DB URLs, API keys, or auth secrets)
- passes strict CPU & virtual-memory limits enforced via ``resource.setrlimit``
- isolates the child in its own process group (``start_new_session=True``)
- enforces a hard wall-clock deadline with ``SIGTERM -> grace -> os.killpg(SIGKILL)``
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_WORKER_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pdf_decode_worker.py"
_MINIMAL_ENV = {
    "PATH": "/usr/bin:/bin:/usr/local/bin",
    "LC_ALL": "C",
    "PYTHONIOENCODING": "utf-8",
}


class PdfIsolationError(ValueError):
    """Raised when the isolated PDF worker fails, crashes, or exceeds its deadline."""

    def __init__(self, code: str, message: str, *, exit_code: int | None = None) -> None:
        self.code = code
        self.exit_code = exit_code
        super().__init__(message)


def _limits() -> tuple[bool, float, int, int]:
    settings = get_settings()
    enabled = bool(getattr(settings, "pdf_isolation_enabled", True))
    timeout_s = max(0.5, float(getattr(settings, "pdf_isolation_timeout_seconds", 30.0)))
    max_mem_mb = max(128, int(getattr(settings, "pdf_isolation_max_memory_mb", 1024)))
    max_cpu_s = max(1, int(getattr(settings, "pdf_isolation_max_cpu_seconds", 25)))
    return enabled, timeout_s, max_mem_mb, max_cpu_s


def is_pdf_isolation_enabled() -> bool:
    return _limits()[0]


def inspect_pdf_isolation_status() -> dict[str, Any]:
    """Return read-only status metadata for the admin KB console (no child launched)."""
    enabled, timeout_s, max_mem_mb, max_cpu_s = _limits()
    return {
        "enabled": enabled,
        "worker_script_exists": _WORKER_SCRIPT.is_file(),
        "worker_script": _WORKER_SCRIPT.name,
        "timeout_seconds": timeout_s,
        "max_memory_mb": max_mem_mb,
        "max_cpu_seconds": max_cpu_s,
        "env_stripped": True,
        "process_group_kill": True,
    }


def _run_worker(
    args: list[str],
    *,
    timeout_seconds: float | None = None,
    max_memory_mb: int | None = None,
    max_cpu_seconds: int | None = None,
    kill_grace_seconds: float = 1.5,
    worker_script: Path | None = None,
) -> dict[str, Any]:
    _enabled, def_timeout, def_mem, def_cpu = _limits()
    timeout = def_timeout if timeout_seconds is None else max(0.05, float(timeout_seconds))
    mem_mb = def_mem if max_memory_mb is None else int(max_memory_mb)
    cpu_s = def_cpu if max_cpu_seconds is None else int(max_cpu_seconds)
    script = worker_script or _WORKER_SCRIPT

    cmd = [
        sys.executable,
        "-I",
        str(script),
        *args,
        "--max-memory-mb",
        str(mem_mb),
        "--max-cpu-seconds",
        str(cpu_s),
    ]
    started = time.monotonic()
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=dict(_MINIMAL_ENV),
        start_new_session=True,
    )
    try:
        stdout_bytes, stderr_bytes = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        try:
            process.terminate()
            process.wait(timeout=kill_grace_seconds)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                process.kill()
            process.wait(timeout=kill_grace_seconds)
        elapsed = round(time.monotonic() - started, 3)
        logger.warning("pdf_isolated.timeout op_args=%s elapsed_s=%.3f", args[:2], elapsed)
        raise PdfIsolationError(
            "timeout",
            f"PDF decode timed out after {timeout:.1f}s and the isolated process group was terminated.",
            exit_code=-1,
        ) from exc

    stdout_text = stdout_bytes.decode("utf-8", "replace").strip()
    stderr_text = stderr_bytes.decode("utf-8", "replace").strip()
    payload: dict[str, Any] | None = None
    if stdout_text:
        last_line = stdout_text.splitlines()[-1]
        try:
            parsed = json.loads(last_line)
            if isinstance(parsed, dict):
                payload = parsed
        except json.JSONDecodeError:
            payload = None

    if process.returncode == 0 and payload and payload.get("ok") is True:
        return payload

    if payload and payload.get("ok") is False:
        code = str(payload.get("code") or "decode_error")
        msg = str(payload.get("error") or "isolated PDF worker failed")
        raise PdfIsolationError(code, msg, exit_code=process.returncode)

    logger.warning(
        "pdf_isolated.crash returncode=%s stderr=%s",
        process.returncode,
        stderr_text[-240:],
    )
    raise PdfIsolationError(
        "crash",
        f"Isolated PDF decoder exited unexpectedly (code {process.returncode}).",
        exit_code=process.returncode,
    )


def isolated_pdf_page_count(
    pdf_path: Path,
    *,
    timeout_seconds: float | None = None,
    max_memory_mb: int | None = None,
    max_cpu_seconds: int | None = None,
) -> int:
    """Count PDF pages inside an isolated subprocess."""
    data = _run_worker(
        ["--op", "count", "--pdf", str(pdf_path)],
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        max_cpu_seconds=max_cpu_seconds,
    )
    return int(data["page_count"])


def isolated_render_pdf_pages(
    pdf_path: Path,
    *,
    out_dir: Path,
    start_page: int,
    end_page: int,
    dpi: int = 150,
    timeout_seconds: float | None = None,
    max_memory_mb: int | None = None,
    max_cpu_seconds: int | None = None,
) -> dict[int, Path]:
    """Render PDF pages ``[start_page..end_page]`` inside an isolated subprocess."""
    if start_page < 1 or end_page < start_page:
        raise ValueError("invalid page range: expected 1 <= start_page <= end_page")
    data = _run_worker(
        [
            "--op",
            "render",
            "--pdf",
            str(pdf_path),
            "--start",
            str(start_page),
            "--end",
            str(end_page),
            "--dpi",
            str(dpi),
            "--out-dir",
            str(out_dir),
        ],
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        max_cpu_seconds=max_cpu_seconds,
    )
    rendered = data.get("rendered") or {}
    return {int(k): Path(v["path"]) for k, v in rendered.items()}


def isolated_extract_page_layout(
    pdf_path: Path,
    *,
    page_index: int,
    timeout_seconds: float | None = None,
    max_memory_mb: int | None = None,
    max_cpu_seconds: int | None = None,
) -> dict[str, Any]:
    """Extract normalized text/image bounding boxes from one PDF page in isolation."""
    return _run_worker(
        [
            "--op",
            "bboxes",
            "--pdf",
            str(pdf_path),
            "--page",
            str(page_index),
        ],
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        max_cpu_seconds=max_cpu_seconds,
    )
