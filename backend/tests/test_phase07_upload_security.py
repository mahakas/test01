"""Phase 07 upload-security tests (server-side enforcement).

Product rule: every request body is capped at 100 MiB; admin book files are
capped at 50 MiB (student endpoints have stricter per-file caps: avatar 5 MiB,
personal files 25 MiB, tutor image 10 MiB, audio 25 MiB — see their tests).
Admin PDFs are streamed to storage rather than buffered whole in RAM. Magic
bytes are verified before anything is stored, stored names are server-generated
(no path traversal), and ingestion registration is durable.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.api import admin as admin_api
from app.models.capabilities import KbIngestionJob
from app.models.curriculum import Book
from test_phase2_capabilities_kb import ADMIN_HEADERS, _client, _make_pdf_with_image, phase2_env  # noqa: F401


@pytest.mark.asyncio
async def test_upload_requires_admin(phase2_env, tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf)
    async with _client() as client:
        with open(pdf, "rb") as handle:
            resp = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                files={"file": ("book.pdf", handle, "application/pdf")},
                data={"grade_number": "12", "book_title": "x", "start_page": "1", "end_page": "1"},
            )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_pdf_wrong_magic_bytes_rejected_before_storage(phase2_env, tmp_path, monkeypatch):
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    fake = tmp_path / "fake.pdf"
    fake.write_bytes(b"PK\x03\x04 not a pdf")  # zip magic posing as .pdf
    async with _client() as client:
        with open(fake, "rb") as handle:
            resp = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                files={"file": ("book.pdf", handle, "application/pdf")},
                data={"grade_number": "12", "book_title": "x", "start_page": "1", "end_page": "1"},
            )
    assert resp.status_code == 422
    assert not (tmp_path / "uploads").exists() or not list((tmp_path / "uploads").iterdir())


@pytest.mark.asyncio
async def test_empty_upload_rejected(phase2_env, tmp_path, monkeypatch):
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    async with _client() as client:
        resp = await client.post(
            "/api/v1/admin/books/upload-and-ingest",
            headers=ADMIN_HEADERS,
            files={"file": ("book.pdf", b"", "application/pdf")},
            data={"grade_number": "12", "book_title": "x", "start_page": "1", "end_page": "1"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_upload_stores_server_generated_name_and_registers_job(phase2_env, tmp_path, monkeypatch):
    """Path traversal + client filename are irrelevant: storage uses uuid names."""
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    pdf = tmp_path / "book.pdf"
    _make_pdf_with_image(pdf, pages=1)
    async with _client() as client:
        with open(pdf, "rb") as handle:
            resp = await client.post(
                "/api/v1/admin/books/upload-and-ingest",
                headers=ADMIN_HEADERS,
                files={"file": ("../../etc/passwd.pdf", handle, "application/pdf")},
                data={"grade_number": "12", "major_code": "math_physics", "book_title": "کتاب امن", "start_page": "1", "end_page": "1"},
            )
        assert resp.status_code == 200, resp.text
        job_id = resp.json()["job_id"]
        async with phase2_env() as session:
            job = await session.get(KbIngestionJob, job_id)
            book = await session.get(Book, resp.json()["book_id"])
    stored_names = [p.name for p in (tmp_path / "uploads").iterdir()]
    assert all(name == Path(book.pdf_file_path).name for name in stored_names)
    assert all("/" not in name and ".." not in name for name in stored_names)
    assert Path(book.pdf_file_path).parent == (tmp_path / "uploads")
    assert job.status == "queued"  # durable registration, worker claims later


@pytest.mark.asyncio
async def test_admin_pdf_over_per_file_cap_returns_clear_413(phase2_env, tmp_path, monkeypatch):
    """PDFs are bounded even though the handler streams accepted files."""
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(admin_api, "MAX_BOOK_UPLOAD_BYTES", 64)
    pdf = tmp_path / "over-limit.pdf"
    _make_pdf_with_image(pdf, pages=1)
    assert pdf.stat().st_size > admin_api.MAX_BOOK_UPLOAD_BYTES

    async with _client() as client:
        resp = await client.post(
            "/api/v1/admin/books/upload-and-ingest",
            headers=ADMIN_HEADERS,
            files={"file": ("over-limit.pdf", pdf.read_bytes(), "application/pdf")},
            data={"grade_number": "12", "major_code": "math_physics", "book_title": "کتاب بزرگ", "start_page": "1", "end_page": "1"},
        )
    assert resp.status_code == 413
    assert resp.json()["detail"] == "file exceeds the maximum allowed size of 64 bytes"
    assert not (tmp_path / "uploads").exists()


@pytest.mark.asyncio
async def test_structured_text_over_per_file_cap_returns_clear_413(phase2_env, tmp_path, monkeypatch):
    """Structured text shares the same per-file cap as PDF uploads."""
    monkeypatch.setattr(admin_api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(admin_api, "MAX_BOOK_UPLOAD_BYTES", 64)
    big_text = b"# fasl\n" + b"0" * (admin_api.MAX_BOOK_UPLOAD_BYTES + 1)
    async with _client() as client:
        resp = await client.post(
            "/api/v1/admin/books/upload-and-ingest",
            headers=ADMIN_HEADERS,
            files={"file": ("big.md", big_text, "text/markdown")},
            data={"grade_number": "12", "major_code": "math_physics", "book_title": "x"},
        )
    assert resp.status_code == 413
    assert resp.json()["detail"] == "file exceeds the maximum allowed size of 64 bytes"
