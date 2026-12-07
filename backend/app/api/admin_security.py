"""Admin runtime system settings, integration connectivity tests & AI audit log routes (Phase 1 — T1.3)."""

from __future__ import annotations

import time

from app.core.config import get_base_settings
from app.core.runtime_config import (
    ALL_RUNTIME_FIELDS,
    RESET_SECTION_FIELDS,
    apply_runtime_patch,
    normalize_persisted_overrides,
    refresh_runtime_clients,
    serialize_admin_settings,
    set_runtime_overrides,
)
from app.db.session import get_session
from app.models.governance import AiAuditLog
from app.services.admin_action_log import log_admin_action
from app.services.auth_billing_service import get_or_init_billing_settings, normalize_iranian_phone
from app.services.sms_provider import get_sms_provider
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Literal
from urllib.parse import urlparse
from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

class AdminSettingsUpdateBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    config: dict[str, Any] | None = None
    clear_secrets: list[str] = Field(default_factory=list)
    clear_overrides: list[str] = Field(default_factory=list)


class AdminSettingsResetBody(BaseModel):
    section: Literal["all", "ai", "vector", "sms", "payment"] = "all"


class TestAiConnectionBody(BaseModel):
    llm_base_url: str | None = Field(default=None, max_length=512)
    llm_api_key: str | None = Field(default=None, max_length=512)
    test_model: str | None = Field(default=None, max_length=255)
    run_prompt: bool = False


class TestVectorBody(BaseModel):
    vector_backend: Literal["qdrant", "pgvector"] | None = None
    qdrant_url: str | None = Field(default=None, max_length=512)
    qdrant_collection: str | None = Field(default=None, max_length=128)


class TestSmsBody(BaseModel):
    sms_provider: Literal["demo", "kavenegar", "sms_ir", "webhook"] | None = None
    sms_api_key: str | None = Field(default=None, max_length=512)
    sms_sender: str | None = Field(default=None, max_length=128)
    sms_template: str | None = Field(default=None, max_length=128)
    sms_webhook_url: str | None = Field(default=None, max_length=512)
    test_phone: str | None = Field(default=None, max_length=24)


class TestStorageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storage_backend: Literal["local", "s3"] | None = None
    storage_local_root: str | None = Field(default=None, max_length=512)
    s3_endpoint_url: str | None = Field(default=None, max_length=512)
    s3_bucket: str | None = Field(default=None, max_length=128)
    s3_region: str | None = Field(default=None, max_length=64)
    s3_access_key_id: str | None = Field(default=None, max_length=256)
    s3_secret_access_key: str | None = Field(default=None, max_length=512)
    s3_key_prefix: str | None = Field(default=None, max_length=128)
    s3_force_path_style: bool | None = None


def _redact_secret(text: str, *secrets_to_hide: str | None) -> str:
    cleaned = text
    for sec in secrets_to_hide:
        if sec and len(sec) >= 4:
            cleaned = cleaned.replace(sec, "***")
    return cleaned[:280]


@router.get("/settings")
async def get_admin_system_settings(response: Response) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        persisted = normalize_persisted_overrides(getattr(billing, "system_config", {}))
        await session.commit()
    return serialize_admin_settings(get_base_settings(), _admin.get_settings(), persisted)


@router.put("/settings")
async def update_admin_system_settings(
    body: AdminSettingsUpdateBody,
    request: Request,
    response: Response,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    raw_patch: dict[str, Any] = {}
    if body.config is not None:
        raw_patch.update(body.config)
    if body.model_extra:
        for k, v in body.model_extra.items():
            if k in ALL_RUNTIME_FIELDS:
                raw_patch[k] = v
            else:
                raise HTTPException(status_code=422, detail=f"تنظیم ناشناخته: {k}")

    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        try:
            updated = apply_runtime_patch(
                getattr(billing, "system_config", {}),
                raw_patch,
                clear_secrets=body.clear_secrets,
                clear_overrides=body.clear_overrides,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        billing.system_config = updated
        await session.commit()

    set_runtime_overrides(updated)
    await refresh_runtime_clients()
    # Audit records which fields were changed — never their values, since
    # runtime settings may include secret material.
    async with _admin.async_session_factory() as audit_session:
        await log_admin_action(
            audit_session,
            request,
            action="settings.update",
            target="settings:runtime",
            payload={
                "changed_fields": sorted(raw_patch.keys()),
                "clear_secrets": bool(body.clear_secrets),
                "clear_overrides": bool(body.clear_overrides),
            },
        )
    return serialize_admin_settings(get_base_settings(), _admin.get_settings(), updated)


@router.post("/settings/reset")
async def reset_admin_system_settings(
    body: AdminSettingsResetBody,
    request: Request,
    response: Response,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    keys_to_remove = RESET_SECTION_FIELDS[body.section]
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        current = normalize_persisted_overrides(getattr(billing, "system_config", {}))
        if body.section == "all":
            next_config: dict[str, Any] = {}
        else:
            next_config = {k: v for k, v in current.items() if k not in keys_to_remove}
        billing.system_config = next_config
        await session.commit()

    set_runtime_overrides(next_config)
    await refresh_runtime_clients()
    async with _admin.async_session_factory() as audit_session:
        await log_admin_action(
            audit_session,
            request,
            action="settings.reset",
            target="settings:runtime",
            payload={"section": body.section, "cleared_fields": sorted(keys_to_remove)},
        )
    return serialize_admin_settings(get_base_settings(), _admin.get_settings(), next_config)


@router.post("/settings/test-ai")
async def test_ai_connection(body: TestAiConnectionBody) -> dict[str, object]:
    """Probe an OpenAI-compatible AI API (`/models` + optional tiny completion) safely.

    All outbound provider traffic lives in :mod:`app.services.ai_gateway`; this route
    only validates input and forwards to :func:`ai_gateway.probe_endpoint`, which also
    scrubs the API key from any upstream error text before it reaches the client.
    """
    from app.services.ai_gateway import probe_endpoint

    settings = _admin.get_settings()
    base_url = (body.llm_base_url or settings.llm_base_url or "").strip().rstrip("/")
    api_key = (body.llm_api_key or settings.llm_api_key or "").strip()
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=422, detail="آدرس پایه API هوش مصنوعی باید با http:// یا https:// شروع شود.")
    if not api_key:
        raise HTTPException(status_code=422, detail="کلید API برای تست اتصال وارد نشده است.")

    probe_model = (
        body.test_model or settings.tutor_model or settings.vision_model_primary or ""
    ).strip()

    probe = await probe_endpoint(
        base_url=base_url,
        api_key=api_key,
        model=probe_model if body.run_prompt else None,
        run_prompt=body.run_prompt,
    )

    prompt_test = probe.get("prompt_test")
    return {
        "ok": bool(probe.get("ok")) or bool(isinstance(prompt_test, dict) and prompt_test.get("ok")),
        "base_url": probe.get("base_url"),
        "status_code": probe.get("status_code"),
        "latency_ms": probe.get("latency_ms"),
        "models": list(probe.get("models") or []),
        "models_count": int(probe.get("models_count") or 0),
        "error": probe.get("error"),
        "prompt_test": prompt_test,
    }


@router.post("/settings/test-vector")
async def test_vector_connection(body: TestVectorBody) -> dict[str, object]:
    """Check the configured vector backend (pgvector extension or Qdrant collections).

    Qdrant transport lives in :func:`app.services.retrieval_service.probe_qdrant`.
    """
    from app.services.retrieval_service import probe_qdrant

    settings = _admin.get_settings()
    backend = body.vector_backend or settings.vector_backend
    started = time.perf_counter()

    if backend == "pgvector":
        is_sqlite = str(getattr(settings, "database_url", "")).startswith("sqlite")
        if is_sqlite:
            return {
                "ok": False,
                "backend": "pgvector",
                "latency_ms": max(1, int(round((time.perf_counter() - started) * 1000))),
                "detail": "پایگاه‌داده فعلی SQLite است؛ افزونه pgvector نیازمند PostgreSQL/Supabase است (در حالت Demo از جستجوی واژگانی استفاده می‌شود).",
            }
        try:
            async with _admin.async_session_factory() as session:
                ext_present = bool(
                    await session.scalar(
                        sql_text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                    )
                )
                table_exists = bool(
                    await session.scalar(
                        sql_text(
                            "SELECT 1 FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name = 'book_page_embeddings'"
                        )
                    )
                )
                vectors_count = 0
                if table_exists:
                    vectors_count = int(
                        await session.scalar(sql_text("SELECT COUNT(*) FROM public.book_page_embeddings"))
                        or 0
                    )
            return {
                "ok": ext_present,
                "backend": "pgvector",
                "latency_ms": max(1, int(round((time.perf_counter() - started) * 1000))),
                "detail": (
                    f"افزونه pgvector فعال است؛ تعداد {vectors_count} بردار صفحه ذخیره شده."
                    if ext_present
                    else "افزونه vector در PostgreSQL نصب یا فعال نشده است (CREATE EXTENSION vector)."
                ),
                "collection_info": {
                    "extension_enabled": ext_present,
                    "table_exists": table_exists,
                    "vectors_count": vectors_count,
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "backend": "pgvector",
                "latency_ms": max(1, int(round((time.perf_counter() - started) * 1000))),
                "detail": f"خطا در بررسی pgvector: {str(exc)[:220]}",
            }

    result = await probe_qdrant(body.qdrant_url, body.qdrant_collection)
    if result.pop("invalid_url", False):
        raise HTTPException(status_code=422, detail="آدرس Qdrant معتبر نیست.")
    return result


@router.post("/settings/test-sms")
async def test_sms_gateway(body: TestSmsBody) -> dict[str, object]:
    settings = _admin.get_settings()
    provider_name = body.sms_provider or settings.sms_provider
    api_key = body.sms_api_key if body.sms_api_key else settings.sms_api_key
    sender = body.sms_sender if body.sms_sender is not None else settings.sms_sender
    template = body.sms_template if body.sms_template is not None else settings.sms_template
    webhook_url = body.sms_webhook_url if body.sms_webhook_url is not None else settings.sms_webhook_url

    if provider_name in ("kavenegar", "sms_ir") and not api_key:
        return {
            "ok": False,
            "provider": provider_name,
            "detail": f"برای درگاه {provider_name} وارد کردن کلید API الزامی است.",
        }
    if provider_name == "sms_ir" and not template:
        return {
            "ok": False,
            "provider": provider_name,
            "detail": "برای درگاه sms.ir وارد کردن شناسه قالب (Template ID) الزامی است.",
        }
    if provider_name == "webhook" and not webhook_url:
        return {
            "ok": False,
            "provider": provider_name,
            "detail": "برای حالت Webhook وارد کردن آدرس Webhook URL الزامی است.",
        }

    if body.test_phone and body.test_phone.strip():
        try:
            phone = normalize_iranian_phone(body.test_phone)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        probe_settings = settings.model_copy(
            update={
                "sms_provider": provider_name,
                "sms_api_key": api_key,
                "sms_sender": sender,
                "sms_template": template,
                "sms_webhook_url": webhook_url,
            }
        )
        try:
            from app.services.sms_wallet_service import send_tracked_otp

            async with _admin.async_session_factory() as sms_session:
                delivery, _ = await send_tracked_otp(
                    sms_session,
                    phone_number=phone,
                    code="123456",
                    purpose="admin_probe",
                    settings=probe_settings,
                    provider=get_sms_provider(probe_settings),
                    commit=True,
                )
            return {
                "ok": True,
                "provider": delivery.provider,
                "detail": f"ارسال آزمایشی کد به {phone} از طریق {delivery.provider} با موفقیت انجام شد.",
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "provider": provider_name,
                "detail": f"خطا در ارسال آزمایشی پیامک: {_redact_secret(str(exc), api_key)}",
            }

    return {
        "ok": True,
        "provider": provider_name,
        "detail": (
            "حالت آزمایشی (Demo) فعال است؛ کد ورود مستقیماً در پاسخ نمایش داده می‌شود."
            if provider_name == "demo"
            else f"پیکربندی درگاه {provider_name} کامل است و آماده ارسال پیامک است."
        ),
    }


class TestClamAvBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clamav_host: str | None = Field(default=None, max_length=255)
    clamav_port: int | None = Field(default=None, ge=1, le=65535)
    clamav_socket_path: str | None = Field(default=None, max_length=512)
    clamav_timeout_seconds: float | None = Field(default=None, gt=0, le=60)


@router.get("/settings/infrastructure")
async def get_admin_infrastructure_status(response: Response) -> dict[str, object]:
    """Read-only non-secret summary of active object storage and upload security scanner."""
    from app.services.storage_backend import summarize_storage_config
    from app.services.upload_guard import summarize_clamav_config

    response.headers["Cache-Control"] = "no-store"
    settings = _admin.get_settings()
    return {
        "storage": summarize_storage_config(settings),
        "upload_scanner": summarize_clamav_config(settings),
    }


@router.post("/settings/test-clamav")
async def test_clamav_connection(body: TestClamAvBody | None = None) -> dict[str, object]:
    """Send a zPING probe to the configured (or candidate) ClamAV clamd daemon."""
    from app.services.upload_guard import ping_clamav

    settings = _admin.get_settings()
    payload = body or TestClamAvBody()
    updates: dict[str, Any] = {}
    for field in ("clamav_host", "clamav_port", "clamav_socket_path", "clamav_timeout_seconds"):
        val = getattr(payload, field)
        if val is not None:
            updates[field] = val
    probe_settings = settings.model_copy(update=updates) if updates else settings
    return await ping_clamav(probe_settings)


@router.post("/settings/test-storage")
async def test_storage_connection(body: TestStorageBody | None = None) -> dict[str, object]:
    """Verify reachability of the configured (or candidate) local/S3 storage backend."""
    from app.services.storage_backend import get_storage_backend

    settings = _admin.get_settings()
    payload = body or TestStorageBody()
    updates: dict[str, Any] = {}
    for field in (
        "storage_backend",
        "storage_local_root",
        "s3_endpoint_url",
        "s3_bucket",
        "s3_region",
        "s3_access_key_id",
        "s3_secret_access_key",
        "s3_key_prefix",
        "s3_force_path_style",
    ):
        val = getattr(payload, field)
        if val is not None:
            updates[field] = val
    probe_settings = settings.model_copy(update=updates) if updates else settings
    try:
        backend = get_storage_backend(probe_settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await backend.health_check()



class AuditFlagBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=255)



@router.get("/audit-logs")
async def list_audit_logs(
    session: AsyncSession = Depends(get_session),
    feature_key: str | None = Query(default=None, max_length=64),
    status: Literal["success", "error", "blocked", "flagged"] | None = Query(default=None),
    user_id: str | None = Query(default=None, max_length=36),
    flagged_only: bool = Query(default=False),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """Filterable glass-box audit trail (Rule 3)."""
    stmt = select(AiAuditLog)
    count_stmt = select(func.count()).select_from(AiAuditLog)
    conditions = []
    if feature_key:
        conditions.append(AiAuditLog.feature_key == feature_key)
    if status:
        conditions.append(AiAuditLog.status == status)
    if user_id:
        conditions.append(AiAuditLog.user_id == user_id)
    if flagged_only:
        conditions.append(AiAuditLog.status == "flagged")
    if date_from is not None:
        conditions.append(AiAuditLog.created_at >= date_from)
    if date_to is not None:
        conditions.append(AiAuditLog.created_at <= date_to)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (
        await session.scalars(
            stmt.order_by(AiAuditLog.created_at.desc()).limit(limit).offset(offset)
        )
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_audit_summary(row) for row in rows],
    }


@router.get("/audit-logs/summary")
async def audit_summary(
    session: AsyncSession = Depends(get_session),
    days: int = Query(default=7, ge=1, le=90),
) -> dict[str, object]:
    """Token & cost summary cards: totals, by day, by feature, by user."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        await session.execute(
            select(
                AiAuditLog.feature_key,
                AiAuditLog.user_id,
                AiAuditLog.tokens_in,
                AiAuditLog.tokens_out,
                AiAuditLog.estimated_cost_usd,
                AiAuditLog.status,
                AiAuditLog.created_at,
            ).where(AiAuditLog.created_at >= since)
        )
    ).all()

    totals = {
        "calls": len(rows),
        "tokens_in": 0,
        "tokens_out": 0,
        "estimated_cost_usd": 0.0,
        "errors": 0,
        "flagged": 0,
    }
    by_feature: dict[str, dict[str, float]] = {}
    by_day: dict[str, dict[str, float]] = {}
    by_user: dict[str, dict[str, float]] = {}
    for feature, user, tokens_in, tokens_out, cost, status, created in rows:
        totals["tokens_in"] += int(tokens_in or 0)
        totals["tokens_out"] += int(tokens_out or 0)
        totals["estimated_cost_usd"] = round(
            float(totals["estimated_cost_usd"]) + float(cost or 0), 6
        )
        if status == "error":
            totals["errors"] += 1
        if status == "flagged":
            totals["flagged"] += 1
        day = created.strftime("%Y-%m-%d") if created else "unknown"
        for bucket, key in ((by_feature, feature), (by_day, day), (by_user, user or "anonymous")):
            entry = bucket.setdefault(
                key, {"calls": 0, "tokens_in": 0, "tokens_out": 0, "estimated_cost_usd": 0.0}
            )
            entry["calls"] += 1
            entry["tokens_in"] += int(tokens_in or 0)
            entry["tokens_out"] += int(tokens_out or 0)
            entry["estimated_cost_usd"] = round(
                entry["estimated_cost_usd"] + float(cost or 0), 6
            )
    return {
        "days": days,
        "totals": totals,
        "by_feature": by_feature,
        "by_day": dict(sorted(by_day.items())),
        "by_user": by_user,
    }


@router.get("/audit-logs/{audit_id}")
async def get_audit_log(
    audit_id: str, session: AsyncSession = Depends(get_session)
) -> dict[str, object]:
    row = await session.get(AiAuditLog, audit_id)
    if row is None:
        raise HTTPException(status_code=404, detail="رکورد موردنظر پیدا نشد.")
    return {"item": _serialize_audit_detail(row)}


@router.post("/audit-logs/{audit_id}/flag")
async def flag_audit_log(
    audit_id: str,
    body: AuditFlagBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    row = await session.get(AiAuditLog, audit_id)
    if row is None:
        raise HTTPException(status_code=404, detail="رکورد موردنظر پیدا نشد.")
    identity = getattr(request.state, "admin_identity", None) or {}
    row.status = "flagged"
    row.flag_reason = (body.reason or "admin_review").strip()[:255]
    row.flagged_by = identity.get("user_id")
    await session.commit()
    return {"item": _serialize_audit_summary(row)}



# --- Student answer feedback: review queue -----------------------------------



def _serialize_audit_summary(row: AiAuditLog) -> dict[str, object]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "session_id": row.session_id,
        "feature_key": row.feature_key,
        "provider_id": row.provider_id,
        "model_name": row.model_name,
        "tokens_in": row.tokens_in,
        "tokens_out": row.tokens_out,
        "estimated_cost_usd": row.estimated_cost_usd,
        "latency_ms": row.latency_ms,
        "status": row.status,
        "rag_hit_count": row.rag_hit_count,
        "flag_reason": row.flag_reason,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "preview": (row.response_text or "")[:160],
    }


def _serialize_audit_detail(row: AiAuditLog) -> dict[str, object]:
    payload = _serialize_audit_summary(row)
    payload.update(
        {
            "request_messages_json": row.request_messages_json or [],
            "response_text": row.response_text,
            "rag_citations_json": row.rag_citations_json or [],
            "error_message": row.error_message,
            "skill_id": row.skill_id,
            "flagged_by": row.flagged_by,
        }
    )
    return payload

