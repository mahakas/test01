from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.services import local_bge_readiness


def _settings(python: Path, model_dir: Path, **overrides):
    values = {
        "embedding_backend": "local_bge_m3",
        "embedding_model": "BAAI/bge-m3",
        "embedding_dimension": 1024,
        "local_embedding_python": str(python),
        "local_embedding_model_path": str(model_dir),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _make_python(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    path.chmod(0o755)
    return path


def _make_model(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "config.json").write_text("{}", encoding="utf-8")
    (path / "pytorch_model.bin").write_bytes(b"metadata-only-test")
    return path


def test_local_bge_readiness_checks_local_prerequisites_only(tmp_path, monkeypatch):
    python = _make_python(tmp_path / "venv" / "bin" / "python")
    model_dir = _make_model(tmp_path / "models" / "bge-m3")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-forwarded")
    calls: list[dict] = []

    def fake_run(command, **kwargs):
        calls.append({"command": command, **kwargs})
        return SimpleNamespace(returncode=0, stdout=json.dumps({"sentence_transformers": True}))

    monkeypatch.setattr(local_bge_readiness.subprocess, "run", fake_run)
    result = local_bge_readiness.inspect_local_bge_readiness(_settings(python, model_dir))

    assert result["ready"] is True
    assert result["provider_calls_made"] is False
    assert result["model_loaded"] is False
    assert result["network_used"] is False
    assert result["checks"] == {
        "python_executable": True,
        "sentence_transformers": True,
        "cached_model": True,
        "expected_profile": True,
    }
    assert len(calls) == 1
    assert calls[0]["command"][0] == str(python)
    assert calls[0]["env"]["HF_HUB_OFFLINE"] == "1"
    assert calls[0]["env"]["TRANSFORMERS_OFFLINE"] == "1"
    assert "OPENAI_API_KEY" not in calls[0]["env"]
    assert "sentence_transformers" in calls[0]["command"][-1]
    assert "SentenceTransformer" not in calls[0]["command"][-1]


def test_local_bge_readiness_reports_missing_dependency_and_cache(tmp_path, monkeypatch):
    python = _make_python(tmp_path / "venv" / "bin" / "python")
    missing_model = tmp_path / "not-cached"
    monkeypatch.setattr(
        local_bge_readiness.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"sentence_transformers": False}),
        ),
    )

    result = local_bge_readiness.inspect_local_bge_readiness(_settings(python, missing_model))

    assert result["ready"] is False
    assert result["checks"]["sentence_transformers"] is False
    assert result["checks"]["cached_model"] is False
    assert len(result["issues"]) == 2


def test_provider_embedding_mode_does_not_probe_local_runtime(tmp_path, monkeypatch):
    def forbidden_probe(*_args, **_kwargs):
        raise AssertionError("local runtime must not be checked when provider mode is selected")

    monkeypatch.setattr(local_bge_readiness.subprocess, "run", forbidden_probe)
    monkeypatch.setattr(
        local_bge_readiness.local_bge_embeddings,
        "_resolve_python_path",
        forbidden_probe,
    )
    settings = SimpleNamespace(
        embedding_backend="provider",
        embedding_model="provider-model",
        embedding_dimension=1536,
        local_embedding_python=None,
        local_embedding_model_path=None,
    )

    result = local_bge_readiness.inspect_local_bge_readiness(settings)

    assert result["backend_enabled"] is False
    assert result["ready"] is False
    assert result["provider_calls_made"] is False
    assert result["network_used"] is False
    assert result["issues"]


def test_readiness_tolerates_null_dimension_setting(tmp_path, monkeypatch):
    """embedding_dimension may be None/blank in env-driven settings; the probe must
    coerce it safely instead of raising TypeError (which surfaced as a 500)."""
    settings = SimpleNamespace(
        embedding_backend="local_bge_m3",
        embedding_model=local_bge_readiness.BGE_MODEL_ID,
        embedding_dimension=None,
        local_embedding_python=None,
        local_embedding_model_path=str(tmp_path),
    )
    monkeypatch.setattr(local_bge_readiness.local_bge_embeddings, "_resolve_python_path", lambda _: "/nonexistent-probe")
    monkeypatch.setattr(local_bge_readiness, "_sentence_transformers_available", lambda _: False)
    monkeypatch.setattr(local_bge_readiness, "_cached_model_directory", lambda *_: None)

    result = local_bge_readiness.inspect_local_bge_readiness(settings)
    assert isinstance(result, dict)
    assert result["checks"]["expected_profile"] is True


def test_readiness_endpoint_never_returns_500(monkeypatch):
    """Health probes describe failure states as data: even if the readiness
    inspection itself blows up, the endpoint answers 200 with ready=false."""
    from httpx import ASGITransport, AsyncClient

    import anyio
    from app.main import app

    def exploding(settings):
        raise RuntimeError("simulated probe failure")

    monkeypatch.setattr(local_bge_readiness, "inspect_local_bge_readiness", exploding)

    async def _call():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(
                "/api/v1/admin/providers/local-bge-readiness",
                headers={"X-Admin-Username": "admin", "X-Admin-Password": "123"},
            )

    resp = anyio.run(_call)
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["ready"] is False
    assert any("readiness probe failed" in issue for issue in payload["issues"])
