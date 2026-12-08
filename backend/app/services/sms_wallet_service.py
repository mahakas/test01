"""Phase 11 (T11.2 & T11.1): Independent SMS Wallet, atomic reserve/refund, OTP isolation & tariffs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models.auth import Plan, User
from app.models.sms_wallet import SmsDeliveryLog, SmsLedger, SmsTariffRule, SmsWallet
from app.services.sms_provider import SmsDeliveryResult, SmsProvider, get_sms_provider

logger = logging.getLogger(__name__)

PLATFORM_OWNER_TYPE = "platform"
USER_OWNER_TYPE = "user"
PLATFORM_OTP_OWNER_ID = "system_otp"
PLATFORM_GENERAL_OWNER_ID = "system_general"

OTP_CATEGORIES: frozenset[str] = frozenset({"otp", "security"})
ALL_SMS_CATEGORIES: tuple[str, ...] = (
    "otp",
    "security",
    "alert",
    "report",
    "notification",
    "promotional",
    "system",
)

DEFAULT_OTP_OPENING_UNITS = 5_000
DEFAULT_OTP_OPENING_TOMAN = 1_250_000
DEFAULT_GENERAL_OPENING_UNITS = 2_000
DEFAULT_GENERAL_OPENING_TOMAN = 500_000
DEFAULT_LOW_BALANCE_COOLDOWN_MINUTES = 60

DEFAULT_TARIFF_RULES: tuple[dict[str, Any], ...] = (
    {"provider": "kavenegar", "category": "otp", "cost_per_segment_toman": 280, "note": "تعرفه پیش‌فرض کاوه‌نگار (OTP سریع)"},
    {"provider": "kavenegar", "category": "*", "cost_per_segment_toman": 240, "note": "تعرفه پیش‌فرض کاوه‌نگار (عمومی)"},
    {"provider": "sms_ir", "category": "otp", "cost_per_segment_toman": 260, "note": "تعرفه پیش‌فرض SMS.ir (احراز هویت)"},
    {"provider": "sms_ir", "category": "*", "cost_per_segment_toman": 220, "note": "تعرفه پیش‌فرض SMS.ir (عمومی)"},
    {"provider": "webhook", "category": "*", "cost_per_segment_toman": 250, "note": "تعرفه پیش‌فرض وب‌هوک رله"},
    {"provider": "demo", "category": "otp", "cost_per_segment_toman": 150, "note": "تعرفه اسمی محیط دمو/آزمایشی (OTP)"},
    {"provider": "demo", "category": "*", "cost_per_segment_toman": 120, "note": "تعرفه اسمی محیط دمو/آزمایشی (عمومی)"},
    {"provider": "*", "category": "*", "cost_per_segment_toman": 250, "note": "تعرفه پشتیبان سراسری"},
)


class InsufficientSmsBalanceError(RuntimeError):
    """Raised when an SMS wallet lacks enough units (respecting OTP/critical reserve floors)."""

    def __init__(
        self,
        message: str,
        *,
        wallet_id: int,
        bucket: str,
        available_units: int,
        required_units: int,
    ) -> None:
        super().__init__(message)
        self.wallet_id = wallet_id
        self.bucket = bucket
        self.available_units = available_units
        self.required_units = required_units


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _mask_phone(phone: str) -> str:
    cleaned = (phone or "").strip()
    if len(cleaned) >= 8:
        return f"{cleaned[:4]}***{cleaned[-4:]}"
    if len(cleaned) >= 4:
        return f"***{cleaned[-4:]}"
    return "***"


def _hash_phone(phone: str) -> str:
    return hashlib.sha256((phone or "").strip().encode("utf-8")).hexdigest()


def _normalize_category(category: str | None) -> str:
    cleaned = str(category or "notification").strip().lower()
    if cleaned in ALL_SMS_CATEGORIES:
        return cleaned
    return "notification"


def _is_pure_ascii_gsm(text: str) -> bool:
    return all(ord(ch) < 128 for ch in text)


def calculate_sms_segments(text: str, tariff: SmsTariffRule | None = None) -> int:
    """Compute SMS segment count (UCS-2 for Persian/Unicode, GSM-7 for ASCII)."""
    length = len(text or "")
    if length == 0:
        return 1
    if _is_pure_ascii_gsm(text):
        single = int(getattr(tariff, "max_chars_en_single", 160) or 160)
        multi = int(getattr(tariff, "max_chars_en_multi", 153) or 153)
    else:
        single = int(getattr(tariff, "max_chars_fa_single", 70) or 70)
        multi = int(getattr(tariff, "max_chars_fa_multi", 67) or 67)
    if length <= single:
        return 1
    return max(1, math.ceil(length / max(1, multi)))


def bucket_for_category(category: str) -> tuple[str, str]:
    """Return ``(owner_id, bucket)`` isolating critical OTP traffic from general/promo traffic."""
    cat = _normalize_category(category)
    if cat in OTP_CATEGORIES:
        return PLATFORM_OTP_OWNER_ID, "otp_critical"
    return PLATFORM_GENERAL_OWNER_ID, "general"


async def _ensure_platform_wallet(
    session: AsyncSession,
    *,
    owner_id: str,
    title_fa: str,
    bucket: str,
    opening_units: int,
    opening_toman: int,
    low_threshold: int,
    critical_reserve: int,
) -> SmsWallet:
    wallet = await session.scalar(
        select(SmsWallet).where(
            SmsWallet.owner_type == PLATFORM_OWNER_TYPE,
            SmsWallet.owner_id == owner_id,
        )
    )
    if wallet is not None:
        return wallet

    now = _utcnow()
    wallet = SmsWallet(
        owner_type=PLATFORM_OWNER_TYPE,
        owner_id=owner_id,
        title_fa=title_fa,
        bucket=bucket,
        balance_units=opening_units,
        reserved_units=0,
        balance_toman=opening_toman,
        low_balance_threshold_units=low_threshold,
        critical_reserve_units=critical_reserve,
        lifetime_credited_units=opening_units,
        lifetime_debited_units=0,
        lifetime_cost_toman=0,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    try:
        async with session.begin_nested():
            session.add(wallet)
            await session.flush()
            session.add(
                SmsLedger(
                    wallet_id=wallet.id,
                    entry_type="opening_balance",
                    category="otp" if bucket == "otp_critical" else "system",
                    delta_units=opening_units,
                    balance_after_units=opening_units,
                    delta_toman=opening_toman,
                    balance_after_toman=opening_toman,
                    idempotency_key=f"sms_opening:{PLATFORM_OWNER_TYPE}:{owner_id}",
                    reference_type="seed",
                    reference_id=owner_id,
                    description=f"موجودی افتتاحیه {title_fa}",
                    actor="system",
                    created_at=now,
                )
            )
            await session.flush()
        return wallet
    except IntegrityError:
        existing = await session.scalar(
            select(SmsWallet).where(
                SmsWallet.owner_type == PLATFORM_OWNER_TYPE,
                SmsWallet.owner_id == owner_id,
            )
        )
        assert existing is not None
        return existing


async def ensure_sms_defaults(session: AsyncSession) -> tuple[SmsWallet, SmsWallet]:
    """Idempotently initialize both separated platform SMS pools and default tariff rules."""
    otp_wallet = await _ensure_platform_wallet(
        session,
        owner_id=PLATFORM_OTP_OWNER_ID,
        title_fa="کیف‌پول حیاتی OTP و امنیت ورود",
        bucket="otp_critical",
        opening_units=DEFAULT_OTP_OPENING_UNITS,
        opening_toman=DEFAULT_OTP_OPENING_TOMAN,
        low_threshold=500,
        critical_reserve=100,
    )
    general_wallet = await _ensure_platform_wallet(
        session,
        owner_id=PLATFORM_GENERAL_OWNER_ID,
        title_fa="کیف‌پول پیامک‌های گزارش، اعلان و تبلیغاتی",
        bucket="general",
        opening_units=DEFAULT_GENERAL_OPENING_UNITS,
        opening_toman=DEFAULT_GENERAL_OPENING_TOMAN,
        low_threshold=300,
        critical_reserve=50,
    )

    existing_keys = {
        (r.provider, r.category)
        for r in (await session.scalars(select(SmsTariffRule))).all()
    }
    now = _utcnow()
    added_any = False
    for rule in DEFAULT_TARIFF_RULES:
        key = (str(rule["provider"]), str(rule["category"]))
        if key not in existing_keys:
            try:
                async with session.begin_nested():
                    session.add(
                        SmsTariffRule(
                            provider=key[0],
                            category=key[1],
                            cost_per_segment_toman=int(rule["cost_per_segment_toman"]),
                            max_chars_fa_single=70,
                            max_chars_fa_multi=67,
                            max_chars_en_single=160,
                            max_chars_en_multi=153,
                            is_active=True,
                            note=str(rule.get("note") or ""),
                            updated_at=now,
                        )
                    )
                    await session.flush()
                added_any = True
            except IntegrityError:
                # Race-safe defaults seeding: a concurrent ensure_sms_defaults already
                # inserted this (provider, category) rule — the desired end state.
                continue
    if added_any:
        await session.flush()

    return otp_wallet, general_wallet


async def get_or_create_user_sms_wallet(session: AsyncSession, user_id: str) -> SmsWallet:
    wallet = await session.scalar(
        select(SmsWallet).where(
            SmsWallet.owner_type == USER_OWNER_TYPE,
            SmsWallet.owner_id == user_id,
        )
    )
    if wallet is not None:
        return wallet
    now = _utcnow()
    wallet = SmsWallet(
        owner_type=USER_OWNER_TYPE,
        owner_id=user_id,
        title_fa="سهمیه پیامک شخصی",
        bucket="user_quota",
        balance_units=0,
        reserved_units=0,
        balance_toman=0,
        low_balance_threshold_units=5,
        critical_reserve_units=0,
        lifetime_credited_units=0,
        lifetime_debited_units=0,
        lifetime_cost_toman=0,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    try:
        async with session.begin_nested():
            session.add(wallet)
            await session.flush()
        return wallet
    except IntegrityError:
        existing = await session.scalar(
            select(SmsWallet).where(
                SmsWallet.owner_type == USER_OWNER_TYPE,
                SmsWallet.owner_id == user_id,
            )
        )
        assert existing is not None
        return existing


async def resolve_sms_tariff(
    session: AsyncSession,
    *,
    provider: str,
    category: str,
) -> SmsTariffRule | None:
    prov = (provider or "*").strip().lower()
    cat = _normalize_category(category)
    candidates = [
        (prov, cat),
        (prov, "*"),
        ("*", cat),
        ("*", "*"),
    ]
    rows = list(
        (
            await session.scalars(
                select(SmsTariffRule).where(
                    SmsTariffRule.is_active.is_(True),
                    SmsTariffRule.provider.in_({prov, "*"}),
                    SmsTariffRule.category.in_({cat, "*"}),
                )
            )
        ).all()
    )
    by_key = {(r.provider, r.category): r for r in rows}
    for key in candidates:
        if key in by_key:
            return by_key[key]
    return None


async def _maybe_emit_low_balance_alert(session: AsyncSession, wallet: SmsWallet) -> bool:
    if wallet.balance_units > wallet.low_balance_threshold_units:
        return False
    now = _utcnow()
    last = _utc(wallet.low_balance_alert_sent_at)
    if last is not None and (now - last) < timedelta(minutes=DEFAULT_LOW_BALANCE_COOLDOWN_MINUTES):
        return False
    wallet.low_balance_alert_sent_at = now
    await session.flush()
    logger.warning(
        json.dumps(
            {
                "event": "sms.wallet.low_balance",
                "wallet_id": wallet.id,
                "owner_type": wallet.owner_type,
                "owner_id": wallet.owner_id,
                "bucket": wallet.bucket,
                "balance_units": int(wallet.balance_units),
                "threshold_units": int(wallet.low_balance_threshold_units),
            },
            ensure_ascii=False,
        )
    )
    return True


async def credit_sms_wallet(
    session: AsyncSession,
    *,
    wallet_id: int,
    delta_units: int,
    delta_toman: int = 0,
    entry_type: str = "topup",
    category: str = "system",
    idempotency_key: str,
    reference_type: str | None = None,
    reference_id: str | None = None,
    description: str | None = None,
    actor: str | None = None,
) -> tuple[SmsLedger, bool]:
    """Idempotently credit (or debit for admin adjustment) an SMS wallet.

    Returns ``(ledger_row, created)``. Duplicate ``idempotency_key`` returns the original entry
    without mutating the wallet.
    """
    existing = await session.scalar(
        select(SmsLedger).where(SmsLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing, False

    if delta_units == 0 and delta_toman == 0:
        raise ValueError("مقدار تغییر واحد یا مبلغ نمی‌تواند هر دو صفر باشد.")

    wallet = await session.get(SmsWallet, wallet_id)
    if wallet is None:
        raise ValueError("کیف‌پول پیامک یافت نشد.")

    now = _utcnow()
    if delta_units < 0:
        needed = abs(delta_units)
        res = await session.execute(
            update(SmsWallet)
            .where(SmsWallet.id == wallet_id, SmsWallet.balance_units >= needed)
            .values(
                balance_units=SmsWallet.balance_units + delta_units,
                balance_toman=SmsWallet.balance_toman + delta_toman,
                lifetime_debited_units=SmsWallet.lifetime_debited_units + needed,
                updated_at=now,
            )
        )
        if res.rowcount != 1:
            await session.refresh(wallet)
            raise InsufficientSmsBalanceError(
                "موجودی کیف‌پول پیامک برای این تعدیل کافی نیست.",
                wallet_id=wallet.id,
                bucket=wallet.bucket,
                available_units=int(wallet.balance_units),
                required_units=needed,
            )
    else:
        await session.execute(
            update(SmsWallet)
            .where(SmsWallet.id == wallet_id)
            .values(
                balance_units=SmsWallet.balance_units + delta_units,
                balance_toman=SmsWallet.balance_toman + delta_toman,
                lifetime_credited_units=SmsWallet.lifetime_credited_units + delta_units,
                updated_at=now,
            )
        )

    await session.refresh(wallet)
    if wallet.balance_units > wallet.low_balance_threshold_units and wallet.low_balance_alert_sent_at is not None:
        wallet.low_balance_alert_sent_at = None

    row = SmsLedger(
        wallet_id=wallet.id,
        entry_type=entry_type,
        category=_normalize_category(category),
        delta_units=delta_units,
        balance_after_units=int(wallet.balance_units),
        delta_toman=delta_toman,
        balance_after_toman=int(wallet.balance_toman),
        idempotency_key=idempotency_key,
        reference_type=reference_type,
        reference_id=reference_id,
        description=(description or "")[:255] or None,
        actor=(actor or "")[:128] or None,
        created_at=now,
    )
    session.add(row)
    await session.flush()
    if delta_units < 0:
        await _maybe_emit_low_balance_alert(session, wallet)
    return row, True


async def transfer_sms_units(
    session: AsyncSession,
    *,
    source_wallet_id: int,
    target_wallet_id: int,
    units: int,
    unit_value_toman: int = 250,
    idempotency_key: str,
    actor: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Atomically move SMS units between two wallets (e.g. general -> system_otp)."""
    if source_wallet_id == target_wallet_id:
        raise ValueError("کیف‌پول مبدأ و مقصد نمی‌توانند یکسان باشند.")
    if units <= 0:
        raise ValueError("تعداد واحد انتقال باید مثبت باشد.")
    toman = int(units) * max(0, int(unit_value_toman))
    desc = (note or "").strip() or f"انتقال {units} واحد پیامک بین کیف‌پول‌ها"

    out_row, out_created = await credit_sms_wallet(
        session,
        wallet_id=source_wallet_id,
        delta_units=-units,
        delta_toman=-toman,
        entry_type="transfer_out",
        category="system",
        idempotency_key=f"{idempotency_key}:out",
        reference_type="sms_transfer",
        reference_id=str(target_wallet_id),
        description=desc,
        actor=actor,
    )
    in_row, _ = await credit_sms_wallet(
        session,
        wallet_id=target_wallet_id,
        delta_units=units,
        delta_toman=toman,
        entry_type="transfer_in",
        category="system",
        idempotency_key=f"{idempotency_key}:in",
        reference_type="sms_transfer",
        reference_id=str(source_wallet_id),
        description=desc,
        actor=actor,
    )
    return {
        "created": out_created,
        "transfer_out": serialize_sms_ledger(out_row),
        "transfer_in": serialize_sms_ledger(in_row),
    }


async def _reserve_wallet_units(
    session: AsyncSession,
    *,
    wallet: SmsWallet,
    units: int,
    cost_toman: int,
    category: str,
    delivery_id: str,
    respect_critical_reserve: bool,
    description: str,
) -> SmsLedger:
    if not wallet.is_active:
        raise InsufficientSmsBalanceError(
            "کیف‌پول پیامک غیرفعال است.",
            wallet_id=wallet.id,
            bucket=wallet.bucket,
            available_units=int(wallet.balance_units),
            required_units=units,
        )
    floor = int(wallet.critical_reserve_units or 0) if respect_critical_reserve else 0
    min_required = units + floor
    now = _utcnow()
    res = await session.execute(
        update(SmsWallet)
        .where(
            SmsWallet.id == wallet.id,
            SmsWallet.is_active.is_(True),
            SmsWallet.balance_units >= min_required,
        )
        .values(
            balance_units=SmsWallet.balance_units - units,
            reserved_units=SmsWallet.reserved_units + units,
            balance_toman=SmsWallet.balance_toman - cost_toman,
            updated_at=now,
        )
    )
    if res.rowcount != 1:
        await session.refresh(wallet)
        await _maybe_emit_low_balance_alert(session, wallet)
        raise InsufficientSmsBalanceError(
            "موجودی کیف‌پول پیامک کافی نیست.",
            wallet_id=wallet.id,
            bucket=wallet.bucket,
            available_units=int(wallet.balance_units),
            required_units=min_required,
        )
    await session.refresh(wallet)
    ledger = SmsLedger(
        wallet_id=wallet.id,
        entry_type="reserve",
        category=_normalize_category(category),
        delta_units=-units,
        balance_after_units=int(wallet.balance_units),
        delta_toman=-cost_toman,
        balance_after_toman=int(wallet.balance_toman),
        idempotency_key=f"sms_reserve:{delivery_id}:{wallet.id}",
        reference_type="sms_delivery",
        reference_id=delivery_id,
        description=description[:255],
        actor="system",
        created_at=now,
    )
    session.add(ledger)
    await session.flush()
    return ledger


async def _settle_wallet_units(
    session: AsyncSession,
    *,
    wallet: SmsWallet,
    units: int,
    cost_toman: int,
) -> None:
    now = _utcnow()
    await session.execute(
        update(SmsWallet)
        .where(SmsWallet.id == wallet.id)
        .values(
            reserved_units=func.max(0, SmsWallet.reserved_units - units),
            lifetime_debited_units=SmsWallet.lifetime_debited_units + units,
            lifetime_cost_toman=SmsWallet.lifetime_cost_toman + cost_toman,
            updated_at=now,
        )
    )
    await session.refresh(wallet)
    await _maybe_emit_low_balance_alert(session, wallet)


async def _refund_wallet_units(
    session: AsyncSession,
    *,
    wallet: SmsWallet,
    units: int,
    cost_toman: int,
    category: str,
    delivery_id: str,
    reason: str,
) -> SmsLedger:
    idem = f"sms_refund:{delivery_id}:{wallet.id}"
    existing = await session.scalar(select(SmsLedger).where(SmsLedger.idempotency_key == idem))
    if existing is not None:
        return existing
    now = _utcnow()
    await session.execute(
        update(SmsWallet)
        .where(SmsWallet.id == wallet.id)
        .values(
            balance_units=SmsWallet.balance_units + units,
            reserved_units=func.max(0, SmsWallet.reserved_units - units),
            balance_toman=SmsWallet.balance_toman + cost_toman,
            updated_at=now,
        )
    )
    await session.refresh(wallet)
    refund_row = SmsLedger(
        wallet_id=wallet.id,
        entry_type="refund",
        category=_normalize_category(category),
        delta_units=units,
        balance_after_units=int(wallet.balance_units),
        delta_toman=cost_toman,
        balance_after_toman=int(wallet.balance_toman),
        idempotency_key=idem,
        reference_type="sms_delivery",
        reference_id=delivery_id,
        description=f"بازگشت خودکار پیامک ناموفق: {reason}"[:255],
        actor="system",
        created_at=now,
    )
    session.add(refund_row)
    await session.flush()
    return refund_row


async def send_tracked_otp(
    session: AsyncSession,
    *,
    phone_number: str,
    code: str,
    purpose: str = "login",
    user_id: str | None = None,
    settings: Settings | None = None,
    provider: SmsProvider | None = None,
    commit: bool = True,
) -> tuple[SmsDeliveryResult, SmsDeliveryLog]:
    """Send an OTP SMS charged strictly against the isolated ``system_otp`` pool.

    Exhausting ``system_general`` (promotional/report SMS) can NEVER block OTP login.
    Failed deliveries automatically refund the reserved unit & Toman in ``sms_ledger``.
    """
    cfg = settings or get_settings()
    sms_provider = provider if provider is not None else get_sms_provider(cfg)
    provider_name = str(getattr(sms_provider, "provider_name", None) or getattr(cfg, "sms_provider", "unknown"))

    otp_wallet, _ = await ensure_sms_defaults(session)
    tariff = await resolve_sms_tariff(session, provider=provider_name, category="otp")
    unit_cost = int(tariff.cost_per_segment_toman) if tariff is not None else 250
    segments = 1
    total_cost = segments * unit_cost

    now = _utcnow()
    delivery_id = str(uuid4())
    masked = _mask_phone(phone_number)
    phash = _hash_phone(phone_number)

    try:
        reserve_row = await _reserve_wallet_units(
            session,
            wallet=otp_wallet,
            units=segments,
            cost_toman=total_cost,
            category="otp",
            delivery_id=delivery_id,
            respect_critical_reserve=False,
            description=f"رزرو پیامک OTP ({purpose}) برای {masked}",
        )
    except InsufficientSmsBalanceError as exc:
        blocked = SmsDeliveryLog(
            id=delivery_id,
            wallet_id=otp_wallet.id,
            user_id=user_id,
            recipient_masked=masked,
            recipient_hash=phash,
            category="otp",
            purpose=purpose[:48],
            provider=provider_name[:32],
            segment_count=segments,
            unit_cost_toman=unit_cost,
            total_cost_toman=0,
            status="blocked_low_balance",
            error_detail=str(exc)[:255],
            created_at=now,
            updated_at=now,
        )
        session.add(blocked)
        await session.flush()
        if commit:
            await session.commit()
        raise

    log_row = SmsDeliveryLog(
        id=delivery_id,
        wallet_id=otp_wallet.id,
        user_id=user_id,
        recipient_masked=masked,
        recipient_hash=phash,
        category="otp",
        purpose=purpose[:48],
        provider=provider_name[:32],
        segment_count=segments,
        unit_cost_toman=unit_cost,
        total_cost_toman=total_cost,
        status="pending",
        ledger_reserve_id=reserve_row.id,
        created_at=now,
        updated_at=now,
    )
    session.add(log_row)
    await session.flush()

    try:
        result = await sms_provider.send_otp(phone_number=phone_number, code=code)
        if not getattr(result, "delivered", False):
            raise RuntimeError("پروایدر پیامک وضعیت تحویل ناموفق برگرداند.")
    except Exception as exc:  # noqa: BLE001
        refund_row = await _refund_wallet_units(
            session,
            wallet=otp_wallet,
            units=segments,
            cost_toman=total_cost,
            category="otp",
            delivery_id=delivery_id,
            reason=str(exc) or exc.__class__.__name__,
        )
        log_row.status = "refunded"
        log_row.error_detail = (str(exc) or exc.__class__.__name__)[:255]
        log_row.ledger_refund_id = refund_row.id
        log_row.updated_at = _utcnow()
        await session.flush()
        if commit:
            await session.commit()
        raise

    await _settle_wallet_units(
        session, wallet=otp_wallet, units=segments, cost_toman=total_cost
    )
    log_row.provider = str(result.provider or provider_name)[:32]
    log_row.provider_message_id = (result.message_id or "")[:128] or None
    log_row.status = "sent"
    log_row.updated_at = _utcnow()
    await session.flush()
    if commit:
        await session.commit()
    return result, log_row


async def send_tracked_sms(
    session: AsyncSession,
    *,
    phone_number: str,
    message: str,
    category: str = "notification",
    purpose: str | None = None,
    user_id: str | None = None,
    settings: Settings | None = None,
    provider: SmsProvider | None = None,
    charge_user_wallet: bool = False,
    commit: bool = False,
) -> tuple[SmsDeliveryResult, SmsDeliveryLog]:
    """Send a general/notification/report/promotional SMS with atomic reserve + auto-refund."""
    cfg = settings or get_settings()
    sms_provider = provider if provider is not None else get_sms_provider(cfg)
    provider_name = str(getattr(sms_provider, "provider_name", None) or getattr(cfg, "sms_provider", "unknown"))

    cat = _normalize_category(category)
    otp_wallet, general_wallet = await ensure_sms_defaults(session)
    platform_wallet = otp_wallet if cat in OTP_CATEGORIES else general_wallet

    tariff = await resolve_sms_tariff(session, provider=provider_name, category=cat)
    segments = calculate_sms_segments(message, tariff)
    unit_cost = int(tariff.cost_per_segment_toman) if tariff is not None else 250
    total_cost = segments * unit_cost

    now = _utcnow()
    delivery_id = str(uuid4())
    masked = _mask_phone(phone_number)
    phash = _hash_phone(phone_number)
    respect_floor = cat == "promotional"

    user_wallet: SmsWallet | None = None
    user_reserved = False
    try:
        reserve_row = await _reserve_wallet_units(
            session,
            wallet=platform_wallet,
            units=segments,
            cost_toman=total_cost,
            category=cat,
            delivery_id=delivery_id,
            respect_critical_reserve=respect_floor,
            description=f"رزرو پیامک ({cat}) برای {masked} ({segments} بخش)",
        )
        if charge_user_wallet and user_id:
            user_wallet = await get_or_create_user_sms_wallet(session, user_id)
            try:
                await _reserve_wallet_units(
                    session,
                    wallet=user_wallet,
                    units=segments,
                    cost_toman=0,
                    category=cat,
                    delivery_id=delivery_id,
                    respect_critical_reserve=False,
                    description=f"مصرف سهمیه پیامک ({cat})",
                )
                user_reserved = True
            except InsufficientSmsBalanceError:
                await _refund_wallet_units(
                    session,
                    wallet=platform_wallet,
                    units=segments,
                    cost_toman=total_cost,
                    category=cat,
                    delivery_id=delivery_id,
                    reason="اتمام سهمیه پیامک کاربر",
                )
                raise
    except InsufficientSmsBalanceError as exc:
        blocked = SmsDeliveryLog(
            id=delivery_id,
            wallet_id=exc.wallet_id,
            user_id=user_id,
            recipient_masked=masked,
            recipient_hash=phash,
            category=cat,
            purpose=(purpose or cat)[:48],
            provider=provider_name[:32],
            segment_count=segments,
            unit_cost_toman=unit_cost,
            total_cost_toman=0,
            status="blocked_low_balance",
            error_detail=str(exc)[:255],
            created_at=now,
            updated_at=now,
        )
        session.add(blocked)
        await session.flush()
        if commit:
            await session.commit()
        raise

    log_row = SmsDeliveryLog(
        id=delivery_id,
        wallet_id=platform_wallet.id,
        user_id=user_id,
        recipient_masked=masked,
        recipient_hash=phash,
        category=cat,
        purpose=(purpose or cat)[:48],
        provider=provider_name[:32],
        segment_count=segments,
        unit_cost_toman=unit_cost,
        total_cost_toman=total_cost,
        status="pending",
        ledger_reserve_id=reserve_row.id,
        created_at=now,
        updated_at=now,
    )
    session.add(log_row)
    await session.flush()

    try:
        result = await sms_provider.send_text(phone_number=phone_number, message=message)
        if not getattr(result, "delivered", False):
            raise RuntimeError("پروایدر پیامک وضعیت تحویل ناموفق برگرداند.")
    except Exception as exc:  # noqa: BLE001
        reason = str(exc) or exc.__class__.__name__
        refund_row = await _refund_wallet_units(
            session,
            wallet=platform_wallet,
            units=segments,
            cost_toman=total_cost,
            category=cat,
            delivery_id=delivery_id,
            reason=reason,
        )
        if user_reserved and user_wallet is not None:
            await _refund_wallet_units(
                session,
                wallet=user_wallet,
                units=segments,
                cost_toman=0,
                category=cat,
                delivery_id=delivery_id,
                reason=reason,
            )
        log_row.status = "refunded"
        log_row.error_detail = reason[:255]
        log_row.ledger_refund_id = refund_row.id
        log_row.updated_at = _utcnow()
        await session.flush()
        if commit:
            await session.commit()
        raise

    await _settle_wallet_units(
        session, wallet=platform_wallet, units=segments, cost_toman=total_cost
    )
    if user_reserved and user_wallet is not None:
        await _settle_wallet_units(session, wallet=user_wallet, units=segments, cost_toman=0)

    log_row.provider = str(result.provider or provider_name)[:32]
    log_row.provider_message_id = (result.message_id or "")[:128] or None
    log_row.status = "sent"
    log_row.updated_at = _utcnow()
    await session.flush()
    if commit:
        await session.commit()
    return result, log_row


async def reconcile_sms_wallet(session: AsyncSession, wallet_id: int) -> dict[str, Any]:
    wallet = await session.get(SmsWallet, wallet_id)
    if wallet is None:
        raise ValueError("کیف‌پول پیامک یافت نشد.")
    row = (
        await session.execute(
            select(
                func.coalesce(func.sum(SmsLedger.delta_units), 0),
                func.coalesce(func.sum(SmsLedger.delta_toman), 0),
                func.count(SmsLedger.id),
            ).where(SmsLedger.wallet_id == wallet_id)
        )
    ).one()
    sum_units = int(row[0] or 0)
    sum_toman = int(row[1] or 0)
    entries = int(row[2] or 0)
    ok = (sum_units == int(wallet.balance_units)) and (sum_toman == int(wallet.balance_toman))
    return {
        "wallet_id": wallet.id,
        "balance_units": int(wallet.balance_units),
        "ledger_sum_units": sum_units,
        "balance_toman": int(wallet.balance_toman),
        "ledger_sum_toman": sum_toman,
        "entry_count": entries,
        "reconciled": ok,
    }


def serialize_sms_wallet(
    wallet: SmsWallet,
    *,
    reconciled: bool | None = None,
) -> dict[str, Any]:
    low = int(wallet.balance_units) <= int(wallet.low_balance_threshold_units)
    critical = int(wallet.balance_units) <= int(wallet.critical_reserve_units)
    data: dict[str, Any] = {
        "id": wallet.id,
        "owner_type": wallet.owner_type,
        "owner_id": wallet.owner_id,
        "title_fa": wallet.title_fa,
        "bucket": wallet.bucket,
        "balance_units": int(wallet.balance_units),
        "reserved_units": int(wallet.reserved_units),
        "balance_toman": int(wallet.balance_toman),
        "low_balance_threshold_units": int(wallet.low_balance_threshold_units),
        "critical_reserve_units": int(wallet.critical_reserve_units),
        "is_low_balance": low,
        "is_critical_balance": critical,
        "low_balance_alert_sent_at": _utc(wallet.low_balance_alert_sent_at).isoformat()
        if wallet.low_balance_alert_sent_at
        else None,
        "lifetime_credited_units": int(wallet.lifetime_credited_units),
        "lifetime_debited_units": int(wallet.lifetime_debited_units),
        "lifetime_cost_toman": int(wallet.lifetime_cost_toman),
        "is_active": bool(wallet.is_active),
        "updated_at": _utc(wallet.updated_at).isoformat() if wallet.updated_at else None,
    }
    if reconciled is not None:
        data["reconciled"] = reconciled
    return data


def serialize_sms_ledger(row: SmsLedger) -> dict[str, Any]:
    return {
        "id": row.id,
        "wallet_id": row.wallet_id,
        "entry_type": row.entry_type,
        "category": row.category,
        "delta_units": int(row.delta_units),
        "balance_after_units": int(row.balance_after_units),
        "delta_toman": int(row.delta_toman),
        "balance_after_toman": int(row.balance_after_toman),
        "idempotency_key": row.idempotency_key,
        "reference_type": row.reference_type,
        "reference_id": row.reference_id,
        "description": row.description,
        "actor": row.actor,
        "created_at": _utc(row.created_at).isoformat() if row.created_at else None,
    }


def serialize_sms_delivery(row: SmsDeliveryLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "wallet_id": row.wallet_id,
        "user_id": row.user_id,
        "recipient_masked": row.recipient_masked,
        "category": row.category,
        "purpose": row.purpose,
        "provider": row.provider,
        "provider_message_id": row.provider_message_id,
        "segment_count": int(row.segment_count),
        "unit_cost_toman": int(row.unit_cost_toman),
        "total_cost_toman": int(row.total_cost_toman),
        "status": row.status,
        "error_detail": row.error_detail,
        "ledger_reserve_id": row.ledger_reserve_id,
        "ledger_refund_id": row.ledger_refund_id,
        "created_at": _utc(row.created_at).isoformat() if row.created_at else None,
        "updated_at": _utc(row.updated_at).isoformat() if row.updated_at else None,
    }


def serialize_sms_tariff(row: SmsTariffRule) -> dict[str, Any]:
    return {
        "id": row.id,
        "provider": row.provider,
        "category": row.category,
        "cost_per_segment_toman": int(row.cost_per_segment_toman),
        "max_chars_fa_single": int(row.max_chars_fa_single),
        "max_chars_fa_multi": int(row.max_chars_fa_multi),
        "max_chars_en_single": int(row.max_chars_en_single),
        "max_chars_en_multi": int(row.max_chars_en_multi),
        "is_active": bool(row.is_active),
        "note": row.note,
        "updated_at": _utc(row.updated_at).isoformat() if row.updated_at else None,
    }


async def upsert_sms_tariff(
    session: AsyncSession,
    *,
    provider: str,
    category: str,
    cost_per_segment_toman: int,
    max_chars_fa_single: int = 70,
    max_chars_fa_multi: int = 67,
    max_chars_en_single: int = 160,
    max_chars_en_multi: int = 153,
    is_active: bool = True,
    note: str | None = None,
) -> SmsTariffRule:
    prov = provider.strip().lower()
    cat = "*" if category.strip() == "*" else _normalize_category(category)
    existing = await session.scalar(
        select(SmsTariffRule).where(
            SmsTariffRule.provider == prov,
            SmsTariffRule.category == cat,
        )
    )
    now = _utcnow()
    if existing is None:
        existing = SmsTariffRule(
            provider=prov,
            category=cat,
            cost_per_segment_toman=cost_per_segment_toman,
            max_chars_fa_single=max_chars_fa_single,
            max_chars_fa_multi=max_chars_fa_multi,
            max_chars_en_single=max_chars_en_single,
            max_chars_en_multi=max_chars_en_multi,
            is_active=is_active,
            note=(note or "").strip()[:255] or None,
            updated_at=now,
        )
        session.add(existing)
    else:
        existing.cost_per_segment_toman = cost_per_segment_toman
        existing.max_chars_fa_single = max_chars_fa_single
        existing.max_chars_fa_multi = max_chars_fa_multi
        existing.max_chars_en_single = max_chars_en_single
        existing.max_chars_en_multi = max_chars_en_multi
        existing.is_active = is_active
        if note is not None:
            existing.note = note.strip()[:255] or None
        existing.updated_at = now
    await session.flush()
    return existing


async def build_sms_overview(session: AsyncSession) -> dict[str, Any]:
    otp_wallet, general_wallet = await ensure_sms_defaults(session)
    now = _utcnow()
    since_24h = now - timedelta(hours=24)
    since_30d = now - timedelta(days=30)

    otp_rec = await reconcile_sms_wallet(session, otp_wallet.id)
    gen_rec = await reconcile_sms_wallet(session, general_wallet.id)

    status_rows = (
        await session.execute(
            select(
                SmsDeliveryLog.status,
                func.count(SmsDeliveryLog.id),
                func.coalesce(func.sum(SmsDeliveryLog.segment_count), 0),
                func.coalesce(func.sum(SmsDeliveryLog.total_cost_toman), 0),
            )
            .where(SmsDeliveryLog.created_at >= since_30d)
            .group_by(SmsDeliveryLog.status)
        )
    ).all()
    by_status = {
        str(st): {
            "count": int(cnt or 0),
            "segments": int(seg or 0),
            "cost_toman": int(cost or 0),
        }
        for st, cnt, seg, cost in status_rows
    }

    cat_rows = (
        await session.execute(
            select(
                SmsDeliveryLog.category,
                func.count(SmsDeliveryLog.id),
                func.coalesce(func.sum(SmsDeliveryLog.total_cost_toman), 0),
            )
            .where(SmsDeliveryLog.created_at >= since_30d)
            .group_by(SmsDeliveryLog.category)
        )
    ).all()
    by_category = {
        str(cat): {"count": int(cnt or 0), "cost_toman": int(cost or 0)}
        for cat, cnt, cost in cat_rows
    }

    last_24h_count = int(
        await session.scalar(
            select(func.count(SmsDeliveryLog.id)).where(SmsDeliveryLog.created_at >= since_24h)
        )
        or 0
    )
    user_wallets_count = int(
        await session.scalar(
            select(func.count(SmsWallet.id)).where(SmsWallet.owner_type == USER_OWNER_TYPE)
        )
        or 0
    )
    user_wallets_units = int(
        await session.scalar(
            select(func.coalesce(func.sum(SmsWallet.balance_units), 0)).where(
                SmsWallet.owner_type == USER_OWNER_TYPE
            )
        )
        or 0
    )

    alerts: list[dict[str, Any]] = []
    for w in (otp_wallet, general_wallet):
        if int(w.balance_units) <= int(w.low_balance_threshold_units):
            alerts.append(
                {
                    "wallet_id": w.id,
                    "owner_id": w.owner_id,
                    "bucket": w.bucket,
                    "severity": "critical"
                    if int(w.balance_units) <= int(w.critical_reserve_units)
                    else "warning",
                    "message_fa": (
                        f"موجودی «{w.title_fa}» به {int(w.balance_units)} واحد رسیده است "
                        f"(آستانه هشدار: {int(w.low_balance_threshold_units)} واحد)."
                    ),
                }
            )

    plan_counts_rows = (
        await session.execute(
            select(User.plan_code, func.count(User.id))
            .where(User.deleted_at.is_(None))
            .group_by(User.plan_code)
        )
    ).all()
    subscribers_by_plan = {str(code or "trial"): int(cnt or 0) for code, cnt in plan_counts_rows}

    total_sent_cost_30d = int(
        sum(
            v["cost_toman"]
            for k, v in by_status.items()
            if k in {"sent", "delivered"}
        )
    )
    return {
        "otp_wallet": serialize_sms_wallet(otp_wallet, reconciled=otp_rec["reconciled"]),
        "general_wallet": serialize_sms_wallet(general_wallet, reconciled=gen_rec["reconciled"]),
        "all_platform_reconciled": bool(otp_rec["reconciled"] and gen_rec["reconciled"]),
        "otp_isolated": True,
        "user_wallets_count": user_wallets_count,
        "user_wallets_total_units": user_wallets_units,
        "deliveries_24h": last_24h_count,
        "deliveries_30d_by_status": by_status,
        "deliveries_30d_by_category": by_category,
        "total_spend_30d_toman": total_sent_cost_30d,
        "alerts": alerts,
        "subscribers_by_plan": subscribers_by_plan,
    }


async def migrate_legacy_plan_users(
    session: AsyncSession,
    *,
    dry_run: bool = True,
    include_trial_to_gift: bool = False,
) -> dict[str, Any]:
    """Safely map legacy subscribers (``normal/pro/vip``) onto the 4 official Blueprint plans.

    Preserves remaining tokens, AI Credits, SMS balance, and expiration date untouched.
    """
    from app.services.auth_billing_service import LEGACY_TO_CANONICAL_PLAN, get_or_init_plans

    plans = await get_or_init_plans(session)
    plans_by_code = {p.code: p for p in plans}

    mapping: dict[str, str] = {
        "normal": LEGACY_TO_CANONICAL_PLAN["normal"],
        "pro": LEGACY_TO_CANONICAL_PLAN["pro"],
        "vip": LEGACY_TO_CANONICAL_PLAN["vip"],
    }
    if include_trial_to_gift:
        mapping["trial"] = "gift"

    breakdown: dict[str, dict[str, Any]] = {}
    total_affected = 0

    for old_code, new_code in mapping.items():
        target_plan: Plan | None = plans_by_code.get(new_code)
        users = list(
            (
                await session.scalars(
                    select(User).where(User.plan_code == old_code, User.deleted_at.is_(None))
                )
            ).all()
        )
        cnt = len(users)
        total_affected += cnt
        breakdown[old_code] = {
            "target_code": new_code,
            "target_name": target_plan.name if target_plan else new_code,
            "count": cnt,
            "migrated": 0 if dry_run else cnt,
        }
        if not dry_run and target_plan is not None and cnt > 0:
            for u in users:
                u.plan_code = target_plan.code
                u.plan_id = target_plan.id
                u.plan_title = target_plan.name
    if not dry_run:
        await session.flush()

    return {
        "dry_run": dry_run,
        "include_trial_to_gift": include_trial_to_gift,
        "total_affected": total_affected,
        "breakdown": breakdown,
    }
