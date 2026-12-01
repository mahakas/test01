"""Synthetic isolated PDF-decode prototype (Phase 07, PDFium supervisor spike).

Constraint from the phase: REAL textbook PDFs must NOT be processed here — the
supervisor/child split is exercised against a SYNTHETIC fixture only. The
child never touches the database, never receives provider secrets, and gets a
minimal environment; the parent owns timeout, termination, crash detection and
recovery. If the real PDFium decode later needs a separate decision, that is a
new architecture gate (see the Phase 07 report, §۱۱).

Parent entrypoint:

    run_decode_supervised(child_script, fixture_path, *, mode, timeout_seconds)

Return contract (dict): {"outcome": completed|crash|timeout, "exit_code",
"duration_seconds", "stdout_tail"} — the parent NEVER inherits a child failure
as its own exception; it recovers and reports.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# The child's environment is built from scratch — only what a decoder needs.
# Nothing from the parent environment (DB URLs, provider keys, AUTH_SECRET…)
# is forwarded; passing secrets to the child is forbidden by the phase rules.
_CHILD_ENV_BASE = {"PATH": "/usr/bin:/bin:/usr/local/bin", "LC_ALL": "C", "PYTHONIOENCODING": "utf-8"}
_CHUNK_SECONDS = 0.05


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(_CHILD_ENV_BASE)
    if extra:
        env.update(extra)
    return env


def run_decode_supervised(
    child_script: str | Path,
    fixture_path: str | Path,
    *,
    mode: str = "success",
    timeout_seconds: float = 5.0,
    kill_grace_seconds: float = 2.0,
) -> dict[str, Any]:
    """Supervise one synthetic decode child process.

    - ``completed`` — child exited 0 inside the timeout
    - ``crash``     — child exited non-zero (its own failure)
    - ``timeout``   — child ran past the deadline: SIGTERM → grace → SIGKILL on
      the whole process GROUP, so no orphan can survive the supervisor
    """
    started = time.monotonic()
    process = subprocess.Popen(
        [
            sys.executable,
            "-I",  # isolated: ignore user site/env, no parent's PYTHONPATH
            str(child_script),
            "--mode",
            mode,
            "--fixture",
            str(fixture_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=child_env(),
        start_new_session=True,  # own process group → group-kill, no orphans
    )
    outcome = "completed"
    exit_code = 0
    try:
        process.wait(timeout=timeout_seconds)
        exit_code = process.returncode
        if exit_code != 0:
            outcome = "crash"
    except subprocess.TimeoutExpired:
        outcome = "timeout"
        exit_code = -1
        try:
            process.terminate()
            process.wait(timeout=kill_grace_seconds)
        except subprocess.TimeoutExpired:
            try:
                import os
                import signal

                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            process.wait(timeout=kill_grace_seconds)
    duration = round(time.monotonic() - started, 3)
    stdout_tail = ""
    if process.stdout is not None:
        try:
            stdout_tail = process.stdout.read().decode("utf-8", "replace")[-300:]
        except Exception:  # noqa: BLE001
            stdout_tail = ""
    try:
        process.stdout.close()  # type: ignore[union-attr]
        process.stderr.close()  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        pass
    return {
        "outcome": outcome,
        "exit_code": exit_code,
        "duration_seconds": duration,
        "stdout_tail": stdout_tail,
        "pid": process.pid,  # process-group leader, for orphan assertions
    }
