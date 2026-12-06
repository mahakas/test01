"""Phase 1 (T1.5) tests: orphan reference checker script + ON DELETE SET NULL foreign keys."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.auth import Plan, User
from app.models.chat import ChatSession
from app.models.curriculum import Book, BookStatus, Grade
from app.models.exam import ExamSession, ExamStatus
from app.models.governance import AiAuditLog
from app.models.phase10 import LearningEvent
from scripts.check_orphan_refs import audit_orphan_refs, fix_nullable_orphans


def _enable_sqlite_fks(engine):
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.mark.asyncio
async def test_fk_constraints_reject_orphans_and_set_null_on_delete(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'fk_enforce.sqlite3'}")
    _enable_sqlite_fks(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as session:
        grade = Grade(number=12, title="دوازدهم", has_major=True)
        session.add(grade)
        await session.flush()
        book = Book(
            title="فیزیک ۳",
            grade_id=grade.id,
            pdf_file_path="/tmp/dummy.pdf",
            total_pdf_pages=1,
            status=BookStatus.ready,
        )
        plan = Plan(
            code="pro",
            name="حرفه‌ای",
            price_toman=100000,
            token_quota=500000,
            duration_days=30,
        )
        session.add_all([book, plan])
        await session.commit()
        book_id, plan_id = book.id, plan.id

    # Invalid users.plan_id rejected by FK
    async with factory() as session:
        session.add(User(id="bad-plan-user", phone_number="09129990001", plan_id=999999))
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

    # Invalid chat_sessions.user_id rejected by FK
    async with factory() as session:
        session.add(
            ChatSession(
                id="bad-chat",
                book_id=book_id,
                user_id="nonexistent-user",
                grade_number=12,
                major_code="math_physics",
                mode="tutor",
                title="تست",
                messages=[],
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

    # Invalid exam_sessions.user_id rejected by FK
    async with factory() as session:
        session.add(
            ExamSession(
                id="bad-exam",
                book_id=book_id,
                user_id="nonexistent-user",
                grade_number=12,
                major_code="math_physics",
                title="آزمون",
                exam_type="final",
                time_limit_seconds=600,
                status=ExamStatus.active,
                questions=[],
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

    # Invalid ai_audit_logs.user_id rejected by FK
    async with factory() as session:
        session.add(
            AiAuditLog(
                id="bad-audit",
                user_id="nonexistent-user",
                feature_key="chat",
                model_name="demo",
                request_messages_json=[],
                rag_citations_json=[],
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

    # Valid rows + hard delete user -> SET NULL preserves history
    async with factory() as session:
        u = User(id="u-live", phone_number="09129990002", plan_id=plan_id, plan_code="pro")
        session.add(u)
        await session.flush()
        session.add(
            ChatSession(
                id="c-live",
                book_id=book_id,
                user_id="u-live",
                grade_number=12,
                major_code="math_physics",
                mode="tutor",
                title="گفت‌وگو",
                messages=[],
            )
        )
        session.add(
            ExamSession(
                id="e-live",
                book_id=book_id,
                user_id="u-live",
                grade_number=12,
                major_code="math_physics",
                title="آزمون",
                exam_type="final",
                time_limit_seconds=600,
                status=ExamStatus.active,
                questions=[],
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        session.add(
            AiAuditLog(
                id="a-live",
                user_id="u-live",
                feature_key="chat",
                model_name="demo",
                request_messages_json=[],
                rag_citations_json=[],
            )
        )
        await session.commit()

    # Deleting plan nulls user.plan_id without deleting user
    async with factory() as session:
        await session.execute(text("DELETE FROM plans WHERE id = :pid"), {"pid": plan_id})
        await session.commit()
    async with factory() as session:
        u_after = await session.get(User, "u-live")
        assert u_after is not None and u_after.plan_id is None

    # Deleting user nulls chat/exam/audit user_id while preserving rows
    async with factory() as session:
        await session.execute(text("DELETE FROM users WHERE id = 'u-live'"))
        await session.commit()
    async with factory() as session:
        chat = await session.get(ChatSession, "c-live")
        exam = await session.get(ExamSession, "e-live")
        audit = await session.get(AiAuditLog, "a-live")
        assert chat is not None and chat.user_id is None
        assert exam is not None and exam.user_id is None
        assert audit is not None and audit.user_id is None

    await engine.dispose()


@pytest.mark.asyncio
async def test_check_orphan_refs_audits_and_fixes_nullable_without_data_loss(tmp_path):
    # Create without SQLite FK pragma to simulate legacy pre-migration orphans
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'fk_legacy.sqlite3'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as session:
        grade = Grade(number=12, title="دوازدهم", has_major=True)
        session.add(grade)
        await session.flush()
        book = Book(
            title="فیزیک ۳",
            grade_id=grade.id,
            pdf_file_path="/tmp/dummy.pdf",
            total_pdf_pages=1,
            status=BookStatus.ready,
        )
        plan = Plan(code="normal", name="اقتصادی", price_toman=50000, token_quota=100000, duration_days=30)
        session.add_all([book, plan])
        await session.flush()
        # Trial user (virtual plan_code="trial" -> valid, NOT flagged!)
        session.add(User(id="u-trial", phone_number="09128880001", plan_code="trial", plan_id=None))
        # User with valid plan_code="normal" but orphan plan_id=777 -> nulled then backfilled to plan.id
        session.add(User(id="u-backfill", phone_number="09128880002", plan_code="normal", plan_id=777))
        # User with unknown non-trial plan_code -> flagged (not auto-fixable)
        session.add(User(id="u-badcode", phone_number="09128880003", plan_code="ghost_plan", plan_id=None))
        session.add(
            ChatSession(
                id="c-orphan",
                book_id=book.id,
                user_id="deleted-u",
                grade_number=12,
                major_code="math_physics",
                mode="tutor",
                title="یتیم",
                messages=[],
            )
        )
        session.add(
            ExamSession(
                id="e-orphan",
                book_id=book.id,
                user_id="deleted-u",
                grade_number=12,
                major_code="math_physics",
                title="آزمون یتیم",
                exam_type="final",
                time_limit_seconds=300,
                status=ExamStatus.active,
                questions=[],
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        session.add(
            AiAuditLog(
                id="a-orphan",
                user_id="deleted-u",
                feature_key="chat",
                model_name="demo",
                request_messages_json=[],
                rag_citations_json=[],
            )
        )
        session.add(
            LearningEvent(
                id="ev-orphan",
                event_id="evt-1",
                user_id="deleted-u",
                event_type="chat.sent",
                occurred_at=datetime.now(timezone.utc),
                source="api",
                source_reference="chat:1",
                idempotency_key="idem-1",
            )
        )
        await session.commit()
        normal_plan_id = plan.id

    async with factory() as session:
        before = await audit_orphan_refs(session)
        assert before["clean"] is False
        assert before["checks"]["users.plan_id"]["count"] == 1
        assert before["checks"]["users.plan_code"]["count"] == 1
        assert before["checks"]["chat_sessions.user_id"]["count"] == 1
        assert before["checks"]["exam_sessions.user_id"]["count"] == 1
        assert before["checks"]["ai_audit_logs.user_id"]["count"] == 1
        assert before["checks"]["learning_events.user_id"]["count"] == 1

        fixes = await fix_nullable_orphans(session)
        assert fixes["users.plan_id_nulled"] == 1
        assert fixes["users.plan_id_backfilled"] == 1
        assert fixes["chat_sessions.user_id_nulled"] == 1
        assert fixes["exam_sessions.user_id_nulled"] == 1
        assert fixes["ai_audit_logs.user_id_nulled"] == 1

        after = await audit_orphan_refs(session)
        assert after["checks"]["users.plan_id"]["count"] == 0
        assert after["checks"]["chat_sessions.user_id"]["count"] == 0
        assert after["checks"]["exam_sessions.user_id"]["count"] == 0
        assert after["checks"]["ai_audit_logs.user_id"]["count"] == 0
        # Non-nullable / virtual checks remain reported for manual operator review
        assert after["checks"]["users.plan_code"]["count"] == 1
        assert after["checks"]["learning_events.user_id"]["count"] == 1

        u_bf = await session.get(User, "u-backfill")
        assert u_bf is not None and u_bf.plan_id == normal_plan_id

    await engine.dispose()


def test_alembic_e6f7a8b9c0d1_creates_and_drops_named_fks_and_cleans_orphans(tmp_path, monkeypatch):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    import sqlalchemy as sa
    from app.core.config import get_settings
    from scripts.check_orphan_refs import main as cli_main

    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "mig_t15.sqlite3"
    url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    # Stop right before T1.5 and plant legacy orphan rows
    command.upgrade(cfg, "d5e6f7a8b9c0")
    raw = sqlite3.connect(db_file)
    raw.execute(
        "INSERT INTO plans (id, code, name, description, price_toman, token_quota, duration_days, is_active, sort_order) "
        "VALUES (10, 'pro', 'حرفه‌ای', '', 100000, 100000, 30, 1, 1)"
    )
    raw.execute(
        "INSERT INTO users (id, phone_number, role, plan_id, plan_code, plan_title, tokens_total, tokens_remaining, tokens_used_total, is_active) "
        "VALUES ('u1', '09127770001', 'student', 999, 'pro', 'حرفه‌ای', 0, 0, 0, 1)"
    )
    raw.execute(
        "INSERT INTO grades (id, number, is_active, title, has_major) VALUES (1, 12, 1, 'دوازدهم', 1)"
    )
    raw.execute(
        "INSERT INTO books (id, title, grade_id, pdf_file_path, total_pdf_pages, status) "
        "VALUES (1, 'فیزیک', 1, '/tmp/a.pdf', 1, 'ready')"
    )
    raw.execute(
        "INSERT INTO chat_sessions (id, book_id, user_id, grade_number, major_code, mode, title, messages) "
        "VALUES ('c1', 1, 'ghost', 12, 'general', 'tutor', 't', '[]')"
    )
    raw.commit()
    raw.close()

    # CLI flags orphans with exit code 2 pre-migration
    assert cli_main(["--database-url", url, "--json"]) == 2

    # Upgrade applies T1.5: cleans orphans, backfills plan_id=10, creates 4 FKs
    command.upgrade(cfg, "e6f7a8b9c0d1")
    sync_engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(sync_engine)
    assert any(fk["name"] == "fk_users_plan_id_plans" for fk in insp.get_foreign_keys("users"))
    assert any(fk["name"] == "fk_chat_sessions_user_id_users" for fk in insp.get_foreign_keys("chat_sessions"))
    assert any(fk["name"] == "fk_exam_sessions_user_id_users" for fk in insp.get_foreign_keys("exam_sessions"))
    assert any(fk["name"] == "fk_ai_audit_logs_user_id_users" for fk in insp.get_foreign_keys("ai_audit_logs"))
    sync_engine.dispose()

    raw = sqlite3.connect(db_file)
    assert raw.execute("SELECT plan_id FROM users WHERE id='u1'").fetchone()[0] == 10
    assert raw.execute("SELECT user_id FROM chat_sessions WHERE id='c1'").fetchone()[0] is None
    raw.close()

    # CLI reports clean (exit code 0) post-migration
    assert cli_main(["--database-url", url, "--json"]) == 0

    # Downgrade cleanly drops the 4 named FKs while preserving rows
    command.downgrade(cfg, "d5e6f7a8b9c0")
    sync_engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(sync_engine)
    assert not any(fk["name"] == "fk_users_plan_id_plans" for fk in insp.get_foreign_keys("users"))
    assert not any(fk["name"] == "fk_chat_sessions_user_id_users" for fk in insp.get_foreign_keys("chat_sessions"))
    sync_engine.dispose()
    get_settings.cache_clear()
