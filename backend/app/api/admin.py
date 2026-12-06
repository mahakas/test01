"""Admin API entrypoint: auth/session guard & domain sub-router registry (Phase 1 — T1.3).

Domain route groups live in dedicated modules (`admin_overview`, `admin_books`,
`admin_book_ops`, `admin_curriculum_import`, `admin_billing`, `admin_providers`,
`admin_security`, `admin_feedback`) and are mounted under `protected_router` with
zero HTTP route or contract changes.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip, constant_time_equal
from app.core.config import get_settings
from app.core.production_guard import is_production
from app.core.signing import derive_session_key
from app.db.session import async_session_factory, get_session
from app.models.auth import LegacyAdminSession, User
from app.services.admin_action_log import log_admin_action
from app.services.ingestion_service import STORAGE_DIR, UPLOAD_DIR  # noqa: F401
from app.services.rate_limiter import check_rate_limit
from app.services.retrieval_service import index_book  # noqa: F401
from app.services.security_audit import log_security_event

ADMIN_COOKIE_NAME = "iran_tutor_admin"
MAX_BOOK_UPLOAD_BYTES = 50 * 1024 * 1024
ADMIN_LOGIN_RATE_LIMIT = 10
ADMIN_LOGIN_RATE_WINDOW_SECONDS = 900
logger = logging.getLogger(__name__)


def _book_upload_limit_detail() -> str:
    mib = 1024 * 1024
    label = (
        f"{MAX_BOOK_UPLOAD_BYTES // mib} MiB"
        if MAX_BOOK_UPLOAD_BYTES % mib == 0
        else f"{MAX_BOOK_UPLOAD_BYTES} bytes"
    )
    return f"file exceeds the maximum allowed size of {label}"


def _admin_signing_key() -> bytes:
    # Derived from AUTH_SECRET / SECRET_KEY only. Never from the LLM key or admin password.
    return derive_session_key("iran-tutor-admin-v3")


def create_admin_session_token(*, ttl_seconds: int | None = None) -> str:
    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.admin_session_ttl_seconds
    expires_at = int(time.time()) + ttl
    nonce = secrets.token_hex(16)
    payload = f"{expires_at}.{nonce}"
    signature = hmac.new(_admin_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_admin_session_token(token: str | None) -> bool:
    if not token or token.count(".") != 2:
        return False
    expires_raw, nonce, signature = token.split(".", 2)
    if not (expires_raw.isascii() and expires_raw.isdigit()) or not nonce or not signature:
        return False
    if int(expires_raw) <= int(time.time()):
        return False
    expected = hmac.new(
        _admin_signing_key(),
        f"{expires_raw}.{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return constant_time_equal(signature, expected)


def _admin_token_candidates(request: Request) -> tuple[str, ...]:
    candidates = [request.headers.get("x-admin-token", "").strip()]
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        candidates.append(auth_header[7:].strip())
    candidates.append(request.cookies.get(ADMIN_COOKIE_NAME, "").strip())
    return tuple(dict.fromkeys(token for token in candidates if token))


async def _legacy_admin_token_is_active(token: str, session: AsyncSession | None) -> bool:
    if session is None or not verify_admin_session_token(token):
        return False
    _expires_raw, nonce, _signature = token.split(".", 2)
    row = await session.get(LegacyAdminSession, nonce)
    if row is None or row.revoked_at is not None:
        return False
    expires_at = row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > datetime.now(timezone.utc)


async def _is_admin_authenticated(request: Request, session: AsyncSession | None = None) -> bool:
    settings = get_settings()
    # The shared-password login and its derived tokens are local-development only.
    # RBAC user sessions are resolved independently by require_admin below.
    if is_production(settings):
        return False
    if not settings.admin_username or not settings.admin_password:
        return False

    for token in _admin_token_candidates(request):
        if await _legacy_admin_token_is_active(token, session):
            return True

    header_user = request.headers.get("x-admin-username")
    header_pw = request.headers.get("x-admin-password")
    if (
        header_user
        and header_pw
        and constant_time_equal(header_user, settings.admin_username)
        and constant_time_equal(header_pw, settings.admin_password)
    ):
        return True

    return False


async def _resolve_rbac_admin(request: Request, session: AsyncSession):
    """Return the user behind an admin-role session token, or `None`.

    Both `admin` and `super_admin` user sessions may enter the admin API; finer
    least-privilege checks happen in the user-management service.
    """
    from app.services.permissions import is_admin_role
    from app.services.rbac import get_optional_user

    try:
        user = await get_optional_user(request, session)
    except Exception:  # noqa: BLE001 - only local development retains the legacy fallback
        logger.exception("admin.auth.rbac_lookup_failed")
        return None
    if user is None or not user.is_active:
        return None
    if getattr(user, "deleted_at", None) is not None:
        return None
    if not is_admin_role(user.role):
        return None
    return user


async def require_admin(
    request: Request, session: AsyncSession = Depends(get_session)
) -> None:
    """Guard every `/api/v1/admin/*` route (Phase 1, Rule 2).

    A real user session whose role is `admin` or `super_admin` is accepted in every
    environment. The legacy shared-password session is accepted only outside production.
    Unauthenticated -> 401, authenticated but not an admin -> 403.
    """
    # A real user session wins over the shared legacy console session: the person is
    # known, so least-privilege rules and audit entries use their actual role.
    user = await _resolve_rbac_admin(request, session)
    if user is None and await _is_admin_authenticated(request, session):
        request.state.admin_identity = {"kind": "admin_session", "user_id": None, "role": "admin"}
        return

    if user is not None:
        from app.services.permissions import normalize_role

        request.state.admin_identity = {
            "kind": "user_session",
            "user_id": user.id,
            "role": normalize_role(user.role),
        }
        request.state.current_user = user
        return

    from app.services.permissions import normalize_role
    from app.services.rbac import get_optional_user

    try:
        candidate = await get_optional_user(request, session)
    except Exception:  # noqa: BLE001
        candidate = None

    logger.warning(
        "Admin auth failed for %s; header_keys=%s has_cookie=%s role=%s",
        request.url.path,
        sorted(k for k in request.headers.keys() if k in {"authorization", "x-admin-token", "cookie"}),
        ADMIN_COOKIE_NAME in request.cookies,
        normalize_role(candidate.role) if candidate is not None else None,
    )
    if candidate is not None:
        raise HTTPException(
            status_code=403,
            detail="این بخش فقط برای مدیران سامانه در دسترس است.",
        )
    raise HTTPException(status_code=401, detail="احراز هویت مدیر لازم است.")


router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
protected_router = APIRouter(dependencies=[Depends(require_admin)])




class AdminLoginBody(BaseModel):
    username: str
    password: str


@router.get("/auth/session")
async def get_admin_session(
    request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    settings = get_settings()
    rbac_user = await _resolve_rbac_admin(request, session)
    legacy_login_enabled = (
        not is_production(settings) and bool(settings.admin_username and settings.admin_password)
    )
    legacy_authed = legacy_login_enabled and await _is_admin_authenticated(request, session)
    return {
        "authenticated": rbac_user is not None or legacy_authed,
        "username": settings.admin_username if legacy_authed else None,
        "auth_method": "rbac" if rbac_user is not None else "shared_password" if legacy_authed else None,
        "legacy_login_enabled": legacy_login_enabled,
    }


@router.post("/auth/login")
async def admin_login(
    body: AdminLoginBody, request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    settings = get_settings()
    if is_production(settings):
        raise HTTPException(
            status_code=404,
            detail="ورود با رمز مشترک در محیط production غیرفعال است؛ از نشست کاربری دارای نقش مدیر استفاده کنید.",
        )
    if not settings.admin_username or not settings.admin_password:
        raise HTTPException(
            status_code=404,
            detail="ورود مشترک مدیر غیرفعال است؛ فقط برای توسعهٔ محلی یک ADMIN_PASSWORD یکتای قوی تنظیم کنید.",
        )
    decision = await check_rate_limit(
        identity=f"admin_login:{client_ip(request)}",
        bucket="admin_login",
        limit=ADMIN_LOGIN_RATE_LIMIT,
        window_seconds=ADMIN_LOGIN_RATE_WINDOW_SECONDS,
        fail_closed=True,
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail="تعداد تلاش‌های ورود بیش از حد مجاز است. کمی بعد دوباره تلاش کنید.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )
    valid_user = bool(settings.admin_username) and constant_time_equal(
        body.username.strip(), settings.admin_username
    )
    valid_pass = bool(settings.admin_password) and constant_time_equal(
        body.password, settings.admin_password
    )
    if not (valid_user and valid_pass):
        # Audit only the attempted username (never the password) plus a safe failure
        # code, so brute force shows up in GET /api/v1/admin/users/audit.
        await log_security_event(
            session,
            request,
            event="admin.login_failed",
            target=body.username.strip()[:64],
            result="failure",
            detail="invalid_credentials",
        )
        raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور مدیر نادرست است.")
    token = create_admin_session_token()
    expires_raw, nonce, _signature = token.split(".", 2)
    now = datetime.now(timezone.utc)
    session.add(
        LegacyAdminSession(
            nonce=nonce,
            expires_at=datetime.fromtimestamp(int(expires_raw), tz=timezone.utc),
        )
    )
    await session.execute(delete(LegacyAdminSession).where(LegacyAdminSession.expires_at <= now))
    await session.commit()
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        max_age=settings.admin_session_ttl_seconds,
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
        path="/",
    )
    await log_security_event(session, request, event="admin.login", target=settings.admin_username)
    return {
        "authenticated": True,
        "token": token,
        "username": settings.admin_username,
    }


@router.post("/auth/logout")
async def admin_logout(
    request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> dict[str, bool]:
    for token in _admin_token_candidates(request):
        if not verify_admin_session_token(token):
            continue
        _expires_raw, nonce, _signature = token.split(".", 2)
        legacy_session = await session.get(LegacyAdminSession, nonce)
        if legacy_session is not None and legacy_session.revoked_at is None:
            legacy_session.revoked_at = datetime.now(timezone.utc)
            await session.commit()
            break
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    response.delete_cookie(
        key=ADMIN_COOKIE_NAME,
        path="/",
        samesite="none" if is_https else "lax",
        secure=is_https,
    )
    await log_security_event(session, request, event="admin.logout", result="success")
    return {"authenticated": False}


@protected_router.post("/auth/revoke-legacy-sessions")
async def revoke_legacy_admin_sessions(
    request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> dict[str, int]:
    """Revoke every active local shared-password token; RBAC user sessions are untouched."""
    now = datetime.now(timezone.utc)
    result = await session.execute(
        update(LegacyAdminSession)
        .where(
            LegacyAdminSession.revoked_at.is_(None),
            LegacyAdminSession.expires_at > now,
        )
        .values(revoked_at=now)
    )
    await session.commit()
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    response.delete_cookie(
        key=ADMIN_COOKIE_NAME,
        path="/",
        samesite="none" if is_https else "lax",
        secure=is_https,
    )
    revoked_count = max(0, int(result.rowcount or 0))
    await log_security_event(
        session,
        request,
        event="admin.legacy_sessions_revoked",
        result="success",
        detail=f"count={revoked_count}",
    )
    return {"revoked_count": revoked_count}


# Mount domain sub-routers under the shared `require_admin` guard (preserving 100% of paths).
from app.api.admin_billing import router as _billing_router  # noqa: E402
from app.api.admin_book_ops import router as _book_ops_router  # noqa: E402
from app.api.admin_books import (  # noqa: E402, F401
    _book_curriculum_scope_rows,
    _branch_wide_applicability_codes,
    _run_ingest_background,
    router as _books_router,
)
from app.api.admin_curriculum_import import (  # noqa: E402, F401
    _prerequisite_scope_is_compatible,
    _validate_objective_unit_reuse,
    router as _curriculum_import_router,
)
from app.api.admin_feedback import router as _feedback_router  # noqa: E402
from app.api.admin_overview import router as _overview_router  # noqa: E402
from app.api.admin_providers import router as _providers_router  # noqa: E402
from app.api.admin_security import router as _security_router  # noqa: E402

for _sub in (
    _curriculum_import_router,
    _books_router,
    _billing_router,
    _overview_router,
    _book_ops_router,
    _security_router,
    _providers_router,
    _feedback_router,
):
    protected_router.include_router(_sub)

router.include_router(protected_router)
