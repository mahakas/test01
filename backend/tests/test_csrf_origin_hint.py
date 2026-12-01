"""CSRF origin rejection must explain itself on local/demo deployments.

Behind the Next.js ``/api`` proxy or a forwarded port (GitHub Codespaces, VS Code
Remote, SSH tunnel) the browser Origin never matches the API Host. Without
``CSRF_ALLOWED_ORIGINS`` every cookie-session mutation is rejected; the error text
is the only place a developer can learn the fix, so non-production responses carry
the configuration hint while production keeps the short student-facing message.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import csrf as csrf_mod
from app.core.csrf import (
    ORIGIN_REJECTED_DEV_HINT,
    ORIGIN_REJECTED_MESSAGE,
    csrf_protection_middleware,
    origin_rejected_detail,
)

PUBLIC_ORIGIN = "https://name-3000.app.github.dev"  # what the browser sends in Codespaces
PATH = "/api/v1/account/academic-profile"


def _settings(app_env: str, *, allowed_origins: str = "", enforcement: str = "on") -> SimpleNamespace:
    return SimpleNamespace(
        app_env=app_env,
        csrf_enforcement=enforcement,
        csrf_allowed_origins=allowed_origins,
    )


@pytest.fixture
def make_client(monkeypatch):
    """Minimal app with only the CSRF middleware; settings patched like the other suites do."""

    def _make(settings: SimpleNamespace) -> TestClient:
        monkeypatch.setattr(csrf_mod, "get_settings", lambda: settings)
        app = FastAPI()

        app.middleware("http")(csrf_protection_middleware)

        @app.put(PATH)
        async def _handler() -> dict[str, bool]:
            return {"ok": True}

        return TestClient(app)

    return _make


def test_local_rejection_names_the_fix(make_client):
    res = make_client(_settings("local")).put(PATH, headers={"Origin": PUBLIC_ORIGIN})
    assert res.status_code == 403
    body = res.json()
    assert body["code"] == "csrf_failed"
    assert body["detail"] == f"{ORIGIN_REJECTED_MESSAGE} {ORIGIN_REJECTED_DEV_HINT}"
    assert "CSRF_ALLOWED_ORIGINS" in body["detail"]


def test_production_rejection_keeps_the_short_student_message(make_client):
    res = make_client(_settings("production")).put(PATH, headers={"Origin": PUBLIC_ORIGIN})
    assert res.status_code == 403
    assert res.json() == {"detail": ORIGIN_REJECTED_MESSAGE, "code": "csrf_failed"}


def test_configuring_the_public_origin_is_the_documented_fix(make_client):
    """Same proxied request, now with the forwarded origin allowed -> reaches the handler."""
    client = make_client(_settings("local", allowed_origins=PUBLIC_ORIGIN))
    assert client.put(PATH, headers={"Origin": PUBLIC_ORIGIN}).status_code == 200
    # a different public origin is still rejected
    other = make_client(_settings("local", allowed_origins=PUBLIC_ORIGIN))
    assert other.put(PATH, headers={"Origin": "https://evil.example"}).status_code == 403


def test_origin_rejected_detail_by_environment():
    assert origin_rejected_detail(_settings("production")) == ORIGIN_REJECTED_MESSAGE
    assert origin_rejected_detail(_settings("local")) == f"{ORIGIN_REJECTED_MESSAGE} {ORIGIN_REJECTED_DEV_HINT}"
    assert origin_rejected_detail(_settings("demo")).endswith(ORIGIN_REJECTED_DEV_HINT)
