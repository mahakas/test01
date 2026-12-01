"""Phase 08-A1: REAL Redis integration test for the admin_reauth fail-closed gate.

Environment pattern follows scripts/phase08a_redis_multiworker.py, but this run
verifies ONLY the corrected admin_reauth path, end to end over HTTP:

 1. real Redis 7.2 + one real uvicorn backend worker (SQLite QA database);
 2. legacy admin session via the shared admin login (QA-only credentials);
 3. healthy Redis: re-auth-protected mutation succeeds with the right
    X-Reauth-Password and is refused (401) with a wrong one;
 4. Redis stopped mid-flight: the NEXT re-auth request answers 503 + Retry-After
    (the real fail-closed branch — no per-process escape, no 401);
 5. Redis restarted: the same worker recovers automatically and the gate works
    again; the counter key in Redis carries a TTL (no TTL-less keys).

No real credentials: the admin user/password here are QA-only values injected
through environment variables of the QA worker. Results are written to
backend/storage/phase08a1_reauth_results.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # allow `import app.*` when run from any cwd
REDIS_CLI = "/home/z/my-project/scripts/phase08a_venv/bin/redis-cli"
REDIS_PORT = int(os.environ.get("QA08A_REDIS_PORT", "6390"))
REDIS_URL = os.environ.get("QA08A_REDIS_URL", f"redis://127.0.0.1:{REDIS_PORT}/0")
DB_PATH = "/tmp/qa08a/reauth.sqlite3"
PORT = 8014
ADMIN_USER = "qa_admin_08a1"
ADMIN_PASS = "Qa08A1!ReauthOnly"  # QA-only value, never a real secret
USER_PHONE = "09132000009"
RESULTS: list[dict] = []


def record(name: str, expected: str, observed, passed: bool) -> None:
    RESULTS.append({"scenario": name, "expected": expected, "observed": str(observed), "pass": bool(passed)})
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: expected={expected} observed={observed}")


def redis_ctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([REDIS_CLI, "-p", str(REDIS_PORT), *args], capture_output=True)


def redis_up() -> bool:
    return redis_ctl("ping").returncode == 0


def start_redis() -> None:
    subprocess.run(
        [
            "/tmp/redis7src/redis-7.2.5/src/redis-server",
            "--port", str(REDIS_PORT), "--dir", "/tmp/qa08a",
            "--save", "", "--appendonly no", "--daemonize", "yes",
        ],
        capture_output=True,
    )
    time.sleep(1.0)


def start_worker() -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        REDIS_URL=REDIS_URL,
        DATABASE_URL=f"sqlite+aiosqlite:///{DB_PATH}",
        APP_ENV="local",
        ADMIN_USERNAME=ADMIN_USER,
        ADMIN_PASSWORD=ADMIN_PASS,
        RATE_LIMIT_FAILURE_MODE="fail_closed",
    )
    log = open("/tmp/qa08a/worker_8014.log", "ab")
    return subprocess.Popen(
        [".venv/bin/python", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BACKEND),
        env=env,
        stdout=log,
        stderr=log,
    )


async def wait_healthy(client: httpx.AsyncClient, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            res = await client.get(f"http://127.0.0.1:{PORT}/api/v1/auth/csrf")
            if res.status_code == 200:
                return True
        except Exception:  # noqa: BLE001 - not up yet
            pass
        await asyncio.sleep(0.4)
    return False


async def seed_schema() -> None:
    """Create the QA schema offline (import every model module first, so the
    metadata is fully populated — the same thing alembic's env.py does)."""
    import importlib
    import pkgutil

    from app.db.base import Base
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.models as models_pkg

    for module_info in pkgutil.iter_modules(models_pkg.__path__):
        importlib.import_module(f"app.models.{module_info.name}")
    engine = create_async_engine(f"sqlite+aiosqlite:///{DB_PATH}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


async def main() -> int:
    import redis as redis_sync

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    await seed_schema()
    if not redis_up():
        start_redis()
    client_r = redis_sync.Redis.from_url(REDIS_URL, decode_responses=True)
    await asyncio.to_thread(client_r.flushdb)

    worker = start_worker()
    async with httpx.AsyncClient(timeout=15.0) as client:
        healthy = await wait_healthy(client)
        record("1. QA backend worker up with real Redis", "healthy", f"healthy={healthy}", healthy)

        login = await client.post(
            f"http://127.0.0.1:{PORT}/api/v1/admin/auth/login",
            json={"username": ADMIN_USER, "password": ADMIN_PASS},
        )
        token = login.json().get("token") if login.status_code == 200 else None
        headers = {"X-Admin-Token": str(token)} if token else {}

        created = await client.post(
            f"http://127.0.0.1:{PORT}/api/v1/admin/users",
            json={"phone_number": USER_PHONE, "full_name": "QA Reauth", "role": "student", "password": "QaUser123!x"},
            headers={**headers, "X-Reauth-Password": ADMIN_PASS},
        )
        record("2. create user behind re-auth gate (healthy Redis)", "201", created.status_code, created.status_code == 201)
        user_id = created.json().get("user", {}).get("id")

        # POST /{id}/password always passes through require_reauth (unconditional).
        wrong = await client.post(
            f"http://127.0.0.1:{PORT}/api/v1/admin/users/{user_id}/password",
            json={"new_password": "QaNewPass123!x", "require_change_on_next_login": False},
            headers={**headers, "X-Reauth-Password": "DefinitelyWrong1!"},
        )
        record("3. wrong re-auth password refused while Redis healthy", "401", wrong.status_code, wrong.status_code == 401)

        # --- outage ----------------------------------------------------------
        redis_ctl("shutdown", "nosave")
        await asyncio.sleep(0.5)
        res_outage = await client.post(
            f"http://127.0.0.1:{PORT}/api/v1/admin/users/{user_id}/password",
            json={"new_password": "QaNewPass123!x", "require_change_on_next_login": False},
            headers={**headers, "X-Reauth-Password": ADMIN_PASS},
        )
        retry_after = res_outage.headers.get("Retry-After")
        record(
            "4. Redis outage mid-flight → sensitive re-auth answers 503 (fail-closed)",
            "503 with Retry-After",
            f"code={res_outage.status_code} retry_after={retry_after}",
            res_outage.status_code == 503 and retry_after is not None,
        )

        # --- recovery --------------------------------------------------------
        start_redis()
        res_recovered = await client.post(
            f"http://127.0.0.1:{PORT}/api/v1/admin/users/{user_id}/password",
            json={"new_password": "QaNewPass123!x", "require_change_on_next_login": False},
            headers={**headers, "X-Reauth-Password": ADMIN_PASS},
        )
        record(
            "5. after Redis restart the same worker recovers automatically",
            "200 (mutation behind a valid re-auth proceeds)",
            res_recovered.status_code,
            res_recovered.status_code == 200,
        )

        # --- TTL hygiene -----------------------------------------------------
        keys = await asyncio.to_thread(client_r.keys, "iran-tutor:rl:admin_reauth:*")
        no_ttl = [key for key in keys if await asyncio.to_thread(client_r.ttl, key) < 0]
        record(
            "6. re-auth budget keys carry a TTL (no TTL-less keys)",
            "0 keys with ttl<0",
            f"keys={len(keys)} no_ttl={len(no_ttl)}",
            len(no_ttl) == 0,
        )
        await asyncio.to_thread(client_r.flushdb)

    worker.terminate()
    out_path = BACKEND / "storage" / "phase08a1_reauth_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(1 for row in RESULTS if row["pass"])
    print(f"\n=== {passed}/{len(RESULTS)} integration checks passed; results → {out_path}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
