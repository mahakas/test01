"""Side-effect-free readiness checks for the offline BGE-M3 embedding runtime.

This module does not load the model, make a network request, or call an AI provider.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from app.services import local_bge_embeddings

BGE_MODEL_ID = "BAAI/bge-m3"
EXPECTED_DIMENSION = 1024


def _has_model_weights(directory: Path) -> bool:
    if not (directory / "config.json").is_file():
        return False
    return any(
        path.is_file()
        for pattern in ("pytorch_model.bin", "model.safetensors", "pytorch_model*.bin", "model-*.safetensors")
        for path in directory.glob(pattern)
    )


def _cached_model_directory(model_id: str, configured_path: str | None) -> Path | None:
    if configured_path and configured_path.strip():
        configured = configured_path.strip()
        candidate = Path(configured).expanduser()
        if candidate.is_dir():
            return candidate if _has_model_weights(candidate) else None
        model_id = configured
    elif local_bge_embeddings.DEFAULT_BGE_SNAPSHOT.is_dir():
        candidate = local_bge_embeddings.DEFAULT_BGE_SNAPSHOT
        return candidate if _has_model_weights(candidate) else None

    hub_cache = os.getenv("HF_HUB_CACHE")
    if hub_cache:
        hub_root = Path(hub_cache).expanduser()
    else:
        hf_home = Path(os.getenv("HF_HOME", "~/.cache/huggingface")).expanduser()
        hub_root = hf_home / "hub"
    model_cache = hub_root / f"models--{model_id.replace('/', '--')}" / "snapshots"
    if not model_cache.is_dir():
        return None
    try:
        snapshots = sorted(model_cache.iterdir(), reverse=True)
    except OSError:
        return None
    return next((path for path in snapshots if path.is_dir() and _has_model_weights(path)), None)


def _sentence_transformers_available(python_path: str) -> bool:
    """Check import metadata in the selected interpreter without importing the package."""
    # Do not forward application secrets or provider credentials to the probe process.
    env = {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "LANG",
            "LC_ALL",
            "HF_HOME",
            "HF_HUB_CACHE",
            "TRANSFORMERS_CACHE",
        )
        if key in os.environ
    }
    env.update(
        {
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "CUDA_VISIBLE_DEVICES": "",
        }
    )
    probe = (
        "import importlib.util,json; "
        "print(json.dumps({'sentence_transformers': "
        "importlib.util.find_spec('sentence_transformers') is not None}))"
    )
    try:
        result = subprocess.run(
            [python_path, "-c", probe],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=env,
        )
        if result.returncode != 0:
            return False
        payload = json.loads(result.stdout.strip())
        return payload.get("sentence_transformers") is True
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, AttributeError):
        return False


def inspect_local_bge_readiness(settings: Any | None = None) -> dict[str, object]:
    """Return local BGE prerequisites only; never initialize embeddings or call a provider."""
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()

    enabled = getattr(settings, "embedding_backend", "local_bge_m3") == "local_bge_m3"
    model_id = str(getattr(settings, "embedding_model", BGE_MODEL_ID))
    configuration_issues: list[str] = []
    try:
        dimension = int(getattr(settings, "embedding_dimension", EXPECTED_DIMENSION))
    except (TypeError, ValueError):
        dimension = -1
        configuration_issues.append("The configured embedding dimension is invalid.")
    checks = {
        "python_executable": False,
        "sentence_transformers": False,
        "cached_model": False,
        "expected_profile": model_id == BGE_MODEL_ID and dimension == EXPECTED_DIMENSION,
    }
    issues: list[str] = list(configuration_issues)

    if not enabled:
        issues.append("Local BGE-M3 is not selected as the embedding backend.")
    else:
        try:
            python_path = local_bge_embeddings._resolve_python_path(
                getattr(settings, "local_embedding_python", None)
            )
            checks["python_executable"] = True
            checks["sentence_transformers"] = _sentence_transformers_available(python_path)
        except (RuntimeError, OSError, ValueError):
            checks["python_executable"] = False

        try:
            cached_model = _cached_model_directory(
                model_id,
                getattr(settings, "local_embedding_model_path", None),
            )
        except (OSError, ValueError):
            cached_model = None
        checks["cached_model"] = cached_model is not None

        if not checks["python_executable"]:
            issues.append("No executable Python interpreter is configured for local BGE-M3.")
        elif not checks["sentence_transformers"]:
            issues.append("sentence-transformers is unavailable in the selected Python environment.")
        if not checks["cached_model"]:
            issues.append("A complete local BAAI/bge-m3 model snapshot was not found in the configured cache/path.")
        if not checks["expected_profile"]:
            issues.append("The local embedding profile must use BAAI/bge-m3 with 1024 dimensions.")

    ready = enabled and all(checks.values())
    return {
        "backend_enabled": enabled,
        "ready": ready,
        "model_id": model_id,
        "dimension": dimension,
        "checks": checks,
        "issues": issues,
        "provider_calls_made": False,
        "model_loaded": False,
        "network_used": False,
    }
