"""Agent Studio API endpoints (Phase 4 — T4.3 / T4.4).

Two routers:
- ``router`` (``/api/v1/agents``): authenticated user-facing catalogue of active
  agents permitted for the caller's role (system prompts are never exposed).
- ``admin_router`` (``/api/v1/admin/agents``): self-guarded ``require_admin``
  management plane for CRUD, tool bindings, sandbox testing, and trace logs.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.api.dependencies import require_authenticated_user
from app.db.session import get_session
from app.models.agents import AgentDefinition, AgentExecutionTrace, AgentToolBinding
from app.models.auth import User
from app.models.capabilities import Skill
from app.services.admin_action_log import log_admin_action
from app.services.admin_user_service import actor_for_request
from app.services.agent_runtime import (
    AGENT_CATEGORIES,
    KNOWN_AGENT_TOOLS,
    KNOWN_TOOL_MAP,
    ensure_agents_seeded,
    inspect_agent_route,
    load_agent_stats,
    run_agent_sandbox,
    serialize_agent,
    serialize_trace,
)
from app.services.ai_provider_service import ROUTABLE_FEATURE_KEYS
from app.services.capability_service import KNOWN_ROLES

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])
admin_router = APIRouter(
    prefix="/api/v1/admin/agents",
    tags=["admin-agents"],
    dependencies=[Depends(_admin.require_admin)],
)


class ToolBindingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_key: str = Field(min_length=1, max_length=64)
    is_enabled: bool = True
    is_read_only: bool | None = None
    requires_confirmation: bool | None = None
    max_calls_per_turn: int = Field(default=3, ge=1, le=20)
    config_json: dict[str, Any] = Field(default_factory=dict)


class AgentCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=2, max_length=63)
    title_fa: str = Field(min_length=2, max_length=120)
    title_en: str = Field(default="", max_length=120)
    role_summary_fa: str = Field(default="", max_length=1000)
    category: str = Field(default="custom", max_length=32)
    system_prompt: str = Field(min_length=10, max_length=20_000)
    linked_skill_slug: str | None = Field(default=None, max_length=64)
    routed_feature_key: str = Field(default="chat", max_length=64)
    model_override: str | None = Field(default=None, max_length=255)
    fallback_model: str | None = Field(default=None, max_length=255)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_steps: int = Field(default=4, ge=1, le=12)
    max_tokens_budget: int = Field(default=4096, ge=256, le=64_000)
    allowed_roles: list[str] = Field(default_factory=lambda: ["super_admin", "admin", "student"])
    handoff_targets: list[str] = Field(default_factory=list, max_length=12)
    is_enabled: bool = True
    sort_order: int = Field(default=120, ge=0, le=10_000)
    tools: list[ToolBindingInput] = Field(default_factory=list, max_length=24)


class AgentUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_fa: str | None = Field(default=None, min_length=2, max_length=120)
    title_en: str | None = Field(default=None, max_length=120)
    role_summary_fa: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=32)
    system_prompt: str | None = Field(default=None, min_length=10, max_length=20_000)
    linked_skill_slug: str | None = Field(default=None, max_length=64)
    clear_linked_skill: bool = False
    routed_feature_key: str | None = Field(default=None, max_length=64)
    model_override: str | None = Field(default=None, max_length=255)
    fallback_model: str | None = Field(default=None, max_length=255)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_steps: int | None = Field(default=None, ge=1, le=12)
    max_tokens_budget: int | None = Field(default=None, ge=256, le=64_000)
    allowed_roles: list[str] | None = None
    handoff_targets: list[str] | None = Field(default=None, max_length=12)
    is_enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    tools: list[ToolBindingInput] | None = Field(default=None, max_length=24)


class AgentSandboxBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=4000)
    mode: Literal["dry_run", "live"] = "dry_run"
    simulate_role: str = Field(default="student", max_length=32)
    simulate_tools: list[str] = Field(default_factory=list, max_length=24)
    book_id: int | None = Field(default=None, gt=0)


def _normalize_roles(raw_roles: list[str]) -> list[str]:
    clean: list[str] = []
    for role in raw_roles:
        r = str(role).strip().lower()
        if r not in KNOWN_ROLES:
            raise HTTPException(status_code=422, detail=f"نقش نامعتبر است: {r}")
        if r not in clean:
            clean.append(r)
    return clean


def _validate_feature_key(key: str) -> str:
    cleaned = key.strip()
    if cleaned not in ROUTABLE_FEATURE_KEYS:
        raise HTTPException(status_code=422, detail=f"کلید مسیر مدل معتبر نیست: {cleaned}")
    return cleaned


def _validate_category(cat: str) -> str:
    cleaned = cat.strip().lower()
    if cleaned not in AGENT_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"دستهٔ ایجنت معتبر نیست: {cleaned}")
    return cleaned


async def _replace_tool_bindings(
    session: AsyncSession,
    agent_key: str,
    tools: list[ToolBindingInput],
) -> list[AgentToolBinding]:
    seen: set[str] = set()
    existing_rows = (
        await session.scalars(
            select(AgentToolBinding).where(AgentToolBinding.agent_key == agent_key)
        )
    ).all()
    existing_by_key = {row.tool_key: row for row in existing_rows}
    now = datetime.now(timezone.utc)

    for item in tools:
        tkey = item.tool_key.strip()
        if tkey not in KNOWN_TOOL_MAP:
            raise HTTPException(status_code=422, detail=f"ابزار ناشناخته است: {tkey}")
        if tkey in seen:
            continue
        seen.add(tkey)
        meta = KNOWN_TOOL_MAP[tkey]
        row = existing_by_key.get(tkey)
        if row is None:
            row = AgentToolBinding(
                agent_key=agent_key,
                tool_key=tkey,
                title_fa=meta["title_fa"],
                is_enabled=item.is_enabled,
                is_read_only=(
                    bool(meta["is_read_only"])
                    if item.is_read_only is None
                    else item.is_read_only
                ),
                requires_confirmation=(
                    bool(meta["requires_confirmation"])
                    if item.requires_confirmation is None
                    else item.requires_confirmation
                ),
                max_calls_per_turn=item.max_calls_per_turn,
                config_json=dict(item.config_json or {}),
                updated_at=now,
            )
            session.add(row)
        else:
            row.title_fa = meta["title_fa"]
            row.is_enabled = item.is_enabled
            if item.is_read_only is not None:
                row.is_read_only = item.is_read_only
            if item.requires_confirmation is not None:
                row.requires_confirmation = item.requires_confirmation
            row.max_calls_per_turn = item.max_calls_per_turn
            row.config_json = dict(item.config_json or {})
            row.updated_at = now

    for old_key, old_row in existing_by_key.items():
        if old_key not in seen:
            await session.delete(old_row)

    await session.flush()
    return list(
        (
            await session.scalars(
                select(AgentToolBinding)
                .where(AgentToolBinding.agent_key == agent_key)
                .order_by(AgentToolBinding.tool_key.asc())
            )
        ).all()
    )


async def _actor_label(request: Request, session: AsyncSession) -> str:
    actor = await actor_for_request(request, session)
    label = getattr(actor, "label", None)
    if label:
        return str(label)
    role = getattr(actor, "role", "admin")
    uid = getattr(actor, "user_id", None) or "legacy"
    return f"{role}:{uid}"


@router.get("/available")
async def list_available_agents_for_user(
    user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return active agents accessible to the authenticated user's role (no system prompts)."""
    await ensure_agents_seeded(session)
    await session.commit()

    role = (user.role or "student").strip().lower()
    agents = (
        await session.scalars(
            select(AgentDefinition)
            .where(AgentDefinition.is_enabled.is_(True))
            .order_by(AgentDefinition.sort_order.asc(), AgentDefinition.key.asc())
        )
    ).all()
    visible = [
        a for a in agents if not a.allowed_roles_json or role in a.allowed_roles_json
    ]
    return {
        "role": role,
        "agents": [
            {
                "key": a.key,
                "title_fa": a.title_fa,
                "title_en": a.title_en,
                "role_summary_fa": a.role_summary_fa,
                "category": a.category,
                "version": a.version,
            }
            for a in visible
        ],
    }


@admin_router.get("")
async def list_admin_agents(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """List all configured agents, their tool bindings, execution stats & catalogues."""
    await ensure_agents_seeded(session)
    await session.commit()

    agents = (
        await session.scalars(
            select(AgentDefinition).order_by(
                AgentDefinition.sort_order.asc(), AgentDefinition.key.asc()
            )
        )
    ).all()
    bindings = (
        await session.scalars(
            select(AgentToolBinding).order_by(
                AgentToolBinding.agent_key.asc(), AgentToolBinding.tool_key.asc()
            )
        )
    ).all()
    by_agent: dict[str, list[AgentToolBinding]] = {}
    for b in bindings:
        by_agent.setdefault(b.agent_key, []).append(b)

    stats_map = await load_agent_stats(session)
    skills = (
        await session.scalars(select(Skill).order_by(Skill.slug.asc()))
    ).all()

    return {
        "agents": [
            serialize_agent(
                a,
                by_agent.get(a.key, []),
                stats=stats_map.get(
                    a.key,
                    {"total_runs": 0, "non_success_runs": 0, "avg_latency_ms": 0, "total_tokens": 0},
                ),
            )
            for a in agents
        ],
        "tool_catalog": list(KNOWN_AGENT_TOOLS),
        "feature_keys": list(ROUTABLE_FEATURE_KEYS),
        "known_roles": list(KNOWN_ROLES),
        "categories": list(AGENT_CATEGORIES),
        "skills": [
            {"slug": s.slug, "title_fa": s.title_fa, "is_active": s.is_active, "version": s.version}
            for s in skills
        ],
    }


@admin_router.get("/traces")
async def list_agent_traces(
    agent_key: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, max_length=24),
    mode: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=40, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return recent persisted Agent Studio execution traces."""
    await ensure_agents_seeded(session)
    stmt = select(AgentExecutionTrace).order_by(AgentExecutionTrace.created_at.desc()).limit(limit)
    if agent_key:
        stmt = stmt.where(AgentExecutionTrace.agent_key == agent_key.strip())
    if status:
        stmt = stmt.where(AgentExecutionTrace.status == status.strip())
    if mode:
        stmt = stmt.where(AgentExecutionTrace.execution_mode == mode.strip())
    rows = (await session.scalars(stmt)).all()
    return {"traces": [serialize_trace(row) for row in rows], "count": len(rows)}


@admin_router.post("", status_code=201)
async def create_admin_agent(
    body: AgentCreateBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create a custom admin-managed agent (is_system=False)."""
    await ensure_agents_seeded(session)
    key = body.key.strip().lower()
    if not _KEY_RE.match(key):
        raise HTTPException(
            status_code=422,
            detail="کلید ایجنت باید با حرف انگلیسی کوچک شروع شود و فقط شامل a-z، 0-9 و _ باشد.",
        )
    if key == "traces":
        raise HTTPException(status_code=422, detail="کلید «traces» رزرو شده است.")
    if await session.get(AgentDefinition, key) is not None:
        raise HTTPException(status_code=409, detail="ایجنتی با این کلید از قبل وجود دارد.")

    category = _validate_category(body.category)
    feature_key = _validate_feature_key(body.routed_feature_key)
    roles = _normalize_roles(body.allowed_roles)
    handoffs = [t.strip().lower() for t in body.handoff_targets if t.strip() and t.strip().lower() != key]

    actor = await _actor_label(request, session)
    now = datetime.now(timezone.utc)
    agent = AgentDefinition(
        key=key,
        title_fa=body.title_fa.strip(),
        title_en=body.title_en.strip(),
        role_summary_fa=body.role_summary_fa.strip(),
        category=category,
        system_prompt=body.system_prompt.strip(),
        linked_skill_slug=(body.linked_skill_slug or "").strip() or None,
        routed_feature_key=feature_key,
        model_override=(body.model_override or "").strip() or None,
        fallback_model=(body.fallback_model or "").strip() or None,
        temperature=body.temperature,
        max_steps=body.max_steps,
        max_tokens_budget=body.max_tokens_budget,
        allowed_roles_json=roles,
        handoff_targets_json=handoffs,
        is_system=False,
        is_enabled=body.is_enabled,
        sort_order=body.sort_order,
        version=1,
        updated_by=actor,
        created_at=now,
        updated_at=now,
    )
    session.add(agent)
    await session.flush()
    bindings = await _replace_tool_bindings(session, agent.key, body.tools)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="agent.create",
        target=f"agent:{agent.key}",
        payload={"title_fa": agent.title_fa, "feature_key": agent.routed_feature_key, "tools": len(bindings)},
    )
    return {"agent": serialize_agent(agent, bindings)}


@admin_router.get("/{agent_key}")
async def get_admin_agent(
    agent_key: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Fetch one agent with its tool bindings, effective route & circuit-breaker status."""
    await ensure_agents_seeded(session)
    agent = await session.get(AgentDefinition, agent_key.strip())
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")
    bindings = list(
        (
            await session.scalars(
                select(AgentToolBinding)
                .where(AgentToolBinding.agent_key == agent.key)
                .order_by(AgentToolBinding.tool_key.asc())
            )
        ).all()
    )
    route_info = await inspect_agent_route(session, agent)
    return {"agent": serialize_agent(agent, bindings), "route": route_info}


@admin_router.put("/{agent_key}")
async def update_admin_agent(
    agent_key: str,
    body: AgentUpdateBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Update an agent definition and/or tool bindings; bumps version on behaviour edits."""
    await ensure_agents_seeded(session)
    agent = await session.get(AgentDefinition, agent_key.strip())
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")

    bump_version = False
    if body.title_fa is not None:
        agent.title_fa = body.title_fa.strip()
    if body.title_en is not None:
        agent.title_en = body.title_en.strip()
    if body.role_summary_fa is not None:
        agent.role_summary_fa = body.role_summary_fa.strip()
    if body.category is not None:
        agent.category = _validate_category(body.category)
    if body.system_prompt is not None and body.system_prompt.strip() != agent.system_prompt:
        agent.system_prompt = body.system_prompt.strip()
        bump_version = True
    if body.clear_linked_skill:
        if agent.linked_skill_slug is not None:
            bump_version = True
        agent.linked_skill_slug = None
    elif body.linked_skill_slug is not None:
        cleaned_slug = body.linked_skill_slug.strip() or None
        if cleaned_slug != agent.linked_skill_slug:
            bump_version = True
        agent.linked_skill_slug = cleaned_slug
    if body.routed_feature_key is not None:
        fk = _validate_feature_key(body.routed_feature_key)
        if fk != agent.routed_feature_key:
            bump_version = True
        agent.routed_feature_key = fk
    if body.model_override is not None:
        mo = body.model_override.strip() or None
        if mo != agent.model_override:
            bump_version = True
        agent.model_override = mo
    if body.fallback_model is not None:
        fm = body.fallback_model.strip() or None
        if fm != agent.fallback_model:
            bump_version = True
        agent.fallback_model = fm
    if body.temperature is not None and body.temperature != agent.temperature:
        agent.temperature = body.temperature
        bump_version = True
    if body.max_steps is not None:
        agent.max_steps = body.max_steps
    if body.max_tokens_budget is not None:
        agent.max_tokens_budget = body.max_tokens_budget
    if body.allowed_roles is not None:
        agent.allowed_roles_json = _normalize_roles(body.allowed_roles)
    if body.handoff_targets is not None:
        # Prevent self-handoff loops
        agent.handoff_targets_json = [
            t.strip().lower()
            for t in body.handoff_targets
            if t.strip() and t.strip().lower() != agent.key
        ]
        bump_version = True
    if body.is_enabled is not None:
        agent.is_enabled = body.is_enabled
    if body.sort_order is not None:
        agent.sort_order = body.sort_order

    if body.tools is not None:
        bindings = await _replace_tool_bindings(session, agent.key, body.tools)
        bump_version = True
    else:
        bindings = list(
            (
                await session.scalars(
                    select(AgentToolBinding)
                    .where(AgentToolBinding.agent_key == agent.key)
                    .order_by(AgentToolBinding.tool_key.asc())
                )
            ).all()
        )

    if bump_version:
        agent.version = int(agent.version) + 1
    agent.updated_by = await _actor_label(request, session)
    agent.updated_at = datetime.now(timezone.utc)
    await session.commit()

    await log_admin_action(
        session,
        request,
        action="agent.update",
        target=f"agent:{agent.key}",
        payload={
            "version": agent.version,
            "is_enabled": agent.is_enabled,
            "routed_feature_key": agent.routed_feature_key,
            "max_steps": agent.max_steps,
            "max_tokens_budget": agent.max_tokens_budget,
            "enabled_tools": [b.tool_key for b in bindings if b.is_enabled],
        },
    )
    return {"agent": serialize_agent(agent, bindings)}


@admin_router.delete("/{agent_key}")
async def delete_admin_agent(
    agent_key: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Delete a custom agent. The 8 core system Blueprint agents cannot be deleted."""
    await ensure_agents_seeded(session)
    agent = await session.get(AgentDefinition, agent_key.strip())
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")
    if agent.is_system:
        raise HTTPException(
            status_code=409,
            detail="ایجنت‌های پایهٔ سامانه قابل حذف نیستند؛ در صورت نیاز می‌توانید آن را غیرفعال کنید.",
        )
    deleted_key = agent.key
    await session.delete(agent)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="agent.delete",
        target=f"agent:{deleted_key}",
        payload={"deleted": True},
    )
    return {"ok": True, "deleted_key": deleted_key}


@admin_router.post("/{agent_key}/sandbox")
async def execute_agent_sandbox(
    agent_key: str,
    body: AgentSandboxBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Run an agent in dry-run or live AI-Gateway sandbox mode and persist its trace."""
    await ensure_agents_seeded(session)
    agent = await session.get(AgentDefinition, agent_key.strip())
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت پیدا نشد.")
    sim_role = body.simulate_role.strip().lower()
    if sim_role not in KNOWN_ROLES:
        raise HTTPException(status_code=422, detail=f"نقش شبیه‌سازی‌شده نامعتبر است: {sim_role}")

    bindings = list(
        (
            await session.scalars(
                select(AgentToolBinding)
                .where(AgentToolBinding.agent_key == agent.key)
                .order_by(AgentToolBinding.tool_key.asc())
            )
        ).all()
    )
    actor = await _actor_label(request, session)
    result = await run_agent_sandbox(
        session,
        agent=agent,
        bindings=bindings,
        prompt=body.prompt.strip(),
        mode=body.mode,
        simulate_role=sim_role,
        simulate_tools=body.simulate_tools,
        book_id=body.book_id,
        actor=actor,
        actor_user_id=None,
    )
    await session.commit()
    return result
