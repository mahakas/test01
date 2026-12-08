"""Admin textbook upload, ingestion, status, page inspection & preview routes (Phase 1 — T1.3)."""

from __future__ import annotations

import hashlib
import logging

from app.models.curriculum import (
    AcademicYear,
    Book,
    BookCurriculumLink,
    BookPage,
    EducationBranch,
    FieldOfStudy,
    Grade,
    Major,
    PageStatus,
    Subject,
)
from app.services.admin_action_log import log_admin_action
from app.services.book_qa_service import (
    QA_STATUS_PENDING,
    book_qa_summary_fields,
    count_visual_pages_by_book,
    flag_page_for_qa_review,
    record_page_qa_approval,
)
from app.services.document_parser import detect_document_format, parse_structured_document
from app.services.ingestion_checks import detect_visual_or_math_qa_reasons
from app.services.ingestion_service import (
    _export_assets,
    build_export_pages,
    ingest_book_pages,
    model_tag,
    pdf_page_count,
)
from app.services.preview import render_single_preview
from app.services.upload_guard import (
    enforce_file_malware_scan,
    enforce_upload_malware_scan,
    verify_extension,
    verify_pdf,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pathlib import Path
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from starlette.datastructures import UploadFile as StarletteUploadFile
from uuid import uuid4
from app.api import admin as _admin

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(_admin.require_admin)])

async def _run_ingest_background(
    *,
    book_id: int,
    pdf_path: Path,
    grade_number: int,
    major_code: str | None,
    book_title: str,
    start_page: int,
    end_page: int,
    model_primary: str,
    model_escalation: str | None,
    escalate_figures: bool,
    job_id: str | None = None,
) -> None:
    # Phase 2: when a tracked KB job exists, the job runner owns execution,
    # progress counters and book status (see kb_ingestion_service).
    if job_id is not None:
        from app.services import kb_ingestion_service

        await kb_ingestion_service.run_ingestion_job(job_id)
        return
    try:
        await ingest_book_pages(
            pdf_path=pdf_path,
            book_id=book_id,
            grade_number=grade_number,
            major_code=major_code,
            book_title=book_title,
            start_page=start_page,
            end_page=end_page,
            model_primary=model_primary,
            model_escalation=model_escalation,
            escalate_figures=escalate_figures,
            use_db=True,
        )
    except Exception:  # noqa: BLE001
        async with _admin.async_session_factory() as session:
            book = await session.get(Book, book_id)
            if book is not None:
                book.status = "failed"
                await session.commit()


def _branch_wide_applicability_codes(
    *,
    applicable_branch_codes: list[str],
    branch_code: str | None,
    selected_field_codes: list[str],
) -> set[str]:
    """Distinguish an explicit branch-wide grant from a field's parent branch."""
    codes = {code.strip() for code in applicable_branch_codes if code and code.strip()}
    if not selected_field_codes and branch_code and branch_code.strip():
        codes.add(branch_code.strip())
    return codes


def _book_curriculum_scope_rows(
    *,
    grade_number: int,
    is_general_book: bool,
    subject_id: int | None,
    branch_wide_branches: list[EducationBranch],
    selected_fields: list[FieldOfStudy],
) -> list[tuple[int | None, int | None, int | None, str]]:
    """Build exact applicability links without widening field-only editions to a whole branch."""
    rows: list[tuple[int | None, int | None, int | None, str]] = []
    if is_general_book or grade_number < 10:
        rows.append((None, None, subject_id, "general"))
    rows.extend(
        (branch.id, None, subject_id, f"branch:{branch.code}")
        for branch in branch_wide_branches
    )
    rows.extend(
        (field.branch_id, field.id, subject_id, f"field:{field.code}")
        for field in selected_fields
    )
    # Stable scope_code uniqueness makes this idempotent even if inputs repeat.
    unique_rows: dict[str, tuple[int | None, int | None, int | None, str]] = {}
    for row in rows:
        unique_rows[row[3]] = row
    return list(unique_rows.values())


@router.post("/books/upload-and-ingest")
async def upload_and_ingest(
    request: Request,
    file: UploadFile | None = File(None),
    pdf_file: UploadFile | None = File(None),
    grade_number: int = Form(...),
    major_code: str | None = Form(None),
    branch_code: str | None = Form(None),
    field_code: str | None = Form(None),
    subject_code: str | None = Form(None),
    applicable_field_codes: list[str] = Form(default=[]),
    applicable_branch_codes: list[str] = Form(default=[]),
    is_general_book: bool = Form(False),
    academic_year_code: str | None = Form(None),
    edition_label: str | None = Form(None),
    print_year: int | None = Form(None),
    publisher: str | None = Form(None),
    book_title: str = Form(...),
    start_page: int = Form(1),
    end_page: int | None = Form(None),
) -> dict[str, object]:
    upload = file or pdf_file
    if upload is None:
        raise HTTPException(status_code=422, detail="لطفاً یک فایل کتاب انتخاب کنید.")

    # This endpoint accepts exactly one file (under either legacy field name).
    # Inspect all multipart file parts so duplicate/ignored parts cannot evade
    # the per-file policy; the ASGI middleware separately bounds the full body.
    form_data = await request.form()
    file_parts = [value for _, value in form_data.multi_items() if isinstance(value, StarletteUploadFile)]
    if len(file_parts) != 1 or file_parts[0] is not upload:
        raise HTTPException(status_code=422, detail="upload exactly one book file")
    if upload.size is not None and upload.size > _admin.MAX_BOOK_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=_admin._book_upload_limit_detail())

    try:
        doc_format = detect_document_format(upload.filename, upload.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if doc_format == "pdf":
        if end_page is None or start_page < 1 or end_page < start_page:
            raise HTTPException(status_code=422, detail="invalid page range")
    elif start_page < 1 or (end_page is not None and end_page < start_page):
        raise HTTPException(status_code=422, detail="invalid page range")

    async with _admin.async_session_factory() as session:
        grade = await session.scalar(select(Grade).where(Grade.number == grade_number))
        if grade is None:
            raise HTTPException(status_code=404, detail=f"grade {grade_number} not found")

        selected_branch_codes = list(dict.fromkeys(
            [code.strip() for code in [*applicable_branch_codes, branch_code] if code and code.strip()]
        ))
        selected_field_codes = list(dict.fromkeys(
            [code.strip() for code in [*applicable_field_codes, field_code, major_code] if code and code.strip()]
        ))
        # branch_code is a required validation/parent selector for field-specific
        # uploads; it is NOT itself a branch-wide applicability grant. A branch-wide
        # link is created only for explicit applicable_branch_codes, or for a
        # branch-only upload where no fields were selected.
        branch_wide_codes = _branch_wide_applicability_codes(
            applicable_branch_codes=applicable_branch_codes,
            branch_code=branch_code,
            selected_field_codes=selected_field_codes,
        )
        selected_subject = None
        if subject_code:
            selected_subject = await session.scalar(
                select(Subject).where(Subject.code == subject_code, Subject.is_active.is_(True))
            )
            if selected_subject is None:
                raise HTTPException(status_code=404, detail=f"subject '{subject_code}' not found")

        selected_year = None
        if academic_year_code:
            selected_year = await session.scalar(
                select(AcademicYear).where(AcademicYear.code == academic_year_code)
            )
            if selected_year is None:
                selected_year = AcademicYear(
                    code=academic_year_code,
                    title=f"سال تحصیلی {academic_year_code}",
                    is_active=False,
                )
                session.add(selected_year)
                await session.flush()

        selected_branches = []
        if grade.number >= 10:
            if not selected_branch_codes and not selected_field_codes and not is_general_book:
                raise HTTPException(status_code=422, detail="برای کتاب‌های متوسطهٔ دوم باید شاخه یا رشته تعیین شود؛ یا کتاب عمومی را مشخص کنید.")
            for code in selected_branch_codes:
                branch = await session.scalar(
                    select(EducationBranch).where(EducationBranch.code == code, EducationBranch.is_active.is_(True))
                )
                if branch is None or not branch.min_grade <= grade.number <= branch.max_grade:
                    raise HTTPException(status_code=422, detail=f"invalid branch '{code}' for grade {grade.number}")
                selected_branches.append(branch)
        elif selected_branch_codes or selected_field_codes or major_code:
            raise HTTPException(status_code=422, detail="شاخه و رشته فقط برای پایه‌های ۱۰ تا ۱۲ قابل انتخاب است.")

        selected_fields = []
        if selected_field_codes:
            for code in selected_field_codes:
                field = await session.scalar(
                    select(FieldOfStudy).where(FieldOfStudy.code == code, FieldOfStudy.is_active.is_(True))
                )
                if field is None:
                    raise HTTPException(status_code=404, detail=f"field '{code}' not found")
                if selected_branches and all(item.id != field.branch_id for item in selected_branches):
                    raise HTTPException(status_code=422, detail=f"field '{code}' is outside the selected branches")
                selected_fields.append(field)

        if any(item.code == "theoretical" for item in selected_branches) and not selected_fields:
            raise HTTPException(status_code=422, detail="برای شاخهٔ نظری حداقل یک رشته باید مشخص شود.")
        if not selected_branches and selected_fields:
            branch_ids = {item.branch_id for item in selected_fields}
            selected_branches = (
                await session.scalars(select(EducationBranch).where(EducationBranch.id.in_(branch_ids)))
            ).all()
        branch_wide_branches = [
            item for item in selected_branches if item.code in branch_wide_codes
        ]

        # Book.major_id remains a compatibility alias only when the edition applies
        # to exactly one old-style field. Multi-field editions use the link table.
        major_id = None
        if len(selected_fields) == 1:
            legacy_major = await session.scalar(
                select(Major).where(Major.code == selected_fields[0].code)
            )
            if legacy_major is not None:
                major_id = legacy_major.id

        # Enforce one 50 MiB file cap for PDFs and structured documents. PDFs
        # are still streamed to disk rather than buffered whole in RAM, and the
        # streaming counter remains authoritative if parser metadata is absent.
        if doc_format == "pdf":
            assert end_page is not None
            head = await upload.read(min(8, _admin.MAX_BOOK_UPLOAD_BYTES + 1))
            if not head:
                raise HTTPException(status_code=422, detail="uploaded file is empty")
            if len(head) > _admin.MAX_BOOK_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail=_admin._book_upload_limit_detail())
            verify_pdf(head)
        else:
            raw_bytes = await upload.read(_admin.MAX_BOOK_UPLOAD_BYTES + 1)
            if not raw_bytes:
                raise HTTPException(status_code=422, detail="uploaded file is empty")
            if len(raw_bytes) > _admin.MAX_BOOK_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail=_admin._book_upload_limit_detail())
            verify_extension(upload.filename or "", raw_bytes)
            await enforce_upload_malware_scan(
                raw_bytes,
                filename=upload.filename or "book",
                context="admin_book_upload",
                actor_label="admin",
            )
        _admin.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        if doc_format != "pdf":
            # Text/structured uploads still write the parsed bytes to storage.
            dest = _admin.UPLOAD_DIR / f"{uuid4().hex}{'.md' if doc_format == 'markdown' else '.' + doc_format}"

        if doc_format == "pdf":
            dest = _admin.UPLOAD_DIR / f"{uuid4().hex}.pdf"
            checksum_hasher = hashlib.sha256()
            uploaded_bytes = 0
            file_limit_exceeded = False
            with dest.open("wb") as out_file:
                out_file.write(head)
                checksum_hasher.update(head)
                uploaded_bytes += len(head)
                while True:
                    remaining_with_overflow = _admin.MAX_BOOK_UPLOAD_BYTES - uploaded_bytes + 1
                    chunk = await upload.read(min(1024 * 1024, remaining_with_overflow))
                    if not chunk:
                        break
                    if uploaded_bytes + len(chunk) > _admin.MAX_BOOK_UPLOAD_BYTES:
                        file_limit_exceeded = True
                        break
                    checksum_hasher.update(chunk)
                    uploaded_bytes += len(chunk)
                    out_file.write(chunk)

            if file_limit_exceeded:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=_admin._book_upload_limit_detail())

            try:
                await enforce_file_malware_scan(
                    dest,
                    filename=upload.filename or "book.pdf",
                    context="admin_book_pdf_upload",
                    actor_label="admin",
                )
            except HTTPException:
                dest.unlink(missing_ok=True)
                raise

            try:
                page_count = pdf_page_count(dest)
            except Exception as exc:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=422, detail="uploaded file is not a valid PDF") from exc
            if end_page > page_count:
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=422,
                    detail=f"page range ends at {end_page}, but the PDF contains only {page_count} pages",
                )

            checksum = checksum_hasher.hexdigest()
            book = Book(
                title=book_title,
                grade_id=grade.id,
                major_id=major_id,
                academic_year_id=selected_year.id if selected_year else None,
                edition_label=edition_label.strip() if edition_label else None,
                print_year=print_year,
                publisher=publisher.strip() if publisher else None,
                source_checksum=checksum,
                catalog_status=QA_STATUS_PENDING,
                approved_at=None,
                pdf_file_path=str(dest),
                total_pdf_pages=end_page - start_page + 1,
                status="ingesting",
            )
            session.add(book)
            await session.flush()
            book_id = book.id
            linked_subject_id = selected_subject.id if selected_subject is not None else None
            scope_rows = _book_curriculum_scope_rows(
                grade_number=grade.number,
                is_general_book=is_general_book,
                subject_id=linked_subject_id,
                branch_wide_branches=branch_wide_branches,
                selected_fields=selected_fields,
            )
            for linked_branch_id, linked_field_id, link_subject_id, scope_code in scope_rows:
                session.add(
                    BookCurriculumLink(
                        book_id=book_id,
                        branch_id=linked_branch_id,
                        field_of_study_id=linked_field_id,
                        subject_id=link_subject_id,
                        scope_code=scope_code,
                    )
                )

            from app.services import kb_ingestion_service

            # Phase 07 durable registration: the job row is created and the
            # book committed in ONE transaction — an API crash between "book
            # saved" and "job saved" can no longer lose the ingestion. No
            # BackgroundTasks dispatch: the standalone worker claims the job.
            job, _created = await kb_ingestion_service.create_ingestion_job(
                session,
                book_id=book_id,
                start_page=start_page,
                end_page=end_page,
                idempotency_key=f"upload:{checksum}:{start_page}-{end_page}",
                commit=False,
            )
            await session.commit()
            await session.refresh(book)
            await log_admin_action(
                session,
                request,
                action="book.upload",
                target=f"book:{book.id}",
                payload={
                    "job_id": job.id,
                    "filename": Path(upload.filename or "").name,
                    "size_bytes": uploaded_bytes,
                    "start_page": start_page,
                    "end_page": end_page,
                },
            )
            return {
                "book_id": book_id,
                "status": "ingesting",
                "format": "pdf",
                "total_pages": end_page - start_page + 1,
                "job_id": job.id,
            }

        # Structured text/document upload (.md, .json, .html)
        try:
            parsed_pages = parse_structured_document(raw_bytes, fmt=doc_format)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if end_page is not None:
            if end_page > len(parsed_pages):
                raise HTTPException(
                    status_code=422,
                    detail=f"page range ends at {end_page}, but the file contains only {len(parsed_pages)} sections/pages",
                )
            selected_pages = parsed_pages[start_page - 1 : end_page]
        else:
            if start_page > len(parsed_pages):
                raise HTTPException(
                    status_code=422,
                    detail=f"start page {start_page} exceeds {len(parsed_pages)} sections/pages",
                )
            selected_pages = parsed_pages[start_page - 1 :]

        dest.write_bytes(raw_bytes)
        model_label = f"structured-{doc_format}"
        checksum = hashlib.sha256(raw_bytes).hexdigest()
        book = Book(
            title=book_title,
            grade_id=grade.id,
            major_id=major_id,
            academic_year_id=selected_year.id if selected_year else None,
            edition_label=edition_label.strip() if edition_label else None,
            print_year=print_year,
            publisher=publisher.strip() if publisher else None,
            source_checksum=checksum,
            catalog_status=QA_STATUS_PENDING,
            approved_at=None,
            pdf_file_path=str(dest),
            total_pdf_pages=len(selected_pages),
            status="created",
        )
        session.add(book)
        await session.flush()
        book_id = book.id
        linked_subject_id = selected_subject.id if selected_subject is not None else None
        scope_rows = _book_curriculum_scope_rows(
            grade_number=grade.number,
            is_general_book=is_general_book,
            subject_id=linked_subject_id,
            branch_wide_branches=branch_wide_branches,
            selected_fields=selected_fields,
        )
        for linked_branch_id, linked_field_id, link_subject_id, scope_code in scope_rows:
            session.add(
                BookCurriculumLink(
                    book_id=book_id,
                    branch_id=linked_branch_id,
                    field_of_study_id=linked_field_id,
                    subject_id=link_subject_id,
                    scope_code=scope_code,
                )
            )

        require_visual_qa = bool(getattr(_admin.get_settings(), "require_qa_for_visuals", True))
        page_rows: list[BookPage] = []
        status_counts: dict[str, int] = {}
        for seq_idx, parsed in enumerate(selected_pages, start=1):
            page_idx = parsed.page_index if end_page is None and start_page == 1 else seq_idx
            page_warnings = list(parsed.warnings or [])
            if require_visual_qa:
                page_warnings.extend(
                    detect_visual_or_math_qa_reasons(
                        parsed.markdown_content,
                        parsed.visual_elements,
                    )
                )
            page_status = PageStatus.needs_review if page_warnings else PageStatus.done
            status_key = page_status.value
            status_counts[status_key] = status_counts.get(status_key, 0) + 1
            row = BookPage(
                book_id=book_id,
                pdf_page_index=page_idx,
                printed_page_number=parsed.printed_page_number,
                chapter_number=parsed.chapter_number,
                chapter_title=parsed.chapter_title,
                markdown_content=parsed.markdown_content,
                visual_elements=parsed.visual_elements,
                page_image_path="",
                status=page_status,
                warnings=page_warnings,
                extraction_model=model_label,
                edited_by_human=False,
            )
            session.add(row)
            page_rows.append(row)

        await session.flush()
        from app.services.structured_extraction_service import extract_book_structured_artifacts

        artifacts_summary = await extract_book_structured_artifacts(
            session,
            book_id=book_id,
            replace=False,
            attach_pdf_bboxes=False,
            pages_override=page_rows,
        )
        await session.commit()

        try:
            _export_assets(book_id, build_export_pages(page_rows))
        except Exception as exc:  # noqa: BLE001
            logger.warning("structured book asset export failed for %s: %s", book_id, exc)

        return {
            "book_id": book_id,
            "status": "created",
            "catalog_status": QA_STATUS_PENDING,
            "requires_qa": True,
            "format": doc_format,
            "total_pages": len(selected_pages),
            "pages": status_counts,
            "artifacts": {
                "formulas": artifacts_summary["formulas_count"],
                "tables": artifacts_summary["tables_count"],
                "charts": artifacts_summary["charts_count"],
            },
        }


class ImportBookUrlBody(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    book_title: str = Field(min_length=1, max_length=200)
    grade_number: int = Field(ge=1, le=12)
    branch_code: str | None = Field(default=None, max_length=64)
    field_code: str | None = Field(default=None, max_length=64)
    subject_code: str | None = Field(default=None, max_length=64)
    is_general_book: bool = False
    edition_label: str | None = Field(default=None, max_length=120)
    print_year: int | None = Field(default=None, ge=1300, le=2200)
    publisher: str | None = Field(default=None, max_length=160)


@router.post("/books/import-url", status_code=201)
async def import_book_from_url(
    body: ImportBookUrlBody,
    request: Request,
) -> dict[str, object]:
    """Fetch a public document URL with SSRF protection and ingest it into the QA queue."""
    from urllib.parse import urlparse
    from app.services.structured_extraction_service import extract_book_structured_artifacts
    from app.services.url_ingest_guard import UnsafeUrlError, fetch_safe_url_bytes

    try:
        raw_bytes, final_url, content_type = await fetch_safe_url_bytes(body.url)
    except UnsafeUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"خطا در دریافت محتوا از نشانی مقصد: {type(exc).__name__}",
        ) from exc

    url_filename = Path(urlparse(final_url).path).name or None
    try:
        doc_format = detect_document_format(url_filename, content_type)
    except ValueError:
        if content_type in {"", "text/plain"}:
            doc_format = "markdown"
        elif "html" in content_type or raw_bytes.lstrip()[:32].lower().startswith((b"<!doctype", b"<html")):
            doc_format = "html"
        else:
            raise HTTPException(
                status_code=422,
                detail="فرمت محتوای نشانی مقصد پشتیبانی نمی‌شود (HTML، Markdown، JSON، DOCX، PPTX، XLSX یا ZIP).",
            )
    if doc_format == "pdf":
        raise HTTPException(
            status_code=422,
            detail="برای فایل‌های PDF از آپلود مستقیم فایل جهت پردازش صفحه‌به‌صفحه استفاده کنید.",
        )

    await enforce_upload_malware_scan(
        raw_bytes,
        filename=url_filename or f"import.{doc_format}",
        context="admin_book_url_import",
        actor_label="admin",
    )

    try:
        parsed_pages = parse_structured_document(raw_bytes, fmt=doc_format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    async with _admin.async_session_factory() as session:
        grade = await session.scalar(select(Grade).where(Grade.number == body.grade_number))
        if grade is None:
            raise HTTPException(status_code=404, detail=f"grade {body.grade_number} not found")

        selected_subject = None
        if body.subject_code:
            selected_subject = await session.scalar(
                select(Subject).where(Subject.code == body.subject_code, Subject.is_active.is_(True))
            )
            if selected_subject is None:
                raise HTTPException(status_code=404, detail=f"subject '{body.subject_code}' not found")

        selected_fields: list[FieldOfStudy] = []
        selected_branches: list[EducationBranch] = []
        if body.field_code:
            field_row = await session.scalar(
                select(FieldOfStudy).where(FieldOfStudy.code == body.field_code.strip())
            )
            if field_row is None:
                raise HTTPException(status_code=404, detail=f"field '{body.field_code}' not found")
            selected_fields.append(field_row)
        if body.branch_code:
            branch_row = await session.scalar(
                select(EducationBranch).where(EducationBranch.code == body.branch_code.strip())
            )
            if branch_row is None:
                raise HTTPException(status_code=404, detail=f"branch '{body.branch_code}' not found")
            selected_branches.append(branch_row)

        if grade.number >= 10 and not selected_fields and not selected_branches and not body.is_general_book:
            raise HTTPException(
                status_code=422,
                detail="برای پایه‌های ۱۰ تا ۱۲، رشته/شاخه یا عمومی‌بودن کتاب باید مشخص شود.",
            )

        major_id = None
        if len(selected_fields) == 1:
            legacy_major = await session.scalar(
                select(Major).where(Major.code == selected_fields[0].code)
            )
            if legacy_major is not None:
                major_id = legacy_major.id

        _admin.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        ext = ".md" if doc_format == "markdown" else f".{doc_format}"
        dest = _admin.UPLOAD_DIR / f"{uuid4().hex}{ext}"
        dest.write_bytes(raw_bytes)
        checksum = hashlib.sha256(raw_bytes).hexdigest()

        book = Book(
            title=body.book_title.strip(),
            grade_id=grade.id,
            major_id=major_id,
            edition_label=body.edition_label.strip() if body.edition_label else None,
            print_year=body.print_year,
            publisher=body.publisher.strip() if body.publisher else None,
            source_checksum=checksum,
            catalog_status=QA_STATUS_PENDING,
            approved_at=None,
            pdf_file_path=str(dest),
            total_pdf_pages=len(parsed_pages),
            status="created",
        )
        session.add(book)
        await session.flush()

        scope_rows = _book_curriculum_scope_rows(
            grade_number=grade.number,
            is_general_book=body.is_general_book,
            subject_id=selected_subject.id if selected_subject else None,
            branch_wide_branches=selected_branches if not selected_fields else [],
            selected_fields=selected_fields,
        )
        for linked_branch_id, linked_field_id, link_subject_id, scope_code in scope_rows:
            session.add(
                BookCurriculumLink(
                    book_id=book.id,
                    branch_id=linked_branch_id,
                    field_of_study_id=linked_field_id,
                    subject_id=link_subject_id,
                    scope_code=scope_code,
                )
            )

        require_visual_qa = bool(getattr(_admin.get_settings(), "require_qa_for_visuals", True))
        status_counts: dict[str, int] = {}
        url_page_rows: list[BookPage] = []
        for page_idx, parsed in enumerate(parsed_pages, start=1):
            page_warnings = list(parsed.warnings)
            if require_visual_qa:
                page_warnings.extend(
                    detect_visual_or_math_qa_reasons(parsed.markdown_content, parsed.visual_elements)
                )
            p_status = PageStatus.needs_review if page_warnings else PageStatus.done
            status_counts[p_status.value] = status_counts.get(p_status.value, 0) + 1
            row = BookPage(
                book_id=book.id,
                pdf_page_index=page_idx,
                printed_page_number=parsed.printed_page_number,
                chapter_number=parsed.chapter_number,
                chapter_title=parsed.chapter_title,
                markdown_content=parsed.markdown_content,
                visual_elements=parsed.visual_elements,
                page_image_path="",
                status=p_status,
                warnings=page_warnings,
                extraction_model=f"url-{doc_format}",
                edited_by_human=False,
            )
            session.add(row)
            url_page_rows.append(row)

        await session.flush()
        artifacts_summary = await extract_book_structured_artifacts(
            session,
            book_id=book.id,
            replace=False,
            attach_pdf_bboxes=False,
            pages_override=url_page_rows,
        )
        await session.commit()
        await log_admin_action(
            session,
            request,
            action="book.import_url",
            target=f"book:{book.id}",
            payload={
                "source_url": final_url[:300],
                "format": doc_format,
                "pages": len(parsed_pages),
                "size_bytes": len(raw_bytes),
            },
        )
        return {
            "book_id": book.id,
            "status": "created",
            "catalog_status": QA_STATUS_PENDING,
            "requires_qa": True,
            "format": doc_format,
            "source_url": final_url,
            "total_pages": len(parsed_pages),
            "pages": status_counts,
            "artifacts": {
                "formulas": artifacts_summary["formulas_count"],
                "tables": artifacts_summary["tables_count"],
                "charts": artifacts_summary["charts_count"],
            },
        }


@router.get("/books")
async def list_admin_books() -> list[dict[str, object]]:
    async with _admin.async_session_factory() as session:
        rows = (
            await session.execute(
                select(Book, Grade.number, Major.code)
                .join(Grade, Book.grade_id == Grade.id)
                .outerjoin(Major, Book.major_id == Major.id)
                .order_by(Book.id.desc())
            )
        ).all()
        page_rows = (
            await session.execute(
                select(BookPage.book_id, BookPage.status, func.count()).group_by(
                    BookPage.book_id, BookPage.status
                )
            )
        ).all()
        counts_by_book: dict[int, dict[str, int]] = {}
        for book_id, status, count in page_rows:
            key = status.value if hasattr(status, "value") else str(status)
            counts_by_book.setdefault(book_id, {})[key] = count
        return [
            {
                "id": book.id,
                "title": book.title,
                "grade_id": book.grade_id,
                "grade_number": grade_number,
                "major_id": book.major_id,
                "major_code": major_code,
                "academic_year_id": book.academic_year_id,
                "edition_label": book.edition_label,
                "print_year": book.print_year,
                "publisher": book.publisher,
                "source_checksum": book.source_checksum,
                "total_pdf_pages": book.total_pdf_pages,
                "status": book.status.value if hasattr(book.status, "value") else book.status,
                "pages": counts_by_book.get(book.id, {}),
                **book_qa_summary_fields(book, counts_by_book.get(book.id, {})),
            }
            for book, grade_number, major_code in rows
        ]


@router.get("/books/{book_id}/status")
async def book_status(book_id: int) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="book not found")
        rows = (
            await session.execute(
                select(BookPage.status, func.count())
                .where(BookPage.book_id == book_id)
                .group_by(BookPage.status)
            )
        ).all()
        counts = {status.value if hasattr(status, "value") else str(status): count for status, count in rows}
        visual_counts = await count_visual_pages_by_book(session, [book_id])
        return {
            "id": book.id,
            "title": book.title,
            "grade_id": book.grade_id,
            "major_id": book.major_id,
            "academic_year_id": book.academic_year_id,
            "edition_label": book.edition_label,
            "print_year": book.print_year,
            "publisher": book.publisher,
            "source_checksum": book.source_checksum,
            "total_pdf_pages": book.total_pdf_pages,
            "status": book.status.value if hasattr(book.status, "value") else book.status,
            "pages": counts,
            **book_qa_summary_fields(
                book,
                counts,
                visual_pages_count=visual_counts.get(book_id, 0),
            ),
        }


@router.get("/books/{book_id}/pages")
async def list_book_pages(book_id: int) -> list[dict[str, object]]:
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="book not found")
        rows = (
            await session.scalars(
                select(BookPage)
                .where(BookPage.book_id == book_id)
                .order_by(BookPage.pdf_page_index)
            )
        ).all()
        return [
            {
                "pdf_page_index": row.pdf_page_index,
                "printed_page_number": row.printed_page_number,
                "chapter_number": row.chapter_number,
                "chapter_title": row.chapter_title,
                "status": row.status.value if hasattr(row.status, "value") else row.status,
                "warnings": row.warnings or [],
                "markdown_content": row.markdown_content or "",
                "original_markdown_content": getattr(row, "original_markdown_content", None),
                "visual_elements": row.visual_elements or [],
                "extraction_model": row.extraction_model,
                "edited_by_human": bool(row.edited_by_human),
                "error_message": row.error_message,
                "image_url": (
                    # Only advertise the image endpoint when the extracted file really
                    # exists on disk — a stale DB path would otherwise produce a 404
                    # fetch and a broken preview slot (missing-file seeds, moved data).
                    f"/api/v1/admin/books/{book_id}/pages/{row.pdf_page_index}/image"
                    if row.page_image_path and Path(row.page_image_path).is_file()
                    else None
                ),
            }
            for row in rows
        ]


@router.get("/books/{book_id}/pages/{idx}/image")
async def get_page_image(book_id: int, idx: int) -> FileResponse:
    async with _admin.async_session_factory() as session:
        page = await session.scalar(
            select(BookPage).where(BookPage.book_id == book_id, BookPage.pdf_page_index == idx)
        )
        if page is None or not page.page_image_path:
            raise HTTPException(status_code=404, detail="page image not found")
        image_path = Path(page.page_image_path)
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="page image file missing")
    return FileResponse(image_path, media_type="image/png")


class PageFixBody(BaseModel):
    markdown_content: str | None = None
    printed_page_number: int | None = None
    chapter_number: int | None = None
    chapter_title: str | None = None


@router.put("/books/{book_id}/pages/{idx}")
async def fix_page(book_id: int, idx: int, request: Request, body: PageFixBody) -> dict[str, object]:
    async with _admin.async_session_factory() as session:
        book = await session.get(Book, book_id)
        page = await session.scalar(
            select(BookPage).where(BookPage.book_id == book_id, BookPage.pdf_page_index == idx)
        )
        if book is None or page is None:
            raise HTTPException(status_code=404, detail="page not found")

        prev_page_status = page.status.value if hasattr(page.status, "value") else str(page.status)
        fields = body.model_fields_set
        if "markdown_content" in fields and body.markdown_content is not None:
            if getattr(page, "original_markdown_content", None) is None:
                page.original_markdown_content = page.markdown_content or ""
            page.markdown_content = body.markdown_content
        if "printed_page_number" in fields:
            page.printed_page_number = body.printed_page_number
        if "chapter_number" in fields:
            page.chapter_number = body.chapter_number
        if "chapter_title" in fields:
            page.chapter_title = body.chapter_title

        page.status = "done"
        page.edited_by_human = True
        page.error_message = None
        page.warnings = []
        await session.flush()
        await record_page_qa_approval(
            session,
            request,
            book=book,
            pdf_page_index=idx,
            previous_page_status=prev_page_status,
        )

        rows = list(
            (
                await session.scalars(
                    select(BookPage)
                    .where(BookPage.book_id == book_id)
                    .order_by(BookPage.pdf_page_index)
                )
            ).all()
        )
        if rows:
            _export_assets(book_id, build_export_pages(rows))
        return {
            "book_id": book_id,
            "pdf_page_index": idx,
            "status": "done",
            "edited_by_human": True,
            "original_markdown_content": getattr(page, "original_markdown_content", None),
        }


class PageFlagBody(BaseModel):
    reason: str | None = None
    unpublish_if_ready: bool = False


@router.post("/books/{book_id}/pages/{idx}/flag")
async def flag_book_page(
    book_id: int,
    idx: int,
    request: Request,
    body: PageFlagBody,
) -> dict[str, object]:
    """Return an extracted/approved page to `needs_review` for human QA follow-up."""
    async with _admin.async_session_factory() as session:
        return await flag_page_for_qa_review(
            session,
            request,
            book_id=book_id,
            pdf_page_index=idx,
            reason=body.reason,
            unpublish_if_ready=body.unpublish_if_ready,
        )


PREVIEW_STATUSES = ("all", "done", "failed", "needs_review", "pending")


@router.get("/books/{book_id}/preview", response_class=HTMLResponse)
async def book_preview(
    book_id: int,
    status: str | None = Query(None),
    page_from: int | None = Query(None, ge=1),
    page_to: int | None = Query(None, ge=1),
) -> str:
    if status is not None and status not in PREVIEW_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"invalid status filter; allowed: {', '.join(PREVIEW_STATUSES)}",
        )
    if page_from is not None and page_to is not None and page_to < page_from:
        raise HTTPException(status_code=422, detail="invalid page range")

    async with _admin.async_session_factory() as session:
        query = select(BookPage).where(BookPage.book_id == book_id)
        if status and status != "all":
            query = query.where(BookPage.status == status)
        if page_from is not None:
            query = query.where(BookPage.pdf_page_index >= page_from)
        if page_to is not None:
            query = query.where(BookPage.pdf_page_index <= page_to)
        rows = (await session.scalars(query.order_by(BookPage.pdf_page_index))).all()
        if not rows:
            raise HTTPException(status_code=404, detail="no pages match the filter")

        model_name = rows[0].extraction_model or "model"
        tag = model_tag(model_name)
        pages = []
        for row in rows:
            pages.append(
                {
                    "pdf_page_index": row.pdf_page_index,
                    "image_path": row.page_image_path,
                    "printed_page_number": row.printed_page_number,
                    "chapter_number": row.chapter_number,
                    "chapter_title": row.chapter_title,
                    "status": row.status.value if hasattr(row.status, "value") else row.status,
                    "warnings": row.warnings,
                    "markdown": row.markdown_content,
                    "visual_elements": row.visual_elements,
                    "model": row.extraction_model,
                    "edited_by_human": bool(row.edited_by_human),
                }
            )
        out_path = _admin.STORAGE_DIR / "books" / str(book_id) / f"preview_{tag}.html"
    rendered = render_single_preview(book_id, tag, pages, out_path)
    return rendered.read_text(encoding="utf-8")

