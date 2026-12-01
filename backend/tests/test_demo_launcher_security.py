from __future__ import annotations

import json
from pathlib import Path
import re

from app.core.config import Settings
from app.core.demo_setup import prepare_demo_env_file

ROOT = Path(__file__).resolve().parents[2]


def test_demo_launcher_and_frontend_dev_default_to_loopback():
    launcher = (ROOT / "scripts" / "run-live-demo.sh").read_text(encoding="utf-8")
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert 'BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"' in launcher
    assert 'FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"' in launcher
    assert 'uvicorn app.main:app --host "$BACKEND_HOST"' in launcher
    assert 'next dev --hostname "$FRONTEND_HOST"' in launcher
    assert package["scripts"]["dev"] == "next dev --hostname 127.0.0.1"


def test_render_start_waits_for_backend_health_before_frontend():
    launcher = (ROOT / "render-start.sh").read_text(encoding="utf-8")
    backend_start = launcher.index('app.main:app --host')
    readiness_probe = launcher.index('/health')
    frontend_start = launcher.index('node server.js')

    assert backend_start < readiness_probe < frontend_start
    assert 'attempt <= 60' in launcher
    assert 'refusing to start frontend' in launcher


def test_admin_password_has_no_code_default_and_demo_template_has_no_password():
    assert Settings.model_fields["admin_password"].default is None
    templates = (
        ROOT / ".env.example",
        ROOT / "backend" / ".env.example",
        ROOT / "backend" / ".env.demo.example",
    )
    for path in templates:
        template = path.read_text(encoding="utf-8")
        assert re.search(r"(?m)^\s*ADMIN_PASSWORD\s*=", template) is None, path


def test_demo_setup_generates_private_secret_and_removes_legacy_placeholders(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DEMO_MODE=true\nADMIN_USERNAME=admin\nADMIN_PASSWORD=123\n"
        "SECRET_KEY=replace_with_a_random_local_secret\n",
        encoding="utf-8",
    )

    generated, removed = prepare_demo_env_file(env_file)
    content = env_file.read_text(encoding="utf-8")
    secret = next(line.split("=", 1)[1] for line in content.splitlines() if line.startswith("SECRET_KEY="))

    assert generated is True
    assert removed is True
    assert "ADMIN_PASSWORD=" not in content
    assert len(secret) >= 32
    assert secret != "replace_with_a_random_local_secret"
    assert env_file.stat().st_mode & 0o077 == 0

    generated_again, removed_again = prepare_demo_env_file(env_file)
    assert generated_again is False
    assert removed_again is False
    assert "SECRET_KEY=" + secret in env_file.read_text(encoding="utf-8")


def test_demo_setup_preserves_explicit_nonplaceholder_values(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ADMIN_PASSWORD=Local-Unique-Secret-2026\nSECRET_KEY=local-secret-key-" + "x" * 40 + "\n",
        encoding="utf-8",
    )

    generated, removed = prepare_demo_env_file(env_file)
    content = env_file.read_text(encoding="utf-8")

    assert generated is False
    assert removed is False
    assert "ADMIN_PASSWORD=Local-Unique-Secret-2026" in content
    assert "SECRET_KEY=local-secret-key-" + "x" * 40 in content
