"""CSRF protection for cookie-authenticated mutations (double-submit token).

The session cookie is HttpOnly, so the browser cannot expose it to JavaScript. A second,
readable cookie holds a random token; every state-changing request must echo it in
`X-CSRF-Token`. An attacker's cross-site page can *send* cookies but cannot read the
token cookie (same-origin policy) nor set the custom header on a simple request, so
forged state changes fail.

Rules:

* `CSRF_ENFORCEMENT=off` disables the middleware (non-browser tooling only).
* `on` (default): reject state-changing requests whose `Origin`/`Referer` host does not
  match the serving host. Browsers always send one of these on a cross-site mutation,
  which is exactly the CSRF signature.
* `strict`: the same origin check **plus** the double-submit token for browser requests.
  Native clients and tests send no `Origin`, so they are unaffected (and not CSRF-able).
* Token-authenticated requests (`X-User-Token` / `Authorization: Bearer`, `X-Admin-Token`)
  are exempt: they are not sent automatically by browsers.
* Exempt paths: login/registration/OTP entry points (no session yet) and `/logout`.
"""

from __future__ import annotations

import hmac
import logging
import secrets
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.client_ip import constant_time_equal
from app.core.production_guard import is_production

logger = logging.getLogger(__name__)

CSRF_COOKIE_NAME = "iran_tutor_csrf"
CSRF_HEADER_NAME = "x-csrf-token"
ORIGIN_REJECTED_MESSAGE = "منبع درخواست معتبر نیست. صفحه را دوباره باز کنید."
# Shown only on local/demo deployments (never in production): behind the Next.js
# proxy or a forwarded port (Codespaces, remote dev) the browser Origin never
# matches the API Host, so the remedy is configuration — not reloading the page.
ORIGIN_REJECTED_DEV_HINT = (
    "نکتهٔ توسعه: اگر برنامه را از طریق پراکسی یا پورت forward‌شده (مثل Codespaces) باز کرده‌اید، "
    "متغیر CSRF_ALLOWED_ORIGINS را در backend/.env روی origin همین صفحه (مثل https://NAME-3000.app.github.dev) "
    "تنظیم کنید و بک‌اند را دوباره اجرا کنید."
)
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE", "PROPFIND"})
# Read-only convenience endpoints that publish the CSRF token to the client.
TOKEN_EXPOSING_PATHS: tuple[str, ...] = (
    "/api/v1/auth/me",
    "/api/v1/auth/csrf",
    "/api/v1/admin/auth/session",
)

# Paths that must work without a CSRF token (they establish (or tear down) the session).
EXEMPT_PATH_SUFFIXES: tuple[str, ...] = (
    "/api/v1/auth/request-otp",
    "/api/v1/auth/verify-otp",
    "/api/v1/auth/login",
    "/api/v1/auth/register/request-otp",
    "/api/v1/auth/register/verify-otp",
    "/api/v1/auth/register/complete",
    "/api/v1/auth/password/recover/request-otp",
    "/api/v1/auth/password/recover/verify-otp",
    "/api/v1/auth/password/recover/complete",
    "/api/v1/auth/logout",
    "/api/v1/admin/auth/login",
    "/api/v1/admin/auth/logout",
)

COOKIE_AUTH_MARKERS = (
    "iran_tutor_user",
    "iran_tutor_admin",
)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_cookie_kwargs(request: Request) -> dict[str, object]:
    https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
    )
    return {
        "httponly": False,  # must be readable by the same-origin client
        "samesite": "none" if https else "lax",
        "secure": https,
        "path": "/",
    }


def ensure_csrf_cookie(request: Request, response) -> str:
    """Return the request's CSRF token, minting and setting one when absent."""
    existing = request.cookies.get(CSRF_COOKIE_NAME)
    # A double-submit token is only meaningful next to a session cookie. Anonymous
    # visitors (and non-browser clients) get none, keeping sessions un-CSRF-able until
    # the browser actually holds a session.
    if not any(request.cookies.get(name) for name in COOKIE_AUTH_MARKERS):
        return ""
    token = existing if existing and len(existing) >= 24 else new_csrf_token()
    if token != existing:
        response.set_cookie(key=CSRF_COOKIE_NAME, value=token, **csrf_cookie_kwargs(request))
    return token


# Assistant/tutor JSON endpoints are called both by the browser and by native/CLI
# clients on the same deployment. They are exempt from the double-submit check when
# the request does not carry an `Origin` header (i.e. not a cross-site browser call);
# browser calls always send `Origin` and are therefore still protected.
NON_BROWSER_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/api/v1/tutor",
    "/api/v1/exams",
    "/api/v1/feedback",
    "/api/v1/flashcards",
    "/api/v1/phase5",
    "/api/v1/notebook",
    "/api/v1/living-book",
    "/api/v1/mastery",
    "/api/v1/mistakes",
    "/api/v1/deep-solve",
)


def _is_non_browser_api_call(request: Request) -> bool:
    if request.headers.get("origin") or request.headers.get("referer"):
        return False
    path = request.url.path
    return any(path.startswith(prefix) for prefix in NON_BROWSER_EXEMPT_PREFIXES)


def _uses_header_auth(request: Request) -> bool:
    if request.headers.get("x-user-token", "").strip():
        return True
    if request.headers.get("x-admin-token", "").strip():
        return True
    auth = request.headers.get("authorization", "")
    return auth.lower().startswith("bearer ") and bool(auth[7:].strip())


def _is_exempt(path: str) -> bool:
    return any(path.endswith(suffix) for suffix in EXEMPT_PATH_SUFFIXES)


async def csrf_protection_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    if request.method.upper() in SAFE_METHODS:
        return await call_next(request)

    settings = get_settings()
    mode = str(getattr(settings, "csrf_enforcement", "on")).strip().lower()
    if mode == "off":
        return await call_next(request)
    if _is_exempt(request.url.path) or _uses_header_auth(request):
        return await call_next(request)

    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    if origin and not _origin_is_allowed(origin, request):
        logger.warning(
            "csrf.origin_rejected path=%s method=%s origin=%s host=%s hint=when the API is "
            "behind a proxy or a forwarded port set CSRF_ALLOWED_ORIGINS to the public origin",
            request.url.path,
            request.method,
            origin,
            _request_host(request),
        )
        return _reject(origin_rejected_detail(get_settings()))

    # Browser requests carry Origin. In `strict` mode the double-submit token is also
    # required; non-browser clients (no Origin/Referer) are not CSRF-able.
    if mode == "strict" and origin:
        cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
        header_token = request.headers.get(CSRF_HEADER_NAME, "")
        if not cookie_token or not header_token or not constant_time_equal(cookie_token, header_token):
            logger.warning("csrf.token_rejected path=%s method=%s", request.url.path, request.method)
            return _reject("درخواست نامعتبر است (نشانهٔ امنیتی CSRF موجود نیست). صفحه را تازه کنید.")

    return await call_next(request)


def _canonical_origin(value: str) -> str | None:
    """Normalize a strict HTTP(S) origin, retaining non-default ports."""
    try:
        parsed = urlparse(value)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        port = parsed.port
    except ValueError:
        return None
    scheme, host = parsed.scheme.lower(), parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port is not None and not (scheme == "http" and port == 80) and not (scheme == "https" and port == 443):
        host = f"{host}:{port}"
    return f"{scheme}://{host}"


def _origin_is_allowed(value: str, request: Request) -> bool:
    candidate = _canonical_origin(value)
    if candidate is None:
        return False
    configured = [item.strip() for item in str(getattr(get_settings(), "csrf_allowed_origins", "") or "").split(",") if item.strip()]
    if configured:
        return any(_canonical_origin(item) == candidate for item in configured)
    return candidate == _canonical_origin(f"{request.url.scheme}://{_request_host(request)}")


def _request_host(request: Request) -> str:
    """Use Host only; X-Forwarded-Host provenance is not guaranteed here.

    Configure CSRF_ALLOWED_ORIGINS explicitly when the public origin differs.
    """
    host = request.headers.get("host") or (request.url.hostname or "")
    return host.lower()


def origin_rejected_detail(settings: object) -> str:
    """Student-facing text for a rejected Origin; local/demo deployments add a config hint."""
    if is_production(settings):
        return ORIGIN_REJECTED_MESSAGE
    return f"{ORIGIN_REJECTED_MESSAGE} {ORIGIN_REJECTED_DEV_HINT}"


def _reject(detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": detail, "code": "csrf_failed"},
        headers={"Cache-Control": "no-store"},
    )


def hmac_tokens_equal(a: str, b: str) -> bool:
    try:
        return hmac.compare_digest(a, b)
    except TypeError:
        return False
