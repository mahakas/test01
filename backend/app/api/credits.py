"""User & Admin AI Credit Ledger, Model Pricing & P&L API routes (Phase 7 — T7.1–T7.4)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import admin as _admin
from app.api.dependencies import require_authenticated_user
from app.db.session import get_session
from app.models.auth import User
from app.models.credits import (
    AiCreditLedger,
    AiCreditWallet,
    CreditConversionRule,
    ModelPricingCatalog,
)
from app.services.admin_action_log import log_admin_action
from app.services.admin_user_service import actor_for_request
from app.services.credit_ledger_service import (
    InsufficientCreditsError,
    credit_wallet,
    debit_wallet,
    ensure_pricing_seeded,
    get_admin_pnl_report,
    get_or_create_wallet,
    get_user_billing_statement,
    migrate_all_legacy_balances,
    reconcile_wallets,
    serialize_ledger,
    serialize_pricing,
    serialize_rule,
    serialize_wallet,
)

router = APIRouter(prefix="/api/v1/credits", tags=["credits"])
admin_router = APIRouter(
    prefix="/api/v1/admin/credits",
    tags=["admin-credits"],
    dependencies=[Depends(_admin.require_admin)],
)


# ---------------------------------------------------------------------------
# User-facing endpoints (transparent billing & usage)
# ---------------------------------------------------------------------------


@router.get("/wallet")
async def get_my_credit_wallet(
    user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return the authenticated user's AI Credit wallet (auto-migrates legacy balance once)."""
    wallet = await get_or_create_wallet(session, user.id, auto_migrate_legacy=True)
    await session.commit()
    recon = await reconcile_wallets(session, user_id=user.id)
    rule = await session.scalar(
        select(CreditConversionRule).where(CreditConversionRule.rule_code == "default")
    )
    return {
        "wallet": serialize_wallet(wallet),
        "reconciled": recon["reconciliation_ok"],
        "conversion_rule": serialize_rule(rule) if rule else None,
    }


@router.get("/statement")
async def get_my_billing_statement(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return transparent AI Credit statement (ledger, feature usage & payments)."""
    data = await get_user_billing_statement(
        session, user_id=user.id, limit=limit, offset=offset
    )
    await session.commit()
    return data


# ---------------------------------------------------------------------------
# Admin financial console endpoints
# ---------------------------------------------------------------------------


class UpsertPricingBody(BaseModel):
    provider_type: str = Field(default="*", min_length=1, max_length=40)
    display_name: str = Field(min_length=1, max_length=160)
    input_usd_per_1m: float = Field(ge=0.0, le=10000.0)
    output_usd_per_1m: float = Field(ge=0.0, le=10000.0)
    audio_usd_per_min: float = Field(default=0.0, ge=0.0, le=1000.0)
    image_usd_per_unit: float = Field(default=0.0, ge=0.0, le=1000.0)
    usd_to_toman_rate: int = Field(default=70000, ge=1, le=10_000_000)
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=255)


class UpsertRuleBody(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    credits_per_usd: float = Field(gt=0.0, le=1_000_000.0)
    margin_multiplier: float = Field(ge=1.0, le=20.0)
    toman_per_credit: float = Field(gt=0.0, le=1_000_000.0)
    legacy_tokens_per_credit: float = Field(gt=0.0, le=1_000_000.0)
    min_charge_credits: int = Field(default=1, ge=0, le=1000)
    is_active: bool = True


class MigrateLegacyBody(BaseModel):
    dry_run: bool = False


class WalletAdjustBody(BaseModel):
    direction: Literal["credit", "debit"]
    amount_credits: int = Field(ge=1, le=100_000_000)
    idempotency_key: str = Field(min_length=4, max_length=150)
    reason: str = Field(min_length=3, max_length=240)


@admin_router.get("/overview")
async def admin_credits_overview(
    days: int = Query(default=30, ge=1, le=365),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Return real profit/loss report, provider costs by model/feature & wallet reconciliation."""
    data = await get_admin_pnl_report(session, days=days)
    await session.commit()
    return data


@admin_router.get("/pricing")
async def admin_list_pricing(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """List per-model USD pricing rows and credit conversion rules."""
    await ensure_pricing_seeded(session)
    await session.commit()
    models = (
        await session.scalars(
            select(ModelPricingCatalog).order_by(ModelPricingCatalog.model_key.asc())
        )
    ).all()
    rules = (
        await session.scalars(
            select(CreditConversionRule).order_by(CreditConversionRule.rule_code.asc())
        )
    ).all()
    return {
        "pricing": [serialize_pricing(m) for m in models],
        "rules": [serialize_rule(r) for r in rules],
    }


@admin_router.put("/pricing/{model_key:path}")
async def admin_upsert_pricing(
    model_key: str,
    body: UpsertPricingBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create or update a real per-model pricing entry."""
    clean_key = model_key.strip()
    if not clean_key or len(clean_key) > 128:
        raise HTTPException(status_code=422, detail="شناسه مدل نامعتبر است.")
    await ensure_pricing_seeded(session)
    actor = await actor_for_request(request, session)
    now = datetime.now(timezone.utc)

    row = await session.scalar(
        select(ModelPricingCatalog).where(ModelPricingCatalog.model_key == clean_key)
    )
    if row is None:
        row = ModelPricingCatalog(
            model_key=clean_key,
            provider_type=body.provider_type.strip(),
            display_name=body.display_name.strip(),
            input_usd_per_1m=body.input_usd_per_1m,
            output_usd_per_1m=body.output_usd_per_1m,
            audio_usd_per_min=body.audio_usd_per_min,
            image_usd_per_unit=body.image_usd_per_unit,
            usd_to_toman_rate=body.usd_to_toman_rate,
            is_active=body.is_active,
            notes=body.notes.strip() if body.notes else None,
            updated_by=actor.label,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.provider_type = body.provider_type.strip()
        row.display_name = body.display_name.strip()
        row.input_usd_per_1m = body.input_usd_per_1m
        row.output_usd_per_1m = body.output_usd_per_1m
        row.audio_usd_per_min = body.audio_usd_per_min
        row.image_usd_per_unit = body.image_usd_per_unit
        row.usd_to_toman_rate = body.usd_to_toman_rate
        row.is_active = body.is_active
        row.notes = body.notes.strip() if body.notes else None
        row.updated_by = actor.label
        row.updated_at = now

    await session.commit()
    await session.refresh(row)
    await log_admin_action(
        session,
        request,
        action="credits.pricing.upsert",
        target=f"model_pricing:{clean_key}",
        payload=serialize_pricing(row),
    )
    return {"item": serialize_pricing(row)}


@admin_router.delete("/pricing/{model_key:path}")
async def admin_delete_pricing(
    model_key: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Delete a non-default model pricing row."""
    clean_key = model_key.strip()
    if clean_key == "default":
        raise HTTPException(
            status_code=400, detail="حذف ردیف پایه default مجاز نیست؛ می‌توانید آن را ویرایش کنید."
        )
    row = await session.scalar(
        select(ModelPricingCatalog).where(ModelPricingCatalog.model_key == clean_key)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="ردیف قیمت مدل یافت نشد.")
    await session.delete(row)
    await session.commit()
    await log_admin_action(
        session,
        request,
        action="credits.pricing.delete",
        target=f"model_pricing:{clean_key}",
        payload={"model_key": clean_key},
    )
    return {"deleted": True, "model_key": clean_key}


@admin_router.put("/rules/{rule_code}")
async def admin_upsert_rule(
    rule_code: str,
    body: UpsertRuleBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create or update an AI Credit conversion rule."""
    clean_code = rule_code.strip()
    if not clean_code or len(clean_code) > 64:
        raise HTTPException(status_code=422, detail="کد قانون نامعتبر است.")
    await ensure_pricing_seeded(session)
    actor = await actor_for_request(request, session)
    now = datetime.now(timezone.utc)

    row = await session.scalar(
        select(CreditConversionRule).where(CreditConversionRule.rule_code == clean_code)
    )
    if row is None:
        row = CreditConversionRule(
            rule_code=clean_code,
            title=body.title.strip(),
            credits_per_usd=body.credits_per_usd,
            margin_multiplier=body.margin_multiplier,
            toman_per_credit=body.toman_per_credit,
            legacy_tokens_per_credit=body.legacy_tokens_per_credit,
            min_charge_credits=body.min_charge_credits,
            is_active=body.is_active,
            updated_by=actor.label,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.title = body.title.strip()
        row.credits_per_usd = body.credits_per_usd
        row.margin_multiplier = body.margin_multiplier
        row.toman_per_credit = body.toman_per_credit
        row.legacy_tokens_per_credit = body.legacy_tokens_per_credit
        row.min_charge_credits = body.min_charge_credits
        row.is_active = body.is_active
        row.updated_by = actor.label
        row.updated_at = now

    await session.commit()
    await session.refresh(row)
    await log_admin_action(
        session,
        request,
        action="credits.rule.upsert",
        target=f"credit_rule:{clean_code}",
        payload=serialize_rule(row),
    )
    return {"item": serialize_rule(row)}


@admin_router.post("/migrate-legacy")
async def admin_migrate_legacy_balances(
    body: MigrateLegacyBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """T7.3: Idempotently convert legacy ``users.tokens_remaining`` into opening ledger entries."""
    actor = await actor_for_request(request, session)
    summary = await migrate_all_legacy_balances(
        session, actor=actor.label, dry_run=body.dry_run
    )
    if not body.dry_run:
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="credits.legacy.migrate",
            target="ai_credit_ledger",
            payload={k: v for k, v in summary.items() if k != "preview"},
        )
    return summary


@admin_router.get("/wallets")
async def admin_list_wallets(
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """List user AI Credit wallets with live reconciliation status."""
    stmt = (
        select(AiCreditWallet, User)
        .join(User, AiCreditWallet.user_id == User.id)
        .order_by(AiCreditWallet.balance_credits.desc(), AiCreditWallet.id.asc())
    )
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(User.phone_number.ilike(like), User.full_name.ilike(like), User.id == q.strip())
        )
    rows = (await session.execute(stmt.limit(limit))).all()

    w_ids = [w.id for w, _u in rows]
    sums: dict[int, int] = {}
    if w_ids:
        sum_rows = (
            await session.execute(
                select(
                    AiCreditLedger.wallet_id,
                    func.coalesce(func.sum(AiCreditLedger.delta_credits), 0),
                )
                .where(AiCreditLedger.wallet_id.in_(w_ids))
                .group_by(AiCreditLedger.wallet_id)
            )
        ).all()
        sums = {int(wid): int(tot or 0) for wid, tot in sum_rows}

    items = []
    for w, u in rows:
        item = serialize_wallet(w, user=u)
        l_sum = sums.get(w.id, 0)
        item["ledger_sum"] = l_sum
        item["reconciled"] = int(w.balance_credits) == l_sum
        items.append(item)
    return {"items": items}


@admin_router.post("/wallets/{user_id}/adjust")
async def admin_adjust_wallet(
    user_id: str,
    body: WalletAdjustBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Append an idempotent manual admin grant or debit entry to a user's AI Credit ledger."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="کاربر یافت نشد.")
    actor = await actor_for_request(request, session)
    try:
        if body.direction == "credit":
            entry = await credit_wallet(
                session,
                user_id=user_id,
                amount_credits=body.amount_credits,
                entry_type="admin_grant",
                idempotency_key=body.idempotency_key.strip(),
                reference_type="admin_adjust",
                reference_id=actor.label,
                description=body.reason.strip(),
                actor=actor.label,
            )
        else:
            entry = await debit_wallet(
                session,
                user_id=user_id,
                amount_credits=body.amount_credits,
                entry_type="admin_debit",
                idempotency_key=body.idempotency_key.strip(),
                reference_type="admin_adjust",
                reference_id=actor.label,
                description=body.reason.strip(),
                actor=actor.label,
            )
    except InsufficientCreditsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await session.commit()
    wallet = await get_or_create_wallet(session, user_id, auto_migrate_legacy=False)
    await log_admin_action(
        session,
        request,
        action="credits.wallet.adjust",
        target=f"user:{user_id}",
        payload={
            "direction": body.direction,
            "amount_credits": body.amount_credits,
            "idempotency_key": body.idempotency_key.strip(),
            "balance_after": entry.balance_after,
            "reason": body.reason.strip(),
        },
    )
    return {"entry": serialize_ledger(entry), "wallet": serialize_wallet(wallet, user=user)}


@admin_router.get("/ledger")
async def admin_list_ledger(
    user_id: str | None = Query(default=None),
    entry_type: str | None = Query(default=None),
    limit: int = Query(default=80, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Read-only view of the append-only ``ai_credit_ledger``."""
    q = select(AiCreditLedger)
    if user_id and user_id.strip():
        q = q.where(AiCreditLedger.user_id == user_id.strip())
    if entry_type and entry_type.strip():
        q = q.where(AiCreditLedger.entry_type == entry_type.strip())
    total = int((await session.scalar(select(func.count()).select_from(q.subquery()))) or 0)
    rows = (
        await session.scalars(
            q.order_by(AiCreditLedger.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [serialize_ledger(r) for r in rows],
    }


@admin_router.post("/reconcile")
async def admin_reconcile_wallets(
    user_id: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Check ``SUM(ai_credit_ledger.delta_credits) == ai_credit_wallets.balance_credits``."""
    return await reconcile_wallets(session, user_id=user_id)
