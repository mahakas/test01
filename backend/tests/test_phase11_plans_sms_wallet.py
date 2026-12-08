"""Phase 11 (T11.1–T11.2) integration tests: 4-tier plans, legacy mapping, Zarinpal idempotency & SMS Wallet."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import secrets
import subprocess
import sys

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import admin as admin_api
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.auth import User, UserSession
from app.models.capabilities import Capability
from app.models.credits import AiCreditWallet
from app.models.sms_wallet import (
    SmsDeliveryLog,
    SmsLedger,
    SmsLedgerImmutabilityError,
    SmsTariffRule,
    SmsWallet,
)
from app.services import auth_billing_service, capability_service, notification_service
from app.services.sms_provider import SmsDeliveryResult, SmsProvider
from app.services.sms_wallet_service import (
    InsufficientSmsBalanceError,
    PLATFORM_GENERAL_OWNER_ID,
    PLATFORM_OTP_OWNER_ID,
    calculate_sms_segments,
    credit_sms_wallet,
    ensure_sms_defaults,
    reconcile_sms_wallet,
    send_tracked_otp,
    send_tracked_sms,
)

ADMIN_HEADERS = {
    "X-Admin-Username": "admin",
    "X-Admin-Password": "123",
}


class _FailingSmsProvider(SmsProvider):
    provider_name = "kavenegar"

    async def send_otp(self, *, phone_number: str, code: str) -> SmsDeliveryResult:
        raise RuntimeError("upstream gateway timeout")

    async def send_text(self, *, phone_number: str, message: str) -> SmsDeliveryResult:
        raise RuntimeError("upstream gateway timeout")


class _HealthyFakeSmsProvider(SmsProvider):
    provider_name = "demo"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send_otp(self, *, phone_number: str, code: str) -> SmsDeliveryResult:
        self.sent.append(("otp", phone_number, code))
        return SmsDeliveryResult(provider="demo", delivered=True, message_id="msg-otp-1")

    async def send_text(self, *, phone_number: str, message: str) -> SmsDeliveryResult:
        self.sent.append(("text", phone_number, message))
        return SmsDeliveryResult(provider="demo", delivered=True, message_id="msg-txt-1")


@pytest_asyncio.fixture()
async def p11_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase11.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("PAYMENT_PROVIDER", "demo")
    monkeypatch.setenv("SMS_PROVIDER", "demo")
    get_settings.cache_clear()

    engine = create_async_engine(db_url, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    orig_admin_factory = admin_api.async_session_factory
    admin_api.async_session_factory = factory
    if hasattr(admin_api, "_reset_rate_limiter_for_tests"):
        admin_api._reset_rate_limiter_for_tests()

    async def _override_session():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session

    async def _make_user(
        *,
        phone: str,
        role: str = "student",
        name: str = "کاربر آزمایشی",
        plan_code: str = "trial",
        tokens_remaining: int = 15_000,
        expires_days: int = 7,
    ) -> tuple[User, dict[str, str]]:
        now = datetime.now(timezone.utc)
        async with factory() as s:
            user = User(
                phone_number=phone,
                full_name=name,
                role=role,
                plan_code=plan_code,
                plan_title=plan_code,
                tokens_total=tokens_remaining,
                tokens_remaining=tokens_remaining,
                plan_expires_at=now + timedelta(days=expires_days),
                is_active=True,
            )
            s.add(user)
            await s.flush()
            nonce = secrets.token_hex(12)
            token = auth_billing_service.create_user_session_token(user.id, nonce=nonce)
            s.add(
                UserSession(
                    user_id=user.id,
                    token_nonce=nonce,
                    expires_at=now + timedelta(days=7),
                )
            )
            await s.commit()
            await s.refresh(user)
            return user, {"Authorization": f"Bearer {token}"}

    try:
        yield {"engine": engine, "factory": factory, "make_user": _make_user, "db_file": db_file}
    finally:
        app.dependency_overrides.pop(get_session, None)
        admin_api.async_session_factory = orig_admin_factory
        get_settings.cache_clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_four_official_tiers_legacy_alias_mapping_and_migration(p11_env):
    factory = p11_env["factory"]
    make_user = p11_env["make_user"]

    student, headers = await make_user(phone="09121110001", plan_code="trial", tokens_remaining=10_000)
    legacy_norm, _ = await make_user(phone="09121110002", plan_code="normal", tokens_remaining=321_000, expires_days=20)
    legacy_pro, _ = await make_user(phone="09121110003", plan_code="pro", tokens_remaining=765_000, expires_days=15)
    legacy_vip, _ = await make_user(phone="09121110004", plan_code="vip", tokens_remaining=2_500_000, expires_days=60)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Default GET /api/v1/plans keeps all 7 active plans (4 official + 3 legacy) for backward compat
        r_all = await client.get("/api/v1/plans")
        assert r_all.status_code == 200
        body = r_all.json()
        codes_all = {p["code"] for p in body["plans"]}
        assert {"gift", "basic", "professional", "premium", "normal", "pro", "vip"}.issubset(codes_all)
        assert [p["code"] for p in body["official_plans"]] == ["gift", "basic", "professional", "premium"]
        assert body["legacy_mapping"] == {
            "trial": "gift",
            "normal": "basic",
            "pro": "professional",
            "vip": "premium",
        }

        # Filter mode ?tier_mode=official returns exactly the 4 official Blueprint tiers
        r_off = await client.get("/api/v1/plans?tier_mode=official")
        assert r_off.status_code == 200
        off_plans = r_off.json()["plans"]
        assert [p["code"] for p in off_plans] == ["gift", "basic", "professional", "premium"]
        assert off_plans[0]["price_toman"] == 0
        assert off_plans[0]["monthly_sms_quota"] == 5
        assert off_plans[2]["monthly_ai_credits"] == 120_000
        assert off_plans[2]["monthly_sms_quota"] == 60

        # Bidirectional capability alias checks: legacy `pro` satisfies `professional` and vice versa
        cap_new = Capability(key="x1", title_fa="t", is_enabled=True, allowed_plans_json=["professional"])
        assert capability_service.is_capability_allowed(cap_new, role="student", plan_code="pro")
        assert capability_service.is_capability_allowed(cap_new, role="student", plan_code="professional")
        assert not capability_service.is_capability_allowed(cap_new, role="student", plan_code="basic")

        cap_old = Capability(key="x2", title_fa="t", is_enabled=True, allowed_plans_json=["vip"])
        assert capability_service.is_capability_allowed(cap_old, role="student", plan_code="premium")
        assert capability_service.is_capability_allowed(cap_old, role="student", plan_code="vip")

        # Claim free Gift plan once -> grants AI Credits & SMS quota; second claim returns 409
        r_gift1 = await client.post("/api/v1/plans/checkout", headers=headers, json={"plan_code": "gift"})
        assert r_gift1.status_code == 200
        g_data = r_gift1.json()
        assert g_data["status"] == "paid"
        assert g_data["ai_credits_granted"] == 2_000
        assert g_data["sms_quota_granted"] == 5
        assert g_data["user"]["plan_code"] == "gift"
        assert g_data["user"]["canonical_plan_code"] == "gift"

        r_gift2 = await client.post("/api/v1/plans/checkout", headers=headers, json={"plan_code": "gift"})
        assert r_gift2.status_code == 409

        # Admin legacy migration dry-run leaves rows untouched
        r_dry = await client.post(
            "/api/v1/admin/sms/plans/migrate-legacy",
            headers=ADMIN_HEADERS,
            json={"dry_run": True},
        )
        assert r_dry.status_code == 200
        assert r_dry.json()["total_affected"] == 3
        assert r_dry.json()["breakdown"]["pro"]["migrated"] == 0

        # Live migration maps normal->basic, pro->professional, vip->premium preserving balances
        r_live = await client.post(
            "/api/v1/admin/sms/plans/migrate-legacy",
            headers=ADMIN_HEADERS,
            json={"dry_run": False},
        )
        assert r_live.status_code == 200
        assert r_live.json()["total_affected"] == 3
        assert r_live.json()["breakdown"]["normal"]["migrated"] == 1
        assert r_live.json()["breakdown"]["pro"]["migrated"] == 1
        assert r_live.json()["breakdown"]["vip"]["migrated"] == 1

    async with factory() as s:
        u_n = await s.get(User, legacy_norm.id)
        u_p = await s.get(User, legacy_pro.id)
        u_v = await s.get(User, legacy_vip.id)
        assert u_n is not None and u_n.plan_code == "basic" and u_n.tokens_remaining == 321_000
        assert u_p is not None and u_p.plan_code == "professional" and u_p.tokens_remaining == 765_000
        assert u_v is not None and u_v.plan_code == "premium" and u_v.tokens_remaining == 2_500_000


@pytest.mark.asyncio
async def test_zarinpal_sandbox_checkout_and_verify_idempotency(p11_env, monkeypatch):
    factory = p11_env["factory"]
    make_user = p11_env["make_user"]

    student, headers = await make_user(phone="09122220001", plan_code="trial", tokens_remaining=15_000)

    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("PAYMENT_PROVIDER", "zarinpal")
    monkeypatch.setenv("ZARINPAL_MERCHANT_ID", "00000000-0000-0000-0000-000000000000")
    monkeypatch.setenv("ZARINPAL_SANDBOX", "true")
    get_settings.cache_clear()

    verify_calls: list[dict] = []
    real_async_client_post = httpx.AsyncClient.post

    async def _fake_zarinpal_post(self, url, *args, **kwargs):
        url_str = str(url)
        if "sandbox.zarinpal.com/pg/v4/payment/request.json" in url_str:
            return httpx.Response(
                200,
                json={"data": {"code": 100, "authority": "S00000000000000000000000000000099999"}},
                request=httpx.Request("POST", url_str),
            )
        if "sandbox.zarinpal.com/pg/v4/payment/verify.json" in url_str:
            verify_calls.append(kwargs.get("json") or {})
            code = 100 if len(verify_calls) == 1 else 101
            return httpx.Response(
                200,
                json={"data": {"code": code, "ref_id": 987654321}},
                request=httpx.Request("POST", url_str),
            )
        return await real_async_client_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_zarinpal_post)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Step 1: Checkout redirects to Zarinpal sandbox
        r_init = await client.post(
            "/api/v1/plans/checkout",
            headers=headers,
            json={"plan_code": "professional"},
        )
        assert r_init.status_code == 200
        init_body = r_init.json()
        assert init_body["status"] == "redirect"
        tx_id = init_body["transaction_id"]
        authority = init_body["authority"]
        assert "sandbox.zarinpal.com/pg/StartPay/" in init_body["payment_url"]

        # Step 2: First verify settles payment & grants tokens + AI Credits + SMS quota
        r_v1 = await client.post(
            "/api/v1/plans/verify",
            headers=headers,
            json={"transaction_id": tx_id, "authority": authority, "status": "OK"},
        )
        assert r_v1.status_code == 200
        v1 = r_v1.json()
        assert v1["status"] == "paid"
        assert v1["already_verified"] is False
        assert v1["ref_id"] == "987654321"
        assert v1["ai_credits_granted"] == 120_000
        assert v1["sms_quota_granted"] == 60
        tokens_after_v1 = v1["user"]["tokens_remaining"]
        expires_after_v1 = v1["user"]["plan_expires_at"]
        # Trial starter tokens do not carry over on first paid upgrade; exact grant is 1,200,000.
        assert tokens_after_v1 == 1_200_000

        # Step 3: Duplicate verify (POST and GET) MUST be strictly idempotent
        r_v2 = await client.post(
            "/api/v1/plans/verify",
            headers=headers,
            json={"transaction_id": tx_id, "authority": authority, "status": "OK"},
        )
        assert r_v2.status_code == 200
        v2 = r_v2.json()
        assert v2["already_verified"] is True
        assert v2["ai_credits_granted"] == 0
        assert v2["sms_quota_granted"] == 0
        assert v2["user"]["tokens_remaining"] == tokens_after_v1
        assert v2["user"]["plan_expires_at"] == expires_after_v1

        r_v3 = await client.get(
            f"/api/v1/plans/verify?Authority={authority}&Status=OK&payment_tx={tx_id}",
            headers=headers,
        )
        assert r_v3.status_code == 200
        assert r_v3.json()["already_verified"] is True
        # Gateway verify endpoint was only invoked ONCE
        assert len(verify_calls) == 1

        # Step 4: Verify user's AI Credit & SMS wallets have NO double counting & reconcile cleanly
        r_sms = await client.get("/api/v1/plans/sms-wallet", headers=headers)
        assert r_sms.status_code == 200
        sms_data = r_sms.json()
        assert sms_data["reconciled"] is True
        assert sms_data["wallet"]["balance_units"] == 60
        assert sms_data["canonical_plan_code"] == "professional"
        assert sms_data["is_legacy_plan"] is False

        async with factory() as s:
            ai_w = await s.scalar(select(AiCreditWallet).where(AiCreditWallet.user_id == student.id))
            assert ai_w is not None
            # Phase 7 rule converts 15,000 trial tokens -> 1,500 opening credits + 120,000 plan_grant = 121,500
            assert int(ai_w.balance_credits) == 121_500

        # Step 5: Cancelled payment (Status=NOK) returns 402 and grants nothing
        r_init2 = await client.post("/api/v1/plans/checkout", headers=headers, json={"plan_code": "basic"})
        tx2 = r_init2.json()["transaction_id"]
        r_nok = await client.post(
            "/api/v1/plans/verify",
            headers=headers,
            json={"transaction_id": tx2, "authority": r_init2.json()["authority"], "status": "NOK"},
        )
        assert r_nok.status_code == 402


@pytest.mark.asyncio
async def test_sms_atomic_debit_auto_refund_segments_and_append_only_triggers(p11_env, tmp_path):
    factory = p11_env["factory"]

    # Segment calculation accuracy (Persian UCS-2 vs ASCII GSM-7)
    assert calculate_sms_segments("سلام") == 1
    assert calculate_sms_segments("س" * 70) == 1
    assert calculate_sms_segments("س" * 71) == 2
    assert calculate_sms_segments("A" * 160) == 1
    assert calculate_sms_segments("A" * 161) == 2

    healthy = _HealthyFakeSmsProvider()
    failing = _FailingSmsProvider()

    async with factory() as s:
        otp_w, gen_w = await ensure_sms_defaults(s)
        init_otp_units = int(otp_w.balance_units)
        init_otp_toman = int(otp_w.balance_toman)
        init_gen_units = int(gen_w.balance_units)
        init_gen_toman = int(gen_w.balance_toman)

        # 1) Successful OTP send deducts 1 unit & demo/otp tariff (150 Toman)
        res, log_ok = await send_tracked_otp(
            s, phone_number="09123330001", code="482910", purpose="login", provider=healthy, commit=True
        )
        assert res.delivered is True
        assert log_ok.status == "sent"
        assert log_ok.total_cost_toman == 150
        await s.refresh(otp_w)
        assert int(otp_w.balance_units) == init_otp_units - 1
        assert int(otp_w.balance_toman) == init_otp_toman - 150
        assert int(otp_w.reserved_units) == 0
        assert (await reconcile_sms_wallet(s, otp_w.id))["reconciled"] is True

        # 2) Failed OTP send auto-refunds reserved unit & Toman and logs status='refunded'
        before_fail_units = int(otp_w.balance_units)
        before_fail_toman = int(otp_w.balance_toman)
        with pytest.raises(RuntimeError, match="upstream gateway timeout"):
            await send_tracked_otp(
                s, phone_number="09123330002", code="111222", purpose="login", provider=failing, commit=True
            )
        await s.refresh(otp_w)
        assert int(otp_w.balance_units) == before_fail_units
        assert int(otp_w.balance_toman) == before_fail_toman
        assert int(otp_w.reserved_units) == 0
        rec_otp = await reconcile_sms_wallet(s, otp_w.id)
        assert rec_otp["reconciled"] is True

        refunded_log = await s.scalar(
            select(SmsDeliveryLog).where(SmsDeliveryLog.status == "refunded", SmsDeliveryLog.category == "otp")
        )
        assert refunded_log is not None
        assert refunded_log.ledger_reserve_id is not None
        assert refunded_log.ledger_refund_id is not None

        # 3) Failed multi-segment Persian SMS auto-refunds ALL 2 segments from system_general
        with pytest.raises(RuntimeError, match="upstream gateway timeout"):
            await send_tracked_sms(
                s,
                phone_number="09123330003",
                message="گ" * 100,  # 2 UCS-2 segments
                category="notification",
                provider=failing,
                commit=True,
            )
        await s.refresh(gen_w)
        assert int(gen_w.balance_units) == init_gen_units
        assert int(gen_w.balance_toman) == init_gen_toman
        assert int(gen_w.reserved_units) == 0
        assert (await reconcile_sms_wallet(s, gen_w.id))["reconciled"] is True

        # 4) ORM immutability listener blocks UPDATE and DELETE on sms_ledger
        any_entry = await s.scalar(select(SmsLedger).limit(1))
        assert any_entry is not None
        any_entry.description = "tampered"
        with pytest.raises(SmsLedgerImmutabilityError):
            await s.flush()
        await s.rollback()

        any_entry2 = await s.scalar(select(SmsLedger).limit(1))
        assert any_entry2 is not None
        await s.delete(any_entry2)
        with pytest.raises(SmsLedgerImmutabilityError):
            await s.flush()
        await s.rollback()

    # 5) Raw SQLite triggers installed by Alembic migration f8a9b0c1d2e3 forbid direct SQL mutation
    trig_db = tmp_path / "alembic_trig.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{trig_db}"
    env.setdefault("LLM_BASE_URL", "http://localhost:8000/v1")
    env.setdefault("LLM_API_KEY", "test-key")
    env.setdefault("VISION_MODEL_A", "gpt-4o-mini")
    env.setdefault("VISION_MODEL_B", "gpt-4o-mini")
    env.setdefault("VISION_MODEL_PRIMARY", "gpt-4o-mini")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=os.path.dirname(os.path.dirname(__file__)),
        env=env,
        check=True,
        capture_output=True,
    )
    trig_eng = create_async_engine(f"sqlite+aiosqlite:///{trig_db}", future=True)
    trig_factory = async_sessionmaker(trig_eng, expire_on_commit=False)
    try:
        async with trig_factory() as ts:
            await ensure_sms_defaults(ts)
            await ts.commit()
            with pytest.raises((IntegrityError, OperationalError, Exception), match="append-only"):
                await ts.execute(text("UPDATE sms_ledger SET delta_units = 999999"))
            await ts.rollback()
            with pytest.raises((IntegrityError, OperationalError, Exception), match="append-only"):
                await ts.execute(text("DELETE FROM sms_ledger"))
            await ts.rollback()
    finally:
        await trig_eng.dispose()


@pytest.mark.asyncio
async def test_otp_budget_isolated_when_general_pool_exhausted(p11_env):
    factory = p11_env["factory"]
    make_user = p11_env["make_user"]

    student, _ = await make_user(phone="09124440001")
    async with factory() as s:
        u = await s.get(User, student.id)
        assert u is not None
        u.preferences = {"notifications": {"exam_reminders": True, "sms_updates": True, "email_updates": False}}
        otp_w, gen_w = await ensure_sms_defaults(s)
        # Drain general pool to 40 units (below critical_reserve_units=50 & low_threshold=300)
        drain_1 = int(gen_w.balance_units) - 40
        await credit_sms_wallet(
            s,
            wallet_id=gen_w.id,
            delta_units=-drain_1,
            entry_type="admin_debit",
            idempotency_key="test:drain_to_40",
            description="تخلیه آزمایشی عمومی تا زیر رزرو بحرانی",
        )
        await s.commit()

        # Promotional SMS is blocked because 40 < 1 + 50 critical reserve
        with pytest.raises(InsufficientSmsBalanceError):
            await send_tracked_sms(
                s,
                phone_number="09124440001",
                message="تخفیف ویژه!",
                category="promotional",
                commit=True,
            )

        # Now drain remaining 40 units of general pool to ZERO
        await credit_sms_wallet(
            s,
            wallet_id=gen_w.id,
            delta_units=-40,
            entry_type="admin_debit",
            idempotency_key="test:drain_to_0",
            description="تخلیه کامل عمومی",
        )
        await s.commit()

        # Non-OTP notification gracefully succeeds for in_app while marking sms delivery failed
        disp = await notification_service.dispatch_notification(
            s,
            user=u,
            category="exam_reminders",
            title="یادآور آزمون",
            body="فردا آزمون ریاضی دارید.",
            channels=["in_app", "sms"],
        )
        await s.commit()
        by_ch = {d["channel"]: d for d in disp["deliveries"]}
        assert by_ch["in_app"]["status"] == "sent"
        assert by_ch["sms"]["status"] == "failed"
        assert by_ch["sms"]["detail"] == "insufficient_sms_balance"

    # CRITICAL INVARIANT: OTP login STILL works seamlessly via isolated system_otp pool!
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_otp = await client.post("/api/v1/auth/request-otp", json={"phone_number": "09124440099"})
        assert r_otp.status_code == 200
        assert len(r_otp.json()["demo_code"]) == 6

        # Admin overview surfaces early low-balance alert for system_general
        r_ov = await client.get("/api/v1/admin/sms/overview", headers=ADMIN_HEADERS)
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov["otp_isolated"] is True
        assert ov["general_wallet"]["balance_units"] == 0
        assert ov["general_wallet"]["is_critical_balance"] is True
        assert ov["otp_wallet"]["balance_units"] == 4999
        assert any(a["owner_id"] == PLATFORM_GENERAL_OWNER_ID for a in ov["alerts"])


@pytest.mark.asyncio
async def test_admin_sms_console_endpoints_and_guards(p11_env):
    make_user = p11_env["make_user"]
    _, stu_headers = await make_user(phone="09125550001", role="student")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Anonymous & student denied
        assert (await client.get("/api/v1/admin/sms/overview")).status_code in {401, 403}
        assert (await client.get("/api/v1/admin/sms/overview", headers=stu_headers)).status_code in {401, 403}

        # Admin lists wallets
        r_w = await client.get("/api/v1/admin/sms/wallets?owner_type=platform", headers=ADMIN_HEADERS)
        assert r_w.status_code == 200
        wallets = {w["owner_id"]: w for w in r_w.json()["items"]}
        otp_id = wallets[PLATFORM_OTP_OWNER_ID]["id"]
        gen_id = wallets[PLATFORM_GENERAL_OWNER_ID]["id"]

        # Idempotent top-up
        idem = "admin-topup-unique-1"
        r_t1 = await client.post(
            "/api/v1/admin/sms/wallets/topup",
            headers=ADMIN_HEADERS,
            json={"wallet_id": gen_id, "delta_units": 500, "delta_toman": 125_000, "idempotency_key": idem},
        )
        assert r_t1.status_code == 200
        assert r_t1.json()["created"] is True
        assert r_t1.json()["wallet"]["balance_units"] == 2500

        r_t2 = await client.post(
            "/api/v1/admin/sms/wallets/topup",
            headers=ADMIN_HEADERS,
            json={"wallet_id": gen_id, "delta_units": 500, "delta_toman": 125_000, "idempotency_key": idem},
        )
        assert r_t2.status_code == 200
        assert r_t2.json()["created"] is False
        assert r_t2.json()["wallet"]["balance_units"] == 2500

        # Transfer from general -> otp
        r_xf = await client.post(
            "/api/v1/admin/sms/wallets/transfer",
            headers=ADMIN_HEADERS,
            json={"source_wallet_id": gen_id, "target_wallet_id": otp_id, "units": 300, "unit_value_toman": 250},
        )
        assert r_xf.status_code == 200
        assert r_xf.json()["created"] is True

        # Update thresholds
        r_th = await client.patch(
            f"/api/v1/admin/sms/wallets/{otp_id}/thresholds",
            headers=ADMIN_HEADERS,
            json={"low_balance_threshold_units": 800, "critical_reserve_units": 200},
        )
        assert r_th.status_code == 200
        assert r_th.json()["wallet"]["low_balance_threshold_units"] == 800

        # Upsert tariff
        r_tar = await client.put(
            "/api/v1/admin/sms/tariffs",
            headers=ADMIN_HEADERS,
            json={"provider": "demo", "category": "report", "cost_per_segment_toman": 180, "note": "تست تعرفه"},
        )
        assert r_tar.status_code == 200
        assert r_tar.json()["tariff"]["cost_per_segment_toman"] == 180

        # Tracked admin test-send uses updated tariff
        r_send = await client.post(
            "/api/v1/admin/sms/test-send",
            headers=ADMIN_HEADERS,
            json={"phone_number": "09125550099", "category": "report", "message": "گزارش هفتگی تست"},
        )
        assert r_send.status_code == 200
        assert r_send.json()["delivery"]["unit_cost_toman"] == 180
        assert r_send.json()["delivery"]["status"] == "sent"

        # Ledger, deliveries & plans summary
        assert (await client.get("/api/v1/admin/sms/ledger", headers=ADMIN_HEADERS)).status_code == 200
        assert (await client.get("/api/v1/admin/sms/deliveries?status=sent", headers=ADMIN_HEADERS)).json()["total"] >= 1
        r_ps = await client.get("/api/v1/admin/sms/plans/summary", headers=ADMIN_HEADERS)
        assert r_ps.status_code == 200
        assert len(r_ps.json()["official_plans"]) == 4
        assert len(r_ps.json()["legacy_plans"]) == 3


async def test_ensure_sms_defaults_race_safe_for_tariff_rules(p11_env):
    """Concurrent admin-SMS console loads all call ensure_sms_defaults; the tariff
    seeding must be idempotent even when a concurrent request already inserted the
    rules between the existence read and the insert (unique (provider, category))."""
    factory = p11_env["factory"]

    async with factory() as s:
        await ensure_sms_defaults(s)
        await s.commit()

    # Simulate the race window: a second request's existence read is stale (sees no
    # tariff rules) although the rows now exist, so it attempts the inserts again.
    async with factory() as s:
        real_scalars = s.scalars

        class _StaleResult:
            def all(self):
                return []  # pretend no tariff rules exist yet

        async def stale_scalars(stmt, *args, **kwargs):
            return _StaleResult()

        s.scalars = stale_scalars
        otp_w, gen_w = await ensure_sms_defaults(s)
        assert otp_w is not None and gen_w is not None
        await s.commit()

    async with factory() as s:
        rows = (await s.scalars(select(SmsTariffRule))).all()
        keys = [(r.provider, r.category) for r in rows]
        assert len(keys) == len(set(keys)), "duplicate tariff rules must not be created"
        assert keys, "default tariff rules must exist"
