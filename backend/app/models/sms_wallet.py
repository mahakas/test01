"""Phase 11 (T11.2): Independent SMS Wallet, append-only ledger, delivery logs & tariff rules."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SmsLedgerImmutabilityError(RuntimeError):
    """Raised when code attempts to UPDATE or DELETE a row in ``sms_ledger``."""


class SmsWallet(Base):
    """Independent SMS unit & Toman balance wallet (platform pools + per-user quotas).

    Critical platform pools:
      - ``owner_type='platform', owner_id='system_otp'`` (``bucket='otp_critical'``)
      - ``owner_type='platform', owner_id='system_general'`` (``bucket='general'``)
    Per-user monthly/purchased SMS quota:
      - ``owner_type='user', owner_id=<user.id>`` (``bucket='user_quota'``)
    """

    __tablename__ = "sms_wallets"
    __table_args__ = (
        UniqueConstraint("owner_type", "owner_id", name="uq_sms_wallets_owner"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_type: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    bucket: Mapped[str] = mapped_column(
        String(24), default="general", server_default="general", index=True, nullable=False
    )
    balance_units: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    reserved_units: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    balance_toman: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    low_balance_threshold_units: Mapped[int] = mapped_column(
        Integer, default=500, server_default="500", nullable=False
    )
    critical_reserve_units: Mapped[int] = mapped_column(
        Integer, default=100, server_default="100", nullable=False
    )
    low_balance_alert_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lifetime_credited_units: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    lifetime_debited_units: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    lifetime_cost_toman: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sa.true(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class SmsLedger(Base):
    """Append-only immutable SMS wallet ledger with unique ``idempotency_key``."""

    __tablename__ = "sms_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    wallet_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sms_wallets.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    entry_type: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    category: Mapped[str] = mapped_column(
        String(24), default="general", server_default="general", index=True, nullable=False
    )
    delta_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after_units: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delta_toman: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    balance_after_toman: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default="0", nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(160), unique=True, index=True, nullable=False
    )
    reference_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True, nullable=False
    )


class SmsDeliveryLog(Base):
    """100% delivery & cost audit log for every outbound SMS attempt."""

    __tablename__ = "sms_delivery_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    wallet_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sms_wallets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    recipient_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    recipient_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    purpose: Mapped[str | None] = mapped_column(String(48), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    segment_count: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    unit_cost_toman: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    total_cost_toman: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    error_detail: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ledger_reserve_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    ledger_refund_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class SmsTariffRule(Base):
    """Per-provider, per-category SMS segment tariff & character-threshold rules."""

    __tablename__ = "sms_tariff_rules"
    __table_args__ = (
        UniqueConstraint("provider", "category", name="uq_sms_tariff_provider_category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    cost_per_segment_toman: Mapped[int] = mapped_column(
        Integer, default=250, server_default="250", nullable=False
    )
    max_chars_fa_single: Mapped[int] = mapped_column(
        Integer, default=70, server_default="70", nullable=False
    )
    max_chars_fa_multi: Mapped[int] = mapped_column(
        Integer, default=67, server_default="67", nullable=False
    )
    max_chars_en_single: Mapped[int] = mapped_column(
        Integer, default=160, server_default="160", nullable=False
    )
    max_chars_en_multi: Mapped[int] = mapped_column(
        Integer, default=153, server_default="153", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sa.true(), nullable=False
    )
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


@event.listens_for(SmsLedger, "before_update")
def _prevent_sms_ledger_update(_mapper, _connection, _target) -> None:
    raise SmsLedgerImmutabilityError("ردیف‌های دفترکل sms_ledger غیرقابل‌ویرایش (append-only) هستند.")


@event.listens_for(SmsLedger, "before_delete")
def _prevent_sms_ledger_delete(_mapper, _connection, _target) -> None:
    raise SmsLedgerImmutabilityError("حذف ردیف‌های دفترکل sms_ledger مجاز نیست (append-only).")
