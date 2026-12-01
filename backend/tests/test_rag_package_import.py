from __future__ import annotations

import hashlib
import json
import zipfile

import pymupdf
import pytest

from app.services.rag_package_import import PackageValidationError, validate_package


ROOT = "Darsyar_Physics3_RAG_Package/"


def _minimal_package(path, *, corrupt_chunk_text: bool = False, unsafe_path: bool = False) -> None:
    pdf = pymupdf.open()
    pdf.new_page()
    pdf_bytes = pdf.tobytes()
    pdf.close()
    document_id = "test-physics-1405"
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    document = {
        "document_id": document_id,
        "title": "Physics textbook test",
        "document_code": "TEST",
        "grade": 12,
        "field": "math_physics",
        "subject": "Physics",
        "publisher": "Test publisher",
        "edition": "Test edition",
        "pdf_sha256": digest,
        "pdf_pages": 1,
    }
    manifest = {
        "document_id": document_id,
        "source_file": "original/source.pdf",
        "pages": 1,
        "chunks": 1,
        "page_images": 1,
        "embedded_images_unique": 0,
        "formula_candidate_pages": 0,
        "table_candidate_pages": 0,
        "chart_candidate_pages": 0,
        "figure_candidate_pages": 0,
    }
    page = {
        "document_id": document_id,
        "pdf_page": 1,
        "printed_page": 1,
        "chapter_number": 1,
        "chapter_title": "Chapter 1",
        "text_raw": "abc",
        "text_normalized": "abc",
        "embedded_images": [],
        "page_image": "page_images/page_001.jpg",
        "review_status": "needs_visual_qa",
    }
    chunk = {
        "chunk_id": "chunk-001",
        "document_id": document_id,
        "content": "wrong" if corrupt_chunk_text else "abc",
        "pdf_page": 1,
        "metadata": {"grade": 12, "pdf_page": 1},
    }
    embedding_input = {
        "id": "chunk-001",
        "text": "abc",
        "metadata": {"grade": 12, "pdf_page": 1},
    }
    quality = {
        "pages_total": 1,
        "total_extracted_characters": 3,
        "chunks_total": 1,
        "candidate_formula_pages": 0,
        "candidate_table_pages": 0,
        "candidate_chart_pages": 0,
        "candidate_figure_pages": 0,
    }
    entries = {
        ROOT + "README_FA.md": "test package",
        ROOT + "metadata/manifest.json": json.dumps(manifest),
        ROOT + "rag/ingestion_guide.md": "test guide",
        ROOT + "quality/quality_report.json": json.dumps(quality),
        ROOT + "quality/review_required.csv": "type,pdf_page,status\n",
        ROOT + "sql/schema_pgvector.sql": "-- test",
        ROOT + "embeddings/embedding_config.json": json.dumps({"embedding_status": "not_generated"}),
        ROOT + "embeddings/embedding_input.jsonl": json.dumps(embedding_input),
        ROOT + "extracted/document.json": json.dumps(document),
        ROOT + "extracted/pages.jsonl": json.dumps(page),
        ROOT + "extracted/chunks.jsonl": json.dumps(chunk),
        ROOT + "extracted/full_text.txt": "abc",
        ROOT + "extracted/formulas.json": "[]",
        ROOT + "extracted/tables.json": "[]",
        ROOT + "extracted/charts.json": "[]",
        ROOT + "extracted/figures.json": "[]",
        ROOT + "extracted/embedded_image_index.json": "[]",
        ROOT + "original/source.pdf": pdf_bytes,
        ROOT + "extracted/page_images/page_001.jpg": b"test image bytes",
    }
    if unsafe_path:
        entries[ROOT + "../../outside.txt"] = "unsafe"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            if isinstance(value, str):
                value = value.encode("utf-8")
            archive.writestr(name, value)


def test_validate_package_checks_pdf_and_counts(tmp_path):
    archive_path = tmp_path / "physics.zip"
    _minimal_package(archive_path)

    result = validate_package(archive_path)

    assert result.summary["pdf_pages"] == 1
    assert result.summary["chunks"] == 1
    assert result.summary["embedding_status"] == "not_generated"
    assert result.summary["page_review_statuses"] == {"needs_visual_qa": 1}
    assert any("No embeddings" in warning for warning in result.summary["warnings"])


def test_validate_package_rejects_chunk_embedding_text_mismatch(tmp_path):
    archive_path = tmp_path / "mismatch.zip"
    _minimal_package(archive_path, corrupt_chunk_text=True)

    with pytest.raises(PackageValidationError, match="Embedding text differs"):
        validate_package(archive_path)


def test_validate_package_rejects_unsafe_paths(tmp_path):
    archive_path = tmp_path / "unsafe.zip"
    _minimal_package(archive_path, unsafe_path=True)

    with pytest.raises(PackageValidationError, match="Unsafe archive path"):
        validate_package(archive_path)
