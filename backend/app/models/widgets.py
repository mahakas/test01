"""Dashboard widget registry & per-user layout models (Phase 3 — T3.1)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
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


class WidgetDefinition(Base):
    """Canonical server-side definition of a real data-backed dashboard widget."""

    __tablename__ = "widget_definitions"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    title_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    title_en: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    description_fa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    icon: Mapped[str] = mapped_column(String(64), nullable=False, default="LayoutGrid")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="learning")
    required_capability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_column: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    default_span: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    default_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    allowed_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    allowed_plans_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class RoleDefaultWidgetConfig(Base):
    """Optional per-role default placement/visibility override for a widget."""

    __tablename__ = "role_default_widget_configs"
    __table_args__ = (
        UniqueConstraint("role_code", "widget_key", name="uq_role_default_widget_config"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    widget_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("widget_definitions.key", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    column_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class UserDashboardLayout(Base):
    """Per-user persisted customization (order, column, visibility of non-pinned widgets)."""

    __tablename__ = "user_dashboard_layouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
