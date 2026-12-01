"""Local-only BGE-M3 dense embeddings via a persistent isolated Python worker."""

from __future__ import annotations

import asyncio
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_BGE_SNAPSHOT = Path(
    "/home/ubuntu/.cache/huggingface/hub/models--BAAI--bge-m3/snapshots/"
    "5617a9f61b028005a4858fdac845db406aefb181"
)
DEFAULT_BGE_PYTHON = Path("/workspace/.venvs/darsyar-bge-m3/bin/python")
WORKER_PATH = Path(__file__).with_name("local_bge_worker.py")
_STARTUP_TIMEOUT_SECONDS = 240
_REQUEST_TIMEOUT_SECONDS = 180

_process: asyncio.subprocess.Process | None = None
_process_signature: tuple[str, str] | None = None
_process_lock = asyncio.Lock()


def _resolve_model_path(configured: str | None) -> str:
    if configured and configured.strip():
        return configured.strip()
    if DEFAULT_BGE_SNAPSHOT.is_dir():
        return str(DEFAULT_BGE_SNAPSHOT)
    return "BAAI/bge-m3"


def _resolve_python_path(configured: str | None) -> str:
    candidates = [configured, os.getenv("BGE_M3_PYTHON")]
    if DEFAULT_BGE_PYTHON.is_file():
        candidates.append(str(DEFAULT_BGE_PYTHON))
    candidates.append(sys.executable)
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            # Keep the venv entrypoint path: resolving its `python` symlink can
            # bypass pyvenv.cfg and launch the system interpreter without packages.
            return os.path.abspath(candidate)
    raise RuntimeError("No executable Python interpreter is available for local BGE-M3")


async def _stop_worker_unlocked() -> None:
    global _process, _process_signature
    process, _process = _process, None
    _process_signature = None
    if process is None or process.returncode is not None:
        return
    if process.stdin is not None:
        process.stdin.close()
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        process.kill()
        await process.wait()


async def _ensure_worker(model_path: str, python_path: str, expected_dimension: int) -> asyncio.subprocess.Process:
    global _process, _process_signature
    signature = (python_path, model_path)
    if _process is not None and _process.returncode is None and _process_signature == signature:
        return _process

    await _stop_worker_unlocked()
    env = os.environ.copy()
    env.update(
        {
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "CUDA_VISIBLE_DEVICES": "",
        }
    )
    process = await asyncio.create_subprocess_exec(
        python_path,
        str(WORKER_PATH),
        model_path,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
    )
    if process.stdout is None:
        process.kill()
        await process.wait()
        raise RuntimeError("Local BGE-M3 worker did not expose its response channel")
    try:
        raw = await asyncio.wait_for(process.stdout.readline(), timeout=_STARTUP_TIMEOUT_SECONDS)
        ready: dict[str, Any] = json.loads(raw) if raw else {}
    except Exception as error:  # noqa: BLE001
        process.kill()
        await process.wait()
        raise RuntimeError("Local BGE-M3 worker failed to initialize offline") from error
    if not ready.get("ready"):
        await _stop_process(process)
        raise RuntimeError(
            f"Local BGE-M3 worker failed to initialize ({ready.get('error_type', 'unknown')})"
        )
    if ready.get("dimension") != expected_dimension:
        await _stop_process(process)
        raise RuntimeError(
            f"Local BGE-M3 dimension mismatch: expected {expected_dimension}, got {ready.get('dimension')}"
        )
    _process = process
    _process_signature = signature
    return process


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        process.kill()
        await process.wait()


async def embed_texts(
    texts: list[str],
    *,
    model_path: str | None = None,
    python_path: str | None = None,
    expected_dimension: int = 1024,
) -> list[list[float]]:
    """Embed query or document strings with the same normalized local BGE-M3 model."""
    if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("local embedding input must contain non-empty strings")
    resolved_model = _resolve_model_path(model_path)
    resolved_python = _resolve_python_path(python_path)

    async with _process_lock:
        process = await _ensure_worker(resolved_model, resolved_python, expected_dimension)
        if process.stdin is None or process.stdout is None:
            raise RuntimeError("Local BGE-M3 worker is unavailable")
        try:
            process.stdin.write(
                (json.dumps({"texts": texts}, ensure_ascii=False) + "\n").encode("utf-8")
            )
            await process.stdin.drain()
            raw = await asyncio.wait_for(process.stdout.readline(), timeout=_REQUEST_TIMEOUT_SECONDS)
            response: dict[str, Any] = json.loads(raw) if raw else {}
        except Exception as error:  # noqa: BLE001
            await _stop_worker_unlocked()
            raise RuntimeError("Local BGE-M3 inference failed") from error
        if not response.get("ok"):
            raise RuntimeError(
                f"Local BGE-M3 inference failed ({response.get('error_type', response.get('error', 'unknown'))})"
            )
        vectors = response.get("vectors")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise RuntimeError("Local BGE-M3 returned an unexpected vector count")
        validated: list[list[float]] = []
        for vector in vectors:
            if not isinstance(vector, list) or len(vector) != expected_dimension:
                raise RuntimeError("Local BGE-M3 returned an unexpected vector dimension")
            values = [float(value) for value in vector]
            if not all(math.isfinite(value) for value in values):
                raise RuntimeError("Local BGE-M3 returned non-finite values")
            norm = math.sqrt(sum(value * value for value in values))
            if not 0.98 <= norm <= 1.02:
                raise RuntimeError("Local BGE-M3 returned a non-normalized vector")
            validated.append(values)
        return validated


async def close_local_embedding_worker() -> None:
    """Terminate the persistent model process during app shutdown or profile change."""
    async with _process_lock:
        await _stop_worker_unlocked()
