"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.llm_client import close_llm_clients
from app.core.request_limits import MAX_REQUEST_BODY_BYTES, RequestBodyLimitMiddleware
from app.core.runtime_config import load_runtime_overrides_from_db
from app.db.seed import seed_database
from app.db.session import engine, get_session
from app.services.local_bge_embeddings import close_local_embedding_worker
from app.services.retrieval_service import close_qdrant


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app.core.config import get_settings
    from app.core.production_guard import enforce_production_settings

    enforce_production_settings(get_settings())  # raises in production with weak secrets
    _warn_insecure_admin_defaults()
    await seed_database()
    await load_runtime_overrides_from_db()
    # Runtime overrides are DB-backed and loaded after the first environment check;
    # validate the effective configuration again before the app starts serving.
    enforce_production_settings(get_settings())
    await _recover_stale_podcast_jobs()
    try:
        yield
    finally:
        await close_qdrant()
        await close_local_embedding_worker()
        await close_llm_clients()
        await engine.dispose()


async def _recover_stale_podcast_jobs() -> None:
    """Mark podcast jobs whose worker died (server restart) as recognizable failures.

    The standalone worker (`backend/scripts/podcast_worker.py`) can then pick up
    queued episodes; unfinished ones become retryable instead of hanging forever.
    """
    import logging

    from app.db.session import async_session_factory
    from app.services.podcast_service import recover_stale_episodes

    try:
        async with async_session_factory() as session:
            recovered = await recover_stale_episodes(session)
        if recovered:
            logging.getLogger("app.podcast").warning(
                "podcast.recovered_stale_jobs count=%s", recovered
            )
    except Exception:  # noqa: BLE001 - startup must never fail because of recovery
        logging.getLogger("app.podcast").exception("podcast.recovery_failed")


_INSECURE_ADMIN_PASSWORDS = {"", "123", "admin", "password", "change_me", "changeme"}


def _warn_insecure_admin_defaults() -> None:
    """Report whether optional local shared-password admin login is disabled or weak."""
    import logging

    from app.core.config import get_settings

    settings = get_settings()
    password = (settings.admin_password or "").strip().lower()
    if not password:
        logging.getLogger("app.security").info(
            "ADMIN_PASSWORD is unset; legacy shared-password admin login is disabled."
        )
    elif password in _INSECURE_ADMIN_PASSWORDS:
        logging.getLogger("app.security").warning(
            "ADMIN_PASSWORD is a known-weak value; set a strong unique value before any real use."
        )


app = FastAPI(title="Iran AI Tutor", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestBodyLimitMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)

# Pin the serving host(s) so a forged Host header cannot pass the CSRF same-origin
# comparison in csrf.py. The list is re-read per request (runtime-testable); the
# production guard refuses to start while ALLOWED_HOSTS is still a wildcard.
@app.middleware("http")
async def enforce_trusted_host(request, call_next):  # type: ignore[no-untyped-def]
    from fastapi.responses import JSONResponse

    allowed = [
        item.strip().lower()
        for item in str(get_settings().allowed_hosts or "*").split(",")
        if item.strip()
    ] or ["*"]
    if allowed != ["*"]:
        host = (request.headers.get("host") or "").lower()
        if host.startswith("["):  # IPv6: keep brackets like starlette's TrustedHostMiddleware
            host = host[: host.index("]") + 1] if "]" in host else host
        else:
            host = host.split(":")[0]
        def _matches(candidate: str, pattern: str) -> bool:
            if pattern.startswith("*."):
                return candidate == pattern[2:] or candidate.endswith("." + pattern[2:])
            return candidate == pattern
        if not any(_matches(host, pattern) for pattern in allowed):
            return JSONResponse(status_code=400, content={"detail": "Invalid host header"})
    return await call_next(request)


# Baseline security headers for every API response. The frontend sets the same headers
# in next.config.ts. Microphone is allowed for same-origin voice input only.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@app.middleware("http")
async def add_security_headers(request, call_next):  # type: ignore[no-untyped-def]
    response = await call_next(request)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


# Phase 14 (T14.4): request-latency metrics for GET /metrics (Prometheus text format).
@app.middleware("http")
async def record_request_metrics(request, call_next):  # type: ignore[no-untyped-def]
    from app.core.observability import metrics_middleware

    return await metrics_middleware(request, call_next)


@app.get("/metrics")
async def prometheus_metrics(request: Request) -> Response:  # type: ignore[no-untyped-def]
    """Prometheus text exposition of the in-process metrics (Phase 14 — T14.4).

    Guarded by ``METRICS_TOKEN`` (``X-Metrics-Token`` header). Without a configured
    token the endpoint is open outside production and returns 404 in production.
    """
    from app.core.config import get_settings
    from app.core.observability import metrics, metrics_access_allowed
    from app.core.production_guard import is_production

    settings = get_settings()
    provided = request.headers.get("x-metrics-token")
    if not metrics_access_allowed(
        getattr(settings, "metrics_token", None),
        provided,
        is_production=is_production(settings),
    ):
        if is_production(settings) and not (getattr(settings, "metrics_token", None) or "").strip():
            return Response(status_code=404, content="Not Found")
        return Response(status_code=401, content='{"detail":"invalid metrics token"}', media_type="application/json")
    return Response(content=metrics.format_prometheus(), media_type="text/plain; version=0.0.4; charset=utf-8")


@app.middleware("http")
async def csrf_protection(request, call_next):  # type: ignore[no-untyped-def]
    """Double-submit CSRF check for cookie-authenticated mutations (see app.core.csrf)."""
    from app.core.csrf import TOKEN_EXPOSING_PATHS, csrf_protection_middleware, ensure_csrf_cookie

    response = await csrf_protection_middleware(request, call_next)
    if request.method.upper() in {"GET", "HEAD"} and any(
        request.url.path.endswith(path) for path in TOKEN_EXPOSING_PATHS
    ):
        token = ensure_csrf_cookie(request, response)
        response.headers["X-CSRF-Token"] = token
    return response


@app.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok", "mode": "demo" if get_settings().demo_mode else "production"}


@app.get("/api/v1/system/status")
async def system_status(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    """Expose non-secret diagnostics useful for the local test harness."""
    await session.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "status": "ok",
        "mode": "demo" if settings.demo_mode else "production",
        "database": "sqlite" if settings.database_url.startswith("sqlite") else "postgresql",
        "vector_backend": settings.vector_backend,
        "vector_search": not settings.demo_mode,
        "external_models": not settings.demo_mode,
    }


from app.api.account import router as account_router  # noqa: E402
from app.api.academic_profile import router as academic_profile_router  # noqa: E402
from app.api.admin import router as admin_router  # noqa: E402
from app.api.admin_roles import router as admin_roles_router  # noqa: E402
from app.api.admin_users import router as admin_users_router  # noqa: E402
from app.api.admin_catalog import router as admin_catalog_router  # noqa: E402
from app.api.auth import router as auth_router  # noqa: E402
from app.api.capabilities import admin_router as capabilities_admin_router  # noqa: E402
from app.api.capabilities import router as capabilities_router  # noqa: E402
from app.api.curriculum import router as curriculum_router  # noqa: E402
from app.api.exams import router as exams_router  # noqa: E402
from app.api.flashcards import admin_router as flashcards_admin_router  # noqa: E402
from app.api.flashcards import router as flashcards_router  # noqa: E402
from app.api.phase4_admin import router as phase4_admin_router  # noqa: E402
from app.api.phase5 import router as phase5_router  # noqa: E402
from app.api.phase5_admin import router as phase5_admin_router  # noqa: E402
from app.api.phase6 import router as phase6_router  # noqa: E402
from app.api.phase6_admin import router as phase6_admin_router  # noqa: E402
from app.api.feedback import router as feedback_router  # noqa: E402
from app.api.kb import router as kb_router  # noqa: E402
from app.api.learning_analytics import router as learning_analytics_router  # noqa: E402
from app.api.learning_progress import router as learning_progress_router  # noqa: E402
from app.api.parent import router as parent_router  # noqa: E402
from app.api.plans import router as plans_router  # noqa: E402
from app.api.podcast import router as podcast_router  # noqa: E402
from app.api.podcast_admin import router as podcast_admin_router  # noqa: E402
from app.api.skills import router as skills_router  # noqa: E402
from app.api.tutor import router as tutor_router  # noqa: E402
from app.api.admin_agents import admin_router as agents_admin_router  # noqa: E402
from app.api.admin_agents import router as agents_router  # noqa: E402
from app.api.admin_rag import router as admin_rag_router  # noqa: E402
from app.api.admin_exams import router as admin_exams_router  # noqa: E402
from app.api.admin_classrooms import router as admin_classrooms_router  # noqa: E402
from app.api.admin_verification import router as admin_verification_router  # noqa: E402
from app.api.credits import admin_router as credits_admin_router  # noqa: E402
from app.api.credits import router as credits_router  # noqa: E402
from app.api.notifications import router as notifications_router  # noqa: E402
from app.api.admin_sms import router as admin_sms_router  # noqa: E402
from app.api.parent_school import router as parent_school_router  # noqa: E402
from app.api.admin_parent_school import router as admin_parent_school_router  # noqa: E402
from app.api.planner import router as planner_router  # noqa: E402
from app.api.teacher import router as teacher_router  # noqa: E402
from app.api.widgets import admin_router as widgets_admin_router  # noqa: E402
from app.api.widgets import router as widgets_router  # noqa: E402

app.include_router(account_router)
app.include_router(academic_profile_router)
app.include_router(admin_router)
app.include_router(admin_roles_router)
app.include_router(admin_users_router)
app.include_router(admin_catalog_router)
app.include_router(auth_router)
app.include_router(parent_router)
app.include_router(curriculum_router)
app.include_router(plans_router)
app.include_router(tutor_router)
app.include_router(exams_router)
app.include_router(feedback_router)
app.include_router(capabilities_router)
app.include_router(capabilities_admin_router)
app.include_router(skills_router)
app.include_router(kb_router)
app.include_router(learning_analytics_router)
app.include_router(learning_progress_router)
app.include_router(flashcards_router)
app.include_router(flashcards_admin_router)
app.include_router(phase4_admin_router)
app.include_router(phase5_router)
app.include_router(phase5_admin_router)
app.include_router(phase6_router)
app.include_router(phase6_admin_router)
app.include_router(podcast_router)
app.include_router(podcast_admin_router)
app.include_router(widgets_router)
app.include_router(widgets_admin_router)
app.include_router(agents_router)
app.include_router(agents_admin_router)
app.include_router(admin_rag_router)
app.include_router(credits_router)
app.include_router(credits_admin_router)
app.include_router(admin_verification_router)
app.include_router(admin_exams_router)
app.include_router(teacher_router)
app.include_router(admin_classrooms_router)
app.include_router(planner_router)
app.include_router(notifications_router)
app.include_router(admin_sms_router)
app.include_router(parent_school_router)
app.include_router(admin_parent_school_router)
