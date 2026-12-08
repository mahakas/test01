"""Admin AI provider vault, model routing, Physics-3 staging & quota routes (Phase 1 — T1.3)."""

from __future__ import annotations

from app.api.rbac_deps import require_roles
from app.db.session import get_session
from app.models.auth import User
from app.models.governance import AiProvider, FeatureModelRoute
from app.services.admin_action_log import log_admin_action
from app.services.ai_provider_service import PROVIDER_CAPABILITIES, PROVIDER_TYPES
from app.services.auth_billing_service import get_or_init_billing_settings
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal
from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

# ---------------------------------------------------------------------------
# PHASE 1 — AI Provider Vault, Model Routing, Quotas, Observability & RBAC
# ---------------------------------------------------------------------------

FEATURE_ROUTE_LABELS: dict[str, str] = {
    "chat": "گفت‌وگوی معلم",
    "solve": "حل تمرین",
    "quiz": "طراحی آزمون",
    "vision_ocr": "خواندن تصویر دانش‌آموز",
    "stt": "تبدیل گفتار به متن",
    "embedding": "بردارسازی (RAG)",
    "flashcards": "فلش‌کارت",
    "ingest_ocr": "پردازش کتاب (OCR)",
    "memory": "حافظهٔ یادگیرنده (L2/L3)",
    "intent_router": "مسیریاب هوشمند حالت‌ها",
    "immersive_reader": "مطالعهٔ عمیق و خلاصه‌سازی صفحه",
    "deep_solve": "حل تشریحی عمیق (Deep Solve)",
    "quiz_validator": "راستی‌آزمای سؤال آزمون",
    "learning_notebook": "ویرایشگر هوشمند دفترچه",
    "web_visualize": "نمودار و تصویرسازی آموزشی",
    "living_book": "کتابچهٔ زنده و شب امتحان",
    "audio_tts": "روخوانی صوتی (TTS)",
    "audio_podcast_script": "اسکریپت پادکست آموزشی",
    "audio_podcast_tts": "تولید صدای پادکست (TTS)",
    "rag_reranker": "رتبه‌بندی مجدد RAG (Reranker)",
    "answer_verifier": "راستی‌آزمای مستقل پاسخ (Answer Verifier)",
    "exam_grader": "تصحیح خودکار آزمون تشریحی (Exam Grader)",
}


class AiProviderCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    provider_type: Literal["openai", "anthropic", "gemini", "openai_compatible", "local"]
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    capabilities: list[str] = Field(default_factory=list)
    is_active: bool = True


class Physics3StageAskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=1200)
    top_k: int = Field(default=3, ge=1, le=5)


class AiProviderUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider_type: Literal["openai", "anthropic", "gemini", "openai_compatible", "local"] | None = None
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    capabilities: list[str] | None = None
    is_active: bool | None = None


class FallbackRouteProviderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: int = Field(gt=0)
    model_name: str | None = Field(default=None, max_length=255)


class FeatureRouteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feature_key: str = Field(min_length=1, max_length=64)
    provider_id: int = Field(gt=0)
    model_name: str = Field(min_length=1, max_length=255)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=200_000)
    fallback_chain: list[FallbackRouteProviderBody] | None = Field(default=None, max_length=8)
    # Backward-compatible single-fallback fields.
    fallback_provider_id: int | None = Field(default=None, gt=0)
    fallback_model_name: str | None = Field(default=None, max_length=255)
    is_active: bool = True


class QuotaPolicyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    daily_tokens: int | None = Field(default=None, ge=0)
    monthly_tokens: int | None = Field(default=None, ge=0)
    daily_requests: int | None = Field(default=None, ge=0)
    requests_per_minute: int | None = Field(default=None, ge=0)


class AdminUserRoleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "super_admin", "moderator", "teacher", "student", "guardian"] | None = None
    grade_level: int | None = Field(default=None, ge=1, le=12)
    major: str | None = Field(default=None, max_length=64)
    plan_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None





@router.get("/providers")
async def list_ai_providers(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    """List configured providers + live circuit-breaker snapshots. API keys stay masked."""
    from app.services.ai_provider_service import serialize_provider
    from app.services.circuit_breaker import snapshot_all_providers
    from app.services.media_capability_service import media_generation_readiness

    rows = (
        await session.scalars(select(AiProvider).order_by(AiProvider.id.asc()))
    ).all()
    cb_overview = await snapshot_all_providers([int(p.id) for p in rows])
    return {
        "providers": [serialize_provider(provider) for provider in rows],
        "circuit_breakers": cb_overview,
        "media_generation": media_generation_readiness(),
        "provider_types": list(PROVIDER_TYPES),
        "capabilities": list(PROVIDER_CAPABILITIES),
    }


@router.get("/providers/circuit-breakers")
async def list_provider_circuit_breakers(
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Inspect live AI Gateway circuit-breaker state for every configured provider."""
    from app.services.circuit_breaker import snapshot_all_providers

    rows = (
        await session.scalars(select(AiProvider).order_by(AiProvider.id.asc()))
    ).all()
    overview = await snapshot_all_providers([int(p.id) for p in rows])
    items = []
    for p in rows:
        snap = dict(overview["by_provider_id"].get(str(p.id), {}))
        snap["provider_id"] = p.id
        snap["provider_name"] = p.name
        snap["is_active"] = p.is_active
        items.append(snap)
    return {**overview, "items": items}


@router.post("/providers/{provider_id}/circuit-breaker/reset")
async def reset_provider_circuit_breaker(
    provider_id: int,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Manually close/reset an open or half-open provider circuit breaker."""
    from app.services.circuit_breaker import get_circuit_breaker, provider_breaker_key

    provider = await session.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="ارائه‌دهنده پیدا نشد.")
    snapshot = await get_circuit_breaker().reset(provider_breaker_key(provider_id))
    snapshot["provider_id"] = provider.id
    snapshot["provider_name"] = provider.name
    await log_admin_action(
        session,
        request,
        action="provider.circuit_breaker.reset",
        target=f"provider:{provider.id}",
        payload={"provider_name": provider.name, "state": snapshot["state"]},
    )
    return {"ok": True, "circuit_breaker": snapshot}


@router.get("/providers/local-bge-readiness")
def local_bge_readiness_status() -> dict[str, object]:
    """Check local BGE prerequisites without loading the model or contacting a provider.

    A readiness probe must describe failure states as data, never crash (500):
    transient FS/interpreter issues surface as ready=false with a reason.
    """
    try:
        from app.services.local_bge_readiness import inspect_local_bge_readiness

        return inspect_local_bge_readiness(_admin.get_settings())
    except Exception as exc:  # noqa: BLE001 - health endpoints degrade, not fail
        return {
            "ready": False,
            "checks": {
                "python_executable": False,
                "sentence_transformers": False,
                "cached_model": False,
                "expected_profile": False,
            },
            "issues": [f"readiness probe failed: {type(exc).__name__}"],
        }


@router.post("/providers")
async def create_ai_provider(
    body: AiProviderCreateBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    from app.services.ai_provider_service import (
        normalize_capabilities,
        serialize_provider,
        set_provider_api_key,
        validate_provider_type,
    )

    try:
        provider_type = validate_provider_type(body.provider_type)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if await session.scalar(select(AiProvider).where(AiProvider.name == body.name.strip())):
        raise HTTPException(status_code=409, detail="ارائه‌دهنده‌ای با این نام از قبل وجود دارد.")

    provider = AiProvider(
        name=body.name.strip(),
        provider_type=provider_type,
        base_url=(body.base_url or "").strip().rstrip("/") or None,
        capabilities=normalize_capabilities(body.capabilities),
        is_active=body.is_active,
    )
    set_provider_api_key(provider, body.api_key)
    session.add(provider)
    await session.commit()
    await session.refresh(provider)
    # Audit only non-secret metadata — the API key itself is never logged.
    await log_admin_action(
        session,
        request,
        action="provider.create",
        target=f"provider:{provider.id}",
        payload={"name": provider.name, "provider_type": provider.provider_type, "capabilities": provider.capabilities},
    )
    return {"provider": serialize_provider(provider)}


@router.put("/providers/{provider_id}")
async def update_ai_provider(
    provider_id: int,
    request: Request,
    body: AiProviderUpdateBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    from app.services.ai_provider_service import (
        normalize_capabilities,
        serialize_provider,
        set_provider_api_key,
    )

    provider = await session.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="ارائه‌دهنده پیدا نشد.")

    if body.name is not None and body.name.strip() != provider.name:
        clash = await session.scalar(select(AiProvider).where(AiProvider.name == body.name.strip()))
        if clash is not None:
            raise HTTPException(status_code=409, detail="ارائه‌دهنده‌ای با این نام از قبل وجود دارد.")
        provider.name = body.name.strip()
    if body.provider_type is not None:
        provider.provider_type = body.provider_type
    if "base_url" in body.model_fields_set:
        provider.base_url = (body.base_url or "").strip().rstrip("/") or None
    if body.capabilities is not None:
        provider.capabilities = normalize_capabilities(body.capabilities)
    if body.is_active is not None:
        provider.is_active = body.is_active
    if body.clear_api_key:
        provider.encrypted_api_key = None
    elif body.api_key is not None and body.api_key.strip():
        set_provider_api_key(provider, body.api_key)

    await session.commit()
    await session.refresh(provider)
    # Field names only — never the key material itself.
    await log_admin_action(
        session,
        request,
        action="provider.update",
        target=f"provider:{provider.id}",
        payload={"changed_fields": sorted(body.model_fields_set), "clear_api_key": bool(body.clear_api_key)},
    )
    return {"provider": serialize_provider(provider)}


@router.delete("/providers/{provider_id}")
async def delete_ai_provider(
    provider_id: int, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    provider = await session.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="ارائه‌دهنده پیدا نشد.")
    in_use = await session.scalar(
        select(func.count())
        .select_from(FeatureModelRoute)
        .where(
            or_(
                FeatureModelRoute.provider_id == provider_id,
                FeatureModelRoute.fallback_provider_id == provider_id,
            )
        )
    )
    if in_use:
        raise HTTPException(
            status_code=409,
            detail="این ارائه‌دهنده در مسیر مدل‌ها استفاده می‌شود؛ ابتدا مسیرها را تغییر دهید.",
        )
    await session.delete(provider)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="provider.delete",
        target=f"provider:{provider_id}",
        payload={"name": provider.name},
    )
    return {"deleted": True, "id": provider_id}


@router.post("/providers/{provider_id}/test")
async def test_ai_provider(
    provider_id: int,
    session: AsyncSession = Depends(get_session),
    run_prompt: bool = Query(default=True),
) -> dict[str, object]:
    """Live connectivity test for one stored provider (key decrypted server-side only)."""
    from datetime import datetime, timezone

    from app.services.ai_gateway import probe_provider

    provider = await session.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="ارائه‌دهنده پیدا نشد.")

    route = await session.scalar(
        select(FeatureModelRoute)
        .where(FeatureModelRoute.provider_id == provider_id, FeatureModelRoute.is_active.is_(True))
        .order_by(FeatureModelRoute.id.asc())
    )
    result = await probe_provider(
        provider, provider_model=route.model_name if route else None, run_prompt=run_prompt
    )
    provider.last_test_status = "ok" if result.get("ok") else "failed"
    provider.last_test_latency_ms = int(result.get("latency_ms") or 0)
    provider.last_test_at = datetime.now(timezone.utc)
    await session.commit()
    return result


@router.get("/providers/{provider_id}/models")
async def list_ai_provider_models(
    provider_id: int,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Fetch model IDs from a saved provider without sending a prompt or returning its key."""
    from app.core.crypto import decrypt_secret
    from app.services.ai_gateway import probe_endpoint

    provider = await session.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="ارائه‌دهنده پیدا نشد.")
    if not provider.base_url:
        raise HTTPException(status_code=422, detail="نشانی پایهٔ provider ثبت نشده است.")

    result = await probe_endpoint(
        base_url=provider.base_url,
        api_key=decrypt_secret(provider.encrypted_api_key),
        provider_type=provider.provider_type,
        run_prompt=False,
        include_models=True,
    )
    return {
        "ok": bool(result.get("ok")),
        "models": list(result.get("models") or []),
        "models_count": int(result.get("models_count") or 0),
        "error": result.get("error"),
    }


@router.post(
    "/staging/physics3/search",
    dependencies=[Depends(require_roles("super_admin"))],
)
async def search_physics3_staging(body: Physics3StageAskBody) -> dict[str, object]:
    """Search review-gated Physics 3 pages for a super-admin only; no DB import occurs."""
    from app.services.staging_rag_service import search_physics3_staging as search_stage

    results = await search_stage(body.query, top_k=body.top_k)
    return {
        "mode": "owner_only_staging",
        "book_status": "created",
        "review_status": "needs_review",
        "provider_called": False,
        "results": results,
    }


@router.post(
    "/staging/physics3/ask",
    dependencies=[Depends(require_roles("super_admin"))],
)
async def ask_physics3_staging(
    body: Physics3StageAskBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Ask the saved chat provider from short retrieved excerpts in owner-only staging."""
    from app.services.ai_gateway import CallContext, complete_text_via_gateway
    from app.services.ai_provider_service import resolve_feature_route_candidates
    from app.services.staging_rag_service import search_physics3_staging as search_stage

    routes = await resolve_feature_route_candidates(session, "chat")
    if not routes or not any(route.api_key for route in routes):
        raise HTTPException(
            status_code=409,
            detail="برای پاسخ‌گویی، ابتدا از پنل مدیر provider دارای کلید API و مسیر chat را ذخیره کنید.",
        )

    sources = await search_stage(body.query, top_k=min(body.top_k, 3))
    if not sources or float(sources[0].get("score") or 0) < 0.20:
        return {
            "mode": "owner_only_staging",
            "book_status": "created",
            "review_status": "needs_review",
            "provider_called": False,
            "answer": "در صفحات stage شده، گزیدهٔ مرتبط و کافی پیدا نشد؛ بنابراین provider فراخوانی نشد.",
            "citations": [],
            "sources": sources,
        }

    citations = [
        {
            "book_title": source["book_title"],
            "grade_number": 12,
            "chapter_number": source.get("chapter_number"),
            "chapter_title": source.get("chapter_title"),
            "pdf_page_index": source["pdf_page_index"],
            "printed_page_number": source.get("printed_page_number"),
            "citation": (
                f"فیزیک ۳ (staging)، صفحهٔ PDF {source['pdf_page_index']}"
                + (
                    f"، صفحهٔ چاپی {source['printed_page_number']}"
                    if source.get("printed_page_number") is not None
                    else ""
                )
            ),
            "score": source.get("score"),
        }
        for source in sources
    ]
    source_text = "\n\n".join(
        f"[{citation['citation']}]\n{source['excerpt']}"
        for citation, source in zip(citations, sources, strict=True)
    )
    messages = [
        {
            "role": "system",
            "content": (
                "فقط بر اساس گزیده‌های منبع زیر پاسخ بده. اگر پاسخ صریحاً در گزیده‌ها پشتیبانی نمی‌شود، "
                "کوتاه بگو در منبع ارائه‌شده پیدا نشد؛ از دانش بیرونی استفاده نکن. در پاسخ، ارجاع صفحه را "
                "با همان قالب داخل براکت بیاور. این یک آزمون داخلی روی دادهٔ بازبینی‌نشده است."
            ),
        },
        {
            "role": "user",
            "content": f"سؤال: {body.query}\n\nگزیده‌های بازیابی‌شده:\n{source_text}",
        },
    ]
    result = await complete_text_via_gateway(
        ctx=CallContext(
            feature_key="chat",
            textbook_strict=True,
            citations=citations,
            rag_hit_count=len(citations),
        ),
        messages=messages,
        session=session,
    )
    await session.commit()
    return {
        "mode": "owner_only_staging",
        "book_status": "created",
        "review_status": "needs_review",
        "provider_called": True,
        "provider_id": result.provider_id,
        "provider_name": result.provider_name,
        "model": result.model_name,
        "answer": result.content,
        "citations": citations,
        "sources": sources,
        "audit_id": result.audit_id,
    }


@router.get("/routes")
async def list_feature_routes(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    from app.services.ai_provider_service import serialize_route

    rows = (
        await session.scalars(select(FeatureModelRoute).order_by(FeatureModelRoute.feature_key.asc()))
    ).all()
    providers = (await session.scalars(select(AiProvider).order_by(AiProvider.id.asc()))).all()
    return {
        "routes": [serialize_route(route) for route in rows],
        "providers": [
            {"id": p.id, "name": p.name, "is_active": p.is_active, "capabilities": list(p.capabilities or [])}
            for p in providers
        ],
        "feature_keys": [
            {"key": key, "label_fa": label} for key, label in FEATURE_ROUTE_LABELS.items()
        ],
    }


@router.put("/routes")
async def upsert_feature_route(
    request: Request,
    body: FeatureRouteBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    from app.services.ai_provider_service import ROUTABLE_FEATURE_KEYS, serialize_route

    if body.feature_key not in ROUTABLE_FEATURE_KEYS:
        raise HTTPException(status_code=422, detail="کلید قابلیت انتخاب‌شده معتبر نیست.")
    primary = await session.get(AiProvider, body.provider_id)
    if primary is None or not primary.is_active:
        raise HTTPException(status_code=422, detail="ارائه‌دهندهٔ اصلی وجود ندارد یا غیرفعال است.")

    if body.fallback_chain is None:
        fallback_chain = (
            [FallbackRouteProviderBody(
                provider_id=body.fallback_provider_id,
                model_name=body.fallback_model_name,
            )]
            if body.fallback_provider_id is not None
            else []
        )
    else:
        fallback_chain = list(body.fallback_chain)

    fallback_ids = [item.provider_id for item in fallback_chain]
    if len(fallback_chain) > 8:
        raise HTTPException(status_code=422, detail="حداکثر ۸ ارائه‌دهندهٔ جایگزین قابل ثبت است.")
    if body.provider_id in fallback_ids or len(set(fallback_ids)) != len(fallback_ids):
        raise HTTPException(status_code=422, detail="ارائه‌دهنده‌های جایگزین باید یکتا و متفاوت از ارائه‌دهندهٔ اصلی باشند.")
    for fallback in fallback_chain:
        provider = await session.get(AiProvider, fallback.provider_id)
        if provider is None or not provider.is_active:
            raise HTTPException(
                status_code=422,
                detail=f"ارائه‌دهندهٔ جایگزین {fallback.provider_id} وجود ندارد یا غیرفعال است.",
            )

    route = await session.scalar(
        select(FeatureModelRoute).where(FeatureModelRoute.feature_key == body.feature_key)
    )
    if route is None:
        route = FeatureModelRoute(feature_key=body.feature_key)
        session.add(route)
    route.provider_id = body.provider_id
    route.model_name = body.model_name.strip()
    route.temperature = body.temperature
    route.max_tokens = body.max_tokens
    route.fallback_chain_json = [
        {
            "provider_id": item.provider_id,
            "model_name": (item.model_name or "").strip() or None,
        }
        for item in fallback_chain
    ]
    # Mirror the first fallback into legacy columns for older API clients.
    route.fallback_provider_id = fallback_chain[0].provider_id if fallback_chain else None
    route.fallback_model_name = (
        (fallback_chain[0].model_name or "").strip() or None
        if fallback_chain
        else None
    )
    route.is_active = body.is_active
    await session.commit()
    await session.refresh(route)
    await log_admin_action(
        session,
        request,
        action="route.set",
        target=f"route:{body.feature_key}",
        payload={
            "provider_id": body.provider_id,
            "model_name": body.model_name.strip(),
            "fallback_provider_ids": fallback_ids,
        },
    )
    return {"route": serialize_route(route)}


@router.delete("/routes/{feature_key}")
async def delete_feature_route(
    feature_key: str, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    route = await session.scalar(
        select(FeatureModelRoute).where(FeatureModelRoute.feature_key == feature_key)
    )
    if route is None:
        raise HTTPException(status_code=404, detail="مسیر مدل موردنظر پیدا نشد.")
    await session.delete(route)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="route.delete",
        target=f"route:{feature_key}",
        payload={"provider_id": route.provider_id},
    )
    return {"deleted": True, "feature_key": feature_key}


@router.get("/quotas")
async def get_quota_policy(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    from app.services.quota_service import (
        DEFAULT_QUOTA_POLICY,
        get_feature_overrides,
        get_quota_policy as read_policy,
    )

    policy = await read_policy(session)
    overrides = await get_feature_overrides(session)
    return {"policy": policy, "defaults": DEFAULT_QUOTA_POLICY, "feature_overrides": overrides}


@router.put("/quotas/features/{feature_key}")
async def set_feature_quota_override(
    feature_key: str,
    request: Request,
    body: QuotaPolicyBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Set per-capability limits. Omitted fields keep the global value (inherit)."""
    import re

    from app.services.quota_service import (
        FEATURE_KEY_PATTERN,
        PER_FEATURE_KEY,
        QUOTA_POLICY_KEY,
        get_feature_overrides,
    )

    if not re.fullmatch(FEATURE_KEY_PATTERN, feature_key):
        raise HTTPException(status_code=422, detail="کلید قابلیت معتبر نیست (حروف کوچک لاتین، عدد و _).")
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=422, detail="حداقل یک سقف برای این قابلیت وارد کنید.")

    billing = await get_or_init_billing_settings(session)
    config = dict(billing.system_config or {})
    quotas = dict(config.get(QUOTA_POLICY_KEY) or {})
    per_feature = dict(quotas.get(PER_FEATURE_KEY) or {})
    per_feature[feature_key] = {**(await get_feature_overrides(session)).get(feature_key, {}), **fields}
    quotas[PER_FEATURE_KEY] = per_feature
    config[QUOTA_POLICY_KEY] = quotas
    billing.system_config = config
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(billing, "system_config")
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="quota.feature.set",
        target=f"quota:{feature_key}",
        payload={"fields": sorted(fields), "override": per_feature[feature_key]},
    )
    return {"feature_key": feature_key, "override": per_feature[feature_key]}


@router.delete("/quotas/features/{feature_key}")
async def delete_feature_quota_override(
    feature_key: str, request: Request, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    from app.services.quota_service import PER_FEATURE_KEY, QUOTA_POLICY_KEY

    billing = await get_or_init_billing_settings(session)
    config = dict(billing.system_config or {})
    quotas = dict(config.get(QUOTA_POLICY_KEY) or {})
    per_feature = dict(quotas.get(PER_FEATURE_KEY) or {})
    if feature_key not in per_feature:
        raise HTTPException(status_code=404, detail="برای این قابلیت سقف اختصاصی ثبت نشده است.")
    per_feature.pop(feature_key)
    quotas[PER_FEATURE_KEY] = per_feature
    config[QUOTA_POLICY_KEY] = quotas
    billing.system_config = config
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(billing, "system_config")
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="quota.feature.delete",
        target=f"quota:{feature_key}",
        payload={},
    )
    return {"deleted": True, "feature_key": feature_key}


@router.put("/quotas")
async def update_quota_policy(
    request: Request, body: QuotaPolicyBody, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    """Persist a quota policy override in `billing_settings.system_config["quotas"]`."""
    from app.services.quota_service import DEFAULT_QUOTA_POLICY, QUOTA_POLICY_KEY

    billing = await get_or_init_billing_settings(session)
    config = dict(billing.system_config or {})
    current = dict(DEFAULT_QUOTA_POLICY)
    stored = config.get(QUOTA_POLICY_KEY)
    if isinstance(stored, dict):
        current.update({k: v for k, v in stored.items() if k in current and isinstance(v, int)})
    for key, value in body.model_dump(exclude_none=True).items():
        if key in current:
            current[key] = int(value)
    # Keep per-capability overrides: only the global keys are replaced here.
    previous = config.get(QUOTA_POLICY_KEY) if isinstance(config.get(QUOTA_POLICY_KEY), dict) else {}
    config[QUOTA_POLICY_KEY] = {**previous, **current}
    billing.system_config = config
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(billing, "system_config")
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="quota.policy.update",
        target="quota:global",
        payload={"policy": current},
    )
    return {"policy": current}


@router.get("/users/{user_id}/quota")
async def get_user_quota(
    user_id: str, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    from app.services.quota_service import get_quota_snapshot

    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="کاربر پیدا نشد.")
    snapshot = await get_quota_snapshot(session, user_id=user_id)
    await session.commit()
    return {"user_id": user_id, "quota": snapshot}


