"""Dynamic RBAC matrix admin routes (`/api/v1/admin/roles/*`, Phase 1 — T1.1)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin import require_admin
from app.db.session import get_session
from app.services import rbac_matrix_service
from app.services.admin_user_service import actor_for_request, require_reauth

router = APIRouter(
    prefix="/api/v1/admin/roles",
    tags=["admin-roles"],
    dependencies=[Depends(require_admin)],
)


class UpdateRolePermissionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permissions: list[str] = Field(default_factory=list)


@router.get("/matrix")
async def get_role_permissions_matrix(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return seeded roles, permission catalog, active grants, and caller edit status."""
    actor = await actor_for_request(request, session)
    return await rbac_matrix_service.get_rbac_matrix(session, actor)


@router.put("/{role_code}/permissions")
async def put_role_permissions(
    role_code: str,
    body: UpdateRolePermissionsBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
    reauth_password: str | None = Header(default=None, alias="X-Reauth-Password"),
) -> dict[str, Any]:
    """Update granted permissions for a role (`super_admin` + fresh reauth required)."""
    actor = await actor_for_request(request, session)
    # Fail closed on non-super_admin before spending reauth rate-limit budget.
    if actor.role != "super_admin" or actor.legacy:
        return await rbac_matrix_service.update_role_permissions(
            session,
            actor=actor,
            role_code=role_code,
            permission_keys=body.permissions,
        )
    await require_reauth(
        request,
        session,
        actor=actor,
        password=reauth_password,
        action="rbac.permissions.update",
    )
    return await rbac_matrix_service.update_role_permissions(
        session,
        actor=actor,
        role_code=role_code,
        permission_keys=body.permissions,
    )
