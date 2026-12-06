"""Phase 4 (T4.1–T4.4) verification tests:
- T4.1: AI Gateway per-provider circuit breaker (closed/open/half_open, fast failover <200ms, streaming, reset API)
- T4.2: Podcast routing keys (audio_podcast_script, audio_podcast_tts) in ROUTABLE_FEATURE_KEYS & /admin/routes
- T4.3: Agent Studio schema (Alembic c0d1e2f3a4b5 up->down->up), 8 Blueprint agents, tool allowlists,
        loop/step/token budget guards, dry-run & live sandbox traces, role-scoped user endpoint.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import admin as admin_api
from app.api.dependencies import require_authenticated_user
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User
from app.models.governance import AiProvider, FeatureModelRoute
from app.models.phase5 import AdminActionLog
from app.services import ai_gateway
from app.services.agent_runtime import SEED_AGENT_KEYS
from app.services.ai_provider_service import ROUTABLE_FEATURE_KEYS, set_provider_api_key
from app.services.circuit_breaker import (
    STATE_CLOSED,
    STATE_HALF_OPEN,
    STATE_OPEN,
    CircuitBreakerOpenError,
    ProviderCircuitBreaker,
    get_circuit_breaker,
    provider_breaker_key,
)


def _clear_settings_cache() -> None:
    from app.core import config as cfg

    if hasattr(cfg._get_base_settings, "cache_clear"):
        cfg._get_base_settings.cache_clear()
    if hasattr(cfg.get_settings, "cache_clear"):
        cfg.get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _reset_global_breaker():
    breaker = get_circuit_breaker()
    breaker.clear_local()
    breaker.set_clock(None)
    yield
    breaker.clear_local()
    breaker.set_clock(None)


def test_alembic_c0d1e2f3a4b5_up_down_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Migration c0d1e2f3a4b5 creates the 3 Agent Studio tables cleanly and downgrades cleanly."""
    db_file = tmp_path / "phase4_migration.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    _clear_settings_cache()

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    try:
        alembic_command.upgrade(cfg, "c0d1e2f3a4b5")
        con = sqlite3.connect(db_file)
        try:
            tables = {
                row[0]
                for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            assert "agent_definitions" in tables
            assert "agent_tool_bindings" in tables
            assert "agent_execution_traces" in tables
            assert "ingestion_review_decisions" in tables
            con.execute(
                """
                INSERT INTO agent_definitions (
                    key, title_fa, title_en, role_summary_fa, category, system_prompt,
                    routed_feature_key, temperature, max_steps, max_tokens_budget,
                    allowed_roles_json, handoff_targets_json, is_system, is_enabled,
                    sort_order, version, created_at, updated_at
                ) VALUES (
                    'test_probe', 'تست', 'Test', '', 'custom', 'system prompt text here',
                    'chat', 0.2, 4, 2048, '["admin"]', '[]', 0, 1, 100, 1,
                    '2026-12-06T00:00:00Z', '2026-12-06T00:00:00Z'
                )
                """
            )
            con.commit()
        finally:
            con.close()

        alembic_command.downgrade(cfg, "b9c0d1e2f3a4")
        con = sqlite3.connect(db_file)
        try:
            tables = {
                row[0]
                for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            assert "agent_definitions" not in tables
            assert "agent_tool_bindings" not in tables
            assert "agent_execution_traces" not in tables
            assert "ingestion_review_decisions" in tables
        finally:
            con.close()

        alembic_command.upgrade(cfg, "head")
        con = sqlite3.connect(db_file)
        try:
            tables = {
                row[0]
                for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            assert {"agent_definitions", "agent_tool_bindings", "agent_execution_traces"} <= tables
        finally:
            con.close()
    finally:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        _clear_settings_cache()


@pytest.mark.asyncio
async def test_circuit_breaker_state_machine_and_manual_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify closed -> open -> half_open -> open -> half_open -> closed transitions."""
    now = [1000.0]
    cb = ProviderCircuitBreaker(clock=lambda: now[0])
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_ENABLED", "true")
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_FAILURE_THRESHOLD", "3")
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS", "30")
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_HALF_OPEN_MAX_CALLS", "1")
    monkeypatch.setenv("REDIS_URL", "")
    _clear_settings_cache()
    try:
        key = "provider:77"
        assert (await cb.allow_request(key))[0] is True
        assert await cb.record_failure(key, httpx.ConnectTimeout("timeout 1")) == STATE_CLOSED
        assert await cb.record_failure(key, httpx.ConnectTimeout("timeout 2")) == STATE_CLOSED
        assert await cb.record_failure(key, httpx.ConnectTimeout("timeout 3")) == STATE_OPEN

        allowed, retry_after, last_err = await cb.allow_request(key)
        assert allowed is False
        assert 29.0 <= retry_after <= 30.0
        assert "timeout 3" in (last_err or "")

        # Advance past cooldown -> half_open admits exactly 1 probe
        now[0] += 31.0
        snap = await cb.get_snapshot(key)
        assert snap["state"] == STATE_HALF_OPEN
        assert (await cb.allow_request(key))[0] is True
        assert (await cb.allow_request(key))[0] is False  # second concurrent probe rejected

        # Probe fails -> re-opens immediately
        assert await cb.record_failure(key, httpx.ReadTimeout("probe fail")) == STATE_OPEN
        assert (await cb.allow_request(key))[0] is False

        # Cooldown again -> probe succeeds -> closed
        now[0] += 31.0
        assert (await cb.allow_request(key))[0] is True
        await cb.record_success(key)
        snap = await cb.get_snapshot(key)
        assert snap["state"] == STATE_CLOSED
        assert snap["consecutive_failures"] == 0

        # Trip again and test manual reset
        for _ in range(3):
            await cb.record_failure(key, httpx.ConnectError("down"))
        assert (await cb.get_snapshot(key))["state"] == STATE_OPEN
        reset_snap = await cb.reset(key)
        assert reset_snap["state"] == STATE_CLOSED
        assert reset_snap["consecutive_failures"] == 0
    finally:
        for var in (
            "AI_CIRCUIT_BREAKER_ENABLED",
            "AI_CIRCUIT_BREAKER_FAILURE_THRESHOLD",
            "AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS",
            "AI_CIRCUIT_BREAKER_HALF_OPEN_MAX_CALLS",
            "REDIS_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        _clear_settings_cache()


@pytest.mark.asyncio
async def test_ai_gateway_fast_failover_when_circuit_open_and_streaming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once primary trips open, subsequent calls jump straight to fallback in <200ms with 0 calls to primary."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'gw.db'}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setenv("AI_CIRCUIT_BREAKER_ENABLED", "true")
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_FAILURE_THRESHOLD", "2")
    monkeypatch.setenv("AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS", "120")
    monkeypatch.setenv("REDIS_URL", "")
    _clear_settings_cache()

    calls: list[str] = []

    async def fake_complete_text(model: str, messages, *, base_url=None, api_key=None, **kwargs):
        calls.append(f"{base_url}|{model}")
        if base_url == "https://primary.invalid/v1":
            raise httpx.ConnectTimeout("primary unreachable")
        return "پاسخ سالم از پروایدر جایگزین"

    async def fake_stream_text(model: str, messages, on_chunk, *, base_url=None, api_key=None, **kwargs):
        calls.append(f"stream:{base_url}|{model}")
        if base_url == "https://primary.invalid/v1":
            raise httpx.ConnectTimeout("primary unreachable")
        await on_chunk("بخش ۱ ")
        await on_chunk("بخش ۲")
        return "بخش ۱ بخش ۲"

    monkeypatch.setattr(ai_gateway, "complete_text", fake_complete_text)
    monkeypatch.setattr(ai_gateway, "stream_text", fake_stream_text)

    try:
        async with Session() as session:
            p1 = AiProvider(
                name="Primary Down",
                provider_type="openai_compatible",
                base_url="https://primary.invalid/v1",
                capabilities=["chat"],
                is_active=True,
            )
            set_provider_api_key(p1, "sk-primary-test")
            p2 = AiProvider(
                name="Fallback Healthy",
                provider_type="openai_compatible",
                base_url="https://fallback.invalid/v1",
                capabilities=["chat"],
                is_active=True,
            )
            set_provider_api_key(p2, "sk-fallback-test")
            session.add_all([p1, p2])
            await session.flush()

            route = FeatureModelRoute(
                feature_key="chat",
                provider_id=p1.id,
                model_name="m-primary",
                fallback_provider_id=p2.id,
                fallback_model_name="m-fallback",
                fallback_chain_json=[{"provider_id": p2.id, "model_name": "m-fallback"}],
                is_active=True,
            )
            session.add(route)
            await session.commit()

            ctx = ai_gateway.CallContext(feature_key="chat")
            # 2 calls fail on primary -> trip circuit open, both succeed on fallback
            r1 = await ai_gateway.complete_text_via_gateway(
                ctx=ctx, messages=[{"role": "user", "content": "سلام ۱"}], session=session
            )
            r2 = await ai_gateway.complete_text_via_gateway(
                ctx=ctx, messages=[{"role": "user", "content": "سلام ۲"}], session=session
            )
            assert r1.provider_id == p2.id
            assert r2.provider_id == p2.id
            assert calls.count("https://primary.invalid/v1|m-primary") == 2

            # 3rd call must skip primary completely and succeed fast (<200ms)
            calls.clear()
            t0 = time.perf_counter()
            r3 = await ai_gateway.complete_text_via_gateway(
                ctx=ctx, messages=[{"role": "user", "content": "سلام ۳"}], session=session
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
            assert r3.provider_id == p2.id
            assert calls == ["https://fallback.invalid/v1|m-fallback"]
            assert elapsed_ms < 200.0

            # Streaming also skips open primary immediately
            calls.clear()
            chunks: list[str] = []

            async def _collect(c: str) -> None:
                chunks.append(c)

            rs = await ai_gateway.stream_text_via_gateway(
                ctx=ctx,
                messages=[{"role": "user", "content": "استریم"}],
                on_chunk=_collect,
                session=session,
            )
            assert rs.provider_id == p2.id
            assert "".join(chunks) == "بخش ۱ بخش ۲"
            assert calls == ["stream:https://fallback.invalid/v1|m-fallback"]

            # Application bug (ValueError) must NOT trip fallback breaker
            async def raise_bug(*args, **kwargs):
                raise ValueError("local bug")

            monkeypatch.setattr(ai_gateway, "complete_text", raise_bug)
            with pytest.raises(ValueError):
                await ai_gateway.complete_text_via_gateway(
                    ctx=ctx, messages=[{"role": "user", "content": "bug"}], session=session
                )
            fb_snap = await get_circuit_breaker().get_snapshot(provider_breaker_key(p2.id))
            assert fb_snap["state"] == STATE_CLOSED
            assert fb_snap["consecutive_failures"] == 0

            # Open fallback as well -> immediate CircuitBreakerOpenError
            for _ in range(2):
                await get_circuit_breaker().record_failure(
                    provider_breaker_key(p2.id), httpx.ConnectError("both down")
                )
            with pytest.raises(CircuitBreakerOpenError):
                await ai_gateway.complete_text_via_gateway(
                    ctx=ctx, messages=[{"role": "user", "content": "fail fast"}], session=session
                )
    finally:
        for var in (
            "AI_CIRCUIT_BREAKER_ENABLED",
            "AI_CIRCUIT_BREAKER_FAILURE_THRESHOLD",
            "AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS",
            "REDIS_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        _clear_settings_cache()
        await engine.dispose()


@pytest.mark.asyncio
async def test_podcast_routes_and_admin_circuit_breaker_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T4.2 + T4.1 admin plane: audio_podcast_script & audio_podcast_tts routes + breaker inspection/reset."""
    assert "audio_podcast_script" in ROUTABLE_FEATURE_KEYS
    assert "audio_podcast_tts" in ROUTABLE_FEATURE_KEYS

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'routes.db'}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setenv("REDIS_URL", "")
    _clear_settings_cache()

    async def override_session():
        async with Session() as s:
            yield s

    async def override_admin():
        return None

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[admin_api.require_admin] = override_admin
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Verify feature_keys expose every ROUTABLE_FEATURE_KEYS entry incl. podcast
            routes_res = await client.get("/api/v1/admin/routes")
            assert routes_res.status_code == 200
            keys = {item["key"] for item in routes_res.json()["feature_keys"]}
            assert set(ROUTABLE_FEATURE_KEYS) <= keys
            assert "audio_podcast_script" in keys
            assert "audio_podcast_tts" in keys

            # Create chat + tts provider and bind both podcast routes
            p_res = await client.post(
                "/api/v1/admin/providers",
                json={
                    "name": "Podcast AI",
                    "provider_type": "openai_compatible",
                    "base_url": "https://podcast.invalid/v1",
                    "api_key": "sk-pod-1234",
                    "capabilities": ["chat", "tts"],
                    "is_active": True,
                },
            )
            assert p_res.status_code == 200
            pid = p_res.json()["provider"]["id"]

            for fk, model in (
                ("audio_podcast_script", "gpt-4o-mini"),
                ("audio_podcast_tts", "gpt-4o-mini-tts"),
            ):
                up = await client.put(
                    "/api/v1/admin/routes",
                    json={
                        "feature_key": fk,
                        "provider_id": pid,
                        "model_name": model,
                        "temperature": 0.3,
                        "is_active": True,
                    },
                )
                assert up.status_code == 200, up.text
                assert up.json()["route"]["feature_key"] == fk

            # Trip breaker and check both /providers and /providers/circuit-breakers
            cb = get_circuit_breaker()
            for _ in range(3):
                await cb.record_failure(provider_breaker_key(pid), httpx.ConnectTimeout("down"))

            list_res = await client.get("/api/v1/admin/providers")
            assert list_res.status_code == 200
            cb_summary = list_res.json()["circuit_breakers"]
            assert cb_summary["open_count"] == 1
            assert cb_summary["by_provider_id"][str(pid)]["state"] == STATE_OPEN

            cb_res = await client.get("/api/v1/admin/providers/circuit-breakers")
            assert cb_res.status_code == 200
            assert cb_res.json()["items"][0]["state"] == STATE_OPEN

            reset_res = await client.post(f"/api/v1/admin/providers/{pid}/circuit-breaker/reset")
            assert reset_res.status_code == 200
            assert reset_res.json()["circuit_breaker"]["state"] == STATE_CLOSED

        async with Session() as s:
            logs = (
                await s.scalars(
                    select(AdminActionLog).where(
                        AdminActionLog.action == "provider.circuit_breaker.reset"
                    )
                )
            ).all()
            assert len(logs) == 1
    finally:
        app.dependency_overrides.clear()
        monkeypatch.delenv("REDIS_URL", raising=False)
        _clear_settings_cache()
        await engine.dispose()


@pytest.mark.asyncio
async def test_agent_studio_crud_sandbox_guards_and_user_role_visibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T4.3/T4.4 end-to-end: 8 seeded agents, CRUD, tool/step/budget guards, dry-run & live traces."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'agents.db'}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    active_user = User(
        id="u-student-1",
        full_name="دانش‌آموز تست",
        phone_number="09120000001",
        role="student",
        is_active=True,
        tokens_remaining=1000,
    )

    async def override_session():
        async with Session() as s:
            yield s

    async def override_admin():
        return None

    async def override_user():
        return active_user

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[admin_api.require_admin] = override_admin
    app.dependency_overrides[require_authenticated_user] = override_user

    async def fake_complete_text(model: str, messages, **kwargs):
        return "پاسخ آزمایشی زنده از درگاه هوش مصنوعی (مستند به کتاب)."

    monkeypatch.setattr(ai_gateway, "complete_text", fake_complete_text)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Admin list seeds all 8 Blueprint agents
            res = await client.get("/api/v1/admin/agents")
            assert res.status_code == 200
            data = res.json()
            keys = [a["key"] for a in data["agents"]]
            assert len(keys) == 8
            assert set(keys) == set(SEED_AGENT_KEYS)
            assert len(data["tool_catalog"]) >= 10
            assert "audio_podcast_script" in data["feature_keys"]

            # 2. Student endpoint excludes parent_advisor and never leaks system_prompt
            u_res = await client.get("/api/v1/agents/available")
            assert u_res.status_code == 200
            student_agents = u_res.json()["agents"]
            student_keys = {a["key"] for a in student_agents}
            assert "socratic_tutor" in student_keys
            assert "parent_advisor" not in student_keys
            assert all("system_prompt" not in a for a in student_agents)

            # Guardian sees parent_advisor & supervisor_router, not problem_solver
            active_user.role = "guardian"
            g_res = await client.get("/api/v1/agents/available")
            assert g_res.status_code == 200
            guardian_keys = {a["key"] for a in g_res.json()["agents"]}
            assert "parent_advisor" in guardian_keys
            assert "supervisor_router" in guardian_keys
            assert "problem_solver" not in guardian_keys

            # 3. Update system agent bumps version & persists tool binding changes
            upd = await client.put(
                "/api/v1/admin/agents/socratic_tutor",
                json={
                    "system_prompt": "پرامپت به‌روزشدهٔ معلم سقراطی با تاکید بر کتاب رسمی ایران.",
                    "model_override": "test-tutor-model",
                    "max_steps": 4,
                    "max_tokens_budget": 3000,
                    "tools": [
                        {"tool_key": "textbook_rag_search", "is_enabled": True, "max_calls_per_turn": 2},
                        {"tool_key": "citation_grounding_check", "is_enabled": True, "max_calls_per_turn": 1},
                    ],
                },
            )
            assert upd.status_code == 200, upd.text
            assert upd.json()["agent"]["version"] == 2
            assert upd.json()["agent"]["enabled_tools_count"] == 2

            # System agents cannot be deleted
            del_sys = await client.delete("/api/v1/admin/agents/socratic_tutor")
            assert del_sys.status_code == 409

            # 4. Create & delete custom agent
            cr = await client.post(
                "/api/v1/admin/agents",
                json={
                    "key": "olympiad_coach",
                    "title_fa": "مربی المپیاد ریاضی",
                    "title_en": "Olympiad Coach",
                    "category": "custom",
                    "system_prompt": "تو مربی مسائل چالشی المپیاد ریاضی با استدلال کامل هستی.",
                    "routed_feature_key": "deep_solve",
                    "max_steps": 3,
                    "max_tokens_budget": 256,
                    "tools": [{"tool_key": "deep_solve_planner", "is_enabled": True, "max_calls_per_turn": 1}],
                },
            )
            assert cr.status_code == 201, cr.text
            assert cr.json()["agent"]["is_system"] is False

            # 5. Supervisor dry-run routing
            r_exam = await client.post(
                "/api/v1/admin/agents/supervisor_router/sandbox",
                json={"prompt": "یک آزمون ۴ سؤالی از فصل اول طرح کن", "mode": "dry_run"},
            )
            assert r_exam.status_code == 200
            assert r_exam.json()["trace"]["status"] == "success"
            assert r_exam.json()["trace"]["routed_to_agent_key"] == "exam_designer"
            assert r_exam.json()["provider_called"] is False

            r_guard = await client.post(
                "/api/v1/admin/agents/supervisor_router/sandbox",
                json={"prompt": "وضعیت مطالعه چطور است؟", "mode": "dry_run", "simulate_role": "guardian"},
            )
            assert r_guard.json()["trace"]["routed_to_agent_key"] == "parent_advisor"

            # 6. Guards: disallowed role, disallowed tool, tool call cap, token budget
            r_role = await client.post(
                "/api/v1/admin/agents/parent_advisor/sandbox",
                json={"prompt": "سلام", "mode": "dry_run", "simulate_role": "student"},
            )
            assert r_role.json()["trace"]["status"] == "blocked"

            r_tool = await client.post(
                "/api/v1/admin/agents/parent_advisor/sandbox",
                json={
                    "prompt": "گزارش",
                    "mode": "dry_run",
                    "simulate_role": "guardian",
                    "simulate_tools": ["exam_question_generator"],
                },
            )
            assert r_tool.json()["trace"]["status"] == "blocked"

            r_cap = await client.post(
                "/api/v1/admin/agents/socratic_tutor/sandbox",
                json={
                    "prompt": "قانون دوم نیوتن",
                    "mode": "dry_run",
                    "simulate_tools": ["citation_grounding_check", "citation_grounding_check"],
                },
            )
            assert r_cap.json()["trace"]["status"] == "step_limit"

            r_budget = await client.post(
                "/api/v1/admin/agents/olympiad_coach/sandbox",
                json={"prompt": "الف " * 700, "mode": "dry_run"},
            )
            assert r_budget.json()["trace"]["status"] == "budget_exceeded"

            # 7. Live sandbox goes through AI Gateway & persists trace
            r_live = await client.post(
                "/api/v1/admin/agents/socratic_tutor/sandbox",
                json={
                    "prompt": "قانون اول نیوتن چیست؟",
                    "mode": "live",
                    "simulate_tools": ["textbook_rag_search"],
                },
            )
            assert r_live.status_code == 200
            live_trace = r_live.json()["trace"]
            assert live_trace["status"] == "success"
            assert live_trace["execution_mode"] == "sandbox_live"
            assert live_trace["tools_used"] == ["textbook_rag_search"]
            assert live_trace["tokens_in"] > 0
            assert live_trace["tokens_out"] > 0
            assert "پاسخ آزمایشی زنده" in (live_trace["output_preview"] or "")

            # 8. Trace listing & filtering
            traces_res = await client.get("/api/v1/admin/agents/traces?agent_key=socratic_tutor")
            assert traces_res.status_code == 200
            assert traces_res.json()["count"] == 2

            # Clean up custom agent
            del_custom = await client.delete("/api/v1/admin/agents/olympiad_coach")
            assert del_custom.status_code == 200
            assert del_custom.json()["deleted_key"] == "olympiad_coach"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
