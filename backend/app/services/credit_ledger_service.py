"""AI Credit Ledger, Model Pricing Catalog & P&L Service (Phase 7 — T7.1 to T7.4).

Guarantees:
1. Zero hardcoded pricing inside ``ai_gateway.py`` — all per-model USD rates & FX
   live in ``model_pricing_catalog`` (admin-editable via ``/api/v1/admin/credits/pricing``).
2. Strict append-only ``ai_credit_ledger`` with unique ``idempotency_key``.
3. Race-safe atomic ``reserve`` -> ``settle`` / ``refund`` using row locking
   (``SELECT ... FOR UPDATE`` on PostgreSQL) AND conditional atomic
   ``UPDATE ... WHERE balance_credits >= :amount``.
4. Mathematical invariant: for every user at every instant,
   ``SUM(ai_credit_ledger.delta_credits) == ai_credit_wallets.balance_credits``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import PaymentTransaction, User
from app.models.credits import (
    AiCreditLedger,
    AiCreditWallet,
    CreditConversionRule,
    LedgerImmutabilityError,
    ModelPricingCatalog,
)
from app.models.governance import AiAuditLog

logger = logging.getLogger(__name__)

__all__ = [
    "LedgerImmutabilityError",
    "InsufficientCreditsError",
    "ReservationNotFoundError",
    "CostBreakdown",
    "SEED_MODEL_PRICING",
    "SEED_CONVERSION_RULES",
    "ensure_pricing_seeded",
    "get_cached_default_rates",
    "calculate_ai_cost",
    "get_or_create_wallet",
    "migrate_all_legacy_balances",
    "credit_wallet",
    "debit_wallet",
    "reserve_credits",
    "settle_reservation",
    "refund_reservation",
    "reconcile_wallets",
    "get_admin_pnl_report",
    "get_user_billing_statement",
    "serialize_pricing",
    "serialize_rule",
    "serialize_wallet",
    "serialize_ledger",
]


class InsufficientCreditsError(ValueError):
    """Raised when a wallet lacks enough available AI Credits for a debit/reserve."""


class ParentCreditLimitError(InsufficientCreditsError):
    """Raised when an active guardian's daily/monthly AI Credit cap blocks a reserve."""


class ReservationNotFoundError(ValueError):
    """Raised when settling or refunding an unknown reservation key."""


@dataclass(frozen=True)
class CostBreakdown:
    model_key_matched: str
    cost_usd: float
    cost_toman: int
    credits: int
    usd_to_toman_rate: int
    input_usd_per_1m: float
    output_usd_per_1m: float
    audio_usd_per_min: float
    image_usd_per_unit: float
    rule_code: str


# Initial catalog seeded once into ``model_pricing_catalog`` (admins can edit every row).
SEED_MODEL_PRICING: tuple[dict[str, Any], ...] = (
    {
        "model_key": "default",
        "provider_type": "*",
        "display_name": "نرخ پیش‌فرض مدل‌های ثبت‌نشده",
        "input_usd_per_1m": 1.00,
        "output_usd_per_1m": 4.00,
        "audio_usd_per_min": 0.006,
        "image_usd_per_unit": 0.004,
        "usd_to_toman_rate": 70000,
        "notes": "در صورت نبودن ردیف اختصاصی مدل در کاتالوگ استفاده می‌شود.",
    },
    {
        "model_key": "gpt-4o",
        "provider_type": "openai",
        "display_name": "OpenAI GPT-4o",
        "input_usd_per_1m": 2.50,
        "output_usd_per_1m": 10.00,
        "audio_usd_per_min": 0.0,
        "image_usd_per_unit": 0.005,
        "usd_to_toman_rate": 70000,
    },
    {
        "model_key": "gpt-4o-mini",
        "provider_type": "openai",
        "display_name": "OpenAI GPT-4o mini",
        "input_usd_per_1m": 0.15,
        "output_usd_per_1m": 0.60,
        "audio_usd_per_min": 0.0,
        "image_usd_per_unit": 0.001,
        "usd_to_toman_rate": 70000,
    },
    {
        "model_key": "claude-3-5-sonnet",
        "provider_type": "anthropic",
        "display_name": "Claude 3.5 Sonnet",
        "input_usd_per_1m": 3.00,
        "output_usd_per_1m": 15.00,
        "audio_usd_per_min": 0.0,
        "image_usd_per_unit": 0.0048,
        "usd_to_toman_rate": 70000,
    },
    {
        "model_key": "gemini-2.0-flash",
        "provider_type": "gemini",
        "display_name": "Google Gemini 2.0 Flash",
        "input_usd_per_1m": 0.10,
        "output_usd_per_1m": 0.40,
        "audio_usd_per_min": 0.002,
        "image_usd_per_unit": 0.0008,
        "usd_to_toman_rate": 70000,
    },
    {
        "model_key": "BAAI/bge-m3",
        "provider_type": "local",
        "display_name": "Local Embedding BAAI/bge-m3",
        "input_usd_per_1m": 0.0,
        "output_usd_per_1m": 0.0,
        "audio_usd_per_min": 0.0,
        "image_usd_per_unit": 0.0,
        "usd_to_toman_rate": 70000,
        "notes": "مدل محلی امبدینگ (هزینه پروایدر خارجی صفر).",
    },
    {
        "model_key": "whisper-1",
        "provider_type": "openai",
        "display_name": "Whisper STT",
        "input_usd_per_1m": 0.0,
        "output_usd_per_1m": 0.0,
        "audio_usd_per_min": 0.006,
        "image_usd_per_unit": 0.0,
        "usd_to_toman_rate": 70000,
    },
    {
        "model_key": "tts-1",
        "provider_type": "openai",
        "display_name": "OpenAI TTS-1",
        "input_usd_per_1m": 15.00,
        "output_usd_per_1m": 0.0,
        "audio_usd_per_min": 0.015,
        "image_usd_per_unit": 0.0,
        "usd_to_toman_rate": 70000,
    },
)

SEED_CONVERSION_RULES: tuple[dict[str, Any], ...] = (
    {
        "rule_code": "default",
        "title": "قانون پایهٔ تبدیل هزینه واقعی به AI Credit",
        "credits_per_usd": 1000.0,
        "margin_multiplier": 1.25,
        "toman_per_credit": 90.0,
        "legacy_tokens_per_credit": 10.0,
        "min_charge_credits": 1,
    },
)

# Lightweight snapshot of last DB-loaded default row for pure-sync helper compatibility.
_last_default_snapshot: tuple[float, float] = (1.00, 4.00)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_cached_default_rates() -> tuple[float, float]:
    """Return the most recently loaded DB default (input_usd_per_1m, output_usd_per_1m)."""
    return _last_default_snapshot


def _is_postgres(session: AsyncSession) -> bool:
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


async def ensure_pricing_seeded(session: AsyncSession) -> None:
    """Idempotently seed baseline pricing catalog & conversion rule with minimal queries."""
    existing_models = set(
        (await session.scalars(select(ModelPricingCatalog.model_key))).all()
    )
    now = _utcnow()
    added = False
    for entry in SEED_MODEL_PRICING:
        if entry["model_key"] not in existing_models:
            session.add(
                ModelPricingCatalog(
                    model_key=entry["model_key"],
                    provider_type=entry["provider_type"],
                    display_name=entry["display_name"],
                    input_usd_per_1m=entry["input_usd_per_1m"],
                    output_usd_per_1m=entry["output_usd_per_1m"],
                    audio_usd_per_min=entry["audio_usd_per_min"],
                    image_usd_per_unit=entry["image_usd_per_unit"],
                    usd_to_toman_rate=entry["usd_to_toman_rate"],
                    is_active=True,
                    notes=entry.get("notes"),
                    updated_by="system_seed",
                    created_at=now,
                    updated_at=now,
                )
            )
            added = True

    existing_rules = set(
        (await session.scalars(select(CreditConversionRule.rule_code))).all()
    )
    for rule in SEED_CONVERSION_RULES:
        if rule["rule_code"] not in existing_rules:
            session.add(
                CreditConversionRule(
                    rule_code=rule["rule_code"],
                    title=rule["title"],
                    credits_per_usd=rule["credits_per_usd"],
                    margin_multiplier=rule["margin_multiplier"],
                    toman_per_credit=rule["toman_per_credit"],
                    legacy_tokens_per_credit=rule["legacy_tokens_per_credit"],
                    min_charge_credits=rule["min_charge_credits"],
                    is_active=True,
                    updated_by="system_seed",
                    created_at=now,
                    updated_at=now,
                )
            )
            added = True

    if added:
        await session.flush()


async def _resolve_pricing_row(
    session: AsyncSession, model_name: str | None
) -> ModelPricingCatalog:
    global _last_default_snapshot
    await ensure_pricing_seeded(session)

    rows = (
        await session.scalars(
            select(ModelPricingCatalog).where(ModelPricingCatalog.is_active.is_(True))
        )
    ).all()
    by_lower = {r.model_key.casefold(): r for r in rows}
    default_row = by_lower.get("default")
    if default_row is not None:
        _last_default_snapshot = (
            float(default_row.input_usd_per_1m),
            float(default_row.output_usd_per_1m),
        )

    cleaned = (model_name or "").strip().casefold()
    if cleaned:
        # 1. Exact match
        if cleaned in by_lower:
            return by_lower[cleaned]
        # 2. Strip provider prefix (e.g. "openai/gpt-4o-mini" -> "gpt-4o-mini")
        tail = cleaned.split("/")[-1]
        if tail in by_lower:
            return by_lower[tail]
        # 3. Longest prefix match (e.g. "gpt-4o-mini-2024-07-18" -> "gpt-4o-mini")
        candidates = [
            r
            for k, r in by_lower.items()
            if k != "default" and (cleaned.startswith(k) or tail.startswith(k))
        ]
        if candidates:
            candidates.sort(key=lambda r: len(r.model_key), reverse=True)
            return candidates[0]

    if default_row is not None:
        return default_row
    # If an admin deactivated "default", read even inactive default row transparently.
    any_default = await session.scalar(
        select(ModelPricingCatalog).where(ModelPricingCatalog.model_key == "default")
    )
    if any_default is not None:
        return any_default
    return rows[0]


async def _resolve_conversion_rule(
    session: AsyncSession, rule_code: str = "default"
) -> CreditConversionRule:
    await ensure_pricing_seeded(session)
    row = await session.scalar(
        select(CreditConversionRule).where(
            CreditConversionRule.rule_code == rule_code,
            CreditConversionRule.is_active.is_(True),
        )
    )
    if row is not None:
        return row
    fallback = await session.scalar(
        select(CreditConversionRule).where(CreditConversionRule.rule_code == "default")
    )
    assert fallback is not None
    return fallback


async def calculate_ai_cost(
    session: AsyncSession,
    *,
    model_name: str | None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    audio_seconds: float = 0.0,
    image_count: int = 0,
    rule_code: str = "default",
) -> CostBreakdown:
    """Compute exact provider cost (USD & Toman) and integer AI Credits from DB catalog."""
    pricing = await _resolve_pricing_row(session, model_name)
    rule = await _resolve_conversion_rule(session, rule_code)

    t_in = max(0, int(tokens_in or 0))
    t_out = max(0, int(tokens_out or 0))
    a_min = max(0.0, float(audio_seconds or 0.0)) / 60.0
    imgs = max(0, int(image_count or 0))

    raw_usd = (
        (t_in / 1_000_000.0) * float(pricing.input_usd_per_1m)
        + (t_out / 1_000_000.0) * float(pricing.output_usd_per_1m)
        + a_min * float(pricing.audio_usd_per_min)
        + imgs * float(pricing.image_usd_per_unit)
    )
    # Keep tiny non-zero token calls representable (> 0) for accurate observability.
    cost_usd = round(raw_usd, 8)
    if raw_usd > 0 and cost_usd == 0:
        cost_usd = 1e-8

    fx = max(1, int(pricing.usd_to_toman_rate or 70000))
    cost_toman = int(math.ceil(cost_usd * fx)) if cost_usd > 0 else 0

    if cost_usd <= 0:
        credits = 0
    else:
        raw_credits = cost_usd * float(rule.credits_per_usd) * float(rule.margin_multiplier)
        credits = max(int(rule.min_charge_credits or 0), int(math.ceil(raw_credits)))

    return CostBreakdown(
        model_key_matched=pricing.model_key,
        cost_usd=cost_usd,
        cost_toman=cost_toman,
        credits=credits,
        usd_to_toman_rate=fx,
        input_usd_per_1m=float(pricing.input_usd_per_1m),
        output_usd_per_1m=float(pricing.output_usd_per_1m),
        audio_usd_per_min=float(pricing.audio_usd_per_min),
        image_usd_per_unit=float(pricing.image_usd_per_unit),
        rule_code=rule.rule_code,
    )


def _legacy_tokens_to_credits(tokens: int, rule: CreditConversionRule) -> int:
    clean = max(0, int(tokens or 0))
    if clean == 0:
        return 0
    ratio = max(0.0001, float(rule.legacy_tokens_per_credit or 10.0))
    return max(1, int(math.ceil(clean / ratio)))


async def get_or_create_wallet(
    session: AsyncSession,
    user_id: str,
    *,
    auto_migrate_legacy: bool = True,
    actor: str = "system",
) -> AiCreditWallet:
    """Return user's wallet, creating it idempotently and optionally recording opening balance."""
    wallet = await session.scalar(
        select(AiCreditWallet).where(AiCreditWallet.user_id == user_id)
    )
    if wallet is None:
        now = _utcnow()
        wallet = AiCreditWallet(
            user_id=user_id,
            balance_credits=0,
            reserved_credits=0,
            lifetime_credited=0,
            lifetime_debited=0,
            legacy_migrated_at=None,
            created_at=now,
            updated_at=now,
        )
        try:
            async with session.begin_nested():
                session.add(wallet)
                await session.flush()
        except IntegrityError:
            wallet = await session.scalar(
                select(AiCreditWallet).where(AiCreditWallet.user_id == user_id)
            )
            assert wallet is not None

    if auto_migrate_legacy and wallet.legacy_migrated_at is None:
        user = await session.get(User, user_id)
        if user is not None:
            rule = await _resolve_conversion_rule(session)
            opening = _legacy_tokens_to_credits(int(user.tokens_remaining or 0), rule)
            idem_key = f"legacy_opening:{user_id}"
            existing = await session.scalar(
                select(AiCreditLedger).where(AiCreditLedger.idempotency_key == idem_key)
            )
            now = _utcnow()
            if existing is None and opening > 0:
                await credit_wallet(
                    session,
                    user_id=user_id,
                    amount_credits=opening,
                    entry_type="opening_balance",
                    idempotency_key=idem_key,
                    reference_type="legacy_migration",
                    reference_id=user_id,
                    description=f"مهاجرت موجودی اولیه از {user.tokens_remaining} توکن قدیمی",
                    actor=actor,
                    auto_migrate_legacy=False,
                )
            await session.execute(
                update(AiCreditWallet)
                .where(
                    AiCreditWallet.id == wallet.id,
                    AiCreditWallet.legacy_migrated_at.is_(None),
                )
                .values(legacy_migrated_at=now, updated_at=now)
            )
            await session.refresh(wallet)

    return wallet


async def migrate_all_legacy_balances(
    session: AsyncSession,
    *,
    actor: str = "admin",
    dry_run: bool = False,
) -> dict[str, Any]:
    """T7.3: Idempotently migrate ``users.tokens_remaining`` into ``opening_balance`` ledger rows."""
    rule = await _resolve_conversion_rule(session)
    users = (await session.scalars(select(User).order_by(User.created_at.asc()))).all()
    existing_wallets = {
        w.user_id: w for w in (await session.scalars(select(AiCreditWallet))).all()
    }
    existing_keys = set(
        (
            await session.scalars(
                select(AiCreditLedger.idempotency_key).where(
                    AiCreditLedger.entry_type == "opening_balance"
                )
            )
        ).all()
    )

    migrated_users = 0
    already_migrated = 0
    zero_balance_marked = 0
    total_tokens_converted = 0
    total_credits_granted = 0
    preview: list[dict[str, Any]] = []

    for u in users:
        w = existing_wallets.get(u.id)
        idem = f"legacy_opening:{u.id}"
        if (w is not None and w.legacy_migrated_at is not None) or idem in existing_keys:
            already_migrated += 1
            continue
        raw_tokens = max(0, int(u.tokens_remaining or 0))
        credits = _legacy_tokens_to_credits(raw_tokens, rule)
        if credits > 0:
            migrated_users += 1
            total_tokens_converted += raw_tokens
            total_credits_granted += credits
            if len(preview) < 25:
                preview.append(
                    {
                        "user_id": u.id,
                        "phone_number": u.phone_number,
                        "tokens_remaining": raw_tokens,
                        "opening_credits": credits,
                    }
                )
        else:
            zero_balance_marked += 1

        if not dry_run:
            await get_or_create_wallet(session, u.id, auto_migrate_legacy=True, actor=actor)

    if not dry_run:
        await session.flush()

    return {
        "dry_run": dry_run,
        "legacy_tokens_per_credit": float(rule.legacy_tokens_per_credit),
        "total_users": len(users),
        "already_migrated": already_migrated,
        "migrated_with_balance": migrated_users,
        "zero_balance_marked": zero_balance_marked,
        "total_tokens_converted": total_tokens_converted,
        "total_credits_granted": total_credits_granted,
        "preview": preview,
    }


async def _lock_wallet_row(session: AsyncSession, user_id: str) -> AiCreditWallet:
    stmt = select(AiCreditWallet).where(AiCreditWallet.user_id == user_id)
    if _is_postgres(session):
        stmt = stmt.with_for_update()
    wallet = await session.scalar(stmt)
    if wallet is None:
        wallet = await get_or_create_wallet(session, user_id, auto_migrate_legacy=False)
        if _is_postgres(session):
            wallet = await session.scalar(
                select(AiCreditWallet)
                .where(AiCreditWallet.id == wallet.id)
                .with_for_update()
            )
            assert wallet is not None
    return wallet


async def credit_wallet(
    session: AsyncSession,
    *,
    user_id: str,
    amount_credits: int,
    entry_type: str = "topup",
    idempotency_key: str,
    reference_type: str | None = None,
    reference_id: str | None = None,
    feature_key: str | None = None,
    model_name: str | None = None,
    cost_usd: float = 0.0,
    cost_toman: int = 0,
    description: str | None = None,
    actor: str | None = None,
    auto_migrate_legacy: bool = True,
) -> AiCreditLedger:
    """Atomically add positive AI Credits and append an immutable ledger entry."""
    amt = int(amount_credits)
    if amt <= 0:
        raise ValueError("مقدار افزایش کردیت باید بزرگ‌تر از صفر باشد.")

    existing = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    if auto_migrate_legacy:
        await get_or_create_wallet(session, user_id, auto_migrate_legacy=True)
    wallet = await _lock_wallet_row(session, user_id)
    now = _utcnow()

    await session.execute(
        update(AiCreditWallet)
        .where(AiCreditWallet.id == wallet.id)
        .values(
            balance_credits=AiCreditWallet.balance_credits + amt,
            lifetime_credited=AiCreditWallet.lifetime_credited + amt,
            updated_at=now,
        )
    )
    new_balance = int(
        (
            await session.scalar(
                select(AiCreditWallet.balance_credits).where(AiCreditWallet.id == wallet.id)
            )
        )
        or 0
    )

    entry = AiCreditLedger(
        id=str(uuid4()),
        user_id=user_id,
        wallet_id=wallet.id,
        entry_type=entry_type,
        delta_credits=amt,
        balance_after=new_balance,
        idempotency_key=idempotency_key,
        reference_type=reference_type,
        reference_id=reference_id,
        feature_key=feature_key,
        model_name=model_name,
        cost_usd=float(cost_usd or 0.0),
        cost_toman=int(cost_toman or 0),
        description=(description or "")[:255] or None,
        actor=actor,
        created_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def debit_wallet(
    session: AsyncSession,
    *,
    user_id: str,
    amount_credits: int,
    entry_type: str = "admin_debit",
    idempotency_key: str,
    reference_type: str | None = None,
    reference_id: str | None = None,
    feature_key: str | None = None,
    model_name: str | None = None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    audio_seconds: float = 0.0,
    image_count: int = 0,
    cost_usd: float = 0.0,
    cost_toman: int = 0,
    description: str | None = None,
    actor: str | None = None,
    auto_migrate_legacy: bool = True,
) -> AiCreditLedger:
    """Atomically deduct positive AI Credits with balance >= amount guard."""
    amt = int(amount_credits)
    if amt <= 0:
        raise ValueError("مقدار کسر کردیت باید بزرگ‌تر از صفر باشد.")

    existing = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    if auto_migrate_legacy:
        await get_or_create_wallet(session, user_id, auto_migrate_legacy=True)
    wallet = await _lock_wallet_row(session, user_id)
    now = _utcnow()

    result = await session.execute(
        update(AiCreditWallet)
        .where(
            AiCreditWallet.id == wallet.id,
            AiCreditWallet.balance_credits >= amt,
        )
        .values(
            balance_credits=AiCreditWallet.balance_credits - amt,
            lifetime_debited=AiCreditWallet.lifetime_debited + amt,
            updated_at=now,
        )
    )
    if (result.rowcount or 0) == 0:
        raise InsufficientCreditsError("موجودی AI Credit برای انجام این عملیات کافی نیست.")

    new_balance = int(
        (
            await session.scalar(
                select(AiCreditWallet.balance_credits).where(AiCreditWallet.id == wallet.id)
            )
        )
        or 0
    )
    entry = AiCreditLedger(
        id=str(uuid4()),
        user_id=user_id,
        wallet_id=wallet.id,
        entry_type=entry_type,
        delta_credits=-amt,
        balance_after=new_balance,
        idempotency_key=idempotency_key,
        reference_type=reference_type,
        reference_id=reference_id,
        feature_key=feature_key,
        model_name=model_name,
        tokens_in=max(0, int(tokens_in)),
        tokens_out=max(0, int(tokens_out)),
        audio_seconds=max(0.0, float(audio_seconds)),
        image_count=max(0, int(image_count)),
        cost_usd=float(cost_usd or 0.0),
        cost_toman=int(cost_toman or 0),
        description=(description or "")[:255] or None,
        actor=actor,
        created_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def reserve_credits(
    session: AsyncSession,
    *,
    user_id: str,
    estimated_credits: int,
    idempotency_key: str,
    feature_key: str | None = None,
    model_name: str | None = None,
    description: str | None = None,
) -> AiCreditLedger:
    """Atomically reserve AI Credits before calling an external AI provider.

    Decrements ``balance_credits`` and increments ``reserved_credits`` inside a single
    conditional SQL ``UPDATE ... WHERE balance_credits >= :amt`` (plus ``FOR UPDATE`` on PG),
    so concurrent requests can never overspend a wallet.
    """
    amt = int(estimated_credits)
    if amt <= 0:
        raise ValueError("مقدار رزرو کردیت باید بزرگ‌تر از صفر باشد.")

    existing = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    # Phase 10 (T10.2): Enforce active guardian daily/monthly spending caps before debiting.
    from app.services.parent_service import check_parent_credit_cap

    cap_ok, cap_reason = await check_parent_credit_cap(
        session, user_id=user_id, requested_credits=amt
    )
    if not cap_ok:
        raise ParentCreditLimitError(
            cap_reason or "سقف مصرف AI Credit تعیین‌شده توسط ولی تکمیل شده است."
        )

    # Ensure row exists before acquiring write lock (never auto-migrate inside tight retry if present)
    wallet = await session.scalar(
        select(AiCreditWallet).where(AiCreditWallet.user_id == user_id)
    )
    if wallet is None:
        wallet = await get_or_create_wallet(session, user_id, auto_migrate_legacy=True)
    if _is_postgres(session):
        wallet = await session.scalar(
            select(AiCreditWallet)
            .where(AiCreditWallet.id == wallet.id)
            .with_for_update()
        )
        assert wallet is not None

    now = _utcnow()
    result = await session.execute(
        update(AiCreditWallet)
        .where(
            AiCreditWallet.id == wallet.id,
            AiCreditWallet.balance_credits >= amt,
        )
        .values(
            balance_credits=AiCreditWallet.balance_credits - amt,
            reserved_credits=AiCreditWallet.reserved_credits + amt,
            lifetime_debited=AiCreditWallet.lifetime_debited + amt,
            updated_at=now,
        )
    )
    if (result.rowcount or 0) == 0:
        raise InsufficientCreditsError("موجودی AI Credit کافی نیست.")

    new_balance = int(
        (
            await session.scalar(
                select(AiCreditWallet.balance_credits).where(AiCreditWallet.id == wallet.id)
            )
        )
        or 0
    )
    entry = AiCreditLedger(
        id=str(uuid4()),
        user_id=user_id,
        wallet_id=wallet.id,
        entry_type="reserve",
        delta_credits=-amt,
        balance_after=new_balance,
        idempotency_key=idempotency_key,
        reference_type="reservation",
        reference_id=idempotency_key,
        feature_key=feature_key,
        model_name=model_name,
        description=(description or f"رزرو پیش از اجرای {feature_key or 'ai'}")[:255],
        actor="ai_gateway",
        created_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def settle_reservation(
    session: AsyncSession,
    *,
    reservation_idempotency_key: str,
    actual_credits: int,
    tokens_in: int = 0,
    tokens_out: int = 0,
    audio_seconds: float = 0.0,
    image_count: int = 0,
    cost_usd: float = 0.0,
    cost_toman: int = 0,
    model_name: str | None = None,
    audit_id: str | None = None,
    description: str | None = None,
) -> AiCreditLedger:
    """Settle an open reservation against real provider usage, refunding any surplus."""
    settle_key = f"settle:{reservation_idempotency_key}"
    existing = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == settle_key)
    )
    if existing is not None:
        return existing

    # Already refunded? Return the refund row idempotently.
    refund_key = f"refund:{reservation_idempotency_key}"
    already_refunded = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == refund_key)
    )
    if already_refunded is not None:
        return already_refunded

    reserve_row = await session.scalar(
        select(AiCreditLedger).where(
            AiCreditLedger.idempotency_key == reservation_idempotency_key,
            AiCreditLedger.entry_type == "reserve",
        )
    )
    if reserve_row is None:
        raise ReservationNotFoundError(f"رزرو با کلید {reservation_idempotency_key} یافت نشد.")

    reserved_amt = abs(int(reserve_row.delta_credits))
    actual_amt = max(0, int(actual_credits))
    wallet = await _lock_wallet_row(session, reserve_row.user_id)
    now = _utcnow()

    release_reserved = min(reserved_amt, max(0, int(wallet.reserved_credits)))
    if actual_amt < reserved_amt:
        # Refund unused reserved credits
        refund_diff = reserved_amt - actual_amt
        delta = refund_diff
        entry_type = "settle"
        await session.execute(
            update(AiCreditWallet)
            .where(AiCreditWallet.id == wallet.id)
            .values(
                balance_credits=AiCreditWallet.balance_credits + refund_diff,
                reserved_credits=AiCreditWallet.reserved_credits - release_reserved,
                lifetime_debited=func.max(0, AiCreditWallet.lifetime_debited - refund_diff)
                if not _is_postgres(session)
                else func.greatest(0, AiCreditWallet.lifetime_debited - refund_diff),
                updated_at=now,
            )
        )
    elif actual_amt > reserved_amt:
        # Charge excess up to available balance so balance never drops below zero
        extra_needed = actual_amt - reserved_amt
        current_bal = max(0, int(wallet.balance_credits))
        extra_charged = min(extra_needed, current_bal)
        delta = -extra_charged
        entry_type = "settle_extra" if extra_charged > 0 else "settle"
        await session.execute(
            update(AiCreditWallet)
            .where(AiCreditWallet.id == wallet.id)
            .values(
                balance_credits=AiCreditWallet.balance_credits - extra_charged,
                reserved_credits=AiCreditWallet.reserved_credits - release_reserved,
                lifetime_debited=AiCreditWallet.lifetime_debited + extra_charged,
                updated_at=now,
            )
        )
    else:
        delta = 0
        entry_type = "settle"
        await session.execute(
            update(AiCreditWallet)
            .where(AiCreditWallet.id == wallet.id)
            .values(
                reserved_credits=AiCreditWallet.reserved_credits - release_reserved,
                updated_at=now,
            )
        )

    new_balance = int(
        (
            await session.scalar(
                select(AiCreditWallet.balance_credits).where(AiCreditWallet.id == wallet.id)
            )
        )
        or 0
    )
    entry = AiCreditLedger(
        id=str(uuid4()),
        user_id=reserve_row.user_id,
        wallet_id=wallet.id,
        entry_type=entry_type,
        delta_credits=delta,
        balance_after=new_balance,
        idempotency_key=settle_key,
        reference_type="ai_audit" if audit_id else "reservation",
        reference_id=audit_id or reservation_idempotency_key,
        feature_key=reserve_row.feature_key,
        model_name=model_name or reserve_row.model_name,
        tokens_in=max(0, int(tokens_in)),
        tokens_out=max(0, int(tokens_out)),
        audio_seconds=max(0.0, float(audio_seconds)),
        image_count=max(0, int(image_count)),
        cost_usd=float(cost_usd or 0.0),
        cost_toman=int(cost_toman or 0),
        description=(
            description
            or f"تسویه نهایی (رزرو {reserved_amt} ← مصرف واقعی {actual_amt} کردیت)"
        )[:255],
        actor="ai_gateway",
        created_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def refund_reservation(
    session: AsyncSession,
    *,
    reservation_idempotency_key: str,
    reason: str = "خطای پروایدر هوش مصنوعی",
    audit_id: str | None = None,
) -> AiCreditLedger:
    """Refund 100% of an open reservation when the provider call fails."""
    refund_key = f"refund:{reservation_idempotency_key}"
    existing = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == refund_key)
    )
    if existing is not None:
        return existing

    settle_key = f"settle:{reservation_idempotency_key}"
    already_settled = await session.scalar(
        select(AiCreditLedger).where(AiCreditLedger.idempotency_key == settle_key)
    )
    if already_settled is not None:
        return already_settled

    reserve_row = await session.scalar(
        select(AiCreditLedger).where(
            AiCreditLedger.idempotency_key == reservation_idempotency_key,
            AiCreditLedger.entry_type == "reserve",
        )
    )
    if reserve_row is None:
        raise ReservationNotFoundError(f"رزرو با کلید {reservation_idempotency_key} یافت نشد.")

    reserved_amt = abs(int(reserve_row.delta_credits))
    wallet = await _lock_wallet_row(session, reserve_row.user_id)
    release_reserved = min(reserved_amt, max(0, int(wallet.reserved_credits)))
    now = _utcnow()

    await session.execute(
        update(AiCreditWallet)
        .where(AiCreditWallet.id == wallet.id)
        .values(
            balance_credits=AiCreditWallet.balance_credits + reserved_amt,
            reserved_credits=AiCreditWallet.reserved_credits - release_reserved,
            lifetime_debited=func.max(0, AiCreditWallet.lifetime_debited - reserved_amt)
            if not _is_postgres(session)
            else func.greatest(0, AiCreditWallet.lifetime_debited - reserved_amt),
            updated_at=now,
        )
    )
    new_balance = int(
        (
            await session.scalar(
                select(AiCreditWallet.balance_credits).where(AiCreditWallet.id == wallet.id)
            )
        )
        or 0
    )
    entry = AiCreditLedger(
        id=str(uuid4()),
        user_id=reserve_row.user_id,
        wallet_id=wallet.id,
        entry_type="refund",
        delta_credits=reserved_amt,
        balance_after=new_balance,
        idempotency_key=refund_key,
        reference_type="ai_audit" if audit_id else "reservation",
        reference_id=audit_id or reservation_idempotency_key,
        feature_key=reserve_row.feature_key,
        model_name=reserve_row.model_name,
        cost_usd=0.0,
        cost_toman=0,
        description=f"بازگشت کامل رزرو: {reason}"[:255],
        actor="ai_gateway",
        created_at=now,
    )
    session.add(entry)
    await session.flush()
    return entry


async def reconcile_wallets(
    session: AsyncSession, *, user_id: str | None = None
) -> dict[str, Any]:
    """Verify invariant: ``SUM(ai_credit_ledger.delta_credits) == ai_credit_wallets.balance_credits``."""
    w_stmt = select(AiCreditWallet)
    if user_id is not None:
        w_stmt = w_stmt.where(AiCreditWallet.user_id == user_id)
    wallets = (await session.scalars(w_stmt)).all()

    sum_stmt = select(
        AiCreditLedger.wallet_id,
        func.coalesce(func.sum(AiCreditLedger.delta_credits), 0),
        func.count(AiCreditLedger.id),
    ).group_by(AiCreditLedger.wallet_id)
    if user_id is not None:
        sum_stmt = sum_stmt.where(AiCreditLedger.user_id == user_id)
    ledger_sums = {
        int(wid): (int(total or 0), int(cnt or 0))
        for wid, total, cnt in (await session.execute(sum_stmt)).all()
    }

    mismatches: list[dict[str, Any]] = []
    for w in wallets:
        l_sum, l_cnt = ledger_sums.get(w.id, (0, 0))
        if int(w.balance_credits) != l_sum:
            mismatches.append(
                {
                    "wallet_id": w.id,
                    "user_id": w.user_id,
                    "wallet_balance": int(w.balance_credits),
                    "ledger_sum": l_sum,
                    "diff": int(w.balance_credits) - l_sum,
                    "ledger_entries": l_cnt,
                }
            )
    return {
        "checked_wallets": len(wallets),
        "reconciliation_ok": len(mismatches) == 0,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "checked_at": _utcnow().isoformat(),
    }


async def get_admin_pnl_report(session: AsyncSession, *, days: int = 30) -> dict[str, Any]:
    """T7.4: Real DB-backed AI Credit & Profit/Loss report (revenue Toman vs provider USD/Toman cost)."""
    await ensure_pricing_seeded(session)
    window_days = max(1, min(365, int(days)))
    since = _utcnow() - timedelta(days=window_days)

    default_pricing = await _resolve_pricing_row(session, "default")
    fx_rate = max(1, int(default_pricing.usd_to_toman_rate or 70000))
    rule = await _resolve_conversion_rule(session)

    # 1. Revenue (paid payment transactions)
    rev_period = int(
        (
            await session.scalar(
                select(func.coalesce(func.sum(PaymentTransaction.amount_toman), 0)).where(
                    PaymentTransaction.status == "paid",
                    PaymentTransaction.created_at >= since,
                )
            )
        )
        or 0
    )
    paid_count_period = int(
        (
            await session.scalar(
                select(func.count(PaymentTransaction.id)).where(
                    PaymentTransaction.status == "paid",
                    PaymentTransaction.created_at >= since,
                )
            )
        )
        or 0
    )
    rev_all_time = int(
        (
            await session.scalar(
                select(func.coalesce(func.sum(PaymentTransaction.amount_toman), 0)).where(
                    PaymentTransaction.status == "paid"
                )
            )
        )
        or 0
    )

    # 2. Real provider cost from ai_audit_logs in period
    audit_rows = (
        await session.execute(
            select(
                AiAuditLog.model_name,
                AiAuditLog.feature_key,
                func.count(AiAuditLog.id),
                func.coalesce(func.sum(AiAuditLog.tokens_in), 0),
                func.coalesce(func.sum(AiAuditLog.tokens_out), 0),
                func.coalesce(func.sum(AiAuditLog.estimated_cost_usd), 0.0),
            )
            .where(AiAuditLog.created_at >= since)
            .group_by(AiAuditLog.model_name, AiAuditLog.feature_key)
        )
    ).all()

    total_calls = 0
    total_tokens_in = 0
    total_tokens_out = 0
    total_cost_usd = 0.0
    by_model: dict[str, dict[str, Any]] = {}
    by_feature: dict[str, dict[str, Any]] = {}

    for m_name, f_key, cnt, t_in, t_out, c_usd in audit_rows:
        m_label = str(m_name or "unknown")
        f_label = str(f_key or "unknown")
        c = int(cnt or 0)
        ti = int(t_in or 0)
        to = int(t_out or 0)
        usd = float(c_usd or 0.0)
        total_calls += c
        total_tokens_in += ti
        total_tokens_out += to
        total_cost_usd += usd

        me = by_model.setdefault(
            m_label,
            {"model_name": m_label, "calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0},
        )
        me["calls"] += c
        me["tokens_in"] += ti
        me["tokens_out"] += to
        me["cost_usd"] += usd

        fe = by_feature.setdefault(
            f_label,
            {"feature_key": f_label, "calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0},
        )
        fe["calls"] += c
        fe["tokens_in"] += ti
        fe["tokens_out"] += to
        fe["cost_usd"] += usd

    model_list = sorted(
        [
            {
                **v,
                "cost_usd": round(v["cost_usd"], 6),
                "cost_toman": int(math.ceil(v["cost_usd"] * fx_rate)) if v["cost_usd"] > 0 else 0,
            }
            for v in by_model.values()
        ],
        key=lambda x: x["cost_usd"],
        reverse=True,
    )
    feature_list = sorted(
        [
            {
                **v,
                "cost_usd": round(v["cost_usd"], 6),
                "cost_toman": int(math.ceil(v["cost_usd"] * fx_rate)) if v["cost_usd"] > 0 else 0,
            }
            for v in by_feature.values()
        ],
        key=lambda x: x["cost_usd"],
        reverse=True,
    )

    # Also include ledger-recorded cost if calls logged outside audit table
    ledger_cost_usd_period = float(
        (
            await session.scalar(
                select(func.coalesce(func.sum(AiCreditLedger.cost_usd), 0.0)).where(
                    AiCreditLedger.created_at >= since,
                    AiCreditLedger.entry_type.in_(("settle", "settle_extra", "usage_debit")),
                )
            )
        )
        or 0.0
    )
    effective_cost_usd = round(max(total_cost_usd, ledger_cost_usd_period), 6)
    provider_cost_toman = int(math.ceil(effective_cost_usd * fx_rate)) if effective_cost_usd > 0 else 0
    gross_profit_toman = rev_period - provider_cost_toman
    margin_pct = (
        round((gross_profit_toman / rev_period) * 100.0, 2) if rev_period > 0 else None
    )

    # 3. Wallet totals & ledger reconciliation
    w_totals = (
        await session.execute(
            select(
                func.count(AiCreditWallet.id),
                func.coalesce(func.sum(AiCreditWallet.balance_credits), 0),
                func.coalesce(func.sum(AiCreditWallet.reserved_credits), 0),
                func.coalesce(func.sum(AiCreditWallet.lifetime_credited), 0),
                func.coalesce(func.sum(AiCreditWallet.lifetime_debited), 0),
            )
        )
    ).one()
    total_users = int((await session.scalar(select(func.count(User.id)))) or 0)
    migrated_wallets = int(
        (
            await session.scalar(
                select(func.count(AiCreditWallet.id)).where(
                    AiCreditWallet.legacy_migrated_at.is_not(None)
                )
            )
        )
        or 0
    )
    recon = await reconcile_wallets(session)

    ledger_entries_total = int(
        (await session.scalar(select(func.count(AiCreditLedger.id)))) or 0
    )

    return {
        "window_days": window_days,
        "fx_usd_to_toman": fx_rate,
        "conversion_rule": serialize_rule(rule),
        "pnl": {
            "revenue_toman": rev_period,
            "revenue_all_time_toman": rev_all_time,
            "paid_transactions_count": paid_count_period,
            "provider_cost_usd": effective_cost_usd,
            "audit_cost_usd": round(total_cost_usd, 6),
            "ledger_cost_usd": round(ledger_cost_usd_period, 6),
            "provider_cost_toman": provider_cost_toman,
            "gross_profit_toman": gross_profit_toman,
            "gross_margin_pct": margin_pct,
            "ai_calls": total_calls,
            "tokens_in": total_tokens_in,
            "tokens_out": total_tokens_out,
        },
        "wallets": {
            "total_users": total_users,
            "total_wallets": int(w_totals[0] or 0),
            "migrated_users": migrated_wallets,
            "unmigrated_users": max(0, total_users - migrated_wallets),
            "total_balance_credits": int(w_totals[1] or 0),
            "total_reserved_credits": int(w_totals[2] or 0),
            "lifetime_credited": int(w_totals[3] or 0),
            "lifetime_debited": int(w_totals[4] or 0),
            "ledger_entries": ledger_entries_total,
            "reconciliation_ok": recon["reconciliation_ok"],
            "mismatch_count": recon["mismatch_count"],
        },
        "by_model": model_list,
        "by_feature": feature_list,
    }


async def get_user_billing_statement(
    session: AsyncSession,
    *,
    user_id: str,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """T7.4: Transparent AI Credit billing & usage statement for ``/app/account/billing``."""
    wallet = await get_or_create_wallet(session, user_id, auto_migrate_legacy=True)
    rule = await _resolve_conversion_rule(session)
    recon = await reconcile_wallets(session, user_id=user_id)

    total_entries = int(
        (
            await session.scalar(
                select(func.count(AiCreditLedger.id)).where(AiCreditLedger.user_id == user_id)
            )
        )
        or 0
    )
    entries = (
        await session.scalars(
            select(AiCreditLedger)
            .where(AiCreditLedger.user_id == user_id)
            .order_by(AiCreditLedger.created_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(200, limit)))
        )
    ).all()

    # Usage breakdown by feature (from ledger debit/settle entries)
    feat_rows = (
        await session.execute(
            select(
                AiCreditLedger.feature_key,
                AiCreditLedger.model_name,
                func.count(AiCreditLedger.id),
                func.coalesce(func.sum(AiCreditLedger.tokens_in), 0),
                func.coalesce(func.sum(AiCreditLedger.tokens_out), 0),
                func.coalesce(func.sum(AiCreditLedger.delta_credits), 0),
                func.coalesce(func.sum(AiCreditLedger.cost_usd), 0.0),
                func.coalesce(func.sum(AiCreditLedger.cost_toman), 0),
            )
            .where(
                AiCreditLedger.user_id == user_id,
                AiCreditLedger.feature_key.is_not(None),
            )
            .group_by(AiCreditLedger.feature_key, AiCreditLedger.model_name)
        )
    ).all()

    usage_breakdown = [
        {
            "feature_key": str(fk or "unknown"),
            "model_name": str(mn or "—"),
            "entries": int(cnt or 0),
            "tokens_in": int(ti or 0),
            "tokens_out": int(to or 0),
            "net_credits_spent": max(0, -int(net_delta or 0)),
            "cost_usd": round(float(c_usd or 0.0), 6),
            "cost_toman": int(c_toman or 0),
        }
        for fk, mn, cnt, ti, to, net_delta, c_usd, c_toman in feat_rows
    ]
    usage_breakdown.sort(key=lambda r: (r["net_credits_spent"], r["cost_toman"]), reverse=True)

    # Recent payment transactions
    payments = (
        await session.scalars(
            select(PaymentTransaction)
            .where(PaymentTransaction.user_id == user_id)
            .order_by(PaymentTransaction.created_at.desc())
            .limit(30)
        )
    ).all()

    return {
        "wallet": serialize_wallet(wallet),
        "reconciled": recon["reconciliation_ok"],
        "conversion_rule": serialize_rule(rule),
        "ledger": {
            "total": total_entries,
            "limit": limit,
            "offset": offset,
            "items": [serialize_ledger(r) for r in entries],
        },
        "usage_breakdown": usage_breakdown,
        "payments": [
            {
                "id": p.id,
                "plan_code": p.plan_code,
                "plan_name": p.plan_name,
                "amount_toman": p.amount_toman,
                "tokens_granted": p.tokens_granted,
                "provider": p.provider,
                "status": p.status,
                "ref_id": p.ref_id,
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            }
            for p in payments
        ],
    }


def serialize_pricing(row: ModelPricingCatalog) -> dict[str, Any]:
    return {
        "id": row.id,
        "model_key": row.model_key,
        "provider_type": row.provider_type,
        "display_name": row.display_name,
        "input_usd_per_1m": float(row.input_usd_per_1m),
        "output_usd_per_1m": float(row.output_usd_per_1m),
        "audio_usd_per_min": float(row.audio_usd_per_min),
        "image_usd_per_unit": float(row.image_usd_per_unit),
        "usd_to_toman_rate": int(row.usd_to_toman_rate),
        "is_active": bool(row.is_active),
        "notes": row.notes,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def serialize_rule(row: CreditConversionRule) -> dict[str, Any]:
    return {
        "id": row.id,
        "rule_code": row.rule_code,
        "title": row.title,
        "credits_per_usd": float(row.credits_per_usd),
        "margin_multiplier": float(row.margin_multiplier),
        "toman_per_credit": float(row.toman_per_credit),
        "legacy_tokens_per_credit": float(row.legacy_tokens_per_credit),
        "min_charge_credits": int(row.min_charge_credits),
        "is_active": bool(row.is_active),
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def serialize_wallet(row: AiCreditWallet, *, user: User | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row.id,
        "user_id": row.user_id,
        "balance_credits": int(row.balance_credits),
        "reserved_credits": int(row.reserved_credits),
        "lifetime_credited": int(row.lifetime_credited),
        "lifetime_debited": int(row.lifetime_debited),
        "legacy_migrated_at": row.legacy_migrated_at.isoformat() if row.legacy_migrated_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if user is not None:
        data["phone_number"] = user.phone_number
        data["full_name"] = user.full_name
        data["role"] = user.role
        data["plan_code"] = user.plan_code
        data["legacy_tokens_remaining"] = int(user.tokens_remaining or 0)
    return data


def serialize_ledger(row: AiCreditLedger) -> dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "wallet_id": row.wallet_id,
        "entry_type": row.entry_type,
        "delta_credits": int(row.delta_credits),
        "balance_after": int(row.balance_after),
        "idempotency_key": row.idempotency_key,
        "reference_type": row.reference_type,
        "reference_id": row.reference_id,
        "feature_key": row.feature_key,
        "model_name": row.model_name,
        "tokens_in": int(row.tokens_in),
        "tokens_out": int(row.tokens_out),
        "audio_seconds": float(row.audio_seconds),
        "image_count": int(row.image_count),
        "cost_usd": float(row.cost_usd),
        "cost_toman": int(row.cost_toman),
        "description": row.description,
        "actor": row.actor,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def enable_sqlite_wal_and_busy_timeout(session: AsyncSession) -> None:
    """Helper used in high-concurrency SQLite tests/environments."""
    if not _is_postgres(session):
        await session.execute(text("PRAGMA busy_timeout = 5000"))
