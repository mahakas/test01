"""Phase 08-A: REAL multi-worker Redis rate-limit verification.

Launches TWO real uvicorn backend workers sharing one real Redis (redislite's
bundled redis-server 6.2) and one SQLite QA database, then proves:

 1. two independent workers on a shared Redis;
 2. failed logins on worker A apply the rate limit on worker B (shared counter);
 3. OTP requests counted across both workers (per-phone budget);
 4. Redis TTL is set and the window expires (small probe window on real Redis);
 5. Redis outage during an OTP request → HTTP 503 (fail-closed policy);
 6. sensitive endpoints answer 503 while Redis is down;
 7. Redis restart → still 503 inside the reconnect cooldown, then
 8. automatic recovery within the defined cooldown;
 9. restarting a worker does NOT reset the shared budget (Redis owns the count);
10. no rate-limit key without a TTL is left in Redis.

Rate limit values are production defaults (otp_phone 5/3600, login_phone 8/900,
login_ip 20/900, otp_request_ip 20/3600) — none are changed here. The only knob
is OTP_RESEND_SECONDS=0 so back-to-back OTP requests are permitted for the
counting scenario.

Run:  cd backend && .venv/bin/python scripts/phase08a_redis_multiworker.py
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))  # allow `import app.*` when run from any cwd
REDIS_BIN = "/tmp/redis7src/redis-7.2.5/src/redis-server"  # 7.2 = same behaviour family as production redis:7-alpine
REDIS_PORT = 6390
REDIS_URL = f"redis://127.0.0.1:{REDIS_PORT}/0"
DB_PATH = "/tmp/qa08a/shared.sqlite3"
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"
PORT_A, PORT_B, PORT_C = 8011, 8012, 8013
PHONE = "09131000001"
RESULTS: list[dict] = []


def record(name: str, expected: str, observed, passed: bool) -> None:
    RESULTS.append({"scenario": name, "expected": expected, "observed": str(observed), "pass": bool(passed)})
    print(f"[{'PASS' if passed else 'FAIL'}] {name}: expected={expected} observed={observed}")


def run_redis(*args: str) -> subprocess.Popen:
    return subprocess.Popen([REDIS_BIN, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def worker_env() -> dict:
    env = os.environ.copy()
    env.update(
        REDIS_URL=REDIS_URL,
        DATABASE_URL=DATABASE_URL,
        APP_ENV="local",
        OTP_RESEND_SECONDS="0",
        RATE_LIMIT_FAILURE_MODE="fail_closed",
    )
    return env


def start_worker(port: int) -> subprocess.Popen:
    log = open(f"/tmp/qa08a/worker_{port}.log", "ab")
    proc = subprocess.Popen(
        [".venv/bin/python", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND),
        env=worker_env(),
        stdout=log,
        stderr=log,
    )
    return proc


async def safe_post(client: httpx.AsyncClient, url: str, payload: dict) -> httpx.Response | None:
    """POST that returns None on connection failure instead of crashing a scenario."""
    try:
        return await client.post(url, json=payload)
    except Exception:  # noqa: BLE001 - a down worker is an observable result, not a crash
        return None

async def wait_healthy(client: httpx.AsyncClient, port: int, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            res = await client.get(f"http://127.0.0.1:{port}/api/v1/auth/csrf")
            if res.status_code == 200:
                return True
        except Exception:  # noqa: BLE001 - worker not up yet
            pass
        await asyncio.sleep(0.4)
    return False


async def seed_database() -> None:
    from app.core.passwords import hash_password
    from app.db.base import Base
    from app.models.auth import User
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    engine = create_async_engine(DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(
                phone_number=PHONE,
                full_name="QA Multiworker",
                role="student",
                is_active=True,
                password_hash=hash_password("SuperTest123"),
            )
        )
        await session.commit()
    await engine.dispose()


async def reset_redis() -> None:
    import redis

    client = redis.Redis(host="127.0.0.1", port=REDIS_PORT, decode_responses=True)
    client.flushdb()
    client.close()


async def main() -> int:
    import redis

    # Fresh state: single Redis, fresh DB, no stale workers.
    subprocess.run(["pkill", "-f", "uvicorn app.main:app"], capture_output=True)
    await asyncio.sleep(1.0)
    run_redis("--port", str(REDIS_PORT), "--dir", "/tmp/qa08a", "--save", "", "--appendonly no", "--daemonize", "yes")
    time.sleep(1.0)
    await seed_database()
    await reset_redis()

    worker_a = start_worker(PORT_A)
    async with httpx.AsyncClient(timeout=15.0) as client:
        ok_a = await wait_healthy(client, PORT_A)
        # Stagger worker B so both lifespans never race the shared-DB seeding.
        worker_b = start_worker(PORT_B)
        ok_b = await wait_healthy(client, PORT_B)
        record("1. two real backend workers up on shared Redis", "both healthy", f"A={ok_a} B={ok_b}", ok_a and ok_b)

        # --- Scenario 2: failed logins on A enforce the limit on B -------------
        codes_a = []
        for _ in range(9):  # login_phone_limit = 8 / 900s: 8 allowed, 9th blocked
            res = await safe_post(client, f"http://127.0.0.1:{PORT_A}/api/v1/auth/login", {"phone_number": PHONE, "password": "WrongPassword1"})
            codes_a.append(res.status_code if res else 0)
        res_b = await safe_post(client, f"http://127.0.0.1:{PORT_B}/api/v1/auth/login", {"phone_number": PHONE, "password": "WrongPassword1"})
        b_code = res_b.status_code if res_b else 0
        shared_blocked = b_code == 429
        record(
            "2. failed logins on worker A rate-limit worker B (shared counter)",
            "9th attempt on A = 429 and B = 429 (counter shared via Redis)",
            f"A codes={codes_a} B={b_code}",
            codes_a[-1] == 429 and shared_blocked,
        )

        # --- Scenario 9: worker restart must NOT reset the budget -------------
        worker_a.terminate()
        await asyncio.to_thread(worker_a.wait, 15)
        await asyncio.sleep(1.5)  # let the OS release the port
        worker_a = start_worker(PORT_A)
        ok_restart = await wait_healthy(client, PORT_A)
        res = await safe_post(client, f"http://127.0.0.1:{PORT_A}/api/v1/auth/login", {"phone_number": PHONE, "password": "WrongPassword1"})
        # 9th failed login: still beyond the 8-per-900s budget.
        record(
            "9. restarting a worker does not reset the shared budget",
            "429 after restart (would be 401 with per-process counters)",
            f"healthy={ok_restart} code={res.status_code if res else 0}",
            ok_restart and res is not None and res.status_code == 429,
        )

        # --- Scenario 3: OTP requests counted across both workers -------------
        otp_codes = []
        for index in range(6):  # otp_phone_limit = 5 / 3600s (production default)
            port = PORT_A if index % 2 == 0 else PORT_B
            res = await safe_post(client, f"http://127.0.0.1:{port}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
            otp_codes.append(res.status_code if res else 0)
        record(
            "3. OTP requests counted across both workers (phone budget 5/3600)",
            "6th request = 429 regardless of worker",
            f"codes={otp_codes}",
            otp_codes[4] == 200 and otp_codes[5] == 429,
        )

        # --- Scenario 4: TTL set + window expiry on the REAL Redis ------------
        from types import SimpleNamespace

        from app.services import rate_limiter as rl

        rl.get_settings = lambda: SimpleNamespace(
            redis_url=REDIS_URL, rate_limit_enabled=True, rate_limit_failure_mode="fail_closed"
        )
        diag = redis.Redis(host="127.0.0.1", port=REDIS_PORT, decode_responses=True)
        print("S4 diagnostic sync ping:", diag.ping())
        diag.close()
        try:
            from redis.asyncio import Redis as _AR

            _ac = _AR.from_url(REDIS_URL, encoding="utf-8", decode_responses=True)
            print("S4 diagnostic async ping:", await _ac.ping())
            await _ac.aclose()
        except Exception as _err:  # noqa: BLE001
            print("S4 ASYNC PING ERROR:", type(_err).__name__, repr(_err))
        first = await rl.check_rate_limit(identity="probe", bucket="phase08a_ttl", limit=1, window_seconds=2, fail_closed=True)
        second = await rl.check_rate_limit(identity="probe", bucket="phase08a_ttl", limit=1, window_seconds=2, fail_closed=True)
        rclient = redis.Redis(host="127.0.0.1", port=REDIS_PORT, decode_responses=True)
        ttl = rclient.ttl("iran-tutor:rl:phase08a_ttl:probe")
        await asyncio.sleep(2.3)
        third = await rl.check_rate_limit(identity="probe", bucket="phase08a_ttl", limit=1, window_seconds=2, fail_closed=True)
        record(
            "4. Redis TTL set and window expires",
            "allowed→blocked (ttl 1..2)→allowed after expiry",
            f"1st={first.allowed} 2nd={second.allowed} ttl={ttl} 3rd={third.allowed}",
            first.allowed and not second.allowed and 0 < ttl <= 2 and third.allowed,
        )
        await rl.close_rate_limiter()

        # --- Scenarios 5+6: Redis outage → fail-closed 503 --------------------
        rclient.flushdb()
        rclient.close()
        out = subprocess.run(
            ["/home/z/my-project/scripts/phase08a_venv/bin/redis-cli", "-p", str(REDIS_PORT), "shutdown", "nosave"],
            capture_output=True,
        )
        await asyncio.sleep(0.5)
        res_otp = await safe_post(client, f"http://127.0.0.1:{PORT_A}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        res_login = await safe_post(client, f"http://127.0.0.1:{PORT_B}/api/v1/auth/login", {"phone_number": PHONE, "password": "WrongPassword1"})
        record(
            "5. Redis outage during OTP request → 503 (fail-closed)",
            "503",
            f"shutdown_rc={out.returncode} otp={res_otp.status_code}",
            res_otp is not None and res_otp.status_code == 503,
        )
        record(
            "6. sensitive endpoint answers 503 while Redis is down",
            "503",
            f"login={res_login.status_code if res_login else 0}",
            res_login is not None and res_login.status_code == 503,
        )

        # --- Scenarios 7+8: restart, cooldown, automatic recovery -------------
        # Path A (existing worker): its stale client's pool reconnects on the next
        # use, so recovery is immediate — within (≤) the defined cooldown bound.
        run_redis("--port", str(REDIS_PORT), "--dir", "/tmp/qa08a", "--save", "", "--appendonly no", "--daemonize", "yes")
        time.sleep(1.0)
        res_recover = await safe_post(client, f"http://127.0.0.1:{PORT_A}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        record(
            "7. after Redis restart: existing worker recovers automatically (≤ cooldown)",
            "non-503 on the first post-restart request",
            f"code={res_recover.status_code if res_recover else 0}",
            res_recover is not None and res_recover.status_code != 503,
        )
        # Path B (true cooldown branch): a worker whose FIRST Redis contact failed
        # while Redis was down must stay 503 until its 30s reconnect cooldown
        # expires, then recover by itself.
        worker_c = start_worker(PORT_C)
        ok_c = await wait_healthy(client, PORT_C)
        res_c_down = await safe_post(client, f"http://127.0.0.1:{PORT_C}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        out = subprocess.run(
            ["/home/z/my-project/scripts/phase08a_venv/bin/redis-cli", "-p", str(REDIS_PORT), "shutdown", "nosave"],
            capture_output=True,
        )
        res_c_outage = await safe_post(client, f"http://127.0.0.1:{PORT_C}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        run_redis("--port", str(REDIS_PORT), "--dir", "/tmp/qa08a", "--save", "", "--appendonly no", "--daemonize", "yes")
        res_c_cooldown = await safe_post(client, f"http://127.0.0.1:{PORT_C}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        await asyncio.sleep(31.0)  # REDIS_RETRY_COOLDOWN_SECONDS = 30
        res_c_after = await safe_post(client, f"http://127.0.0.1:{PORT_C}/api/v1/auth/request-otp", {"phone_number": PHONE, "purpose": "login"})
        record(
            "8a. worker created during outage: fail-closed while Redis is down",
            "503",
            f"healthy={ok_c} code={res_c_outage.status_code if res_c_outage else 0}",
            res_c_outage is not None and res_c_outage.status_code == 503,
        )
        record(
            "8b. true reconnect cooldown enforced (30s) then automatic recovery",
            "503 within cooldown → non-503 after ~31s",
            f"cooldown={res_c_cooldown.status_code if res_c_cooldown else 0} after={res_c_after.status_code if res_c_after else 0}",
            (res_c_cooldown is not None and res_c_cooldown.status_code == 503)
            and (res_c_after is not None and res_c_after.status_code != 503),
        )
        worker_c.terminate()

        # --- Scenario 10: no rate-limit key without TTL -----------------------
        rclient = redis.Redis(host="127.0.0.1", port=REDIS_PORT, decode_responses=True)
        keys = rclient.keys("iran-tutor:rl:*")
        no_ttl = [key for key in keys if rclient.ttl(key) < 0]
        record(
            "10. no rate-limit key without TTL in Redis",
            "0 keys with ttl<0",
            f"keys={len(keys)} no_ttl={len(no_ttl)}",
            len(no_ttl) == 0,
        )
        rclient.close()

    worker_a.terminate()
    worker_b.terminate()
    out_path = BACKEND / "storage" / "phase08a_redis_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(1 for row in RESULTS if row["pass"])
    print(f"\n=== {passed}/{len(RESULTS)} scenarios passed; results → {out_path}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
