"""Phase 5 (T5.1–T5.3) verification tests:
- T5.1: Isolated PDF decode subprocess worker (count, render, bboxes, status, corrupt PDF)
- T5.2: DOCX / PPTX / XLSX / ZIP parsers, anti-XXE, anti-zip-bomb/traversal/symlink/nested-zip,
        magic-bytes validation, SSRF & per-hop redirect guard, POST /api/v1/admin/books/import-url
- T5.3: Alembic up->down->up (d1e2f3a4b5c6), structured extraction (formulas/tables/charts + bboxes),
        GET/POST /api/v1/admin/kb/books/{id}/artifacts*
"""

from __future__ import annotations

import io
from pathlib import Path
import sqlite3
import zipfile

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import httpx
from httpx import ASGITransport, AsyncClient
import pymupdf
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import admin as admin_api
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.curriculum import Book, BookPage, EducationBranch, FieldOfStudy, Grade, PageStatus
from app.services.document_parser import (
    detect_document_format,
    parse_docx_document,
    parse_pptx_document,
    parse_xlsx_document,
    parse_zip_bundle_document,
)
from app.services.ingestion_service import pdf_page_count, render_pdf_pages
from app.services.pdf_isolated import (
    PdfIsolationError,
    inspect_pdf_isolation_status,
    isolated_extract_page_layout,
    isolated_pdf_page_count,
    isolated_render_pdf_pages,
)
from app.services.structured_extraction_service import (
    parse_charts_from_page,
    parse_formulas_from_markdown,
    parse_tables_from_markdown,
)
from app.services.upload_guard import validate_zip_archive_safety
from app.services.url_ingest_guard import (
    UnsafeUrlError,
    fetch_safe_url_bytes,
    validate_safe_ingest_url,
)

ADMIN_HEADERS = {"X-Admin-Username": "admin", "X-Admin-Password": "123"}


def _make_sample_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((48, 72), "Newton second law F = ma", fontsize=14)
    page.insert_text((48, 120), "Velocity Table m/s", fontsize=12)
    # Embed a small real PNG image so image_blocks gets a non-empty bbox
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
    pix.clear_with(180)
    page.insert_image(pymupdf.Rect(50, 200, 190, 320), stream=pix.tobytes("png"))
    page2 = doc.new_page(width=400, height=500)
    page2.insert_text((48, 80), "Chapter 2: Energy E = mc^2", fontsize=14)
    doc.save(path)
    doc.close()
    return path


def _make_sample_docx(*, xml_override: bytes | None = None) -> bytes:
    doc_xml = xml_override or (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<w:body>"
        "<w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr>"
        "<w:r><w:t>فصل ۱: حرکت بر خط راست</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>تندی\u200cسنج خودرو سرعت لحظه\u200cای را نشان می\u200cدهد.</w:t></w:r></w:p>"
        "<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>نکتهٔ اول: جابه\u200cجایی برداری است.</w:t></w:r></w:p>"
        "<w:p><m:oMathPara><m:oMath>"
        "<m:r><m:t>v=</m:t></m:r>"
        "<m:f><m:num><m:r><m:t>x</m:t></m:r></m:num><m:den><m:r><m:t>t</m:t></m:r></m:den></m:f>"
        "</m:oMath></m:oMathPara></w:p>"
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>زمان (s)</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>مکان (m)</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>0</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>4</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>12</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>"
        "<w:p><w:r><w:t>صفحهٔ دوم شامل نمودار است.</w:t></w:r>"
        "<w:r><w:drawing><a:blip/></w:drawing></w:r></w:p>"
        "</w:body></w:document>"
    ).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/charts/chart1.xml", '<?xml version="1.0"?><chart/>')
    return buf.getvalue()


def _make_sample_pptx() -> bytes:
    slide1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree>"
        "<p:sp><p:nvSpPr><p:nvPr><p:ph type=\"title\"/></p:nvPr></p:nvSpPr>"
        "<p:txBody><a:p><a:r><a:t>قانون اول نیوتن</a:t></a:r></a:p></p:txBody></p:sp>"
        "<p:sp><p:txBody><a:p><a:r><a:t>لختی اجسام حفظ می\u200cشود</a:t></a:r></a:p></p:txBody></p:sp>"
        "<p:pic/>"
        "</p:spTree></p:cSld></p:sld>"
    )
    notes1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:notes xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<a:t>یادداشت معلم دربارهٔ آزمایش سکه</a:t></p:notes>"
    )
    slide2 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree>"
        "<a:tbl>"
        "<a:tr><a:tc><a:t>کمیت</a:t></a:tc><a:tc><a:t>یکا</a:t></a:tc></a:tr>"
        "<a:tr><a:tc><a:t>نیرو</a:t></a:tc><a:tc><a:t>نیوتن</a:t></a:tc></a:tr>"
        "</a:tbl>"
        "</p:spTree></p:cSld></p:sld>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/slides/slide1.xml", slide1)
        zf.writestr("ppt/notesSlides/notesSlide1.xml", notes1)
        zf.writestr("ppt/slides/slide2.xml", slide2)
    return buf.getvalue()


def _make_sample_xlsx() -> bytes:
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheets><sheet name="جدول آزمایش"/></sheets></workbook>'
    )
    shared = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>عنصر</t></si><si><t>عدد اتمی</t></si><si><t>اکسیژن</t></si>"
        "</sst>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>8</v></c></row>'
        '<row r="3"><c r="A3" t="inlineStr"><is><t>کربن</t></is></c><c r="B3"><v>6</v></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/charts/chart1.xml", '<?xml version="1.0"?><chart/>')
    return buf.getvalue()


def test_phase5_alembic_migration_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "p5_alembic.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    get_settings.cache_clear()
    try:
        backend_dir = Path(__file__).resolve().parents[1]
        cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))

        alembic_command.upgrade(cfg, "head")
        with sqlite3.connect(db_path) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"extracted_formulas", "extracted_tables", "extracted_charts"}.issubset(tables)

        alembic_command.downgrade(cfg, "c0d1e2f3a4b5")
        with sqlite3.connect(db_path) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert not ({"extracted_formulas", "extracted_tables", "extracted_charts"} & tables)

        alembic_command.upgrade(cfg, "head")
        with sqlite3.connect(db_path) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"extracted_formulas", "extracted_tables", "extracted_charts"}.issubset(tables)
    finally:
        get_settings.cache_clear()


def test_t51_isolated_pdf_decode_worker(tmp_path: Path) -> None:
    status = inspect_pdf_isolation_status()
    assert status["enabled"] is True
    assert status["worker_script_exists"] is True
    assert status["timeout_seconds"] >= 5

    pdf_path = _make_sample_pdf(tmp_path / "sample.pdf")
    assert isolated_pdf_page_count(pdf_path) == 2
    assert pdf_page_count(pdf_path) == 2

    out_dir = tmp_path / "renders"
    rendered = isolated_render_pdf_pages(pdf_path, start_page=1, end_page=2, out_dir=out_dir, dpi=72)
    assert len(rendered) == 2
    assert all(p.is_file() and p.stat().st_size > 100 for p in rendered.values())

    # Via ingestion_service public API as well
    rendered_via_svc = render_pdf_pages(pdf_path, tmp_path / "r2", 1, 1, dpi=72)
    assert 1 in rendered_via_svc and rendered_via_svc[1].is_file()

    layout = isolated_extract_page_layout(pdf_path, page_index=1)
    assert layout["page"] == 1
    assert any("Newton" in b["text"] for b in layout["text_blocks"])
    assert len(layout["image_blocks"]) >= 1
    bbox = layout["image_blocks"][0]["bbox"]
    assert 0.0 <= bbox["x"] < bbox["x"] + bbox["w"] <= 1.0 or (0.0 <= bbox.get("x0", 0) < bbox.get("x1", 1) <= 1.0)

    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"%PDF-1.4\nnot-a-valid-xref-at-all")
    with pytest.raises(PdfIsolationError):
        isolated_pdf_page_count(corrupt)


def test_t52_multimodal_office_and_zip_parsers_and_security_guards() -> None:
    assert detect_document_format("lesson.docx") == "docx"
    assert detect_document_format("slides.pptx") == "pptx"
    assert detect_document_format("data.xlsx") == "xlsx"
    assert detect_document_format("pack.zip") == "zip"

    # DOCX (RTL ZWNJ, heading, list, OMML equation, Markdown table, page break, visual + chart)
    docx_bytes = _make_sample_docx()
    docx_pages = parse_docx_document(docx_bytes)
    assert len(docx_pages) == 2
    assert "فصل ۱: حرکت بر خط راست" in docx_pages[0].markdown_content
    assert "تندی\u200cسنج" in docx_pages[0].markdown_content
    assert "\\frac{x}{t}" in docx_pages[0].markdown_content
    assert "| زمان (s) | مکان (m) |" in docx_pages[0].markdown_content
    assert any(v["type"] == "chart" for v in docx_pages[0].visual_elements)
    assert any(v["type"] == "image" for v in docx_pages[1].visual_elements)

    # PPTX (slides, notes, table, image)
    pptx_pages = parse_pptx_document(_make_sample_pptx())
    assert len(pptx_pages) == 2
    assert "قانون اول نیوتن" in pptx_pages[0].markdown_content
    assert "یادداشت اسلاید" in pptx_pages[0].markdown_content
    assert "| کمیت | یکا |" in pptx_pages[1].markdown_content

    # XLSX (sharedStrings, inlineStr, sheet name, chart)
    xlsx_pages = parse_xlsx_document(_make_sample_xlsx())
    assert len(xlsx_pages) == 1
    assert xlsx_pages[0].chapter_title == "جدول آزمایش"
    assert "| اکسیژن | 8 |" in xlsx_pages[0].markdown_content
    assert "| کربن | 6 |" in xlsx_pages[0].markdown_content
    assert any(v["type"] == "chart" for v in xlsx_pages[0].visual_elements)

    # ZIP bundle combining .md + .docx
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("01_intro.md", "# مقدمه\n\nفرمول انرژی $E = mc^2$")
        zf.writestr("02_lesson.docx", docx_bytes)
    zip_pages = parse_zip_bundle_document(zbuf.getvalue())
    assert len(zip_pages) == 3

    # Security 1: XXE / Billion-laughs XML bomb blocked inside DOCX
    xxe_xml = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b"<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>"
    )
    with pytest.raises(ValueError):
        parse_docx_document(_make_sample_docx(xml_override=xxe_xml))

    # Security 2: Path traversal in ZIP
    trav_buf = io.BytesIO()
    with zipfile.ZipFile(trav_buf, "w") as zf:
        zf.writestr("../escape.md", "boom")
    with pytest.raises(ValueError, match="path traversal"):
        validate_zip_archive_safety(trav_buf.getvalue())

    # Security 3: Symlink inside ZIP
    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, "w") as zf:
        zi = zipfile.ZipInfo("link.md")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(ValueError, match="symlink|پیوند"):
        validate_zip_archive_safety(sym_buf.getvalue())

    # Security 4: Nested ZIP rejected
    nested_buf = io.BytesIO()
    with zipfile.ZipFile(nested_buf, "w") as zf:
        zf.writestr("inner.zip", b"PK\x05\x06" + b"\x00" * 18)
    with pytest.raises(ValueError, match="تو|تودرتو|nested|ZIP"):
        validate_zip_archive_safety(nested_buf.getvalue(), forbid_nested_zip=True)

    # Security 5: Zip bomb ratio blocked
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.md", b"A" * (2 * 1024 * 1024))
    with pytest.raises(ValueError, match="فشرده|حجم|بمب|ratio"):
        validate_zip_archive_safety(bomb_buf.getvalue(), max_compression_ratio=20.0)


@pytest.mark.asyncio
async def test_t52_ssrf_url_guard_and_redirect_blocking() -> None:
    bad_urls = [
        "file:///etc/passwd",
        "ftp://example.com/book.md",
        "http://localhost/admin",
        "http://127.0.0.1:8000/api",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://100.64.0.10/cgnat",
        "http://[::1]/secret",
        "http://[::ffff:127.0.0.1]/secret",
        "https://user:pass@93.184.216.34/doc.html",
    ]
    for url in bad_urls:
        with pytest.raises(UnsafeUrlError):
            validate_safe_ingest_url(url)

    # Public IP passes validation without touching DNS
    safe_url, resolved_ips = validate_safe_ingest_url("https://93.184.216.34/book.md")
    assert safe_url.startswith("https://")
    assert resolved_ips == ["93.184.216.34"]

    # Redirect hop to AWS metadata IP MUST be blocked
    def _redirect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"location": "http://169.254.169.254/latest/meta-data/"},
            request=request,
        )

    transport = httpx.MockTransport(_redirect_handler)
    with pytest.raises(UnsafeUrlError):
        await fetch_safe_url_bytes("https://93.184.216.34/start", transport=transport)


def test_t53_structured_markdown_extractors() -> None:
    md = (
        "# فصل ۱\n\n"
        "فرمول سرعت $v = \\frac{x}{t}$ و قانون نیوتن:\n\n"
        "$$\nF = m a\n$$\n\n"
        "جدول ۱: نتایج آزمایش\n"
        "| جرم (kg) | شتاب (m/s^2) | نیرو (N) |\n"
        "| --- | --- | --- |\n"
        "| 2 | 3 | 6 |\n"
        "| 4 | 5 | 20 |\n\n"
        "![نمودار نیرو-شتاب](force_accel.png)\n"
    )
    formulas = parse_formulas_from_markdown(md)
    assert len(formulas) == 2
    assert formulas[0]["is_display"] is False and "v" in formulas[0]["variables"]
    assert formulas[1]["is_display"] is True and formulas[1]["latex"] == "F = m a"

    tables = parse_tables_from_markdown(md)
    assert len(tables) == 1
    assert tables[0]["caption"] == "جدول ۱: نتایج آزمایش"
    assert tables[0]["row_count"] == 2 and tables[0]["col_count"] == 3

    charts = parse_charts_from_page(
        md,
        [
            {
                "label": "شکل ۱-۱",
                "type": "chart",
                "scientific_description": "محور افقی: زمان، محور عمودی: مکان",
            }
        ],
    )
    assert len(charts) == 2
    assert charts[0]["x_axis_label"] == "زمان"
    assert charts[0]["y_axis_label"] == "مکان"
    assert charts[1]["chart_type"] == "chart"


@pytest.mark.asyncio
async def test_phase5_end_to_end_upload_url_import_and_artifacts_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "p5_e2e.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as seed:
        grade = Grade(number=12, title="دوازدهم", has_major=True)
        branch = EducationBranch(code="theoretical", title="نظری", min_grade=10, max_grade=12, is_active=True)
        seed.add_all([grade, branch])
        await seed.flush()
        field = FieldOfStudy(code="math_physics", branch_id=branch.id, title="ریاضی‌فیزیک", is_active=True)
        seed.add(field)
        await seed.commit()

    async def _override_session():
        async with session_factory() as s:
            yield s

    monkeypatch.setattr(admin_api, "async_session_factory", session_factory)
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr("app.services.ingestion_service.STORAGE_DIR", tmp_path / "storage")
    app.dependency_overrides[get_session] = _override_session

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 0. Unauthenticated requests rejected with 401
            unauth = await client.get("/api/v1/admin/kb/pdf-isolation/status")
            assert unauth.status_code == 401
            unauth_url = await client.post(
                "/api/v1/admin/books/import-url",
                json={"url": "https://93.184.216.34/a.md", "book_title": "X", "grade_number": 12, "is_general_book": True},
            )
            assert unauth_url.status_code == 401

            # 1. PDF isolation status endpoint (real require_admin via ADMIN_HEADERS)
            iso_resp = await client.get("/api/v1/admin/kb/pdf-isolation/status", headers=ADMIN_HEADERS)
            assert iso_resp.status_code == 200
            assert iso_resp.json()["enabled"] is True

            # 2. Spoofed .docx magic bytes rejected with 415
            spoof = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                data={"grade_number": "12", "field_code": "math_physics", "book_title": "جعلی"},
                files={"file": ("fake.docx", b"not-a-zip-file", "application/octet-stream")},
            )
            assert spoof.status_code == 415

            # 3. Valid DOCX upload -> fail-closed pending_review + auto-extracted artifacts
            docx_resp = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                data={"grade_number": "12", "field_code": "math_physics", "book_title": "فیزیک ورد"},
                files={
                    "file": (
                        "physics.docx",
                        _make_sample_docx(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert docx_resp.status_code == 200, docx_resp.text
            payload = docx_resp.json()
            assert payload["format"] == "docx"
            assert payload["catalog_status"] == "pending_review"
            assert payload["requires_qa"] is True
            assert payload["artifacts"]["formulas"] >= 1
            assert payload["artifacts"]["tables"] == 1
            assert payload["artifacts"]["charts"] >= 1
            docx_book_id = payload["book_id"]

            art_get = await client.get(
                f"/api/v1/admin/kb/books/{docx_book_id}/artifacts",
                headers=ADMIN_HEADERS,
            )
            assert art_get.status_code == 200
            art_json = art_get.json()
            assert art_json["summary"]["formulas"] >= 1
            assert art_json["summary"]["tables"] == 1
            assert art_json["tables"][0]["headers"] == ["زمان (s)", "مکان (m)"]

            # 4. Safe URL import rejects private SSRF URL
            ssrf_resp = await client.post(
                "/api/v1/admin/books/import-url",
                headers=ADMIN_HEADERS,
                json={
                    "url": "http://169.254.169.254/latest/meta-data/",
                    "book_title": "SSRF",
                    "grade_number": 12,
                    "is_general_book": True,
                },
            )
            assert ssrf_resp.status_code == 422

            # 5. Safe URL import succeeds with mocked fetcher (fail-closed pending_review)
            async def _fake_fetch(url: str, **_kwargs):
                html = (
                    "<html><head><title>شیمی</title></head><body>"
                    "<h1>فصل ۱: مول</h1><p>رابطه $n = \\frac{m}{M}$ برقرار است.</p>"
                    "</body></html>"
                ).encode("utf-8")
                return html, url, "text/html"

            monkeypatch.setattr("app.services.url_ingest_guard.fetch_safe_url_bytes", _fake_fetch)
            url_resp = await client.post(
                "/api/v1/admin/books/import-url",
                headers=ADMIN_HEADERS,
                json={
                    "url": "https://93.184.216.34/chemistry.html",
                    "book_title": "شیمی تحت وب",
                    "grade_number": 12,
                    "field_code": "math_physics",
                },
            )
            assert url_resp.status_code == 201, url_resp.text
            url_data = url_resp.json()
            assert url_data["catalog_status"] == "pending_review"
            assert url_data["format"] == "html"
            assert url_data["artifacts"]["formulas"] == 1

            # 6. PDF book artifact extraction attaches real normalized bbox_json via isolated worker
            pdf_file = _make_sample_pdf(tmp_path / "real_book.pdf")
            async with session_factory() as s:
                g = await s.get(Grade, 1)
                pdf_book = Book(
                    title="فیزیک PDF",
                    grade_id=g.id,
                    pdf_file_path=str(pdf_file),
                    total_pdf_pages=2,
                    status="created",
                    catalog_status="pending_review",
                )
                s.add(pdf_book)
                await s.flush()
                s.add(
                    BookPage(
                        book_id=pdf_book.id,
                        pdf_page_index=1,
                        printed_page_number=1,
                        markdown_content="Newton second law $F = ma$\n\n| Velocity | m/s |\n| --- | --- |\n| 10 | 2 |",
                        visual_elements=[{"label": "نمودار ۱", "type": "chart", "scientific_description": "شکل نیرو"}],
                        page_image_path="",
                        status=PageStatus.needs_review,
                        warnings=[],
                    )
                )
                await s.commit()
                pdf_book_id = pdf_book.id

            ext_resp = await client.post(
                f"/api/v1/admin/kb/books/{pdf_book_id}/artifacts/extract",
                headers=ADMIN_HEADERS,
                json={"replace": True, "attach_pdf_bboxes": True},
            )
            assert ext_resp.status_code == 200, ext_resp.text
            ext_data = ext_resp.json()
            assert ext_data["pdf_bbox_pages_matched"] == 1
            assert ext_data["formulas_count"] == 1
            assert ext_data["tables_count"] == 1
            assert ext_data["charts_count"] == 1

            pdf_art = await client.get(
                f"/api/v1/admin/kb/books/{pdf_book_id}/artifacts?page_index=1",
                headers=ADMIN_HEADERS,
            )
            assert pdf_art.status_code == 200
            pdf_art_data = pdf_art.json()
            assert pdf_art_data["charts"][0]["bbox"] is not None
            assert pdf_art_data["tables"][0]["bbox"] is not None
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
