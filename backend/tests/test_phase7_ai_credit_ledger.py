"""Phase 7 AI Credit Ledger, Model Pricing & P&L tests (T7.1–T7.4).

Covers every roadmap acceptance criterion:
- Zero hardcoded ``_PRICE_PER_MTOK`` left in ``ai_gateway.py``
- Real per-model USD pricing (tokens, audio/min, image/unit) + live DB updates reflected in audit log
- Strict append-only immutability (ORM listeners AND SQLite DB triggers via Alembic migration)
- Concurrency: 10 parallel reservations against a limited balance (zero overspend, SUM(ledger)==wallet)
- Atomic reserve -> settle (surplus refund) & 100% refund on provider failure
- Idempotent legacy ``users.tokens_remaining`` -> ``opening_balance`` migration
- Admin financial P&L console & authenticated user billing statement APIs
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import tempfile

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import httpx
import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import require_authenticated_user
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app as fastapi_app
from app.models.auth import PaymentTransaction, User
from app.models.credits import (
    AiCreditLedger,
    AiCreditWallet,
    LedgerImmutabilityError,
    ModelPricingCatalog,
)
from app.models.governance import AiAuditLog
from app.services import ai_gateway
from app.services.credit_ledger_service import (
    InsufficientCreditsError,
    calculate_ai_cost,
    credit_wallet,
    ensure_pricing_seeded,
    get_or_create_wallet,
    migrate_all_legacy_balances,
    reconcile_wallets,
    refund_reservation,
    reserve_credits,
    settle_reservation,
)

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}


async def _make_db(tmp_path: Path, name: str = "phase7_credits.db"):
    db_file = tmp_path / name
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file}",
        poolclass=NullPool,
        connect_args={"timeout": 30},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory, db_file


@pytest.mark.asyncio
async def test_t71_zero_hardcoded_prices_and_live_catalog_cost(tmp_path: Path):
    # Hard acceptance check: zero hardcoded _PRICE_PER_MTOK remaining in ai_gateway.py
    gw_path = Path(ai_gateway.__file__).resolve()
    gw_src = gw_path.read_text(encoding="utf-8")
    assert "_PRICE_PER_MTOK" not in gw_src
    assert not hasattr(ai_gateway, "_PRICE_PER_MTOK")

    engine, factory, _ = await _make_db(tmp_path, "pricing.db")
    try:
        async with factory() as s:
            await ensure_pricing_seeded(s)
            await s.commit()

            # GPT-4o: $2.50/1M in, $10.00/1M out
            bd_4o = await calculate_ai_cost(
                s, model_name="openai/gpt-4o", tokens_in=1_000_000, tokens_out=500_000
            )
            assert bd_4o.model_key_matched == "gpt-4o"
            assert bd_4o.cost_usd == pytest.approx(7.50, rel=1e-6)
            assert bd_4o.cost_toman == 7.5 * 70000
            assert bd_4o.credits == int(7.5 * 1000 * 1.25)

            # Local BAAI/bge-m3 is $0 -> 0 credits
            bd_local = await calculate_ai_cost(
                s, model_name="BAAI/bge-m3", tokens_in=500_000, tokens_out=0
            )
            assert bd_local.cost_usd == 0.0
            assert bd_local.credits == 0

            # Whisper audio/min pricing ($0.006/min -> 120s = $0.012)
            bd_audio = await calculate_ai_cost(s, model_name="whisper-1", audio_seconds=120.0)
            assert bd_audio.cost_usd == pytest.approx(0.012, rel=1e-6)
            assert bd_audio.credits > 0

            # Updating DB pricing immediately affects calculation
            row = await s.scalar(
                select(ModelPricingCatalog).where(ModelPricingCatalog.model_key == "gpt-4o-mini")
            )
            assert row is not None
            row.input_usd_per_1m = 2.0
            row.output_usd_per_1m = 8.0
            await s.commit()

            bd_updated = await calculate_ai_cost(
                s, model_name="gpt-4o-mini-2025", tokens_in=500_000, tokens_out=250_000
            )
            assert bd_updated.model_key_matched == "gpt-4o-mini"
            assert bd_updated.cost_usd == pytest.approx(3.0, rel=1e-6)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_t71_append_only_orm_immutability(tmp_path: Path):
    engine, factory, _ = await _make_db(tmp_path, "immut.db")
    try:
        async with factory() as s:
            u = User(phone_number="09120007001", role="student", tokens_remaining=0)
            s.add(u)
            await s.flush()
            entry = await credit_wallet(
                s,
                user_id=u.id,
                amount_credits=500,
                entry_type="topup",
                idempotency_key="topup:immut:1",
                description="شارژ آزمایشی",
            )
            await s.commit()
            eid = entry.id

        # ORM UPDATE must be rejected
        async with factory() as s:
            row = await s.get(AiCreditLedger, eid)
            assert row is not None
            row.delta_credits = 9999
            with pytest.raises(LedgerImmutabilityError):
                await s.flush()
            await s.rollback()

        # ORM DELETE must be rejected
        async with factory() as s:
            row = await s.get(AiCreditLedger, eid)
            assert row is not None
            await s.delete(row)
            with pytest.raises(LedgerImmutabilityError):
                await s.flush()
            await s.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_t72_concurrency_10_parallel_reserves_no_overspend(tmp_path: Path):
    """10 concurrent reservations of 30 credits against 100 balance: exactly 3 succeed, 7 fail."""
    engine, factory, _ = await _make_db(tmp_path, "concurrency.db")
    try:
        async with factory() as s:
            u = User(phone_number="09120007002", role="student", tokens_remaining=0)
            s.add(u)
            await s.flush()
            await get_or_create_wallet(s, u.id, auto_migrate_legacy=True)
            await credit_wallet(
                s,
                user_id=u.id,
                amount_credits=100,
                entry_type="topup",
                idempotency_key="topup:conc:100",
                auto_migrate_legacy=False,
            )
            await s.commit()
            user_id = u.id

        async def _attempt(idx: int) -> str:
            for attempt in range(8):
                try:
                    async with factory() as s:
                        await reserve_credits(
                            s,
                            user_id=user_id,
                            estimated_credits=30,
                            idempotency_key=f"conc:req:{idx}",
                            feature_key="chat",
                            model_name="gpt-4o",
                        )
                        await s.commit()
                        return "ok"
                except InsufficientCreditsError:
                    return "insufficient"
                except OperationalError as exc:
                    if "locked" in str(exc).lower() and attempt < 7:
                        await asyncio.sleep(0.02 * (attempt + 1))
                        continue
                    raise
            return "error"

        outcomes = await asyncio.gather(*[_attempt(i) for i in range(10)])
        assert outcomes.count("ok") == 3
        assert outcomes.count("insufficient") == 7

        async with factory() as s:
            w = await s.scalar(select(AiCreditWallet).where(AiCreditWallet.user_id == user_id))
            assert w is not None
            assert w.balance_credits == 10
            assert w.reserved_credits == 90
            recon = await reconcile_wallets(s, user_id=user_id)
            assert recon["reconciliation_ok"] is True
            assert recon["mismatch_count"] == 0
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_t72_gateway_reserve_settle_and_refund_on_provider_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, factory, _ = await _make_db(tmp_path, "gateway_credits.db")
    try:
        async with factory() as s:
            u = User(phone_number="09120007003", role="student", tokens_remaining=0)
            s.add(u)
            await s.flush()
            await get_or_create_wallet(s, u.id, auto_migrate_legacy=True)
            await credit_wallet(
                s,
                user_id=u.id,
                amount_credits=100,
                entry_type="topup",
                idempotency_key="topup:gw:100",
                auto_migrate_legacy=False,
            )
            await s.commit()
            uid = u.id

        # 1. Success path: reserve 25, settle smaller real usage -> surplus refunded
        async def _fake_ok(model, messages, **_kwargs):
            return "پاسخ موفق کوتاه"

        monkeypatch.setattr(ai_gateway, "complete_text", _fake_ok)
        async with factory() as s:
            ctx = ai_gateway.CallContext(
                feature_key="chat",
                user_id=uid,
                charge_credits=True,
                estimated_credits=25,
                idempotency_key="gw:ok:1",
            )
            res = await ai_gateway.complete_text_via_gateway(
                ctx=ctx,
                messages=[{"role": "user", "content": "سلام"}],
                model="gpt-4o-mini",
                session=s,
            )
            await s.commit()
            assert res.credits_charged >= 1
            assert res.credits_charged < 25
            assert res.cost_usd > 0
            audit = await s.get(AiAuditLog, res.audit_id)
            assert audit is not None
            assert audit.estimated_cost_usd == pytest.approx(res.cost_usd, rel=1e-6)

            w = await s.scalar(select(AiCreditWallet).where(AiCreditWallet.user_id == uid))
            assert w is not None
            assert w.reserved_credits == 0
            assert w.balance_credits == 100 - res.credits_charged
            bal_after_ok = w.balance_credits

            # Idempotent re-settle creates no duplicate row
            await settle_reservation(
                s, reservation_idempotency_key="gw:ok:1", actual_credits=res.credits_charged
            )
            await s.commit()

        # 2. Failure path: provider throws -> 100% of reserved 25 credits refunded
        async def _fake_fail(model, messages, **_kwargs):
            raise RuntimeError("upstream 503 unavailable")

        monkeypatch.setattr(ai_gateway, "complete_text", _fake_fail)
        async with factory() as s:
            ctx_fail = ai_gateway.CallContext(
                feature_key="chat",
                user_id=uid,
                charge_credits=True,
                estimated_credits=25,
                idempotency_key="gw:fail:1",
            )
            with pytest.raises(RuntimeError, match="upstream 503"):
                await ai_gateway.complete_text_via_gateway(
                    ctx=ctx_fail,
                    messages=[{"role": "user", "content": "تست خطا"}],
                    model="gpt-4o",
                    session=s,
                )
            await s.commit()

            w = await s.scalar(select(AiCreditWallet).where(AiCreditWallet.user_id == uid))
            assert w is not None
            assert w.reserved_credits == 0
            assert w.balance_credits == bal_after_ok

            refund_row = await s.scalar(
                select(AiCreditLedger).where(AiCreditLedger.idempotency_key == "refund:gw:fail:1")
            )
            assert refund_row is not None
            assert refund_row.entry_type == "refund"
            assert refund_row.delta_credits == 25

            # Idempotent re-refund is a no-op
            same_row = await refund_reservation(s, reservation_idempotency_key="gw:fail:1")
            assert same_row.id == refund_row.id

            recon = await reconcile_wallets(s, user_id=uid)
            assert recon["reconciliation_ok"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_t73_legacy_tokens_migration_idempotent(tmp_path: Path):
    engine, factory, _ = await _make_db(tmp_path, "migrate.db")
    try:
        async with factory() as s:
            u1 = User(phone_number="09120007010", role="student", tokens_remaining=1500)
            u2 = User(phone_number="09120007011", role="student", tokens_remaining=0)
            s.add_all([u1, u2])
            await s.commit()

            # Dry run changes nothing
            dry = await migrate_all_legacy_balances(s, actor="admin", dry_run=True)
            assert dry["dry_run"] is True
            assert dry["migrated_with_balance"] == 1
            assert dry["total_credits_granted"] == 150  # 1500 / 10
            assert (await s.scalars(select(AiCreditLedger))).all() == []

            # Live run creates opening_balance
            live = await migrate_all_legacy_balances(s, actor="admin", dry_run=False)
            await s.commit()
            assert live["migrated_with_balance"] == 1
            assert live["zero_balance_marked"] == 1
            assert live["total_credits_granted"] == 150

            # Second run is 100% idempotent (0 new entries)
            again = await migrate_all_legacy_balances(s, actor="admin", dry_run=False)
            assert again["already_migrated"] == 2
            assert again["migrated_with_balance"] == 0
            assert again["total_credits_granted"] == 0

            recon = await reconcile_wallets(s)
            assert recon["reconciliation_ok"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_t74_admin_pnl_console_and_user_statement_apis(tmp_path: Path):
    engine, factory, _ = await _make_db(tmp_path, "api_pnl.db")
    orig_get_session = fastapi_app.dependency_overrides.get(get_session)
    orig_auth = fastapi_app.dependency_overrides.get(require_authenticated_user)

    async with factory() as s:
        student = User(
            phone_number="09120007020",
            full_name="سارا رضایی",
            role="student",
            tokens_remaining=2000,
        )
        s.add(student)
        await s.flush()
        # Real paid transaction: 150,000 Toman
        s.add(
            PaymentTransaction(
                user_id=student.id,
                plan_code="pro",
                plan_name="حرفه‌ای",
                amount_toman=150_000,
                tokens_granted=50000,
                duration_days=30,
                provider="zarinpal",
                status="paid",
                ref_id="REF-999",
                paid_at=datetime.now(timezone.utc),
            )
        )
        # Real AI audit log: $0.50 USD (= 35,000 Toman at 70,000 FX)
        s.add(
            AiAuditLog(
                user_id=student.id,
                feature_key="chat",
                model_name="gpt-4o",
                tokens_in=100_000,
                tokens_out=25_000,
                estimated_cost_usd=0.50,
                latency_ms=420,
                status="success",
            )
        )
        await s.commit()
        student_id = student.id

    async def _override_session():
        async with factory() as s:
            yield s

    async def _override_user():
        async with factory() as s:
            u = await s.get(User, student_id)
            assert u is not None
            return u

    fastapi_app.dependency_overrides[get_session] = _override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as client:
            # Guard checks
            assert (await client.get("/api/v1/admin/credits/overview")).status_code in (401, 403)
            assert (await client.get("/api/v1/credits/wallet")).status_code in (401, 403)

            # Admin pricing CRUD + default delete guard
            pr = await client.get("/api/v1/admin/credits/pricing", headers=ADMIN_HEADERS)
            assert pr.status_code == 200
            assert any(r["model_key"] == "gpt-4o" for r in pr.json()["pricing"])

            up = await client.put(
                "/api/v1/admin/credits/pricing/deepseek/deepseek-chat",
                json={
                    "provider_type": "openai_compatible",
                    "display_name": "DeepSeek Chat",
                    "input_usd_per_1m": 0.27,
                    "output_usd_per_1m": 1.10,
                    "usd_to_toman_rate": 70000,
                },
                headers=ADMIN_HEADERS,
            )
            assert up.status_code == 200
            assert up.json()["item"]["model_key"] == "deepseek/deepseek-chat"

            del_def = await client.delete(
                "/api/v1/admin/credits/pricing/default", headers=ADMIN_HEADERS
            )
            assert del_def.status_code == 400

            del_custom = await client.delete(
                "/api/v1/admin/credits/pricing/deepseek/deepseek-chat", headers=ADMIN_HEADERS
            )
            assert del_custom.status_code == 200

            # Admin rule update
            rl = await client.put(
                "/api/v1/admin/credits/rules/default",
                json={
                    "title": "قانون پایه به‌روز",
                    "credits_per_usd": 1000,
                    "margin_multiplier": 1.3,
                    "toman_per_credit": 95,
                    "legacy_tokens_per_credit": 10,
                    "min_charge_credits": 1,
                },
                headers=ADMIN_HEADERS,
            )
            assert rl.status_code == 200
            assert rl.json()["item"]["margin_multiplier"] == 1.3

            # Admin legacy migration
            mig = await client.post(
                "/api/v1/admin/credits/migrate-legacy",
                json={"dry_run": False},
                headers=ADMIN_HEADERS,
            )
            assert mig.status_code == 200
            assert mig.json()["total_credits_granted"] == 200  # 2000 / 10

            # Admin manual credit & debit (+ insufficient 409)
            adj_add = await client.post(
                f"/api/v1/admin/credits/wallets/{student_id}/adjust",
                json={
                    "direction": "credit",
                    "amount_credits": 50,
                    "idempotency_key": "adm:grant:1",
                    "reason": "پاداش خوش‌آمدگویی",
                },
                headers=ADMIN_HEADERS,
            )
            assert adj_add.status_code == 200
            assert adj_add.json()["wallet"]["balance_credits"] == 250

            # Idempotent retry keeps balance 250
            adj_dup = await client.post(
                f"/api/v1/admin/credits/wallets/{student_id}/adjust",
                json={
                    "direction": "credit",
                    "amount_credits": 50,
                    "idempotency_key": "adm:grant:1",
                    "reason": "پاداش خوش‌آمدگویی",
                },
                headers=ADMIN_HEADERS,
            )
            assert adj_dup.status_code == 200
            assert adj_dup.json()["wallet"]["balance_credits"] == 250

            adj_over = await client.post(
                f"/api/v1/admin/credits/wallets/{student_id}/adjust",
                json={
                    "direction": "debit",
                    "amount_credits": 9999,
                    "idempotency_key": "adm:debit:over",
                    "reason": "تست کمبود",
                },
                headers=ADMIN_HEADERS,
            )
            assert adj_over.status_code == 409

            # Admin P&L overview: 150,000 revenue - 35,000 provider cost = 115,000 gross profit
            ov = await client.get("/api/v1/admin/credits/overview?days=30", headers=ADMIN_HEADERS)
            assert ov.status_code == 200
            pnl = ov.json()["pnl"]
            assert pnl["revenue_toman"] == 150_000
            assert pnl["provider_cost_usd"] == pytest.approx(0.50, rel=1e-6)
            assert pnl["provider_cost_toman"] == 35_000
            assert pnl["gross_profit_toman"] == 115_000
            assert ov.json()["wallets"]["reconciliation_ok"] is True
            assert ov.json()["by_model"][0]["model_name"] == "gpt-4o"

            # Wallets, ledger & reconcile endpoints
            ws = await client.get("/api/v1/admin/credits/wallets", headers=ADMIN_HEADERS)
            assert ws.status_code == 200
            assert ws.json()["items"][0]["reconciled"] is True

            lg = await client.get("/api/v1/admin/credits/ledger", headers=ADMIN_HEADERS)
            assert lg.status_code == 200
            assert lg.json()["total"] == 2  # opening_balance + admin_grant

            rc = await client.post("/api/v1/admin/credits/reconcile", headers=ADMIN_HEADERS)
            assert rc.status_code == 200
            assert rc.json()["reconciliation_ok"] is True

            # User statement endpoint
            fastapi_app.dependency_overrides[require_authenticated_user] = _override_user
            st = await client.get("/api/v1/credits/statement")
            assert st.status_code == 200
            st_data = st.json()
            assert st_data["wallet"]["balance_credits"] == 250
            assert st_data["reconciled"] is True
            assert len(st_data["ledger"]["items"]) == 2
            assert st_data["payments"][0]["amount_toman"] == 150_000
    finally:
        if orig_get_session is None:
            fastapi_app.dependency_overrides.pop(get_session, None)
        else:
            fastapi_app.dependency_overrides[get_session] = orig_get_session
        if orig_auth is None:
            fastapi_app.dependency_overrides.pop(require_authenticated_user, None)
        else:
            fastapi_app.dependency_overrides[require_authenticated_user] = orig_auth
        await engine.dispose()


def test_phase7_alembic_migration_b0c1d2e3f4a5_roundtrip_and_db_triggers():
    """Verify b0c1d2e3f4a5 creates 4 tables + SQLite append-only triggers blocking raw SQL UPDATE/DELETE."""
    backend_dir = Path(__file__).resolve().parents[1]
    prev_db = os.environ.get("DATABASE_URL")
    get_settings.cache_clear()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
        db_path = tf.name
    try:
        os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
        get_settings.cache_clear()
        cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))

        alembic_command.upgrade(cfg, "head")
        conn = sqlite3.connect(db_path)
        try:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for tbl in (
                "model_pricing_catalog",
                "credit_conversion_rules",
                "ai_credit_wallets",
                "ai_credit_ledger",
            ):
                assert tbl in tables

            now_s = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO users (id, phone_number, role, plan_code, tokens_remaining, tokens_total, "
                "is_active, preferences, created_at) "
                "VALUES ('u-trig', '09120007099', 'student', 'trial', 0, 0, 1, '{}', ?)",
                (now_s,),
            )
            conn.execute(
                "INSERT INTO ai_credit_wallets (id, user_id, balance_credits, reserved_credits, "
                "lifetime_credited, lifetime_debited, created_at, updated_at) "
                "VALUES (1, 'u-trig', 10, 0, 10, 0, ?, ?)",
                (now_s, now_s),
            )
            conn.execute(
                "INSERT INTO ai_credit_ledger (id, user_id, wallet_id, entry_type, delta_credits, "
                "balance_after, idempotency_key, tokens_in, tokens_out, audio_seconds, image_count, "
                "cost_usd, cost_toman, created_at) "
                "VALUES ('l-1', 'u-trig', 1, 'topup', 10, 10, 'trig:k1', 0, 0, 0.0, 0, 0.0, 0, ?)",
                (now_s,),
            )
            conn.commit()

            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute("UPDATE ai_credit_ledger SET delta_credits = 999 WHERE id = 'l-1'")
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute("DELETE FROM ai_credit_ledger WHERE id = 'l-1'")
        finally:
            conn.close()

        alembic_command.downgrade(cfg, "a9b0c1d2e3f4")
        conn = sqlite3.connect(db_path)
        try:
            tables_after = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            assert "ai_credit_ledger" not in tables_after
            assert "model_pricing_catalog" not in tables_after
        finally:
            conn.close()

        alembic_command.upgrade(cfg, "head")
    finally:
        if prev_db is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db
        get_settings.cache_clear()
        if os.path.exists(db_path):
            os.unlink(db_path)
