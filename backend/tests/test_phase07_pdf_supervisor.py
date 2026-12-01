"""Phase 07: PDFium supervisor prototype tests — SYNTHETIC fixture only.

The supervisor/child split is exercised against a generated fixture file; no
real textbook PDF is opened, no database is touched, and the child runs with a
minimal environment (no secrets forwarded). Gate: real-PDF decode stays behind
its own architecture decision (report §۱۱).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.pdf_supervisor_prototype import run_decode_supervised

CHILD = Path(__file__).resolve().parents[1] / "scripts" / "synthetic_pdf_decoder_child.py"


@pytest.fixture()
def fixture_path(tmp_path: Path) -> Path:
    fixture = tmp_path / "synthetic_page.bin"
    fixture.write_bytes(b"A" * 4096)  # 16 synthetic decode chunks
    return fixture


def test_child_success_completes_and_reports_chunks(fixture_path: Path) -> None:
    result = run_decode_supervised(CHILD, fixture_path, mode="success", timeout_seconds=30)
    assert result["outcome"] == "completed"
    assert result["exit_code"] == 0
    assert "decode complete" in result["stdout_tail"]


def test_child_crash_is_reported_not_raised(fixture_path: Path) -> None:
    result = run_decode_supervised(CHILD, fixture_path, mode="crash", timeout_seconds=30)
    assert result["outcome"] == "crash"
    assert result["exit_code"] == 3


def test_child_timeout_is_terminated_by_supervisor(fixture_path: Path) -> None:
    result = run_decode_supervised(CHILD, fixture_path, mode="hang", timeout_seconds=1.0)
    assert result["outcome"] == "timeout"
    assert result["exit_code"] == -1
    assert result["duration_seconds"] < 10  # terminated, not waited forever


def test_no_orphan_processes_after_timeout(fixture_path: Path) -> None:
    result = run_decode_supervised(CHILD, fixture_path, mode="hang", timeout_seconds=0.5)
    assert result["outcome"] == "timeout"
    # The child led its own process group; after termination the whole group
    # must be gone — signalling the group raises ProcessLookupError.
    with pytest.raises(ProcessLookupError):
        os.killpg(result["pid"], 0)
    # and no decoder process lingers anywhere
    out = subprocess.run(
        ["ps", "-eo", "pid,ppid,args"], capture_output=True, text=True, timeout=10
    ).stdout
    assert "synthetic_pdf_decoder_child" not in out


def test_parent_recovers_after_child_crash(fixture_path: Path) -> None:
    first = run_decode_supervised(CHILD, fixture_path, mode="crash", timeout_seconds=30)
    assert first["outcome"] == "crash"
    second = run_decode_supervised(CHILD, fixture_path, mode="success", timeout_seconds=30)
    assert second["outcome"] == "completed"  # the supervisor itself is healthy


def test_child_environment_has_no_secrets(fixture_path: Path) -> None:
    """The child env is minimal by construction; prove it by asking the child
    (mode hang + a wrapper is overkill) — instead inspect the parent's env
    builder directly and assert nothing sensitive is forwarded."""
    from scripts.pdf_supervisor_prototype import child_env

    env = child_env()
    assert set(env) <= {"PATH", "LC_ALL", "PYTHONIOENCODING"}
    for key in os.environ:
        if any(token in key.upper() for token in ("SECRET", "KEY", "PASSWORD", "DATABASE", "TOKEN")):
            assert key not in env
