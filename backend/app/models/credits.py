"""Phase 7 AI Credit & Model Pricing models (T7.1).

Four tables:
- ``model_pricing_catalog``: live USD pricing (input/output per 1M tokens, audio/min, image/unit) + FX rate.
- ``credit_conversion_rules``: USD/margin/legacy-token -> AI Credit conversion rules.
- ``ai_credit_wallets``: per-user balance & active reservation snapshot.
- ``ai_credit_ledger``: strictly append-only ledger (guarded by both ORM listeners and DB triggers).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LedgerImmutabilityError(ValueError):
    """Raised whenever code attempts to update or delete an append-only ledger row."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ModelPricingCatalog(Base):
    """Admin-editable real per-model provider pricing catalog (replaces hardcoded rates)."""

    __tablename__ = "model_pricing_catalog"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    provider_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="*", server_default="*"
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    input_usd_per_1m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    output_usd_per_1m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    audio_usd_per_min: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    image_usd_per_unit: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    usd_to_toman_rate: Mapped[int] = mapped_column(
        Integer, nullable=False, default=70000, server_default="70000"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class CreditConversionRule(Base):
    """Rules converting provider USD cost and legacy token balances into integer AI Credits."""

    __tablename__ = "credit_conversion_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    credits_per_usd: Mapped[float] = mapped_column(Float, nullable=False, default=1000.0)
    margin_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.25)
    toman_per_credit: Mapped[float] = mapped_column(Float, nullable=False, default=90.0)
    legacy_tokens_per_credit: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    min_charge_credits: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AiCreditWallet(Base):
    """Per-user AI Credit balance snapshot.

    Invariant: ``balance_credits == SUM(ai_credit_ledger.delta_credits)`` for ``user_id``.
    """

    __tablename__ = "ai_credit_wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        unique=True,
        index=True,
        nullable=False,
    )
    balance_credits: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    reserved_credits: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    lifetime_credited: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    lifetime_debited: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    legacy_migrated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class AiCreditLedger(Base):
    """Append-only immutable AI Credit ledger with unique ``idempotency_key``."""

    __tablename__ = "ai_credit_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    wallet_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ai_credit_wallets.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    entry_type: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    delta_credits: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(160), unique=True, index=True, nullable=False
    )
    reference_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    feature_key: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    audio_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cost_toman: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )


@event.listens_for(AiCreditLedger, "before_update")
def _prevent_ledger_update(_mapper, _connection, _target) -> None:
    raise LedgerImmutabilityError("ردیف‌های دفترکل ai_credit_ledger غیرقابل‌ویرایش (append-only) هستند.")


@event.listens_for(AiCreditLedger, "before_delete")
def _prevent_ledger_delete(_mapper, _connection, _target) -> None:
    raise LedgerImmutabilityError("حذف ردیف‌های دفترکل ai_credit_ledger مجاز نیست (append-only).")
