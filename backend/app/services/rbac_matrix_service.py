"""Dynamic RBAC matrix service with short-TTL cache & audit logging (Phase 1 — T1.1).

The static hierarchy in ``app.services.permissions`` remains the immutable safety floor
(e.g. only ``super_admin`` may edit role permissions or mint ``super_admin`` accounts,
and ``super_admin``'s own locked permissions cannot be stripped).
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase5 import AdminActionLog
from app.models.rbac import Permission, Role, RolePermission
from app.services.permissions import AdminActor, ROLE_RANKS, normalize_role

_CACHE_TTL_SECONDS = 30.0
_cached_at: float = 0.0
_cached_matrix: dict[str, frozenset[str]] | None = None

SEED_ROLES: tuple[dict[str, Any], ...] = (
    {
        "code": "student",
        "title_fa": "دانش‌آموز",
        "description_fa": "کاربر اصلی یادگیرنده با دسترسی به ابزارهای آموزشی هم‌پایه.",
        "rank": ROLE_RANKS["student"],
        "is_system": True,
        "is_locked": False,
    },
    {
        "code": "guardian",
        "title_fa": "والد / ولی",
        "description_fa": "پورتال مستقل ولی با دسترسی به اطلاعات حساب و پنل والدین.",
        "rank": ROLE_RANKS["guardian"],
        "is_system": True,
        "is_locked": False,
    },
    {
        "code": "teacher",
        "title_fa": "معلم",
        "description_fa": "دسترسی پیش‌نمایش تمام پایه‌ها و ابزارهای آموزشی.",
        "rank": ROLE_RANKS["teacher"],
        "is_system": True,
        "is_locked": False,
    },
    {
        "code": "moderator",
        "title_fa": "ناظر",
        "description_fa": "دسترسی خواندنی به فهرست کاربران، نشست‌ها و گزارش‌های ممیزی.",
        "rank": ROLE_RANKS["moderator"],
        "is_system": True,
        "is_locked": False,
    },
    {
        "code": "admin",
        "title_fa": "مدیر",
        "description_fa": "مدیریت کاربران (هم‌رده یا پایین‌تر)، کاتالوگ آموزشی، کتاب‌ها و AI.",
        "rank": ROLE_RANKS["admin"],
        "is_system": True,
        "is_locked": False,
    },
    {
        "code": "super_admin",
        "title_fa": "مدیر ارشد",
        "description_fa": "دسترسی کامل و قفل‌شده؛ تنها نقش مجاز برای ویرایش ماتریس RBAC.",
        "rank": ROLE_RANKS["super_admin"],
        "is_system": True,
        "is_locked": True,
    },
)

SEED_PERMISSIONS: tuple[dict[str, Any], ...] = (
    {"key": "learning.tutor", "category": "learning", "title_fa": "گفتگو با معلم خصوصی AI", "description_fa": "استفاده از چت، حل مسئله و جریان SSE.", "sort_order": 1},
    {"key": "learning.flashcards", "category": "learning", "title_fa": "فلش‌کارت و مرور فاصله‌دار", "description_fa": "ساخت، مرور و خروجی فلش‌کارت‌ها.", "sort_order": 2},
    {"key": "learning.exams", "category": "learning", "title_fa": "شرکت در آزمون‌ها", "description_fa": "ساخت و ثبت آزمون از کتب درسی.", "sort_order": 3},
    {"key": "learning.tools", "category": "learning", "title_fa": "ابزارهای مطالعه پیشرفته", "description_fa": "دفترچه یادگیری، کتاب زنده، حل عمیق و پادکست.", "sort_order": 4},
    {"key": "learning.preview_all_grades", "category": "learning", "title_fa": "پیش‌نمایش کتاب بدون قید پایه", "description_fa": "مشاهده کتب همه پایه‌ها برای معلم و تیم مدیریت.", "sort_order": 5},
    {"key": "parent.portal", "category": "parent", "title_fa": "دسترسی به پنل والدین", "description_fa": "ورود به فضای اختصاصی والد / ولی (/parent).", "sort_order": 6},
    {"key": "account.self", "category": "account", "title_fa": "مدیریت حساب شخصی", "description_fa": "پروفایل، تنظیمات، رمز عبور و نشست‌های خود.", "sort_order": 7},
    {"key": "admin.users.read", "category": "users", "title_fa": "مشاهده فهرست و پرونده کاربران", "description_fa": "دسترسی خواندنی به کاربران و نشست‌ها.", "sort_order": 8},
    {"key": "admin.users.manage", "category": "users", "title_fa": "ویرایش و مدیریت کاربران", "description_fa": "تغییر نقش/وضعیت/سهمیه کاربران هم‌رده یا پایین‌تر.", "sort_order": 9},
    {"key": "admin.audit.read", "category": "security", "title_fa": "مشاهده لاگ ممیزی و شفافیت AI", "description_fa": "خواندن admin_action_logs و ai_audit_logs.", "sort_order": 10},
    {"key": "admin.catalog.manage", "category": "content", "title_fa": "مدیریت کاتالوگ آموزشی ایران", "description_fa": "CRUD دوره‌ها، پایه‌ها، شاخه‌ها، رشته‌ها و کتاب‌ها.", "sort_order": 11},
    {"key": "admin.kb.manage", "category": "content", "title_fa": "آپلود، پردازش PDF و مدیریت KB", "description_fa": "اجرای صف اینجست، بازنمایه‌سازی و استخراج شکل‌ها.", "sort_order": 12},
    {"key": "admin.ai.manage", "category": "ai", "title_fa": "مدیریت ارائه‌دهندگان، مهارت‌ها و قابلیت‌ها", "description_fa": "پیکربندی کلیدهای AI، مسیریابی، Skills و Feature Flags.", "sort_order": 13},
    {"key": "admin.billing.manage", "category": "finance", "title_fa": "مدیریت بسته‌ها و صورتحساب", "description_fa": "ویرایش پلن‌ها، تعرفه‌ها و تنظیمات اشتراک.", "sort_order": 14},
    {"key": "admin.security.manage", "category": "security", "title_fa": "تنظیمات امنیتی و لغو نشست‌ها", "description_fa": "تنظیمات زمان اجرا و لغو نشست‌های legacy.", "sort_order": 15},
    {"key": "admin.rbac.manage", "category": "security", "title_fa": "ویرایش ماتریس نقش‌ها و مجوزها", "description_fa": "اختصاصی مدیر ارشد (super_admin) با تأیید رمز.", "sort_order": 16},
)

ALL_PERMISSION_KEYS: frozenset[str] = frozenset(p["key"] for p in SEED_PERMISSIONS)

DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "student": frozenset({
        "learning.tutor",
        "learning.flashcards",
        "learning.exams",
        "learning.tools",
        "account.self",
    }),
    "guardian": frozenset({
        "parent.portal",
        "account.self",
    }),
    "teacher": frozenset({
        "learning.tutor",
        "learning.flashcards",
        "learning.exams",
        "learning.tools",
        "learning.preview_all_grades",
        "account.self",
    }),
    "moderator": frozenset({
        "learning.tutor",
        "learning.preview_all_grades",
        "account.self",
        "admin.users.read",
        "admin.audit.read",
    }),
    "admin": frozenset(ALL_PERMISSION_KEYS - {"admin.rbac.manage"}),
    "super_admin": ALL_PERMISSION_KEYS,
}


def invalidate_rbac_cache() -> None:
    global _cached_at, _cached_matrix
    _cached_at = 0.0
    _cached_matrix = None


async def seed_rbac(session: AsyncSession) -> None:
    """Idempotently seed roles, permissions, and initial mappings without overwriting edits."""
    existing_roles = set((await session.scalars(select(Role.code))).all())
    newly_created_roles: set[str] = set()
    for spec in SEED_ROLES:
        if spec["code"] not in existing_roles:
            session.add(Role(**spec))
            newly_created_roles.add(spec["code"])

    existing_perms = set((await session.scalars(select(Permission.key))).all())
    for spec in SEED_PERMISSIONS:
        if spec["key"] not in existing_perms:
            session.add(Permission(**spec))

    await session.flush()

    # Seed defaults ONLY for newly inserted roles so admin customizations persist.
    for role_code in newly_created_roles:
        for perm_key in sorted(DEFAULT_ROLE_PERMISSIONS.get(role_code, frozenset())):
            session.add(
                RolePermission(
                    role_code=role_code,
                    permission_key=perm_key,
                    granted_by="system:seed",
                )
            )

    # super_admin is locked and must always hold every seeded permission.
    if "super_admin" not in newly_created_roles:
        existing_super = set(
            (
                await session.scalars(
                    select(RolePermission.permission_key).where(
                        RolePermission.role_code == "super_admin"
                    )
                )
            ).all()
        )
        for perm_key in sorted(ALL_PERMISSION_KEYS - existing_super):
            session.add(
                RolePermission(
                    role_code="super_admin",
                    permission_key=perm_key,
                    granted_by="system:seed",
                )
            )

    await session.flush()
    invalidate_rbac_cache()


async def _load_matrix_map(session: AsyncSession) -> dict[str, frozenset[str]]:
    global _cached_at, _cached_matrix
    now = time.monotonic()
    if _cached_matrix is not None and (now - _cached_at) < _CACHE_TTL_SECONDS:
        return _cached_matrix

    role_count = len((await session.scalars(select(Role.code))).all())
    if role_count == 0:
        return DEFAULT_ROLE_PERMISSIONS

    rows = (
        await session.execute(select(RolePermission.role_code, RolePermission.permission_key))
    ).all()
    buckets: dict[str, set[str]] = {spec["code"]: set() for spec in SEED_ROLES}
    for role_code, perm_key in rows:
        buckets.setdefault(role_code, set()).add(perm_key)
    buckets["super_admin"] = set(ALL_PERMISSION_KEYS) | buckets.get("super_admin", set())
    result = {k: frozenset(v) for k, v in buckets.items()}
    _cached_matrix = result
    _cached_at = now
    return result


async def has_permission(
    session: AsyncSession, role_code: str | None, permission_key: str
) -> bool:
    """Return True if ``role_code`` currently holds ``permission_key``."""
    role = normalize_role(role_code, default="student")
    if role == "super_admin":
        return True
    matrix = await _load_matrix_map(session)
    return permission_key in matrix.get(role, frozenset())


async def get_role_permissions_for_role(
    session: AsyncSession, role_code: str | None
) -> list[str]:
    role = normalize_role(role_code, default="student")
    matrix = await _load_matrix_map(session)
    return sorted(matrix.get(role, frozenset()))


async def get_rbac_matrix(session: AsyncSession, actor: AdminActor) -> dict[str, Any]:
    """Return full roles, permissions catalog, matrix map and caller edit capability."""
    roles = list((await session.scalars(select(Role).order_by(Role.rank.asc()))).all())
    if not roles:
        await seed_rbac(session)
        await session.commit()
        roles = list((await session.scalars(select(Role).order_by(Role.rank.asc()))).all())

    perms = list(
        (
            await session.scalars(
                select(Permission).order_by(Permission.sort_order.asc(), Permission.key.asc())
            )
        ).all()
    )
    rp_rows = (
        await session.execute(select(RolePermission.role_code, RolePermission.permission_key))
    ).all()
    matrix: dict[str, list[str]] = {r.code: [] for r in roles}
    for role_code, perm_key in rp_rows:
        matrix.setdefault(role_code, []).append(perm_key)
    for role_code in matrix:
        matrix[role_code] = sorted(matrix[role_code])

    return {
        "roles": [
            {
                "code": r.code,
                "title_fa": r.title_fa,
                "description_fa": r.description_fa,
                "rank": r.rank,
                "is_system": r.is_system,
                "is_locked": r.is_locked,
            }
            for r in roles
        ],
        "permissions": [
            {
                "key": p.key,
                "category": p.category,
                "title_fa": p.title_fa,
                "description_fa": p.description_fa,
                "sort_order": p.sort_order,
            }
            for p in perms
        ],
        "matrix": matrix,
        "actor": {
            "role": actor.role,
            "rank": actor.rank,
            "legacy": actor.legacy,
            "can_edit": actor.role == "super_admin" and not actor.legacy,
        },
    }


async def update_role_permissions(
    session: AsyncSession,
    *,
    actor: AdminActor,
    role_code: str,
    permission_keys: list[str],
) -> dict[str, Any]:
    """Replace the permission set for ``role_code`` (``super_admin`` only, audited)."""
    if actor.role != "super_admin" or actor.legacy:
        raise HTTPException(
            status_code=403,
            detail="فقط مدیر ارشد (super_admin) اجازهٔ ویرایش ماتریس مجوزهای نقش‌ها را دارد.",
        )

    existing_roles = (await session.scalars(select(Role.code))).all()
    if not existing_roles:
        await seed_rbac(session)

    normalized_code = role_code.strip().lower()
    role = await session.get(Role, normalized_code)
    if role is None:
        raise HTTPException(status_code=404, detail=f"نقش «{role_code}» یافت نشد.")
    if role.is_locked or role.code == "super_admin":
        raise HTTPException(
            status_code=409,
            detail="مجوزهای نقش «مدیر ارشد» برای حفظ امنیت سامانه قفل شده و قابل تغییر نیستند.",
        )

    valid_keys = set((await session.scalars(select(Permission.key))).all())
    requested = sorted({k.strip() for k in permission_keys if k and k.strip()})
    unknown = [k for k in requested if k not in valid_keys]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"مجوزهای ناشناخته: {', '.join(unknown)}",
        )
    if "admin.rbac.manage" in requested and role.code != "super_admin":
        raise HTTPException(
            status_code=422,
            detail="مجوز «admin.rbac.manage» منحصراً متعلق به مدیر ارشد است و قابل واگذاری نیست.",
        )

    before = sorted(
        (
            await session.scalars(
                select(RolePermission.permission_key).where(
                    RolePermission.role_code == role.code
                )
            )
        ).all()
    )
    added = sorted(set(requested) - set(before))
    removed = sorted(set(before) - set(requested))

    await session.execute(
        delete(RolePermission).where(RolePermission.role_code == role.code)
    )
    for perm_key in requested:
        session.add(
            RolePermission(
                role_code=role.code,
                permission_key=perm_key,
                granted_by=actor.label,
            )
        )

    session.add(
        AdminActionLog(
            actor=actor.label,
            action="rbac.permissions.update",
            target=f"role:{role.code}",
            payload_json={
                "role": role.code,
                "before": before,
                "after": requested,
                "added": added,
                "removed": removed,
            },
        )
    )
    await session.commit()
    invalidate_rbac_cache()
    return {
        "role": role.code,
        "permissions": requested,
        "added": added,
        "removed": removed,
    }
