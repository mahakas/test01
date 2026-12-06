"""Notification inbox & preference-aware multi-channel delivery service (Phase 10 — T10.5).

Connects the user's real ``/app/account/settings/notifications`` toggles
(``usage_alerts``, ``plan_expiry_reminders``, ``exam_reminders``, ``security_alerts``,
``email_updates``) directly to ``notifications`` and ``notification_deliveries``.
When a category preference is disabled, delivery is strictly suppressed and recorded
as ``skipped_preference`` for auditability (and in-app creation is suppressed unless
``bypass_preference=True`` for mandatory two-way verification codes).
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any, Sequence

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.roles_hub import (
    NOTIFICATION_CATEGORIES,
    NOTIFICATION_CHANNELS,
    NOTIFICATION_SEVERITIES,
    Notification,
    NotificationDelivery,
)
from app.services.account_service import normalize_preferences
from app.services.auth_billing_service import utc_iso

logger = logging.getLogger(__name__)

# Maps notification categories onto the user preference key under preferences["notifications"].
CATEGORY_TO_PREF_KEY: dict[str, str] = {
    "usage_alerts": "usage_alerts",
    "plan_expiry_reminders": "plan_expiry_reminders",
    "exam_reminders": "exam_reminders",
    "security_alerts": "security_alerts",
    "email_updates": "email_updates",
    "classroom": "exam_reminders",
    "planner": "exam_reminders",
}


def is_category_enabled(user: User, category: str) -> bool:
    """Return True if the user's notification preference permits ``category``."""
    prefs = normalize_preferences(getattr(user, "preferences", None))
    notif_prefs = prefs.get("notifications", {})
    pref_key = CATEGORY_TO_PREF_KEY.get(category)
    if pref_key is None:
        return True
    return bool(notif_prefs.get(pref_key, True))


def is_channel_enabled(user: User, channel: str, category: str) -> tuple[bool, str | None]:
    """Check whether ``channel`` should dispatch for ``user`` and ``category``."""
    prefs = normalize_preferences(getattr(user, "preferences", None))
    notif_prefs = prefs.get("notifications", {})
    raw_notif = (
        getattr(user, "preferences", None).get("notifications", {})
        if isinstance(getattr(user, "preferences", None), dict)
        else {}
    )

    if not is_category_enabled(user, category):
        return False, f"preference_off:{CATEGORY_TO_PREF_KEY.get(category, category)}"

    if channel == "email":
        if not bool(notif_prefs.get("email_updates", False)):
            return False, "preference_off:email_updates"
        if not (user.email or "").strip():
            return False, "no_email"
        return True, None

    if channel == "sms":
        # Respect explicit sms_updates=False if stored; otherwise tied to category toggle
        if isinstance(raw_notif, dict) and raw_notif.get("sms_updates") is False:
            return False, "preference_off:sms_updates"
        if not (user.phone_number or "").strip():
            return False, "no_phone"
        return True, None

    # in_app
    return True, None


def serialize_delivery(row: NotificationDelivery) -> dict[str, Any]:
    return {
        "id": row.id,
        "notification_id": row.notification_id,
        "channel": row.channel,
        "status": row.status,
        "recipient": row.recipient,
        "provider": row.provider,
        "detail": row.detail,
        "created_at": utc_iso(row.created_at),
    }


def serialize_notification(
    row: Notification,
    *,
    deliveries: Sequence[NotificationDelivery] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": row.id,
        "user_id": row.user_id,
        "category": row.category,
        "title": row.title,
        "body": row.body,
        "severity": row.severity,
        "action_url": row.action_url,
        "metadata": dict(row.metadata_json or {}),
        "is_read": bool(row.is_read),
        "read_at": utc_iso(row.read_at),
        "created_at": utc_iso(row.created_at),
    }
    if deliveries is not None:
        payload["deliveries"] = [serialize_delivery(d) for d in deliveries]
    return payload


async def dispatch_notification(
    session: AsyncSession,
    *,
    user: User,
    category: str,
    title: str,
    body: str,
    severity: str = "info",
    action_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    channels: Sequence[str] = ("in_app",),
    bypass_preference: bool = False,
) -> dict[str, Any]:
    """Create and dispatch a notification across requested channels honoring preferences.

    Returns ``{"sent": bool, "suppressed": bool, "notification": dict | None, "deliveries": list[dict]}``.
    If ``in_app`` is off because the user disabled the category preference (and
    ``bypass_preference`` is False), **no** unread inbox item is created and the result
    reports ``suppressed=True`` with per-channel ``skipped_preference`` descriptors.
    """
    safe_category = category if category in NOTIFICATION_CATEGORIES else "system"
    safe_severity = severity if severity in NOTIFICATION_SEVERITIES else "info"
    norm_channels = [c for c in dict.fromkeys(channels) if c in NOTIFICATION_CHANNELS] or ["in_app"]
    now = datetime.now(timezone.utc)

    cat_enabled = bypass_preference or is_category_enabled(user, safe_category)
    if not cat_enabled:
        pref_key = CATEGORY_TO_PREF_KEY.get(safe_category, safe_category)
        return {
            "sent": False,
            "suppressed": True,
            "reason": f"preference_off:{pref_key}",
            "notification": None,
            "deliveries": [
                {
                    "channel": ch,
                    "status": "skipped_preference",
                    "recipient": None,
                    "provider": None,
                    "detail": f"ترجیح «{pref_key}» توسط کاربر خاموش است.",
                }
                for ch in norm_channels
            ],
        }

    notif = Notification(
        user_id=user.id,
        category=safe_category,
        title=title.strip()[:240],
        body=body.strip(),
        severity=safe_severity,
        action_url=action_url.strip()[:300] if action_url else None,
        metadata_json=dict(metadata or {}),
        is_read=False,
        created_at=now,
    )
    session.add(notif)
    await session.flush()

    delivery_rows: list[NotificationDelivery] = []
    any_sent = False
    for ch in norm_channels:
        allowed, reason = (True, None) if (bypass_preference and ch == "in_app") else is_channel_enabled(
            user, ch, safe_category
        )
        if not allowed:
            status = "skipped_no_contact" if reason in ("no_email", "no_phone") else "skipped_preference"
            row = NotificationDelivery(
                notification_id=notif.id,
                user_id=user.id,
                channel=ch,
                status=status,
                recipient=None,
                provider=None,
                detail=reason,
                created_at=now,
            )
            session.add(row)
            delivery_rows.append(row)
            continue

        if ch == "in_app":
            row = NotificationDelivery(
                notification_id=notif.id,
                user_id=user.id,
                channel="in_app",
                status="sent",
                recipient=user.id,
                provider="darsyar_inbox",
                detail="delivered_to_inbox",
                created_at=now,
            )
            any_sent = True
        elif ch == "sms":
            from app.services.sms_wallet_service import (
                InsufficientSmsBalanceError,
                send_tracked_sms,
            )

            phone = (user.phone_number or "").strip()
            masked = f"{phone[:4]}***{phone[-4:]}" if len(phone) >= 8 else (f"***{phone[-4:]}" if phone else None)
            sms_cat = (
                "security"
                if category in {"security_alerts", "security"}
                else "alert"
                if category in {"usage_alerts", "plan_expiry_reminders", "parent_alert"}
                else "report"
                if category == "weekly_report"
                else "notification"
            )
            sms_text = f"درسیار: {title}" + (f" — {body}" if body else "")
            try:
                res, sms_log = await send_tracked_sms(
                    session,
                    phone_number=phone,
                    message=sms_text[:300],
                    category=sms_cat,
                    purpose=category,
                    user_id=user.id,
                    charge_user_wallet=False,
                    commit=False,
                )
                row = NotificationDelivery(
                    notification_id=notif.id,
                    user_id=user.id,
                    channel="sms",
                    status="sent",
                    recipient=masked,
                    provider=res.provider,
                    detail=f"sms_log:{sms_log.id};cost={sms_log.total_cost_toman}",
                    created_at=now,
                )
                any_sent = True
            except InsufficientSmsBalanceError:
                row = NotificationDelivery(
                    notification_id=notif.id,
                    user_id=user.id,
                    channel="sms",
                    status="failed",
                    recipient=masked,
                    provider="sms_wallet",
                    detail="insufficient_sms_balance",
                    created_at=now,
                )
            except Exception as exc:  # noqa: BLE001
                row = NotificationDelivery(
                    notification_id=notif.id,
                    user_id=user.id,
                    channel="sms",
                    status="failed",
                    recipient=masked,
                    provider="sms_wallet",
                    detail=f"refunded:{str(exc)[:180]}",
                    created_at=now,
                )
        else:  # email
            row = NotificationDelivery(
                notification_id=notif.id,
                user_id=user.id,
                channel="email",
                status="sent",
                recipient=(user.email or "").strip()[:200],
                provider="email_log_adapter",
                detail="queued_for_email_transport",
                created_at=now,
            )
            any_sent = True

        session.add(row)
        delivery_rows.append(row)

    await session.flush()
    return {
        "sent": any_sent,
        "suppressed": False,
        "reason": None,
        "notification": serialize_notification(notif, deliveries=delivery_rows),
        "deliveries": [serialize_delivery(d) for d in delivery_rows],
    }


async def list_user_notifications(
    session: AsyncSession,
    *,
    user_id: str,
    unread_only: bool = False,
    category: str | None = None,
    limit: int = 40,
    offset: int = 0,
) -> dict[str, Any]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    count_stmt = select(func.count(Notification.id)).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
        count_stmt = count_stmt.where(Notification.is_read.is_(False))
    if category and category in NOTIFICATION_CATEGORIES:
        stmt = stmt.where(Notification.category == category)
        count_stmt = count_stmt.where(Notification.category == category)

    total = int(await session.scalar(count_stmt) or 0)
    unread_count = int(
        await session.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    rows = list(
        (
            await session.scalars(
                stmt.order_by(desc(Notification.created_at)).offset(max(0, offset)).limit(min(max(1, limit), 100))
            )
        ).all()
    )
    deliveries_by_id: dict[str, list[NotificationDelivery]] = {}
    if rows:
        ids = [r.id for r in rows]
        d_rows = list(
            (
                await session.scalars(
                    select(NotificationDelivery).where(NotificationDelivery.notification_id.in_(ids))
                )
            ).all()
        )
        for d in d_rows:
            deliveries_by_id.setdefault(d.notification_id, []).append(d)

    return {
        "total": total,
        "unread_count": unread_count,
        "items": [
            serialize_notification(r, deliveries=deliveries_by_id.get(r.id, [])) for r in rows
        ],
    }


async def mark_notification_read(
    session: AsyncSession,
    *,
    user_id: str,
    notification_id: str,
) -> Notification | None:
    row = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if row is None:
        return None
    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(timezone.utc)
        await session.flush()
    return row


async def mark_all_read(session: AsyncSession, *, user_id: str) -> int:
    now = datetime.now(timezone.utc)
    res = await session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=now)
    )
    await session.flush()
    return int(res.rowcount or 0)


async def delete_notification(
    session: AsyncSession,
    *,
    user_id: str,
    notification_id: str,
) -> bool:
    row = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if row is None:
        return False
    await session.delete(row)
    await session.flush()
    return True
