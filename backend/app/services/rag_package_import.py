"""Validate and import pre-extracted textbook RAG packages into Darsyar.

The importer deliberately does not generate embeddings or mark package text as
approved. Imported pages remain ``needs_review`` and the book remains
``created`` until a human reviews the OCR and promotes the pages through the
normal admin workflow.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import pymupdf

PACKAGE_ROOT = "Darsyar_Physics3_RAG_Package"
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 10_000


class PackageValidationError(ValueError):
    """Raised when a package is malformed, unsafe, or internally inconsistent."""


@dataclass(frozen=True)
class ValidatedPackage:
    archive_path: Path
    prefix: str
    manifest: dict[str, Any]
    document: dict[str, Any]
    pages: list[dict[str, Any]]
    chunks: list[dict[str, Any]]
    embedding_inputs: list[dict[str, Any]]
    quality_report: dict[str, Any]
    review_rows: list[dict[str, str]]
    pdf_sha256: str
    summary: dict[str, Any]


def _json_from_zip(archive: zipfile.ZipFile, member: str) -> Any:
    try:
        return json.loads(archive.read(member).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackageValidationError(f"Invalid or missing JSON file: {member}") from exc


def _jsonl_from_zip(archive: zipfile.ZipFile, member: str) -> list[dict[str, Any]]:
    try:
        text = archive.read(member).decode("utf-8")
    except (KeyError, UnicodeDecodeError) as exc:
        raise PackageValidationError(f"Invalid or missing JSONL file: {member}") from exc
    result: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PackageValidationError(f"Invalid JSON at {member}:{line_number}") from exc
        if not isinstance(value, dict):
            raise PackageValidationError(f"Expected a JSON object at {member}:{line_number}")
        result.append(value)
    return result


def _safe_inventory(archive: zipfile.ZipFile) -> set[str]:
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_MEMBERS:
        raise PackageValidationError("Archive contains too many files")
    if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
        raise PackageValidationError("Archive expands beyond the allowed size")

    names: set[str] = set()
    for info in infos:
        name = info.filename
        path = PurePosixPath(name)
        if (
            not name
            or "\\" in name
            or path.is_absolute()
            or any(part in {"..", ""} for part in path.parts)
        ):
            raise PackageValidationError(f"Unsafe archive path: {name!r}")
        if name in names:
            raise PackageValidationError(f"Duplicate archive path: {name}")
        names.add(name)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise PackageValidationError(f"Symbolic links are not accepted: {name}")
        if info.flag_bits & 0x1:
            raise PackageValidationError(f"Encrypted archive member is not accepted: {name}")
    return names


def validate_package(archive_path: str | Path) -> ValidatedPackage:
    """Validate package structure, content references, hashes, and PDF page count.

    This is read-only: the archive is never extracted and no database or AI
    provider is contacted.
    """
    path = Path(archive_path).expanduser().resolve()
    if not path.is_file():
        raise PackageValidationError(f"Package archive does not exist: {path}")

    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackageValidationError("File is not a readable ZIP archive") from exc

    with archive:
        names = _safe_inventory(archive)
        prefix = f"{PACKAGE_ROOT}/"
        if not any(name.startswith(prefix) for name in names):
            raise PackageValidationError(f"Expected a {PACKAGE_ROOT}/ directory in the archive")

        required = [
            "README_FA.md",
            "metadata/manifest.json",
            "rag/ingestion_guide.md",
            "quality/quality_report.json",
            "quality/review_required.csv",
            "sql/schema_pgvector.sql",
            "embeddings/embedding_config.json",
            "embeddings/embedding_input.jsonl",
            "extracted/document.json",
            "extracted/pages.jsonl",
            "extracted/chunks.jsonl",
            "extracted/full_text.txt",
            "extracted/formulas.json",
            "extracted/tables.json",
            "extracted/charts.json",
            "extracted/figures.json",
            "extracted/embedded_image_index.json",
            "original/source.pdf",
        ]
        missing = [prefix + member for member in required if prefix + member not in names]
        if missing:
            raise PackageValidationError("Missing required files: " + ", ".join(missing))

        manifest = _json_from_zip(archive, prefix + "metadata/manifest.json")
        document = _json_from_zip(archive, prefix + "extracted/document.json")
        quality = _json_from_zip(archive, prefix + "quality/quality_report.json")
        embedding_config = _json_from_zip(archive, prefix + "embeddings/embedding_config.json")
        pages = _jsonl_from_zip(archive, prefix + "extracted/pages.jsonl")
        chunks = _jsonl_from_zip(archive, prefix + "extracted/chunks.jsonl")
        embedding_inputs = _jsonl_from_zip(archive, prefix + "embeddings/embedding_input.jsonl")

        candidate_lists: dict[str, list[Any]] = {}
        for kind in ("formulas", "tables", "charts", "figures", "embedded_image_index"):
            value = _json_from_zip(archive, prefix + f"extracted/{kind}.json")
            if not isinstance(value, list):
                raise PackageValidationError(f"Expected a JSON list in extracted/{kind}.json")
            candidate_lists[kind] = value

        try:
            review_rows = list(
                csv.DictReader(
                    io.StringIO(
                        archive.read(prefix + "quality/review_required.csv").decode("utf-8-sig")
                    )
                )
            )
        except (KeyError, UnicodeDecodeError, csv.Error) as exc:
            raise PackageValidationError("Invalid quality/review_required.csv") from exc

        pdf_member = prefix + str(manifest.get("source_file") or "original/source.pdf")
        if pdf_member != prefix + "original/source.pdf" or pdf_member not in names:
            raise PackageValidationError("Manifest source_file must point to original/source.pdf")
        pdf_bytes = archive.read(pdf_member)
        pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        expected_sha = str(document.get("pdf_sha256") or "").lower()
        if not expected_sha or pdf_sha256 != expected_sha:
            raise PackageValidationError("PDF SHA-256 does not match extracted/document.json")
        try:
            pdf = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            actual_page_count = pdf.page_count
            pdf.close()
        except Exception as exc:  # noqa: BLE001
            raise PackageValidationError("Source PDF cannot be opened") from exc

        expected_pages = int(manifest.get("pages") or 0)
        if expected_pages != actual_page_count or expected_pages != len(pages):
            raise PackageValidationError(
                f"Page count mismatch: PDF={actual_page_count}, manifest={expected_pages}, JSONL={len(pages)}"
            )
        if int(document.get("pdf_pages") or 0) != actual_page_count:
            raise PackageValidationError("document.json PDF page count does not match the PDF")
        if int(manifest.get("chunks") or 0) != len(chunks):
            raise PackageValidationError("manifest chunk count does not match chunks.jsonl")
        if int(quality.get("chunks_total") or 0) != len(chunks):
            raise PackageValidationError("quality report chunk count does not match chunks.jsonl")

        expected_pages_set = set(range(1, actual_page_count + 1))
        page_numbers = [item.get("pdf_page") for item in pages]
        if set(page_numbers) != expected_pages_set or len(page_numbers) != len(set(page_numbers)):
            raise PackageValidationError("pages.jsonl must contain each PDF page exactly once")
        document_id = document.get("document_id")
        if not document_id or manifest.get("document_id") != document_id:
            raise PackageValidationError("Manifest and document identifiers do not match")

        page_image_members = {
            name
            for name in names
            if name.startswith(prefix + "extracted/page_images/") and not name.endswith("/")
        }
        embedded_image_members = {
            name
            for name in names
            if name.startswith(prefix + "extracted/embedded_images/") and not name.endswith("/")
        }
        if len(page_image_members) != int(manifest.get("page_images") or 0):
            raise PackageValidationError("Page-image file count does not match manifest")
        if len(embedded_image_members) != int(manifest.get("embedded_images_unique") or 0):
            raise PackageValidationError("Embedded-image file count does not match manifest")
        for page in pages:
            if page.get("document_id") != document_id:
                raise PackageValidationError("A page has the wrong document_id")
            if not isinstance(page.get("text_normalized"), str) or not page["text_normalized"].strip():
                raise PackageValidationError(f"Page {page.get('pdf_page')} has no normalized text")
            page_image = page.get("page_image")
            if not page_image or prefix + "extracted/" + page_image not in page_image_members:
                raise PackageValidationError(f"Missing page image for PDF page {page.get('pdf_page')}")
            for image_name in page.get("embedded_images") or []:
                if prefix + "extracted/embedded_images/" + image_name not in embedded_image_members:
                    raise PackageValidationError(f"Missing embedded image {image_name}")

        chunk_ids = [item.get("chunk_id") for item in chunks]
        input_ids = [item.get("id") for item in embedding_inputs]
        if any(not value for value in chunk_ids) or len(chunk_ids) != len(set(chunk_ids)):
            raise PackageValidationError("chunks.jsonl must have unique non-empty chunk_id values")
        if any(not value for value in input_ids) or len(input_ids) != len(set(input_ids)):
            raise PackageValidationError("embedding_input.jsonl must have unique non-empty id values")
        chunk_by_id = {item["chunk_id"]: item for item in chunks}
        input_by_id = {item["id"]: item for item in embedding_inputs}
        if set(chunk_by_id) != set(input_by_id):
            raise PackageValidationError("Chunk IDs and embedding_input IDs do not match")
        for chunk_id, chunk in chunk_by_id.items():
            embedding_input = input_by_id[chunk_id]
            if embedding_input.get("text") != chunk.get("content"):
                raise PackageValidationError(f"Embedding text differs from chunk content: {chunk_id}")
            if chunk.get("document_id") != document_id:
                raise PackageValidationError(f"Chunk references another document: {chunk_id}")
            if chunk.get("pdf_page") not in expected_pages_set:
                raise PackageValidationError(f"Chunk has an invalid PDF page: {chunk_id}")
            for key, value in (chunk.get("metadata") or {}).items():
                if key in (embedding_input.get("metadata") or {}) and embedding_input["metadata"][key] != value:
                    raise PackageValidationError(f"Embedding metadata mismatch for {chunk_id}: {key}")

        image_index = candidate_lists["embedded_image_index"]
        indexed_files: set[str] = set()
        tiny_image_files: set[str] = set()
        for item in image_index:
            relative = item.get("file")
            if not relative or prefix + "extracted/" + relative not in names:
                raise PackageValidationError("Embedded-image index references a missing file")
            indexed_files.add(prefix + "extracted/" + relative)
            image_bytes = archive.read(prefix + "extracted/" + relative)
            if hashlib.sha256(image_bytes).hexdigest() != item.get("sha256"):
                raise PackageValidationError(f"Embedded image checksum mismatch: {relative}")
            if len(image_bytes) <= 104:
                tiny_image_files.add(relative)
        if indexed_files != embedded_image_members:
            raise PackageValidationError("Embedded-image index does not cover the packaged images")
        tiny_image_count = len(tiny_image_files)

        candidate_count_fields = {
            "formulas": "formula_candidate_pages",
            "tables": "table_candidate_pages",
            "charts": "chart_candidate_pages",
            "figures": "figure_candidate_pages",
        }
        for name, report_field in candidate_count_fields.items():
            if len(candidate_lists[name]) != int(manifest.get(report_field) or 0):
                raise PackageValidationError(f"{name}.json count does not match manifest")
            if len(candidate_lists[name]) != int(quality.get("candidate_" + name.rstrip("s") + "_pages") or 0):
                # The quality report uses candidate_formula_pages, candidate_table_pages,
                # candidate_chart_pages, and candidate_figure_pages.
                raise PackageValidationError(f"{name}.json count does not match quality report")

        review_counts = dict(Counter(row.get("type", "unknown") for row in review_rows))
        page_review_statuses = dict(Counter(page.get("review_status", "unknown") for page in pages))
        normalized_chars = sum(len(page["text_normalized"]) for page in pages)
        chunk_chars = sum(len(str(chunk.get("content") or "")) for chunk in chunks)
        full_text_chars = len(archive.read(prefix + "extracted/full_text.txt").decode("utf-8"))
        if normalized_chars != int(quality.get("total_extracted_characters") or -1):
            raise PackageValidationError("Normalized page text count does not match quality report")
        config_status = embedding_config.get("embedding_status")
        if config_status not in {"not_generated", "pending"}:
            raise PackageValidationError(f"Unexpected package embedding status: {config_status}")

        warnings: list[str] = []
        if page_review_statuses.get("needs_visual_qa", 0) == actual_page_count:
            warnings.append("All pages are marked needs_visual_qa; none is approved for student-facing retrieval.")
        if review_counts:
            warnings.append("Formula/table/chart/figure records are candidates, not verified structured content.")
        if chunk_chars != normalized_chars:
            warnings.append(
                f"Chunk content covers {chunk_chars:,} characters while normalized page text has {normalized_chars:,}; "
                "the importer therefore uses page-level normalized text, not the supplied chunks."
            )
        if full_text_chars != normalized_chars:
            warnings.append(
                f"full_text.txt has {full_text_chars:,} characters while normalized page text has {normalized_chars:,}; "
                "the full-text file includes per-page headers/separators."
            )
        if tiny_image_count:
            warnings.append(
                f"{tiny_image_count} unique indexed image files are 104 bytes or less; "
                "inspect these before relying on them."
            )
        if config_status == "not_generated":
            warnings.append("No embeddings are present; indexing must use the model configured in Darsyar.")

        summary = {
            "archive": str(path),
            "document_id": document_id,
            "title": document.get("title"),
            "document_code": document.get("document_code"),
            "edition": document.get("edition"),
            "grade": document.get("grade"),
            "field": document.get("field"),
            "pdf_pages": actual_page_count,
            "page_images": len(page_image_members),
            "embedded_image_files": len(embedded_image_members),
            "embedded_image_index_rows": len(image_index),
            "chunks": len(chunks),
            "chunk_ids_match_embedding_inputs": True,
            "normalized_page_characters": normalized_chars,
            "chunk_characters": chunk_chars,
            "full_text_characters": full_text_chars,
            "candidate_counts": {
                "formulas": len(candidate_lists["formulas"]),
                "tables": len(candidate_lists["tables"]),
                "charts": len(candidate_lists["charts"]),
                "figures": len(candidate_lists["figures"]),
            },
            "review_required_rows": len(review_rows),
            "page_review_statuses": page_review_statuses,
            "embedding_status": config_status,
            "pdf_sha256": pdf_sha256,
            "warnings": warnings,
        }

        return ValidatedPackage(
            archive_path=path,
            prefix=prefix,
            manifest=manifest,
            document=document,
            pages=pages,
            chunks=chunks,
            embedding_inputs=embedding_inputs,
            quality_report=quality,
            review_rows=review_rows,
            pdf_sha256=pdf_sha256,
            summary=summary,
        )


def _atomic_copy_zip_member(
    archive: zipfile.ZipFile, member: str, target: Path
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as destination, archive.open(member) as source:
            shutil.copyfileobj(source, destination)
            destination.flush()
            os.fsync(destination.fileno())
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, target)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _atomic_copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as destination, source.open("rb") as src:
            shutil.copyfileobj(src, destination)
            destination.flush()
            os.fsync(destination.fileno())
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, target)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


async def import_into_book(
    package: ValidatedPackage,
    *,
    book_id: int,
    overwrite_human: bool = False,
    allow_title_mismatch: bool = False,
) -> dict[str, Any]:
    """Import validated text/images into an existing Book, without embedding.

    The book is intentionally set to ``created`` and every imported page to
    ``needs_review``. Human-reviewed page rows are protected unless the caller
    explicitly opts in to overwriting them.
    """
    from sqlalchemy import select

    from app.db.session import async_session_factory
    from app.models.curriculum import Book, BookPage, BookStatus, Grade, Major, PageStatus
    from app.services.ingestion_service import STORAGE_DIR

    document = package.document
    root = STORAGE_DIR / "books" / str(book_id)
    source_suffix = package.pdf_sha256[:12]
    document_id = str(document["document_id"])
    safe_document_id = "".join(ch for ch in document_id if ch.isalnum() or ch in "-_")
    if safe_document_id != document_id or not safe_document_id:
        raise PackageValidationError("document_id contains unsupported path characters")
    source_pdf_path = root / "sources" / f"{safe_document_id}-{source_suffix}.pdf"
    package_zip_path = root / "rag_packages" / f"{safe_document_id}-{source_suffix}.zip"
    page_image_dir = root / "package_pages" / f"{safe_document_id}-{source_suffix}"

    async with async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise PackageValidationError(f"Book {book_id} does not exist; create the curriculum book first")
        grade = await session.get(Grade, book.grade_id)
        if grade is None or grade.number != int(document.get("grade") or -1):
            raise PackageValidationError("Target book grade does not match the package")
        if not allow_title_mismatch and book.title.strip() != str(document.get("title") or "").strip():
            raise PackageValidationError(
                "Target book title does not exactly match package metadata; use --allow-title-mismatch only after confirming the edition"
            )
        if book.major_id is not None:
            major = await session.get(Major, book.major_id)
            if major is not None and major.code != "math_physics":
                raise PackageValidationError("Target book is not assigned to the mathematics-and-physics field")
        existing_pages = list(
            (
                await session.scalars(
                    select(BookPage).where(BookPage.book_id == book_id)
                )
            ).all()
        )
        if not overwrite_human and any(page.edited_by_human for page in existing_pages):
            raise PackageValidationError(
                "Target book contains human-edited pages; use --overwrite-human only if replacing them is intended"
            )

    with zipfile.ZipFile(package.archive_path) as archive:
        pdf_member = package.prefix + "original/source.pdf"
        if not source_pdf_path.exists():
            _atomic_copy_zip_member(archive, pdf_member, source_pdf_path)
        if not package_zip_path.exists():
            _atomic_copy_file(package.archive_path, package_zip_path)
        page_paths: dict[int, Path] = {}
        for page in package.pages:
            page_number = int(page["pdf_page"])
            image_member = package.prefix + "extracted/" + str(page["page_image"])
            target = page_image_dir / f"page_{page_number:03d}.jpg"
            if not target.exists():
                _atomic_copy_zip_member(archive, image_member, target)
            page_paths[page_number] = target

    async with async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise PackageValidationError(f"Book {book_id} disappeared during import")
        existing_pages = list(
            (
                await session.scalars(
                    select(BookPage).where(BookPage.book_id == book_id)
                )
            ).all()
        )
        if not overwrite_human and any(page.edited_by_human for page in existing_pages):
            raise PackageValidationError("A page was human-edited while the import was being prepared")
        by_index = {page.pdf_page_index: page for page in existing_pages}
        stale_page_count = 0
        for page_data in package.pages:
            page_index = int(page_data["pdf_page"])
            content = page_data["text_normalized"]
            page = by_index.get(page_index)
            if page is None:
                page = BookPage(book_id=book_id, pdf_page_index=page_index)
                session.add(page)
            page.printed_page_number = page_data.get("printed_page")
            page.chapter_number = page_data.get("chapter_number")
            page.chapter_title = page_data.get("chapter_title")
            page.markdown_content = content
            page.original_markdown_content = content
            page.visual_elements = []
            page.page_image_path = str(page_paths[page_index].resolve())
            page.status = PageStatus.needs_review
            page.error_message = None
            page.extraction_model = "PyMuPDF package import; semantic QA pending"
            page.prompt_tokens = None
            page.completion_tokens = None
            page.warnings = [
                "Machine-extracted package text; right-to-left reading order may be imperfect.",
                "Formula, table, chart, and figure candidates are not verified; human visual review is required.",
            ]
            page.edited_by_human = False
        for page in existing_pages:
            if page.pdf_page_index > len(package.pages):
                page.markdown_content = ""
                page.visual_elements = []
                page.status = PageStatus.pending
                page.error_message = "Page is outside the imported PDF page range."
                page.warnings = ["Removed from the active edition during package replacement."]
                stale_page_count += 1

        book.pdf_file_path = str(source_pdf_path.resolve())
        book.total_pdf_pages = len(package.pages)
        book.status = BookStatus.created
        book.edition_label = str(document.get("edition") or book.edition_label or "") or None
        book.print_year = 1405
        book.publisher = str(document.get("publisher") or book.publisher or "") or None
        book.source_checksum = package.pdf_sha256
        await session.commit()

    return {
        "book_id": book_id,
        "document_id": document_id,
        "imported_pages": len(package.pages),
        "pages_needing_review": len(package.pages),
        "stale_pages_disabled": stale_page_count,
        "book_status": "created",
        "embeddings_generated": 0,
        "page_images_directory": str(page_image_dir.resolve()),
        "source_pdf": str(source_pdf_path.resolve()),
        "package_archive": str(package_zip_path.resolve()),
    }
