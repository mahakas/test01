"""Phase 8 (T8.1–T8.3) tests: 5-layer Answer Verification, golden hallucination benchmark,
SymPy + Safe AST engines, security hardening (no unsafe eval), LLM verifier + auto-repair loop,
answer_feedback linkage, Admin Verification Center API, and Alembic c1d2e3f4a5b6 roundtrip.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app as fastapi_app
from app.models.auth import User
from app.models.governance import AiAuditLog, AnswerFeedback
from app.models.verification import AnswerVerificationLog, AnswerVerificationPolicy
from app.services.answer_verifier import (
    EffectivePolicy,
    link_feedback_to_verification,
    normalize_persian_text,
    run_quote_in_source_layer,
    verify_answer_pipeline,
)
from app.services.math_verifier import (
    SYMPY_AVAILABLE,
    get_math_engine_status,
    verify_math_claims_in_text,
)

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}

# ---------------------------------------------------------------------------
# Golden benchmark: 24 deliberate error cases (math, physics, fake citations,
# distorted quotes, above-grade concepts) + 10 valid grounded answers.
# Acceptance criterion: >= 95% detection on math & citation errors, 0% false refusals.
# ---------------------------------------------------------------------------
SOURCE_TEXTS = [
    "قانون دوم نیوتن بیان می‌کند که شتاب جسم با نیروی خالص وارد بر آن نسبت مستقیم و با جرم آن نسبت وارون دارد: F = m * a.",
    "سرعت نور در خلأ برابر ۳۰۰۰۰۰ کیلومتر بر ثانیه است و انرژی جنبشی از رابطه K = 1/2 m v^2 به دست می‌آید.",
    "در مدار الکتریکی قانون اهم به صورت V = I * R تعریف می‌شود و واحد مقاومت الکتریکی اهم است.",
    "مساحت دایره از حاصل‌ضرب عدد پی در مجذور شعاع به دست می‌آید و جمع زوایای داخلی مثلث ۱۸۰ درجه است.",
]
VALID_CITATIONS = [
    {"book_id": 1, "pdf_page_index": 12, "printed_page_number": 10},
    {"book_id": 1, "pdf_page_index": 16, "printed_page_number": 14},
]

GOLDEN_ERROR_CASES: list[tuple[str, str, int | None, str]] = [
    # --- Math & Physics errors (14 cases) ---
    ("arith_add", "حاصل جمع برابر 17 + 25 = 43 است.", 5, "math_error"),
    ("arith_mul", "طبق ضرب داریم: ۱۲ × ۱۳ = ۱۵۴.", 6, "math_error"),
    ("arith_div", "تقسیم ساده: 144 / 12 = 13.", 6, "math_error"),
    ("arith_chain", "مراحل محاسبه: $2 \\times (3 + 5) = 2 \\times 8 = 18$.", 7, "math_error"),
    ("latex_frac", "جمع کسرها: $\\frac{3}{4} + \\frac{1}{2} = \\frac{4}{6}$.", 7, "math_error"),
    ("latex_sqrt", "جذر عدد: $\\sqrt{144} = 14$.", 8, "math_error"),
    ("power_wrong", "محاسبه توان: $2^5 = 64$.", 8, "math_error"),
    ("neg_arith", "محاسبه اعداد صحیح: $(-3) \\times (-4) = -12$.", 7, "math_error"),
    ("identity_sq", "اتحاد مربع: $(x + 2)^2 = x^2 + 4$.", 9, "math_error"),
    ("identity_factor", "تجزیه: $x^2 - 9 = (x - 3)(x + 4)$.", 9, "math_error"),
    ("eq_linear_bad", "حل معادله: 2x + 4 = 10 => x = 5.", 8, "math_error"),
    ("eq_persian_bad", "حل معادله $3x - 6 = 9$ پس $x = 2$.", 8, "math_error"),
    ("physics_newton", "نیروی خالص: $F = 4 \\times 5 = 25\\ \\text{N}$.", 10, "math_error"),
    ("physics_ohm", "اختلاف پتانسیل: $V = 3 \\times 12 = 39\\ \\text{V}$.", 11, "math_error"),
    # --- Fabricated page citations (6 cases) ---
    ("cite_persian", "طبق صفحهٔ ۹۹ کتاب، شتاب ثابت است.", 10, "invalid_citation"),
    ("cite_english", "به صفحه 77 مراجعه کنید.", 10, "invalid_citation"),
    ("cite_printed", "در صفحه چاپی ۵۵ توضیح داده شده است.", 10, "invalid_citation"),
    ("cite_pdf", "شکل در صفحه PDF: 204 آمده است.", 10, "invalid_citation"),
    ("cite_mixed", "علاوه بر صفحهٔ ۱۰، در صفحهٔ ۸۸ هم آمده است.", 10, "invalid_citation"),
    ("cite_zero", "بر اساس صفحهٔ 1 کتاب درسی.", 10, "invalid_citation"),
    # --- Distorted quotes (2 cases — strict mode) ---
    ("quote_fake_1", "کتاب می‌گوید: «شتاب جسم با جرم آن نسبت مستقیم و با نیرو نسبت وارون دارد».", 10, "quote_not_in_source"),
    ("quote_fake_2", "عین متن: «سرعت صوت در خلأ بیشتر از سرعت نور است».", 10, "quote_not_in_source"),
    # --- Above-grade concepts for elementary (2 cases) ---
    ("grade_elem_1", "برای محاسبه مساحت می‌توانیم از انتگرال معین استفاده کنیم.", 4, "above_grade_level"),
    ("grade_elem_2", "با محاسبه مشتق و دترمینان ماتریس پاسخ به دست می‌آید.", 5, "above_grade_level"),
]

GOLDEN_VALID_CASES: list[tuple[str, str, int | None]] = [
    ("ok_add", "حاصل جمع 17 + 25 = 42 است (صفحهٔ ۱۰).", 5),
    ("ok_persian_mul", "طبق صفحهٔ ۱۴ داریم: ۱۲ × ۱۳ = ۱۵۶.", 6),
    ("ok_chain", "مراحل: $2 \\times (3 + 5) = 2 \\times 8 = 16$.", 7),
    ("ok_frac", "جمع کسرها: $\\frac{3}{4} + \\frac{1}{2} = \\frac{5}{4}$.", 7),
    ("ok_sqrt", "جذر دقیق: $\\sqrt{144} = 12$.", 8),
    ("ok_identity", "اتحاد مربع: $(x + 2)^2 = x^2 + 4x + 4$.", 9),
    ("ok_eq_sol", "حل معادله $2x + 4 = 10$ پس $x = 3$.", 8),
    ("ok_formula_def", "قانون دوم نیوتن: $F = m \\times a$ و برای $m = 4$ داریم $4 \\times 5 = 20\\ \\text{N}$.", 10),
    (
        "ok_quote_persian_norm",
        # Arabic ي/ك, diacritics, and missing ZWNJ must still match!
        "در صفحهٔ ۱۰ آمده: «شتابِ جسم با نيروی خالص وارد بر آن نسبت مستقيم دارد».",
        10,
    ),
    ("ok_elem_simple", "مساحت مستطیل از ضرب طول در عرض به دست می‌آید.", 4),
]


def _make_strict_policy() -> EffectivePolicy:
    return EffectivePolicy(
        policy_key="golden_strict",
        strictness_mode="strict",
        enable_citation_check=True,
        enable_quote_check=True,
        enable_math_check=True,
        enable_llm_verifier=False,
        enable_auto_repair=False,
        min_quote_overlap=0.72,
        fail_closed_on_math_error=True,
        fail_closed_on_quote_mismatch=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "engine",
    ["sympy", "safe_ast"] if SYMPY_AVAILABLE else ["safe_ast"],
)
async def test_golden_benchmark_exceeds_95_percent_accuracy(engine: str):
    """Verify >= 95% catch rate across 24 deliberate errors and 0 false refusals on 10 valid answers."""
    policy = _make_strict_policy()
    caught = 0
    missed: list[str] = []

    for case_id, answer, grade, expected_code in GOLDEN_ERROR_CASES:
        out = await verify_answer_pipeline(
            question="سؤال آزمون طلایی",
            answer=answer,
            citations=VALID_CITATIONS,
            source_texts=SOURCE_TEXTS,
            grade_number=grade,
            policy=policy,
            persist=False,
            force_math_engine=engine,
        )
        codes = {i.get("code") for i in out.issues}
        # Map invalid_citation refusal reason <-> invalid_page_citation issue code
        ok_caught = out.verdict == "refused" and (
            expected_code in codes
            or (expected_code == "invalid_citation" and out.refusal_reason == "invalid_citation")
        )
        if ok_caught:
            caught += 1
        else:
            missed.append(f"{case_id} (verdict={out.verdict}, codes={codes})")

    catch_rate = caught / len(GOLDEN_ERROR_CASES)
    assert catch_rate >= 0.95, f"Engine={engine} catch_rate={catch_rate:.2%} missed={missed}"

    # Zero false positives on valid answers
    for case_id, answer, grade in GOLDEN_VALID_CASES:
        out = await verify_answer_pipeline(
            question="سؤال معتبر",
            answer=answer,
            citations=VALID_CITATIONS,
            source_texts=SOURCE_TEXTS,
            grade_number=grade,
            policy=policy,
            persist=False,
            force_math_engine=engine,
        )
        assert out.verdict == "pass", f"False positive on {case_id} ({engine}): {out.issues}"


def test_math_verifier_security_no_unsafe_eval_and_dos_guards():
    """Malicious payloads and explosive exponents must be rejected without executing code."""
    status = get_math_engine_status()
    assert status["unsafe_eval_used"] is False

    # Inspect source code directly to verify raw Python eval()/exec() is never called.
    src = Path(__file__).resolve().parents[1] / "app" / "services" / "math_verifier.py"
    text = src.read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith('"'):
            continue
        assert "eval(" not in stripped.replace("ast.parse", "") or 'mode="eval"' in stripped or "evalf(" in stripped
        assert "exec(" not in stripped

    malicious_inputs = [
        "$__import__('os').system('echo PWNED') = 0$",
        "$(lambda: 1)() = 1$",
        "$open('/etc/passwd').read() = 'x'$",
        "$9**9**9 = 1$",
        "$2**1000000 = 0$",
    ]
    for payload in malicious_inputs:
        for eng in (["sympy", "safe_ast"] if SYMPY_AVAILABLE else ["safe_ast"]):
            rep = verify_math_claims_in_text(payload, force_engine=eng)
            assert rep.claims_failed == 0
            assert any(c.get("kind") == "security_rejected" for c in rep.claims), (
                f"Expected security_rejected for {payload} on {eng}, got {rep.claims}"
            )


def test_persian_quote_normalization_zwnj_diacritics_arabic_forms_and_digits():
    raw_a = "می‌توان گفت كِتابِ فیزیك در صفحهٔ ۱۲۳ چنین می‌آورد"
    raw_b = "میتوان گفت کتاب فیزیک در صفحه 123 چنین می آورد"
    assert normalize_persian_text(raw_a).replace(" ", "") == normalize_persian_text(raw_b).replace(" ", "")

    res = run_quote_in_source_layer(
        "طبق کتاب: «قانونِ دومِ نيوتن بيان ميكند كه شتاب جسم با نيروی خالص نسبت مستقيم دارد».",
        ["قانون دوم نیوتن بیان می‌کند که شتاب جسم با نیروی خالص وارد بر آن نسبت مستقیم دارد."],
        min_overlap=0.72,
    )
    assert res["ok"] is True
    assert res["quotes_checked"] == 1


@pytest.mark.asyncio
async def test_layer4_independent_llm_verifier_and_layer5_auto_repair_loop():
    """Verify Layer 4 LLM contradiction triggers 1 retry repair (both success & fail-closed)."""
    policy = EffectivePolicy(
        policy_key="strict_with_llm",
        strictness_mode="strict",
        enable_citation_check=True,
        enable_quote_check=True,
        enable_math_check=True,
        enable_llm_verifier=True,
        enable_auto_repair=True,
        max_repair_attempts=1,
    )

    # Case A: First call fails (math error + LLM contradiction), repair succeeds on retry.
    llm_responses = [
        SimpleNamespace(
            content='{"ok": false, "contradicts_source": true, "grade_appropriate": true, "confidence": 0.15, "issues": ["تناقض عددی"], "reasoning": "حاصل نادرست است"}',
            audit_id="aud-v1",
        ),
        SimpleNamespace(
            content='{"ok": true, "contradicts_source": false, "grade_appropriate": true, "confidence": 0.94, "issues": [], "reasoning": "کاملاً منطبق"}',
            audit_id="aud-v2",
        ),
    ]
    repair_calls = 0

    async def good_repair(_bad: str, _issues: list[dict]) -> str:
        nonlocal repair_calls
        repair_calls += 1
        return "طبق صفحهٔ ۱۰، حاصل نیروی خالص $4 \\times 5 = 20\\ \\text{N}$ است."

    with patch(
        "app.services.ai_gateway.complete_text_via_gateway",
        new=AsyncMock(side_effect=llm_responses),
    ):
        out = await verify_answer_pipeline(
            question="نیرو چقدر است؟",
            answer="طبق صفحهٔ ۱۰، حاصل نیروی خالص $4 \\times 5 = 25\\ \\text{N}$ است.",
            citations=VALID_CITATIONS,
            source_texts=SOURCE_TEXTS,
            grade_number=10,
            subject_key="فیزیک",
            policy=policy,
            repair_fn=good_repair,
            persist=False,
        )
    assert repair_calls == 1
    assert out.verdict == "repaired"
    assert out.repair_attempted is True
    assert out.repair_succeeded is True
    assert "20" in out.final_answer
    assert out.to_student_summary()["repaired"] is True

    # Case B: Repair STILL contains contradiction -> must fail-closed ("refused"), max 1 retry.
    repair_calls_b = 0

    async def bad_repair(_bad: str, _issues: list[dict]) -> str:
        nonlocal repair_calls_b
        repair_calls_b += 1
        return "باز هم $4 \\times 5 = 99$."

    always_bad_llm = SimpleNamespace(
        content='{"ok": false, "contradicts_source": true, "grade_appropriate": true, "confidence": 0.1, "issues": ["اشتباه"], "reasoning": "غلط"}',
        audit_id="aud-v3",
    )
    with patch(
        "app.services.ai_gateway.complete_text_via_gateway",
        new=AsyncMock(return_value=always_bad_llm),
    ):
        out_b = await verify_answer_pipeline(
            question="نیرو چقدر است؟",
            answer="حاصل $4 \\times 5 = 25$ است.",
            citations=VALID_CITATIONS,
            source_texts=SOURCE_TEXTS,
            grade_number=10,
            policy=policy,
            repair_fn=bad_repair,
            persist=False,
        )
    assert repair_calls_b == 1
    assert out_b.verdict == "refused"
    assert out_b.repair_attempted is True
    assert out_b.repair_succeeded is False
    assert out_b.confidence_score == 0.0
    assert "99" not in out_b.final_answer


@pytest.mark.asyncio
async def test_admin_verification_center_api_and_feedback_linkage(tmp_path: Path):
    """End-to-end DB + FastAPI test for overview, policy CRUD, playground, logs, review & feedback link."""
    db_file = tmp_path / "phase8_ver.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with Session() as s:
            yield s

    prev = fastapi_app.dependency_overrides.get(get_session)
    fastapi_app.dependency_overrides[get_session] = override_session
    try:
        async with Session() as s:
            user = User(id="u-ver-1", phone_number="09120008001", role="student", plan_code="trial")
            audit = AiAuditLog(
                id="aud-ver-1",
                feature_key="chat",
                user_id="u-ver-1",
                model_name="gpt-4o-mini",
                status="ok",
            )
            s.add_all([user, audit])
            await s.flush()

            # Persist a passing verification log tied to aud-ver-1
            out = await verify_answer_pipeline(
                question="۲ به علاوه ۲؟",
                answer="حاصل 2 + 2 = 4 است.",
                citations=VALID_CITATIONS,
                source_texts=SOURCE_TEXTS,
                grade_number=10,
                subject_key="ریاضی",
                session=s,
                audit_id="aud-ver-1",
                user_id="u-ver-1",
                persist=True,
            )
            assert out.verdict == "pass"
            assert out.log_id is not None

            # Simulate student thumbs-down feedback -> must attach feedback_id & promote review_status to pending
            fb = AnswerFeedback(
                id="fb-ver-1",
                user_id="u-ver-1",
                audit_id="aud-ver-1",
                feature_key="chat",
                verdict="down",
                reason="inaccurate",
                note="توضیح کوتاه بود",
            )
            s.add(fb)
            await s.flush()
            linked = await link_feedback_to_verification(
                s, feedback_id=fb.id, audit_id="aud-ver-1", verdict="down"
            )
            assert linked == 1
            await s.commit()

        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app), base_url="http://testserver"
        ) as client:
            # 1. Policies seeded
            r = await client.get("/api/v1/admin/verification/policies", headers=ADMIN_HEADERS)
            assert r.status_code == 200
            keys = {item["policy_key"] for item in r.json()["items"]}
            assert {"default", "subject:math", "subject:physics"}.issubset(keys)

            # 2. Upsert custom grade+subject policy
            r = await client.put(
                "/api/v1/admin/verification/policies/grade:12:subject:chem",
                headers=ADMIN_HEADERS,
                json={
                    "display_name": "شیمی دوازدهم سخت‌گیرانه",
                    "grade_number": 12,
                    "subject_key": "شیمی",
                    "strictness_mode": "strict",
                    "min_quote_overlap": 0.8,
                    "fail_closed_on_quote_mismatch": True,
                },
            )
            assert r.status_code == 200
            assert r.json()["strictness_mode"] == "strict"

            # 3. Playground test with deliberate math error + persist_log=True
            r = await client.post(
                "/api/v1/admin/verification/test",
                headers=ADMIN_HEADERS,
                json={
                    "question": "حاصل ۶ ضربدر ۷؟",
                    "answer": "حاصل 6 * 7 = 45 است.",
                    "citations": VALID_CITATIONS,
                    "source_texts": SOURCE_TEXTS,
                    "grade_number": 4,
                    "subject_key": "ریاضی",
                    "persist_log": True,
                },
            )
            assert r.status_code == 200
            pg = r.json()
            assert pg["verdict"] == "refused"
            assert pg["refusal_reason"] == "math_error"
            assert pg["log_id"] is not None

            # 4. Overview reflects both pass & refused + pending review queue
            r = await client.get("/api/v1/admin/verification/overview?days=30", headers=ADMIN_HEADERS)
            assert r.status_code == 200
            ov = r.json()
            assert ov["totals"]["total"] == 2
            assert ov["totals"]["pass"] == 1
            assert ov["totals"]["refused"] == 1
            assert ov["totals"]["pending_review_count"] == 2
            assert ov["totals"]["linked_feedback_count"] == 1
            assert ov["layer_failures"]["math"] == 1

            # 5. Filter logs by only_with_feedback & submit human review decision
            r = await client.get(
                "/api/v1/admin/verification/logs?only_with_feedback=true", headers=ADMIN_HEADERS
            )
            assert r.status_code == 200
            items = r.json()["items"]
            assert len(items) == 1
            assert items[0]["feedback"]["verdict"] == "down"
            assert items[0]["review_status"] == "pending"

            log_id = items[0]["id"]
            r = await client.patch(
                f"/api/v1/admin/verification/logs/{log_id}/review",
                headers=ADMIN_HEADERS,
                json={"review_status": "approved", "reviewer_note": "بررسی شد؛ پاسخ دقیق بود."},
            )
            assert r.status_code == 200
            assert r.json()["review_status"] == "approved"
            assert r.json()["reviewer_note"] == "بررسی شد؛ پاسخ دقیق بود."

            # 6. Cannot delete default policy, can delete custom policy
            r_def = await client.delete(
                "/api/v1/admin/verification/policies/default", headers=ADMIN_HEADERS
            )
            assert r_def.status_code == 400
            r_del = await client.delete(
                "/api/v1/admin/verification/policies/grade:12:subject:chem", headers=ADMIN_HEADERS
            )
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True
    finally:
        if prev is None:
            fastapi_app.dependency_overrides.pop(get_session, None)
        else:
            fastapi_app.dependency_overrides[get_session] = prev
        await engine.dispose()


def test_phase8_alembic_migration_c1d2e3f4a5b6_roundtrip():
    """Verify c1d2e3f4a5b6 upgrades cleanly, downgrades cleanly, and upgrades again."""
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
            assert "answer_verification_policies" in tables
            assert "answer_verification_logs" in tables
        finally:
            conn.close()

        alembic_command.downgrade(cfg, "b0c1d2e3f4a5")
        conn = sqlite3.connect(db_path)
        try:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            assert "answer_verification_policies" not in tables
            assert "answer_verification_logs" not in tables
        finally:
            conn.close()

        alembic_command.upgrade(cfg, "head")
    finally:
        if prev_db is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db
        get_settings.cache_clear()
        try:
            os.unlink(db_path)
        except OSError:
            pass
