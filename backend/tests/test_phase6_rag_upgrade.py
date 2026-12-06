"""Phase 6 RAG Upgrade tests (T6.1–T6.4):
- T6.1: Structure-aware Parent-Child chunking preserving formulas/tables/exercises & bbox links
- T6.2: Optional post-RRF reranker (off / lexical_cross / http fallback) + rag_reranker route key
- T6.3: Official vs supplementary weighting & explicit citation labels
- T6.4: Universal Admin RAG Control Center API, strict cross-book isolation & golden benchmark P@k/MRR
- Alembic migration a9b0c1d2e3f4 upgrade/downgrade cycle
"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import admin as admin_api
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app as fastapi_app
from app.models.curriculum import Book, BookPage, BookStatus, Grade, PageStatus
from app.models.extraction import ExtractedChart, ExtractedFormula, ExtractedTable
from app.models.rag import DocumentChunk, RagBenchmarkCase
from app.services.ai_provider_service import ROUTABLE_FEATURE_KEYS
from app.services.rag_chunking_service import chunk_page_markdown, rebuild_book_chunks
from app.services.rag_control_service import run_golden_benchmark, run_rag_playground
from app.services.rag_reranker_service import (
    apply_source_type_weights,
    rerank_candidates,
    source_type_label_fa,
)
from app.services.retrieval_service import merge_hybrid_results
from app.services.tutor_service import _source_label

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}


def _make_sample_physics_markdown() -> str:
    return (
        "# فصل دوم: جریان الکتریکی و مدارها\n\n"
        "اختلاف پتانسیل الکتریکی باعث حرکت بارهای الکتریکی در رسانا می‌شود.\n\n"
        "## قانون اهم\n\n"
        "در رسانای اهمی در دمای ثابت، نسبت اختلاف پتانسیل به شدت جریان مقداری ثابت است:\n\n"
        "$$\nV = R \\cdot I\n$$\n\n"
        "جدول ۱: مقاومت ویژهٔ برخی رساناها\n"
        "| ماده | مقاومت ویژه (اهم‌متر) | نوع |\n"
        "| --- | --- | --- |\n"
        "| مس | 1.7e-8 | رسانا |\n"
        "| نقره | 1.6e-8 | رسانا |\n\n"
        "تمرین ۱: اگر دو سر مقاومتی ۱۰ اهمی به اختلاف پتانسیل ۲۰ ولت وصل شود،\n"
        "الف) شدت جریان گذرنده چقدر است؟\n"
        "ب) توان مصرفی مقاومت را محاسبه کنید.\n"
    )


def test_t61_structure_aware_chunking_keeps_formula_table_exercise_atomic():
    md = _make_sample_physics_markdown()
    f_bbox = {"x": 0.12, "y": 0.34, "w": 0.4, "h": 0.08}
    t_bbox = {"x": 0.1, "y": 0.48, "w": 0.8, "h": 0.18}
    c_bbox = {"x": 0.2, "y": 0.72, "w": 0.5, "h": 0.2}

    sections = chunk_page_markdown(
        md,
        chapter_title="جریان الکتریکی",
        visual_elements=[
            {
                "label": "شکل ۲-۱",
                "type": "circuit_diagram",
                "scientific_description": "نمودار مدار ساده شامل باتری و مقاومت اهمی",
            }
        ],
        formula_bboxes=[(r"V = R \cdot I", f_bbox)],
        table_bboxes=[("جدول ۱ مقاومت ویژه مس نقره", t_bbox)],
        chart_bboxes=[("شکل ۲-۱ مدار ساده باتری", c_bbox)],
        max_chars=260,
        overlap_chars=40,
    )

    assert len(sections) == 2
    assert sections[0].heading_path == "فصل دوم: جریان الکتریکی و مدارها"
    assert sections[1].heading_path == "فصل دوم: جریان الکتریکی و مدارها > قانون اهم"

    children = [ch for sec in sections for ch in sec.children]
    types = [ch.chunk_type for ch in children]
    assert "formula" in types
    assert "table" in types
    assert "exercise" in types
    assert "figure" in types

    formula_ch = next(ch for ch in children if ch.chunk_type == "formula")
    assert "$$" in formula_ch.content_markdown
    assert r"V = R \cdot I" in formula_ch.content_markdown
    assert formula_ch.bbox_json == f_bbox

    table_ch = next(ch for ch in children if ch.chunk_type == "table")
    assert "| مس |" in table_ch.content_markdown
    assert "| نقره |" in table_ch.content_markdown
    assert table_ch.bbox_json == t_bbox

    ex_ch = next(ch for ch in children if ch.chunk_type == "exercise")
    assert "الف)" in ex_ch.content_markdown and "ب)" in ex_ch.content_markdown

    fig_ch = next(ch for ch in children if ch.chunk_type == "figure")
    assert fig_ch.bbox_json == c_bbox


@pytest.mark.asyncio
async def test_t62_reranker_promotes_exact_phrase_formula_and_handles_modes():
    assert "rag_reranker" in ROUTABLE_FEATURE_KEYS

    candidates = [
        {
            "id": "c1",
            "book_id": 1,
            "pdf_page_index": 2,
            "chunk_type": "text",
            "heading_path": "مقدمه",
            "content_markdown": "اهم نام دانشمند آلمانی است. در این فصل قانون حرکت و قانون نیرو نیز مرور می‌شود.",
            "source_type": "official",
            "score": 0.90,
        },
        {
            "id": "c2",
            "book_id": 1,
            "pdf_page_index": 5,
            "chunk_type": "formula",
            "heading_path": "قانون اهم",
            "content_markdown": "فرمول قانون اهم: $$V = R \\cdot I$$ که در آن V اختلاف پتانسیل و I جریان است.",
            "source_type": "official",
            "score": 0.55,
        },
    ]

    # Mode: off preserves incoming baseline rank
    off_res = await rerank_candidates("فرمول قانون اهم چیست؟", candidates, mode="off", top_k=2)
    assert [it["id"] for it in off_res["items"]] == ["c1", "c2"]
    assert all(it["rank_delta"] == 0 for it in off_res["items"])

    # Mode: lexical_cross promotes exact formula chunk from rank 2 to rank 1
    lex_res = await rerank_candidates(
        "فرمول قانون اهم چیست؟", candidates, mode="lexical_cross", top_k=2
    )
    assert lex_res["mode_used"] == "lexical_cross"
    assert lex_res["items"][0]["id"] == "c2"
    assert lex_res["items"][0]["rank_before"] == 2
    assert lex_res["items"][0]["rank_after"] == 1
    assert lex_res["items"][0]["rank_delta"] == 1

    # Mode: http without configured URL falls back gracefully to lexical_cross
    http_res = await rerank_candidates("فرمول قانون اهم چیست؟", candidates, mode="http", top_k=2)
    assert http_res["fallback_used"] is True
    assert http_res["mode_used"] == "lexical_cross"
    assert http_res["items"][0]["id"] == "c2"


def test_t63_official_vs_supplement_weighting_and_citation_labels():
    assert source_type_label_fa("official") == "منبع رسمی درسی"
    assert source_type_label_fa("supplement") == "منبع کمک‌درسی"

    # Identical RRF rank across channels: official must outrank supplement
    vec = [
        {"book_id": 20, "pdf_page_index": 1, "source_type": "supplement", "score": 0.95},
        {"book_id": 10, "pdf_page_index": 1, "source_type": "official", "score": 0.94},
    ]
    fused = merge_hybrid_results(
        vec,
        [],
        top_k=2,
        official_weight=1.0,
        supplement_weight=0.72,
    )
    assert fused[0]["book_id"] == 10
    assert fused[0]["source_label_fa"] == "منبع رسمی درسی"
    assert fused[1]["book_id"] == 20
    assert fused[1]["source_label_fa"] == "منبع کمک‌درسی"

    weighted = apply_source_type_weights(
        [
            {"id": "s", "score": 0.8, "source_type": "supplement"},
            {"id": "o", "score": 0.8, "source_type": "official"},
        ],
        official_weight=1.0,
        supplement_weight=0.72,
    )
    assert weighted[0]["id"] == "o"
    assert weighted[1]["score"] == pytest.approx(0.8 * 0.72, rel=1e-4)

    # Citation formatter distinguishes supplementary textbooks clearly
    sup_label = _source_label(
        {
            "book_title": "جزوهٔ جمع‌بندی فیزیک",
            "grade_number": 11,
            "printed_page_number": 14,
            "source_type": "supplement",
        }
    )
    off_label = _source_label(
        {
            "book_title": "فیزیک ۲",
            "grade_number": 11,
            "printed_page_number": 14,
            "source_type": "official",
        }
    )
    assert "[منبع کمک‌درسی]" in sup_label
    assert "[منبع کمک‌درسی]" not in off_label


async def _build_temp_db(tmp_path: Path):
    db_file = tmp_path / "phase6_rag.db"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file}",
        poolclass=NullPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, session_factory


@pytest.mark.asyncio
async def test_t64_admin_rag_api_isolation_playground_and_golden_benchmark(tmp_path: Path):
    engine, session_factory = await _build_temp_db(tmp_path)
    orig_get_session = fastapi_app.dependency_overrides.get(get_session)
    orig_admin_sf = admin_api.async_session_factory

    async def _override_session():
        async with session_factory() as s:
            yield s

    fastapi_app.dependency_overrides[get_session] = _override_session
    admin_api.async_session_factory = session_factory

    try:
        # Seed 2 official books + 1 supplement book to test cross-book isolation & weighting
        async with session_factory() as s:
            grade = Grade(number=11, title="یازدهم", has_major=True)
            s.add(grade)
            await s.flush()

            phys = Book(
                title="فیزیک یازدهم رسمی",
                grade_id=grade.id,
                pdf_file_path="/tmp/phys11.pdf",
                total_pdf_pages=3,
                status=BookStatus.ready,
                catalog_status="approved",
                source_type="official",
            )
            bio = Book(
                title="زیست یازدهم رسمی",
                grade_id=grade.id,
                pdf_file_path="/tmp/bio11.pdf",
                total_pdf_pages=1,
                status=BookStatus.ready,
                catalog_status="approved",
                source_type="official",
            )
            supp = Book(
                title="کمک‌درسی فیزیک یازدهم",
                grade_id=grade.id,
                pdf_file_path="/tmp/phys11_supp.pdf",
                total_pdf_pages=1,
                status=BookStatus.ready,
                catalog_status="approved",
                source_type="supplement",
            )
            s.add_all([phys, bio, supp])
            await s.flush()

            # Page 1: mentions قانون and اهم repeatedly (decoy for plain TF baseline!)
            p1 = BookPage(
                book_id=phys.id,
                pdf_page_index=1,
                printed_page_number=10,
                chapter_number=1,
                chapter_title="مرور تاریخ علم",
                page_image_path="/tmp/phys_p1.png",
                markdown_content=(
                    "# مرور تاریخ علم\n\n"
                    "اهم، اهم، اهم، اهم! در تاریخ علم قانون‌های فراوانی هست: قانون اول، قانون دوم، "
                    "قانون سوم، قانون چهارم و یکاهای الکتریکی. اما اینجا فقط داستان زندگی اهم است."
                ),
                status=PageStatus.done,
            )
            # Page 2: actual Ohm's law formula, table & exercise
            p2 = BookPage(
                book_id=phys.id,
                pdf_page_index=2,
                printed_page_number=24,
                chapter_number=2,
                chapter_title="جریان الکتریکی",
                page_image_path="/tmp/phys_p2.png",
                markdown_content=_make_sample_physics_markdown(),
                visual_elements=[
                    {
                        "label": "شکل ۲-۱",
                        "type": "diagram",
                        "scientific_description": "مدار الکتریکی آزمایش قانون اهم",
                    }
                ],
                status=PageStatus.done,
            )
            # Page 3: optics
            p3 = BookPage(
                book_id=phys.id,
                pdf_page_index=3,
                printed_page_number=50,
                chapter_number=3,
                chapter_title="مغناطیس",
                page_image_path="/tmp/phys_p3.png",
                markdown_content="# میدان مغناطیسی\n\nنیروی مغناطیسی بر سیم حامل جریان وارد می‌شود.",
                status=PageStatus.done,
            )
            # Biology book contains identical query keywords to catch any cross-book leak
            b1 = BookPage(
                book_id=bio.id,
                pdf_page_index=1,
                printed_page_number=5,
                chapter_number=1,
                chapter_title="عصب",
                page_image_path="/tmp/bio_p1.png",
                markdown_content="# فرمول قانون اهم در غشای سلول\n\nفرمول قانون اهم V = R * I برای مقایسه.",
                status=PageStatus.done,
            )
            # Supplementary physics book with identical Ohm's law text
            s1 = BookPage(
                book_id=supp.id,
                pdf_page_index=1,
                printed_page_number=12,
                chapter_number=2,
                chapter_title="جریان الکتریکی",
                page_image_path="/tmp/supp_p1.png",
                markdown_content=_make_sample_physics_markdown(),
                status=PageStatus.done,
            )
            s.add_all([p1, p2, p3, b1, s1])
            await s.flush()

            # Attach Phase 5 extracted bboxes on physics page 2
            s.add(
                ExtractedFormula(
                    book_id=phys.id,
                    book_page_id=p2.id,
                    pdf_page_index=2,
                    latex=r"V = R \cdot I",
                    bbox_json={"x": 0.15, "y": 0.30, "w": 0.35, "h": 0.08},
                )
            )
            s.add(
                ExtractedTable(
                    book_id=phys.id,
                    book_page_id=p2.id,
                    pdf_page_index=2,
                    caption="جدول ۱: مقاومت ویژهٔ برخی رساناها",
                    headers_json=["ماده", "مقاومت ویژه (اهم‌متر)", "نوع"],
                    rows_json=[["مس", "1.7e-8", "رسانا"]],
                    bbox_json={"x": 0.1, "y": 0.5, "w": 0.8, "h": 0.2},
                )
            )
            s.add(
                ExtractedChart(
                    book_id=phys.id,
                    book_page_id=p2.id,
                    pdf_page_index=2,
                    title="شکل ۲-۱",
                    description_fa="مدار الکتریکی آزمایش قانون اهم",
                    bbox_json={"x": 0.2, "y": 0.72, "w": 0.5, "h": 0.2},
                )
            )
            await s.commit()
            phys_id, bio_id, supp_id = phys.id, bio.id, supp.id

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as client:
            # Auth guard check
            unauth = await client.get("/api/v1/admin/rag/overview")
            assert unauth.status_code in (401, 403)

            # Rebuild chunks twice to verify idempotency + bbox links
            r1 = await client.post(
                f"/api/v1/admin/rag/books/{phys_id}/chunks/rebuild",
                json={},
                headers=ADMIN_HEADERS,
            )
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["pages_processed"] == 3
            assert d1["parent_chunks"] >= 3
            assert d1["child_chunks"] >= 5
            assert d1["bbox_linked_chunks"] >= 3

            r2 = await client.post(
                f"/api/v1/admin/rag/books/{phys_id}/chunks/rebuild",
                json={},
                headers=ADMIN_HEADERS,
            )
            assert r2.status_code == 200
            assert r2.json()["total_chunks"] == d1["total_chunks"]

            # Rebuild biology and supplement books too
            for bid in (bio_id, supp_id):
                resp = await client.post(
                    f"/api/v1/admin/rag/books/{bid}/chunks/rebuild",
                    json={},
                    headers=ADMIN_HEADERS,
                )
                assert resp.status_code == 200

            # Inspect formula chunks via GET endpoint
            ch_resp = await client.get(
                f"/api/v1/admin/rag/books/{phys_id}/chunks?chunk_type=formula",
                headers=ADMIN_HEADERS,
            )
            assert ch_resp.status_code == 200
            ch_data = ch_resp.json()
            assert ch_data["total"] == 1
            assert ch_data["items"][0]["bbox"] == {"x": 0.15, "y": 0.30, "w": 0.35, "h": 0.08}
            assert ch_data["items"][0]["parent_chunk_id"] is not None

            # Overview reflects real counts
            ov = await client.get("/api/v1/admin/rag/overview", headers=ADMIN_HEADERS)
            assert ov.status_code == 200
            summary = ov.json()["summary"]
            assert summary["total_books"] == 3
            assert summary["chunked_books"] == 3
            assert summary["official_books"] == 2
            assert summary["supplement_books"] == 1

            # Playground strict cross-book isolation: query scoped to phys_id must NEVER leak bio_id/supp_id
            pg = await client.post(
                "/api/v1/admin/rag/playground",
                json={
                    "query": "فرمول قانون اهم V R I",
                    "book_ids": [phys_id],
                    "top_k": 5,
                    "reranker_mode": "lexical_cross",
                },
                headers=ADMIN_HEADERS,
            )
            assert pg.status_code == 200
            pg_data = pg.json()
            assert pg_data["coverage"]["mode"] == "chunk"
            assert pg_data["after_rerank"]
            assert all(it["book_id"] == phys_id for it in pg_data["before_rerank"])
            assert all(it["book_id"] == phys_id for it in pg_data["after_rerank"])
            # Formula/Ohm page 2 must rank #1 after reranking
            assert pg_data["after_rerank"][0]["pdf_page_index"] == 2
            assert pg_data["after_rerank"][0]["parent_excerpt"]

            # Mixed official + supplement search puts official ahead of identical supplement
            mix = await client.post(
                "/api/v1/admin/rag/playground",
                json={
                    "query": "جدول مقاومت ویژه مس نقره",
                    "book_ids": [phys_id, supp_id],
                    "top_k": 4,
                    "reranker_mode": "lexical_cross",
                    "official_weight": 1.0,
                    "supplement_weight": 0.72,
                },
                headers=ADMIN_HEADERS,
            )
            assert mix.status_code == 200
            mix_after = mix.json()["after_rerank"]
            assert mix_after[0]["book_id"] == phys_id
            assert mix_after[0]["source_type"] == "official"
            assert mix_after[0]["source_label_fa"] == "منبع رسمی درسی"
            assert any(it["source_type"] == "supplement" for it in mix_after)

            # PATCH book source_type syncs DocumentChunk.source_type
            patch_resp = await client.patch(
                f"/api/v1/admin/books/{bio_id}",
                json={"source_type": "supplement"},
                headers=ADMIN_HEADERS,
            )
            assert patch_resp.status_code == 200
            assert patch_resp.json()["book"]["source_type"] == "supplement"
            async with session_factory() as s:
                bio_chunks = (
                    await s.scalars(select(DocumentChunk).where(DocumentChunk.book_id == bio_id))
                ).all()
                assert bio_chunks and all(c.source_type == "supplement" for c in bio_chunks)

            # Golden benchmark CRUD + live Precision@k / MRR evaluation
            c_resp = await client.post(
                "/api/v1/admin/rag/benchmarks",
                json={
                    "book_id": phys_id,
                    "question": "فرمول قانون اهم چیست؟",
                    "expected_page_indices": [2],
                    "expected_keywords": ["قانون اهم", "مقاومت"],
                    "notes": "تست طلایی فصل ۲",
                },
                headers=ADMIN_HEADERS,
            )
            assert c_resp.status_code == 201
            case_id = c_resp.json()["item"]["id"]

            list_b = await client.get(
                f"/api/v1/admin/rag/benchmarks?book_id={phys_id}",
                headers=ADMIN_HEADERS,
            )
            assert list_b.status_code == 200
            assert len(list_b.json()["items"]) == 1

            run_b = await client.post(
                "/api/v1/admin/rag/benchmarks/run",
                json={"book_id": phys_id, "top_k": 3, "reranker_mode": "lexical_cross"},
                headers=ADMIN_HEADERS,
            )
            assert run_b.status_code == 200
            b_data = run_b.json()
            assert b_data["evaluated_cases"] == 1
            assert b_data["reranked"]["mrr"] == 1.0
            assert b_data["reranked"]["hit_rate_at_k"] == 1.0
            assert b_data["reranked"]["mrr"] >= b_data["baseline"]["mrr"]

            del_b = await client.delete(
                f"/api/v1/admin/rag/benchmarks/{case_id}",
                headers=ADMIN_HEADERS,
            )
            assert del_b.status_code == 200
            assert del_b.json()["deleted"] is True

        # Direct service-level sanity check on deleted case
        async with session_factory() as s:
            empty_bench = await run_golden_benchmark(s, book_id=phys_id)
            assert empty_bench["evaluated_cases"] == 0
            # Verify non-empty rebuild helper works directly too
            stats = await rebuild_book_chunks(s, book_id=phys_id)
            assert stats["child_chunks"] >= 5
            pg_direct = await run_rag_playground(
                s, query="میدان مغناطیسی", book_ids=[phys_id], top_k=3
            )
            assert pg_direct["after_rerank"][0]["pdf_page_index"] == 3
    finally:
        admin_api.async_session_factory = orig_admin_sf
        if orig_get_session is None:
            fastapi_app.dependency_overrides.pop(get_session, None)
        else:
            fastapi_app.dependency_overrides[get_session] = orig_get_session
        await engine.dispose()


def test_phase6_alembic_migration_upgrade_and_downgrade():
    """Verify a9b0c1d2e3f4 upgrades cleanly from scratch, downgrades, and re-upgrades."""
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
            assert "document_chunks" in tables
            assert "rag_benchmark_cases" in tables
            book_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(books)").fetchall()
            }
            assert "source_type" in book_cols
        finally:
            conn.close()

        alembic_command.downgrade(cfg, "f5a6b7c8d9e0")
        conn = sqlite3.connect(db_path)
        try:
            tables_after = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            assert "document_chunks" not in tables_after
            assert "rag_benchmark_cases" not in tables_after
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
