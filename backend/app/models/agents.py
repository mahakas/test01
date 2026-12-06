"""Agent Studio ORM models: definitions, tool bindings & execution traces (Phase 4 — T4.3)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class AgentDefinition(Base):
    """Admin-configurable AI agent aligned with the 8 Blueprint agents (+ custom agents)."""

    __tablename__ = "agent_definitions"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    title_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    title_en: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    role_summary_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="instruction")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    linked_skill_slug: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    routed_feature_key: Mapped[str] = mapped_column(String(64), nullable=False, default="chat")
    model_override: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fallback_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    max_tokens_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=4096)
    allowed_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    handoff_targets_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AgentToolBinding(Base):
    """Explicit allowlist binding an agent to a platform tool with per-turn safety caps."""

    __tablename__ = "agent_tool_bindings"
    __table_args__ = (
        UniqueConstraint("agent_key", "tool_key", name="uq_agent_tool_binding"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("agent_definitions.key", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tool_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title_fa: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    requires_confirmation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_calls_per_turn: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AgentExecutionTrace(Base):
    """Append-only observability trace of an agent sandbox or runtime execution."""

    __tablename__ = "agent_execution_traces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    agent_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("agent_definitions.key", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    execution_mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="sandbox_dry_run"
    )
    trigger_source: Mapped[str] = mapped_column(
        String(32), nullable=False, default="admin_sandbox"
    )
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    routed_to_agent_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    output_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    steps_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    tools_used_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_steps_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_budget_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=4096)
    provider_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="success", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
