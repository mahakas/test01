"""Parent / guardian portal foundation routes (`/api/v1/parent/*`, Phase 1 — T1.2).

Keeps guardian accounts cleanly separated from student-only learning endpoints and
never exposes another student's data before verified parent-student linking exists.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_guardian
from app.db.session import get_session
from app.models.auth import User
from app.services import rbac_matrix_service
from app.services.auth_billing_service import utc_iso

router = APIRouter(prefix="/api/v1/parent", tags=["parent"])


@router.get("/me")
async def get_parent_me(
    response: Response,
    current_user: User = Depends(require_guardian),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return the authenticated guardian's profile, permissions, and child-link status."""
    response.headers["Cache-Control"] = "no-store, private"
    perms = await rbac_matrix_service.get_role_permissions_for_role(session, current_user.role)
    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "first_name": current_user.first_name,
            "last_name": current_user.last_name,
            "phone_number": current_user.phone_number,
            "email": current_user.email,
            "role": current_user.role,
            "is_active": current_user.is_active,
            "created_at": utc_iso(current_user.created_at),
        },
        "permissions": sorted(perms),
        "linked_students": [],
        "linking": {
            "enabled": False,
            "status": "pending_milestone",
            "message_fa": (
                "حساب والد شما فعال است. اتصال تأییدشدهٔ دانش‌آموز (با کد دعوت و تأیید OTP) "
                "و گزارش پیشرفت هفتگی در مرحلهٔ اختصاصی پنل والدین فعال خواهد شد؛ "
                "تا آن زمان هیچ اطلاعاتی از سایر دانش‌آموزان نمایش داده نمی‌شود."
            ),
        },
    }
