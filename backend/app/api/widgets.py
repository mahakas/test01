"""Dashboard widget APIs (user `/api/v1/dashboard/*` & admin `/api/v1/admin/widgets*`, Phase 3 — T3.1)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin import require_admin
from app.api.dependencies import require_student
from app.db.session import get_session
from app.models.auth import User
from app.services import widget_service
from app.services.admin_user_service import actor_for_request

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard-widgets"])

admin_router = APIRouter(
    prefix="/api/v1/admin/widgets",
    tags=["admin-widgets"],
    dependencies=[Depends(require_admin)],
)


class LayoutItemBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=64)
    visible: bool = True
    column: int = Field(default=1, ge=1, le=3)
    order: int = Field(default=100, ge=0, le=10000)


class SaveLayoutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[LayoutItemBody] = Field(default_factory=list, max_length=64)


class RoleOverrideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_code: str = Field(min_length=1, max_length=32)
    is_enabled: bool = True
    is_pinned: bool = False
    column_index: int = Field(default=1, ge=1, le=3)
    sort_order: int = Field(default=100, ge=0, le=10000)
    clear: bool = False


class UpdateWidgetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_fa: str | None = Field(default=None, min_length=1, max_length=120)
    description_fa: str | None = Field(default=None, max_length=1000)
    is_enabled: bool | None = None
    is_pinned: bool | None = None
    default_column: int | None = Field(default=None, ge=1, le=3)
    default_span: int | None = Field(default=None, ge=1, le=3)
    default_order: int | None = Field(default=None, ge=0, le=10000)
    allowed_roles: list[str] | None = None
    allowed_plans: list[str] | None = None
    required_capability: str | None = None
    role_override: RoleOverrideBody | None = None


@router.get("/widgets")
async def get_dashboard_widgets(
    response: Response,
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return all allowed widgets, merged user layout, and real batched data in one response."""
    response.headers["Cache-Control"] = "no-store"
    return await widget_service.build_user_dashboard(session, user=user)


@router.put("/layout")
async def put_dashboard_layout(
    body: SaveLayoutBody,
    response: Response,
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Persist the authenticated student's custom widget order, column, and visibility."""
    response.headers["Cache-Control"] = "no-store"
    return await widget_service.save_user_layout(
        session,
        user=user,
        items=[item.model_dump() for item in body.items],
    )


@router.post("/layout/reset")
async def post_reset_dashboard_layout(
    response: Response,
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Reset the authenticated student's dashboard layout back to role/system defaults."""
    response.headers["Cache-Control"] = "no-store"
    return await widget_service.reset_user_layout(session, user=user)


@admin_router.get("")
async def list_admin_widgets(
    response: Response,
    preview_role: str | None = Query(default=None, max_length=32),
    preview_plan: str | None = Query(default=None, max_length=32),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return full widget definitions, role overrides, available plans/capabilities, and optional role preview."""
    response.headers["Cache-Control"] = "no-store"
    return await widget_service.admin_list_widgets(
        session,
        preview_role=preview_role,
        preview_plan=preview_plan,
    )


@admin_router.put("/{widget_key}")
async def update_admin_widget(
    widget_key: str,
    body: UpdateWidgetBody,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Update a widget's visibility, pinning, default placement, role/plan gates, or per-role override."""
    response.headers["Cache-Control"] = "no-store"
    actor = await actor_for_request(request, session)
    actor_label = actor.label if hasattr(actor, "label") and actor.label else f"{actor.role}:{actor.user_id or 'legacy'}"
    updates = body.model_dump(exclude_unset=True)
    return await widget_service.admin_update_widget(
        session,
        widget_key=widget_key,
        actor_label=actor_label,
        updates=updates,
    )
