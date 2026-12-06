"""Admin billing plans/settings & legacy user management/session routes (Phase 1 — T1.3)."""

from __future__ import annotations

from app.models.auth import PaymentTransaction, Plan, TokenUsageLog, User, UserSession
from app.models.curriculum import Book
from app.services.account_service import get_user_storage_quota_bytes
from app.services.admin_action_log import log_admin_action
from app.services.auth_billing_service import (
    apply_plan_to_user,
    get_or_init_billing_settings,
    get_or_init_plans,
    get_user_today_tokens,
    serialize_plan,
    serialize_user,
    utc_iso,
)
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from typing import Literal
from uuid import uuid4
from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

class BillingSettingsUpdateBody(BaseModel):
    token_price_per_1k_toman: int = Field(ge=1, le=100_000_000)
    starter_tokens: int = Field(ge=0, le=100_000_000)
    starter_duration_days: int = Field(ge=1, le=3650)
    starter_storage_bytes: int | None = Field(default=None, ge=1_048_576, le=10_737_418_240)


class PlanUpdateBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_toman: int | None = Field(default=None, ge=0, le=1_000_000_000)
    token_quota: int | None = Field(default=None, ge=1, le=1_000_000_000)
    monthly_ai_credits: int | None = Field(default=None, ge=0, le=1_000_000_000)
    monthly_sms_quota: int | None = Field(default=None, ge=0, le=1_000_000)
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    storage_quota_bytes: int | None = Field(default=None, ge=1_048_576, le=107_374_182_400)
    tier: str | None = Field(default=None, max_length=24)
    badge_fa: str | None = Field(default=None, max_length=64)
    features: list[str] | None = None
    is_legacy: bool | None = None
    legacy_alias_of: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None


class AdminUserUpdateBody(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    plan_code: str | None = Field(default=None, min_length=1, max_length=32)
    apply_plan_defaults: bool = True
    tokens_remaining: int | None = Field(default=None, ge=0, le=1_000_000_000)
    add_tokens: int | None = Field(default=None, ge=-1_000_000_000, le=1_000_000_000)
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    is_active: bool | None = None


@router.get("/billing")
async def get_admin_billing() -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        plans = await get_or_init_plans(session)
        await session.commit()
        return {
            "settings": {
                "token_price_per_1k_toman": billing.token_price_per_1k_toman,
                "starter_tokens": billing.starter_tokens,
                "starter_duration_days": billing.starter_duration_days,
                "starter_storage_bytes": billing.starter_storage_bytes,
            },
            "plans": [serialize_plan(plan) for plan in plans],
        }


@router.put("/billing/settings")
async def update_admin_billing_settings(request: Request, body: BillingSettingsUpdateBody) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        billing.token_price_per_1k_toman = body.token_price_per_1k_toman
        billing.starter_tokens = body.starter_tokens
        billing.starter_duration_days = body.starter_duration_days
        if body.starter_storage_bytes is not None:
            billing.starter_storage_bytes = body.starter_storage_bytes
        await session.commit()
        await session.refresh(billing)
        await log_admin_action(
            session,
            request,
            action="billing.settings.update",
            target="billing:settings",
            payload={
                "token_price_per_1k_toman": billing.token_price_per_1k_toman,
                "starter_tokens": billing.starter_tokens,
                "starter_duration_days": billing.starter_duration_days,
            },
        )
        return {
            "settings": {
                "token_price_per_1k_toman": billing.token_price_per_1k_toman,
                "starter_tokens": billing.starter_tokens,
                "starter_duration_days": billing.starter_duration_days,
                "starter_storage_bytes": billing.starter_storage_bytes,
            }
        }


@router.put("/billing/plans/{plan_code}")
async def update_admin_plan(plan_code: str, request: Request, body: PlanUpdateBody) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        await get_or_init_plans(session)
        plan = await session.scalar(select(Plan).where(Plan.code == plan_code.strip()))
        if plan is None:
            raise HTTPException(status_code=404, detail="پلن مورد نظر یافت نشد.")
        fields = body.model_fields_set
        if "name" in fields and body.name is not None:
            plan.name = body.name.strip()
        if "description" in fields and body.description is not None:
            plan.description = body.description.strip()
        if "price_toman" in fields and body.price_toman is not None:
            plan.price_toman = body.price_toman
        if "token_quota" in fields and body.token_quota is not None:
            plan.token_quota = body.token_quota
        if "monthly_ai_credits" in fields and body.monthly_ai_credits is not None:
            plan.monthly_ai_credits = body.monthly_ai_credits
        if "monthly_sms_quota" in fields and body.monthly_sms_quota is not None:
            plan.monthly_sms_quota = body.monthly_sms_quota
        if "duration_days" in fields and body.duration_days is not None:
            plan.duration_days = body.duration_days
        if "storage_quota_bytes" in fields and body.storage_quota_bytes is not None:
            plan.storage_quota_bytes = body.storage_quota_bytes
        if "tier" in fields and body.tier is not None:
            plan.tier = body.tier.strip().lower()
        if "badge_fa" in fields:
            plan.badge_fa = body.badge_fa.strip() if body.badge_fa else None
        if "features" in fields and body.features is not None:
            plan.features_json = [str(f).strip() for f in body.features if str(f).strip()][:12]
        if "is_legacy" in fields and body.is_legacy is not None:
            plan.is_legacy = body.is_legacy
        if "legacy_alias_of" in fields:
            plan.legacy_alias_of = body.legacy_alias_of.strip().lower() if body.legacy_alias_of else None
        if "is_active" in fields and body.is_active is not None:
            plan.is_active = body.is_active
        await session.commit()
        await session.refresh(plan)
        await log_admin_action(
            session,
            request,
            action="billing.plan.update",
            target=f"plan:{plan.code}",
            payload={"changed_fields": sorted(fields)},
        )
        return {"plan": serialize_plan(plan)}


@router.get("/users")
async def list_admin_users(
    request: Request,
    q: str | None = Query(None, max_length=64),
    plan: str | None = Query(None, max_length=32),
    role: str | None = Query(None, max_length=32),
    status: Literal["active", "inactive", "deleted", "all"] = Query("all"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    limit: int | None = Query(default=None, ge=1, le=500),
) -> dict[str, object]:
    """User list with search, role/plan/status filters and pagination.

    Delegates to `admin_user_service` so the admin UI and tests share one query path.
    `limit` keeps the previous (unpaginated) caller signature working: it maps onto
    `page_size` for page 1.
    """
    from app.services.admin_user_service import UserListQuery, actor_for_request, list_users

    async with _admin.async_session_factory() as session:
        actor = await actor_for_request(request, session)
        from app.services import permissions

        if not permissions.can_read_users(actor):
            raise HTTPException(status_code=403, detail="دسترسی به فهرست کاربران مجاز نیست.")
        effective_page_size = limit if limit is not None else page_size
        effective_page = 1 if limit is not None else page
        return await list_users(
            session,
            UserListQuery(
                q=q,
                role=role,
                status=status,
                plan=plan,
                page=effective_page,
                page_size=effective_page_size,
            ),
        )


@router.put("/users/{user_id}")
async def update_admin_user(user_id: str, body: AdminUserUpdateBody, request: Request) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="کاربر یافت نشد.")

        billing = await get_or_init_billing_settings(session)
        await get_or_init_plans(session)
        now = datetime.now(timezone.utc)
        fields = body.model_fields_set

        if "full_name" in fields:
            user.full_name = body.full_name.strip() if body.full_name and body.full_name.strip() else None
        if "is_active" in fields and body.is_active is not None:
            user.is_active = body.is_active

        if body.plan_code is not None:
            code = body.plan_code.strip()
            if code == "trial":
                if body.apply_plan_defaults:
                    apply_plan_to_user(
                        user,
                        plan_code="trial",
                        plan_name="هدیه ثبت‌نام",
                        tokens_granted=billing.starter_tokens,
                        duration_days=body.duration_days or billing.starter_duration_days,
                        carry_over_valid=False,
                        now=now,
                    )
                else:
                    user.plan_code = "trial"
                    user.plan_title = "هدیه ثبت‌نام"
            else:
                plan = await session.scalar(select(Plan).where(Plan.code == code))
                if plan is None:
                    raise HTTPException(status_code=404, detail="پلن انتخاب‌شده یافت نشد.")
                if body.apply_plan_defaults:
                    days = body.duration_days or plan.duration_days
                    apply_plan_to_user(
                        user,
                        plan_code=plan.code,
                        plan_name=plan.name,
                        tokens_granted=plan.token_quota,
                        duration_days=days,
                        carry_over_valid=True,
                        now=now,
                    )
                    session.add(
                        PaymentTransaction(
                            user_id=user.id,
                            plan_code=plan.code,
                            plan_name=plan.name,
                            amount_toman=0,
                            tokens_granted=plan.token_quota,
                            duration_days=days,
                            provider="admin_grant",
                            authority=f"ADMIN-{uuid4().hex[:10].upper()}",
                            ref_id="ADMIN",
                            status="paid",
                            paid_at=now,
                        )
                    )
                else:
                    user.plan_code = plan.code
                    user.plan_title = plan.name

        if body.tokens_remaining is not None:
            user.tokens_remaining = body.tokens_remaining
            if user.tokens_total < body.tokens_remaining:
                user.tokens_total = body.tokens_remaining

        if body.add_tokens is not None and body.add_tokens != 0:
            user.tokens_remaining = max(0, user.tokens_remaining + body.add_tokens)
            if body.add_tokens > 0:
                user.tokens_total = max(user.tokens_total, user.tokens_remaining)

        if body.duration_days is not None and body.plan_code is None:
            user.plan_expires_at = now + timedelta(days=body.duration_days)

        # Phase 08: mirror the newer admin_users contract — a deactivation must not
        # leave the target's live sessions valid, and the mutation needs audit rows.
        revoked_sessions = 0
        if "is_active" in fields and body.is_active is not None and not body.is_active:
            from app.services.auth_service import revoke_user_sessions

            revoked_sessions = await revoke_user_sessions(session, user.id, now=now)

        await session.commit()
        await session.refresh(user)
        if "is_active" in fields and body.is_active is not None:
            await log_admin_action(
                session,
                request,
                action="user.deactivate" if not body.is_active else "user.activate",
                target=f"user:{user.id}",
                payload={"source": "legacy_users_endpoint", "revoked_sessions": revoked_sessions},
            )
        credit_fields = [
            name
            for name in ("plan_code", "tokens_remaining", "add_tokens", "duration_days", "apply_plan_defaults")
            if getattr(body, name, None) is not None
        ]
        if credit_fields:
            await log_admin_action(
                session,
                request,
                action="user.credits",
                target=f"user:{user.id}",
                payload={"source": "legacy_users_endpoint", "fields": credit_fields},
            )
        today_tokens = await get_user_today_tokens(session, user.id)
        storage_quota = await get_user_storage_quota_bytes(session, user, billing)
        return {
            "user": serialize_user(
                user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=storage_quota,
                now=now,
            )
        }


@router.get("/users/{user_id}/usage")
async def get_admin_user_usage(
    user_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="کاربر یافت نشد.")

        billing = await get_or_init_billing_settings(session)
        now = datetime.now(timezone.utc)
        today_tokens = await get_user_today_tokens(session, user.id)

        action_rows = (
            await session.execute(
                select(
                    TokenUsageLog.action,
                    func.count(TokenUsageLog.id),
                    func.coalesce(func.sum(TokenUsageLog.prompt_tokens), 0),
                    func.coalesce(func.sum(TokenUsageLog.completion_tokens), 0),
                    func.coalesce(func.sum(TokenUsageLog.total_tokens), 0),
                    func.coalesce(func.sum(TokenUsageLog.cost_toman), 0),
                )
                .where(TokenUsageLog.user_id == user.id)
                .group_by(TokenUsageLog.action)
                .order_by(func.coalesce(func.sum(TokenUsageLog.total_tokens), 0).desc())
            )
        ).all()

        cutoff = now - timedelta(days=days)
        daily_source_rows = (
            await session.execute(
                select(
                    TokenUsageLog.created_at,
                    TokenUsageLog.total_tokens,
                    TokenUsageLog.cost_toman,
                )
                .where(TokenUsageLog.user_id == user.id, TokenUsageLog.created_at >= cutoff)
                .order_by(TokenUsageLog.created_at.desc())
            )
        ).all()
        daily_buckets: dict[str, dict[str, int]] = {}
        for created_at, total_tok, cost_tm in daily_source_rows:
            dt = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=timezone.utc)
            date_key = dt.date().isoformat()
            bucket = daily_buckets.setdefault(
                date_key, {"requests": 0, "total_tokens": 0, "cost_toman": 0}
            )
            bucket["requests"] += 1
            bucket["total_tokens"] += int(total_tok or 0)
            bucket["cost_toman"] += int(cost_tm or 0)

        log_rows = (
            await session.execute(
                select(TokenUsageLog, Book.title)
                .outerjoin(Book, TokenUsageLog.book_id == Book.id)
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

        storage_quota = await get_user_storage_quota_bytes(session, user, billing)
        return {
            "user": serialize_user(
                user,
                today_tokens=today_tokens,
                token_price_per_1k_toman=billing.token_price_per_1k_toman,
                storage_quota_bytes=storage_quota,
                now=now,
            ),
            "token_price_per_1k_toman": billing.token_price_per_1k_toman,
            "by_action": [
                {
                    "action": action,
                    "count": int(cnt or 0),
                    "prompt_tokens": int(p_tok or 0),
                    "completion_tokens": int(c_tok or 0),
                    "total_tokens": int(t_tok or 0),
                    "cost_toman": int(cost or 0),
                }
                for action, cnt, p_tok, c_tok, t_tok, cost in action_rows
            ],
            "daily": [
                {"date": date_key, **stats}
                for date_key, stats in sorted(daily_buckets.items(), reverse=True)
            ],
            "logs": [
                {
                    "id": item.id,
                    "action": item.action,
                    "book_id": item.book_id,
                    "book_title": book_title,
                    "prompt_tokens": item.prompt_tokens,
                    "completion_tokens": item.completion_tokens,
                    "total_tokens": item.total_tokens,
                    "cost_toman": item.cost_toman,
                    "created_at": utc_iso(item.created_at),
                }
                for item, book_title in log_rows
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



@router.get("/users/{user_id}/sessions")
async def get_admin_user_sessions(user_id: str) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    async with _admin.async_session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="کاربر یافت نشد.")
        rows = (
            await session.scalars(
                select(UserSession)
                .where(UserSession.user_id == user_id)
                .order_by(UserSession.created_at.desc())
                .limit(30)
            )
        ).all()
        items = []
        for s in rows:
            exp = s.expires_at if s.expires_at.tzinfo is not None else s.expires_at.replace(tzinfo=timezone.utc)
            items.append(
                {
                    "id": s.id,
                    "user_agent": s.user_agent,
                    "ip_address": s.ip_address,
                    "is_active": s.revoked_at is None and exp > now,
                    "last_seen_at": utc_iso(s.last_seen_at),
                    "expires_at": utc_iso(s.expires_at),
                    "revoked_at": utc_iso(s.revoked_at),
                    "created_at": utc_iso(s.created_at),
                }
            )
        return {"user_id": user_id, "sessions": items}


@router.post("/users/{user_id}/revoke-sessions")
async def revoke_admin_user_sessions(user_id: str) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    async with _admin.async_session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="کاربر یافت نشد.")
        result = await session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await session.commit()
        return {"user_id": user_id, "revoked_count": int(result.rowcount or 0)}

