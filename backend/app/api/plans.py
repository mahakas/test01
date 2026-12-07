"""Plans catalog, payment checkout/verification, and token usage endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_authenticated_user, require_student
from app.core.config import get_settings
from app.core.production_guard import is_production
from app.db.session import get_session
from app.models.auth import PaymentTransaction, Plan, TokenUsageLog, User
from app.models.sms_wallet import SmsDeliveryLog, SmsLedger
from app.services.account_service import get_user_storage_quota_bytes
from app.services.auth_billing_service import (
    LEGACY_TO_CANONICAL_PLAN,
    OFFICIAL_PLAN_CODES,
    apply_plan_to_user,
    get_or_init_billing_settings,
    get_or_init_plans,
    get_user_today_tokens,
    resolve_canonical_plan_code,
    serialize_plan,
    serialize_user,
    utc_iso,
)
from app.services.credit_ledger_service import credit_wallet
from app.services.payment_provider import get_payment_provider
from app.services.sms_wallet_service import (
    credit_sms_wallet,
    get_or_create_user_sms_wallet,
    reconcile_sms_wallet,
    serialize_sms_delivery,
    serialize_sms_ledger,
    serialize_sms_wallet,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/plans", tags=["plans"])


def _ensure_payment_provider_available(settings) -> None:
    if not is_production(settings):
        return
    if bool(getattr(settings, "demo_mode", False)) or str(
        getattr(settings, "payment_provider", "") or ""
    ).strip().lower() == "demo":
        raise HTTPException(
            status_code=503,
            detail="درگاه پرداخت آزمایشی در محیط production غیرفعال است؛ درگاه واقعی را پیکربندی کنید.",
        )


class CheckoutRequest(BaseModel):
    plan_code: str = Field(min_length=1, max_length=32)


class VerifyPaymentBody(BaseModel):
    transaction_id: str | None = None
    authority: str = Field(min_length=1, max_length=128)
    status: str | None = None


async def _fulfill_paid_transaction(
    *,
    session: AsyncSession,
    user: User,
    tx: PaymentTransaction,
    plan: Plan | None,
    now: datetime,
) -> tuple[int, int]:
    """Grant tokens, monthly AI Credits, and monthly SMS quota idempotently for a paid tx."""
    ai_credits = (
        int(getattr(plan, "monthly_ai_credits", 0) or 0)
        if plan is not None
        else 0
    ) or max(0, int(tx.tokens_granted or 0) // 10)
    sms_quota = int(getattr(plan, "monthly_sms_quota", 0) or 0) if plan is not None else 0

    # Credit AI Credit wallet BEFORE mutating user.tokens_remaining so first-time legacy
    # opening_balance migration never double-counts this plan purchase.
    if ai_credits > 0:
        await credit_wallet(
            session,
            user_id=user.id,
            amount_credits=ai_credits,
            entry_type="plan_grant",
            idempotency_key=f"plan_tx:{tx.id}:ai_credits",
            reference_type="payment_tx",
            reference_id=tx.id,
            cost_toman=int(tx.amount_toman or 0),
            description=f"شارژ اشتراک {tx.plan_name} ({tx.plan_code})",
            actor="billing",
            auto_migrate_legacy=True,
        )

    if sms_quota > 0:
        sms_wallet = await get_or_create_user_sms_wallet(session, user.id)
        await credit_sms_wallet(
            session,
            wallet_id=sms_wallet.id,
            delta_units=sms_quota,
            delta_toman=0,
            entry_type="plan_grant",
            category="system",
            idempotency_key=f"plan_tx:{tx.id}:sms_quota",
            reference_type="payment_tx",
            reference_id=tx.id,
            description=f"سهمیه پیامک اشتراک {tx.plan_name} ({tx.plan_code})",
            actor="billing",
        )

    apply_plan_to_user(
        user,
        plan_code=tx.plan_code,
        plan_name=tx.plan_name,
        tokens_granted=tx.tokens_granted,
        duration_days=tx.duration_days,
        carry_over_valid=True,
        now=now,
    )
    if plan is not None:
        user.plan_id = plan.id
    return ai_credits, sms_quota


@router.get("")
async def list_public_plans(
    tier_mode: str | None = Query(default=None, pattern="^(all|official|legacy)$"),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    settings = get_settings()
    _ensure_payment_provider_available(settings)
    billing = await get_or_init_billing_settings(session)
    plans = await get_or_init_plans(session)
    await session.commit()
    active_serialized = [serialize_plan(plan) for plan in plans if plan.is_active]
    official_serialized = [p for p in active_serialized if p["code"] in OFFICIAL_PLAN_CODES]
    if tier_mode == "official":
        visible = official_serialized
    elif tier_mode == "legacy":
        visible = [p for p in active_serialized if p["code"] not in OFFICIAL_PLAN_CODES]
    else:
        visible = active_serialized
    return {
        "plans": visible,
        "official_plans": official_serialized,
        "legacy_mapping": LEGACY_TO_CANONICAL_PLAN,
        "token_price_per_1k_toman": billing.token_price_per_1k_toman,
        "starter_tokens": billing.starter_tokens,
        "starter_duration_days": billing.starter_duration_days,
        "payment_mode": "demo" if (settings.demo_mode or settings.payment_provider == "demo") else settings.payment_provider,
    }


@router.post("/checkout")
async def checkout_plan(
    body: CheckoutRequest,
    request: Request,
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    await get_or_init_plans(session)
    plan = await session.scalar(
        select(Plan).where(Plan.code == body.plan_code.strip(), Plan.is_active.is_(True))
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="پلن انتخاب‌شده پیدا نشد یا غیرفعال است.")

    # Free Gift tier (price_toman == 0): claimable once per user without external payment redirect.
    if int(plan.price_toman or 0) == 0:
        existing_gift = await session.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.user_id == user.id,
                PaymentTransaction.plan_code == plan.code,
                PaymentTransaction.status == "paid",
            )
        )
        if existing_gift is not None:
            raise HTTPException(
                status_code=409,
                detail="بستهٔ هدیه قبلاً برای حساب شما فعال شده است.",
            )
        now = datetime.now(timezone.utc)
        tx = PaymentTransaction(
            user_id=user.id,
            plan_code=plan.code,
            plan_name=plan.name,
            amount_toman=0,
            tokens_granted=plan.token_quota,
            duration_days=plan.duration_days,
            provider="gift",
            status="paid",
            paid_at=now,
        )
        session.add(tx)
        await session.flush()
        tx.authority = f"GIFT-{tx.id[:8].upper()}"
        tx.ref_id = f"GIFT-{tx.id[:10].upper()}"
        db_user = await session.get(User, user.id)
        target_user = db_user if db_user is not None else user
        ai_credits, sms_quota = await _fulfill_paid_transaction(
            session=session, user=target_user, tx=tx, plan=plan, now=now
        )
        await session.commit()
        if db_user is not None:
            await session.refresh(db_user)
        billing = await get_or_init_billing_settings(session)
        today_tokens = await get_user_today_tokens(session, target_user.id)
        return {
            "status": "paid",
            "already_verified": False,
            "transaction_id": tx.id,
            "ref_id": tx.ref_id,
            "ai_credits_granted": ai_credits,
            "sms_quota_granted": sms_quota,
            "plan": serialize_plan(plan),
            "user": serialize_user(
                target_user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=int(getattr(plan, "storage_quota_bytes", 104_857_600) or 104_857_600),
                now=now,
            ),
        }

    settings = get_settings()
    _ensure_payment_provider_available(settings)
    provider = get_payment_provider(settings)
    tx = PaymentTransaction(
        user_id=user.id,
        plan_code=plan.code,
        plan_name=plan.name,
        amount_toman=plan.price_toman,
        tokens_granted=plan.token_quota,
        duration_days=plan.duration_days,
        provider=provider.provider_name,
        status="pending",
    )
    session.add(tx)
    await session.flush()

    origin = settings.public_app_url or str(request.base_url).rstrip("/")
    callback_url = f"{origin}/app/account/upgrade?payment_tx={tx.id}"
    try:
        init_res = await provider.create_payment(
            transaction_id=tx.id,
            amount_toman=plan.price_toman,
            description=f"خرید اشتراک {plan.name} درسیار ({plan.token_quota:,} توکن)",
            callback_url=callback_url,
            mobile=user.phone_number,
        )
    except Exception as error:  # noqa: BLE001
        tx.status = "failed"
        await session.commit()
        logger.exception("Payment init failed for transaction %s", tx.id)
        raise HTTPException(
            status_code=503,
            detail="درگاه پرداخت در حال حاضر در دسترس نیست. لطفاً بعداً تلاش کنید.",
        ) from error

    tx.authority = init_res.authority
    tx.ref_id = init_res.ref_id
    now = datetime.now(timezone.utc)

    if init_res.status == "paid":
        tx.status = "paid"
        tx.paid_at = now
        ai_credits, sms_quota = await _fulfill_paid_transaction(
            session=session, user=user, tx=tx, plan=plan, now=now
        )
        await session.commit()
        await session.refresh(user)
        billing = await get_or_init_billing_settings(session)
        today_tokens = await get_user_today_tokens(session, user.id)
        return {
            "status": "paid",
            "already_verified": False,
            "transaction_id": tx.id,
            "ref_id": tx.ref_id,
            "ai_credits_granted": ai_credits,
            "sms_quota_granted": sms_quota,
            "plan": serialize_plan(plan),
            "user": serialize_user(
                user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=int(getattr(plan, "storage_quota_bytes", 104_857_600) or 104_857_600),
                now=now,
            ),
        }

    await session.commit()
    return {
        "status": "redirect",
        "transaction_id": tx.id,
        "authority": tx.authority,
        "payment_url": init_res.payment_url,
    }


async def _verify_transaction(
    *,
    session: AsyncSession,
    user: User,
    authority: str,
    transaction_id: str | None,
    gateway_status: str | None,
) -> dict[str, object]:
    query = select(PaymentTransaction).where(
        PaymentTransaction.user_id == user.id,
        PaymentTransaction.authority == authority,
    )
    if transaction_id:
        query = query.where(PaymentTransaction.id == transaction_id)
    tx = await session.scalar(query)
    if tx is None:
        raise HTTPException(status_code=404, detail="تراکنش یافت نشد.")

    billing = await get_or_init_billing_settings(session)
    if tx.status == "paid":
        today_tokens = await get_user_today_tokens(session, user.id)
        storage_quota = await get_user_storage_quota_bytes(session, user, billing)
        return {
            "status": "paid",
            "already_verified": True,
            "transaction_id": tx.id,
            "ref_id": tx.ref_id,
            "ai_credits_granted": 0,
            "sms_quota_granted": 0,
            "user": serialize_user(
                user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=storage_quota,
            ),
        }

    if gateway_status and gateway_status.upper() != "OK":
        tx.status = "cancelled"
        await session.commit()
        raise HTTPException(status_code=402, detail="پرداخت توسط کاربر لغو یا ناموفق شد.")

    settings = get_settings()
    _ensure_payment_provider_available(settings)
    provider = get_payment_provider(settings)
    result = await provider.verify_payment(authority=authority, amount_toman=tx.amount_toman)
    if not result.paid:
        tx.status = "failed"
        await session.commit()
        raise HTTPException(status_code=402, detail=f"تأیید پرداخت انجام نشد: {result.message or ''}".strip())

    now = datetime.now(timezone.utc)
    # Atomic conditional state transition prevents double-fulfillment on concurrent callbacks.
    transition = await session.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.id == tx.id, PaymentTransaction.status == "pending")
        .values(status="paid", ref_id=result.ref_id, paid_at=now)
    )
    if transition.rowcount != 1:
        await session.refresh(tx)
        await session.refresh(user)
        today_tokens = await get_user_today_tokens(session, user.id)
        storage_quota = await get_user_storage_quota_bytes(session, user, billing)
        return {
            "status": "paid",
            "already_verified": True,
            "transaction_id": tx.id,
            "ref_id": tx.ref_id,
            "ai_credits_granted": 0,
            "sms_quota_granted": 0,
            "user": serialize_user(
                user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=storage_quota,
                now=now,
            ),
        }

    await session.refresh(tx)
    plan = await session.scalar(select(Plan).where(Plan.code == tx.plan_code))
    ai_credits, sms_quota = await _fulfill_paid_transaction(
        session=session, user=user, tx=tx, plan=plan, now=now
    )
    await session.commit()
    await session.refresh(user)
    today_tokens = await get_user_today_tokens(session, user.id)
    storage_quota = await get_user_storage_quota_bytes(session, user, billing)
    return {
        "status": "paid",
        "already_verified": False,
        "transaction_id": tx.id,
        "ref_id": tx.ref_id,
        "ai_credits_granted": ai_credits,
        "sms_quota_granted": sms_quota,
        "user": serialize_user(
            user,
            today_tokens=today_tokens,
            token_price_per_1k_toman=billing.token_price_per_1k_toman,
            storage_quota_bytes=storage_quota,
            now=now,
        ),
    }


@router.post("/verify")
async def verify_plan_payment_post(
    body: VerifyPaymentBody,
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    return await _verify_transaction(
        session=session,
        user=user,
        authority=body.authority,
        transaction_id=body.transaction_id,
        gateway_status=body.status,
    )


@router.get("/verify")
async def verify_plan_payment_get(
    Authority: str = Query(..., min_length=1),
    Status: str | None = Query(None),
    payment_tx: str | None = Query(None),
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    return await _verify_transaction(
        session=session,
        user=user,
        authority=Authority,
        transaction_id=payment_tx,
        gateway_status=Status,
    )


@router.get("/usage")
async def get_my_usage(
    response: Response,
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(require_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    billing = await get_or_init_billing_settings(session)
    today_tokens = await get_user_today_tokens(session, user.id)
    storage_quota = await get_user_storage_quota_bytes(session, user, billing)
    logs = (
        await session.scalars(
            select(TokenUsageLog)
            .where(TokenUsageLog.user_id == user.id)
            .order_by(TokenUsageLog.created_at.desc())
            .limit(limit)
        )
    ).all()
    payments = (
        await session.scalars(
            select(PaymentTransaction)
            .where(PaymentTransaction.user_id == user.id)
            .order_by(PaymentTransaction.created_at.desc())
            .limit(20)
        )
    ).all()
    return {
        "user": serialize_user(
            user,
            today_tokens=today_tokens,
            token_price_per_1k_toman=billing.token_price_per_1k_toman,
            storage_quota_bytes=storage_quota,
        ),
        "token_price_per_1k_toman": billing.token_price_per_1k_toman,
        "logs": [
            {
                "id": item.id,
                "action": item.action,
                "book_id": item.book_id,
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "total_tokens": item.total_tokens,
                "cost_toman": item.cost_toman,
                "created_at": utc_iso(item.created_at),
            }
            for item in logs
        ],
        "transactions": [
            {
                "id": tx.id,
                "plan_code": tx.plan_code,
                "plan_name": tx.plan_name,
                "amount_toman": tx.amount_toman,
                "tokens_granted": tx.tokens_granted,
                "duration_days": tx.duration_days,
                "provider": tx.provider,
                "status": tx.status,
                "ref_id": tx.ref_id,
                "created_at": utc_iso(tx.created_at),
                "paid_at": utc_iso(tx.paid_at),
            }
            for tx in payments
        ],
    }


@router.get("/sms-wallet")
async def get_my_sms_wallet(
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Return authenticated user's personal SMS quota wallet, ledger & delivery logs."""
    response.headers["Cache-Control"] = "no-store"
    wallet = await get_or_create_user_sms_wallet(session, user.id)
    rec = await reconcile_sms_wallet(session, wallet.id)
    ledger_rows = list(
        (
            await session.scalars(
                select(SmsLedger)
                .where(SmsLedger.wallet_id == wallet.id)
                .order_by(SmsLedger.created_at.desc(), SmsLedger.id.desc())
                .limit(limit)
            )
        ).all()
    )
    delivery_rows = list(
        (
            await session.scalars(
                select(SmsDeliveryLog)
                .where(SmsDeliveryLog.user_id == user.id)
                .order_by(SmsDeliveryLog.created_at.desc(), SmsDeliveryLog.id.desc())
                .limit(limit)
            )
        ).all()
    )
    await session.commit()
    canonical = resolve_canonical_plan_code(user.plan_code)
    return {
        "plan_code": user.plan_code,
        "plan_title": user.plan_title,
        "canonical_plan_code": canonical,
        "is_legacy_plan": bool(user.plan_code in LEGACY_TO_CANONICAL_PLAN),
        "wallet": serialize_sms_wallet(wallet, reconciled=rec["reconciled"]),
        "reconciled": rec["reconciled"],
        "ledger": [serialize_sms_ledger(r) for r in ledger_rows],
        "deliveries": [serialize_sms_delivery(r) for r in delivery_rows],
    }
