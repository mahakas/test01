"""Admin SMS Wallet & 4-tier subscription plan management console API (Phase 11 — T11.1–T11.2)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api import admin as _admin
from app.core.config import get_settings
from app.models.auth import User
from app.models.sms_wallet import SmsDeliveryLog, SmsLedger, SmsTariffRule, SmsWallet
from app.services.admin_action_log import log_admin_action
from app.services.auth_billing_service import (
    LEGACY_TO_CANONICAL_PLAN,
    OFFICIAL_PLAN_CODES,
    get_or_init_plans,
    normalize_iranian_phone,
    serialize_plan,
)
from app.services.sms_wallet_service import (
    ALL_SMS_CATEGORIES,
    InsufficientSmsBalanceError,
    build_sms_overview,
    credit_sms_wallet,
    ensure_sms_defaults,
    migrate_legacy_plan_users,
    reconcile_sms_wallet,
    send_tracked_otp,
    send_tracked_sms,
    serialize_sms_delivery,
    serialize_sms_ledger,
    serialize_sms_tariff,
    serialize_sms_wallet,
    transfer_sms_units,
    upsert_sms_tariff,
)

router = APIRouter(
    prefix="/api/v1/admin/sms",
    tags=["admin-sms"],
    dependencies=[Depends(_admin.require_admin)],
)


class SmsWalletTopupBody(BaseModel):
    wallet_id: int = Field(ge=1)
    delta_units: int = Field(ge=-10_000_000, le=10_000_000)
    delta_toman: int = Field(default=0, ge=-1_000_000_000, le=1_000_000_000)
    entry_type: str = Field(default="topup", pattern="^(topup|admin_grant|admin_debit)$")
    description: str = Field(default="شارژ مدیریتی کیف‌پول پیامک", max_length=255)
    idempotency_key: str | None = Field(default=None, max_length=160)


class SmsWalletThresholdBody(BaseModel):
    low_balance_threshold_units: int | None = Field(default=None, ge=0, le=10_000_000)
    critical_reserve_units: int | None = Field(default=None, ge=0, le=10_000_000)
    is_active: bool | None = None
    title_fa: str | None = Field(default=None, min_length=1, max_length=120)


class SmsWalletTransferBody(BaseModel):
    source_wallet_id: int = Field(ge=1)
    target_wallet_id: int = Field(ge=1)
    units: int = Field(ge=1, le=10_000_000)
    unit_value_toman: int = Field(default=250, ge=0, le=100_000)
    note: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, max_length=160)


class SmsTariffUpsertBody(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    category: str = Field(min_length=1, max_length=24)
    cost_per_segment_toman: int = Field(ge=0, le=100_000)
    max_chars_fa_single: int = Field(default=70, ge=10, le=500)
    max_chars_fa_multi: int = Field(default=67, ge=10, le=500)
    max_chars_en_single: int = Field(default=160, ge=20, le=1000)
    max_chars_en_multi: int = Field(default=153, ge=20, le=1000)
    is_active: bool = True
    note: str | None = Field(default=None, max_length=255)


class SmsTestSendBody(BaseModel):
    phone_number: str = Field(min_length=10, max_length=24)
    category: str = Field(default="notification", max_length=24)
    message: str = Field(default="پیامک آزمایشی درسیار برای بررسی کیف‌پول مستقل پیامک.", min_length=1, max_length=400)


class LegacyPlanMigrateBody(BaseModel):
    dry_run: bool = True
    include_trial_to_gift: bool = False


@router.get("/overview")
async def get_admin_sms_overview() -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        data = await build_sms_overview(session)
        await session.commit()
        return data


@router.get("/wallets")
async def list_admin_sms_wallets(
    owner_type: str | None = Query(default=None, pattern="^(platform|user)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        stmt = select(SmsWallet)
        count_stmt = select(func.count(SmsWallet.id))
        if owner_type:
            stmt = stmt.where(SmsWallet.owner_type == owner_type)
            count_stmt = count_stmt.where(SmsWallet.owner_type == owner_type)
        total = int(await session.scalar(count_stmt) or 0)
        wallets = list(
            (
                await session.scalars(
                    stmt.order_by(SmsWallet.owner_type.asc(), SmsWallet.id.asc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        items = []
        for w in wallets:
            rec = await reconcile_sms_wallet(session, w.id)
            items.append(serialize_sms_wallet(w, reconciled=rec["reconciled"]))
        await session.commit()
        return {"total": total, "items": items}


@router.post("/wallets/topup")
async def admin_topup_sms_wallet(
    request: Request,
    body: SmsWalletTopupBody,
    actor: Any = Depends(_admin.require_admin),
) -> dict[str, Any]:
    actor_label = str(getattr(actor, "label", "admin") or "admin")
    idem = (body.idempotency_key or "").strip() or f"admin_sms:{uuid4()}"
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        try:
            ledger_row, created = await credit_sms_wallet(
                session,
                wallet_id=body.wallet_id,
                delta_units=body.delta_units,
                delta_toman=body.delta_toman,
                entry_type=body.entry_type,
                category="system",
                idempotency_key=idem,
                reference_type="admin_manual",
                reference_id=actor_label,
                description=body.description,
                actor=actor_label,
            )
        except InsufficientSmsBalanceError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        wallet = await session.get(SmsWallet, body.wallet_id)
        assert wallet is not None
        rec = await reconcile_sms_wallet(session, wallet.id)
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="sms.wallet.adjust",
            target=f"sms_wallet:{wallet.owner_type}:{wallet.owner_id}",
            payload={
                "wallet_id": wallet.id,
                "delta_units": body.delta_units,
                "delta_toman": body.delta_toman,
                "entry_type": body.entry_type,
                "idempotency_key": idem,
                "created": created,
            },
        )
        return {
            "created": created,
            "wallet": serialize_sms_wallet(wallet, reconciled=rec["reconciled"]),
            "entry": serialize_sms_ledger(ledger_row),
        }


@router.patch("/wallets/{wallet_id}/thresholds")
async def admin_update_sms_wallet_thresholds(
    wallet_id: int,
    request: Request,
    body: SmsWalletThresholdBody,
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        wallet = await session.get(SmsWallet, wallet_id)
        if wallet is None:
            raise HTTPException(status_code=404, detail="کیف‌پول پیامک یافت نشد.")
        fields = body.model_fields_set
        if "low_balance_threshold_units" in fields and body.low_balance_threshold_units is not None:
            wallet.low_balance_threshold_units = body.low_balance_threshold_units
        if "critical_reserve_units" in fields and body.critical_reserve_units is not None:
            wallet.critical_reserve_units = body.critical_reserve_units
        if "is_active" in fields and body.is_active is not None:
            wallet.is_active = body.is_active
        if "title_fa" in fields and body.title_fa is not None:
            wallet.title_fa = body.title_fa.strip()
        wallet.updated_at = datetime.now(timezone.utc)
        rec = await reconcile_sms_wallet(session, wallet.id)
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="sms.wallet.thresholds",
            target=f"sms_wallet:{wallet.owner_type}:{wallet.owner_id}",
            payload={
                "low_balance_threshold_units": wallet.low_balance_threshold_units,
                "critical_reserve_units": wallet.critical_reserve_units,
                "is_active": wallet.is_active,
            },
        )
        return {"wallet": serialize_sms_wallet(wallet, reconciled=rec["reconciled"])}


@router.post("/wallets/transfer")
async def admin_transfer_sms_units(
    request: Request,
    body: SmsWalletTransferBody,
    actor: Any = Depends(_admin.require_admin),
) -> dict[str, Any]:
    actor_label = str(getattr(actor, "label", "admin") or "admin")
    idem = (body.idempotency_key or "").strip() or f"sms_xfer:{uuid4()}"
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        try:
            result = await transfer_sms_units(
                session,
                source_wallet_id=body.source_wallet_id,
                target_wallet_id=body.target_wallet_id,
                units=body.units,
                unit_value_toman=body.unit_value_toman,
                idempotency_key=idem,
                actor=actor_label,
                note=body.note,
            )
        except InsufficientSmsBalanceError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="sms.wallet.transfer",
            target=f"sms_wallet:{body.source_wallet_id}->{body.target_wallet_id}",
            payload={"units": body.units, "unit_value_toman": body.unit_value_toman},
        )
        return result


@router.get("/ledger")
async def list_admin_sms_ledger(
    wallet_id: int | None = Query(default=None, ge=1),
    entry_type: str | None = Query(default=None, max_length=24),
    category: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        stmt = select(SmsLedger)
        count_stmt = select(func.count(SmsLedger.id))
        if wallet_id is not None:
            stmt = stmt.where(SmsLedger.wallet_id == wallet_id)
            count_stmt = count_stmt.where(SmsLedger.wallet_id == wallet_id)
        if entry_type:
            stmt = stmt.where(SmsLedger.entry_type == entry_type.strip())
            count_stmt = count_stmt.where(SmsLedger.entry_type == entry_type.strip())
        if category:
            stmt = stmt.where(SmsLedger.category == category.strip().lower())
            count_stmt = count_stmt.where(SmsLedger.category == category.strip().lower())
        total = int(await session.scalar(count_stmt) or 0)
        rows = list(
            (
                await session.scalars(
                    stmt.order_by(SmsLedger.created_at.desc(), SmsLedger.id.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        await session.commit()
        return {"total": total, "items": [serialize_sms_ledger(r) for r in rows]}


@router.get("/deliveries")
async def list_admin_sms_deliveries(
    category: str | None = Query(default=None, max_length=24),
    status: str | None = Query(default=None, max_length=24),
    provider: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        stmt = select(SmsDeliveryLog)
        count_stmt = select(func.count(SmsDeliveryLog.id))
        if category:
            stmt = stmt.where(SmsDeliveryLog.category == category.strip().lower())
            count_stmt = count_stmt.where(SmsDeliveryLog.category == category.strip().lower())
        if status:
            stmt = stmt.where(SmsDeliveryLog.status == status.strip().lower())
            count_stmt = count_stmt.where(SmsDeliveryLog.status == status.strip().lower())
        if provider:
            stmt = stmt.where(SmsDeliveryLog.provider == provider.strip().lower())
            count_stmt = count_stmt.where(SmsDeliveryLog.provider == provider.strip().lower())
        total = int(await session.scalar(count_stmt) or 0)
        rows = list(
            (
                await session.scalars(
                    stmt.order_by(SmsDeliveryLog.created_at.desc(), SmsDeliveryLog.id.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
        )
        await session.commit()
        return {"total": total, "items": [serialize_sms_delivery(r) for r in rows]}


@router.get("/tariffs")
async def list_admin_sms_tariffs() -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        rows = list(
            (
                await session.scalars(
                    select(SmsTariffRule).order_by(
                        SmsTariffRule.provider.asc(), SmsTariffRule.category.asc()
                    )
                )
            ).all()
        )
        await session.commit()
        return {
            "categories": list(ALL_SMS_CATEGORIES),
            "items": [serialize_sms_tariff(r) for r in rows],
        }


@router.put("/tariffs")
async def admin_upsert_sms_tariff(
    request: Request,
    body: SmsTariffUpsertBody,
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        await ensure_sms_defaults(session)
        rule = await upsert_sms_tariff(
            session,
            provider=body.provider,
            category=body.category,
            cost_per_segment_toman=body.cost_per_segment_toman,
            max_chars_fa_single=body.max_chars_fa_single,
            max_chars_fa_multi=body.max_chars_fa_multi,
            max_chars_en_single=body.max_chars_en_single,
            max_chars_en_multi=body.max_chars_en_multi,
            is_active=body.is_active,
            note=body.note,
        )
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="sms.tariff.upsert",
            target=f"sms_tariff:{rule.provider}:{rule.category}",
            payload={
                "cost_per_segment_toman": rule.cost_per_segment_toman,
                "is_active": rule.is_active,
            },
        )
        return {"tariff": serialize_sms_tariff(rule)}


@router.post("/test-send")
async def admin_test_send_sms(
    request: Request,
    body: SmsTestSendBody,
) -> dict[str, Any]:
    try:
        phone = normalize_iranian_phone(body.phone_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cat = body.category.strip().lower()
    if cat not in ALL_SMS_CATEGORIES:
        raise HTTPException(status_code=400, detail="دسته پیامک نامعتبر است.")

    cfg = get_settings()
    async with _admin.async_session_factory() as session:
        try:
            if cat == "otp":
                res, log_row = await send_tracked_otp(
                    session,
                    phone_number=phone,
                    code="123456",
                    purpose="admin_test",
                    settings=cfg,
                    commit=True,
                )
            else:
                res, log_row = await send_tracked_sms(
                    session,
                    phone_number=phone,
                    message=body.message,
                    category=cat,
                    purpose="admin_test",
                    settings=cfg,
                    commit=True,
                )
        except InsufficientSmsBalanceError as exc:
            raise HTTPException(status_code=402, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"ارسال ناموفق (وجه بازگشت داده شد): {exc}") from exc

        await log_admin_action(
            session,
            request,
            action="sms.test_send",
            target=f"sms_delivery:{log_row.id}",
            payload={
                "category": cat,
                "provider": res.provider,
                "segments": log_row.segment_count,
                "total_cost_toman": log_row.total_cost_toman,
            },
        )
        return {
            "ok": True,
            "provider": res.provider,
            "delivery": serialize_sms_delivery(log_row),
        }


@router.get("/plans/summary")
async def admin_plans_tier_summary() -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        plans = await get_or_init_plans(session)
        counts_rows = (
            await session.execute(
                select(User.plan_code, func.count(User.id))
                .where(User.deleted_at.is_(None))
                .group_by(User.plan_code)
            )
        ).all()
        counts = {str(code or "trial"): int(cnt or 0) for code, cnt in counts_rows}
        serialized = [
            {
                **serialize_plan(p),
                "subscriber_count": counts.get(p.code, 0),
            }
            for p in plans
        ]
        official = [p for p in serialized if p["code"] in OFFICIAL_PLAN_CODES]
        legacy = [p for p in serialized if p["code"] not in OFFICIAL_PLAN_CODES]
        legacy_users_total = sum(counts.get(k, 0) for k in ("normal", "pro", "vip"))
        await session.commit()
        return {
            "official_plans": official,
            "legacy_plans": legacy,
            "legacy_mapping": LEGACY_TO_CANONICAL_PLAN,
            "legacy_users_total": legacy_users_total,
            "trial_users_total": counts.get("trial", 0),
        }


@router.post("/plans/migrate-legacy")
async def admin_migrate_legacy_plans(
    request: Request,
    body: LegacyPlanMigrateBody,
) -> dict[str, Any]:
    async with _admin.async_session_factory() as session:
        report = await migrate_legacy_plan_users(
            session,
            dry_run=body.dry_run,
            include_trial_to_gift=body.include_trial_to_gift,
        )
        await session.commit()
        if not body.dry_run:
            await log_admin_action(
                session,
                request,
                action="billing.plans.migrate_legacy",
                target="users:legacy_plans",
                payload=report,
            )
        return report
