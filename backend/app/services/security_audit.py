"""Security event audit trail (Phase 08).

Authentication and session lifecycle events (logins, OTP flows, password
changes, logouts, re-authentication failures) are recorded in the existing
`AdminActionLog` table so `GET /api/v1/admin/users/audit` shows them next to
the admin mutations. Every payload is secret-free: never a password, OTP code,
session token, CSRF value or cookie content — only ids, masked phone numbers,
result and safe failure codes.
"""

from __future__ import annotations

import logging

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase5 import AdminActionLog

logger = logging.getLogger(__name__)


def mask_phone(phone: str | None) -> str | None:
    """Keep only the last 4 digits so audit rows never hold a full MSISDN."""
    cleaned = (phone or "").strip()
    if len(cleaned) < 4:
        return "***"
    return f"***{cleaned[-4:]}"


async def log_security_event(
    session: AsyncSession,
    request: Request | None,
    *,
    event: str,
    actor_id: str | None = None,
    target: str | None = None,
    result: str = "success",
    detail: str | None = None,
    phone: str | None = None,
) -> None:
    """Append one security audit row and commit it. Best-effort: a failed audit
    write must never turn an already-handled auth flow into a 500."""
    identity = getattr(request.state, "admin_identity", None) if request is not None else None
    if identity and identity.get("kind") == "user_session" and identity.get("user_id"):
        actor = f"user:{identity['user_id']}"
    elif actor_id:
        actor = f"user:{actor_id}"
    else:
        actor = "anonymous"
    payload: dict[str, object] = {
        "event": event,
        "result": result,
    }
    if request is not None:
        from app.core.client_ip import client_ip

        payload["ip"] = (client_ip(request) or "")[:64]
        payload["user_agent"] = (request.headers.get("user-agent") or "")[:256]
    if phone:
        payload["phone_masked"] = mask_phone(phone)
    if detail:
        payload["detail"] = detail[:120]
    row = AdminActionLog(
        actor=actor[:64],
        action=event[:64],
        target=(target or "")[:128],
        payload_json=payload,
    )
    session.add(row)
    try:
        await session.commit()
    except Exception:  # noqa: BLE001 - audit must not break the auth flow
        await session.rollback()
        logger.exception("security_audit.write_failed event=%s", event)
