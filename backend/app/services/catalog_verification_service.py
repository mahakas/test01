"""Official Iranian education-catalog verification, audit, import & student selector service.

Implements Phase 13 (`T13.1`–`T13.3`):
- `T13.1`: Safe `source_url` / `official_url` validation & official domain provenance.
- `T13.2`: Per-year `national_code` uniqueness enforcement, readiness summary,
  duplicate detector, and exportable JSON/CSV verification templates.
- `T13.3`: Transactional `catalog/import` pipeline (JSON & CSV, dry-run preview
  + atomic commit) for verifying the 44 TVO and 74 Kardanesh (plus 4 theoretical)
  programs and importing specialist & common textbooks with `catalog_import_runs`
  audit logging, plus the student-facing `list_student_catalog_textbooks` selector.

Honesty invariant: zero `national_code` values are fabricated automatically.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.catalog_data_official import (
    OFFICIAL_EDUCATION_DOMAINS,
    OFFICIAL_PORTAL_SOURCES,
    is_official_education_url,
    normalize_national_code,
    validate_and_normalize_official_url,
)
from app.models.catalog import (
    CatalogCourseTextbook,
    CatalogImportRun,
    CatalogSource,
    CatalogTextbook,
    EducationGround,
    ProgramAvailability,
)
from app.models.curriculum import (
    AcademicYear,
    Book,
    BookStatus,
    EducationBranch,
    FieldOfStudy,
    Grade,
    Subject,
)
from app.services import admin_catalog_service, permissions

DEFAULT_ACADEMIC_YEAR_CODE = "1405-1406"
DEFAULT_CATALOG_KEY = "darsyar_iran_education_catalog_1405-1406"

VALID_TEXTBOOK_KINDS = frozenset(
    {"student_book", "workbook", "supplementary", "periodical", "teacher_guide"}
)
VALID_AUDIENCE_VARIANTS = frozenset({"general", "girls", "boys", "religious_minority"})
VALID_AUDIENCE_SCOPES = frozenset({"national", "school_specific", "provincial", "minority"})
VALID_IMPL_STATUSES = frozenset(
    {"confirmed", "experimental", "regional_pilot", "needs_verification"}
)
VALID_TEXTBOOK_VALIDITIES = frozenset({"active", "needs_verification", "unknown"})
VALID_PROGRAM_VALIDITIES = frozenset(
    {"active", "stopped_development", "redesigned", "needs_verification", "unknown"}
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(text: str) -> str:
    slug = re.sub(r"[\s،,\-_ـ]+", "-", text.strip())
    return re.sub(r"-+", "-", slug).strip("-") or "book"


def _pct(part: int, whole: int) -> float:
    if whole <= 0:
        return 0.0
    return round((part / whole) * 100.0, 2)


def _scope_code(
    *,
    year_code: str,
    grade_number: int | None,
    branch_code: str | None,
    field_code: str | None,
) -> str:
    parts = [f"year:{year_code}", f"grade:{grade_number if grade_number is not None else 'unassigned'}"]
    if branch_code:
        parts.append(f"branch:{branch_code}")
    if field_code:
        parts.append(f"field:{field_code}")
    return "|".join(parts)


async def _resolve_year(session: AsyncSession, year_code: str | None) -> AcademicYear:
    code = (year_code or "").strip()
    if code:
        year = await session.scalar(select(AcademicYear).where(AcademicYear.code == code))
        if year is None:
            raise HTTPException(
                status_code=404,
                detail=f"سال تحصیلی «{code}» یافت نشد.",
            )
        return year
    year = await session.scalar(
        select(AcademicYear).where(AcademicYear.code == DEFAULT_ACADEMIC_YEAR_CODE)
    )
    if year is None:
        year = await session.scalar(
            select(AcademicYear).where(AcademicYear.is_active.is_(True)).order_by(AcademicYear.id.desc())
        )
    if year is None:
        year = await session.scalar(select(AcademicYear).order_by(AcademicYear.id.desc()))
    if year is None:
        raise HTTPException(status_code=404, detail="هیچ سال تحصیلی در سیستم ثبت نشده است.")
    return year


def _serialize_import_run(
    run: CatalogImportRun,
    *,
    year_code: str | None = None,
    source: CatalogSource | None = None,
) -> dict[str, Any]:
    stats = run.stats or {}
    return {
        "id": run.id,
        "catalog_key": run.catalog_key,
        "academic_year_id": run.academic_year_id,
        "academic_year_code": year_code,
        "source_key": source.key if source else stats.get("source_key"),
        "source_title": source.title if source else stats.get("source_title"),
        "source_url": source.url if source else stats.get("source_url"),
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "stats": stats,
        "notes": run.notes,
    }


def _extract_url_value(item: dict[str, Any]) -> tuple[bool, str | None]:
    """Return (provided, raw_value) supporting both `source_url` and `official_url`."""
    if "source_url" in item:
        return True, item.get("source_url")
    if "official_url" in item:
        return True, item.get("official_url")
    return False, None


def _parse_bool(raw: Any, default: bool = True) -> bool:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in {"1", "true", "yes", "y", "بله", "اجباری"}:
        return True
    if text in {"0", "false", "no", "n", "خیر", "اختیاری"}:
        return False
    raise ValueError(f"مقدار منطقی نامعتبر: {raw}")


# ---------------------------------------------------------------------------
# Readiness & verification summary
# ---------------------------------------------------------------------------


async def get_verification_summary(
    session: AsyncSession,
    *,
    academic_year_code: str | None = None,
) -> dict[str, Any]:
    """Compute a complete verification & coverage report for an academic year."""
    year = await _resolve_year(session, academic_year_code)

    grades = (await session.scalars(select(Grade).order_by(Grade.number.asc()))).all()
    grade_by_id = {g.id: g for g in grades}

    branches = (
        await session.scalars(select(EducationBranch).order_by(EducationBranch.sort_order.asc(), EducationBranch.id.asc()))
    ).all()
    branch_by_id = {b.id: b for b in branches}

    grounds = (
        await session.scalars(select(EducationGround).order_by(EducationGround.branch_id.asc(), EducationGround.sort_order.asc()))
    ).all()
    ground_by_id = {g.id: g for g in grounds}

    fields = (
        await session.scalars(
            select(FieldOfStudy)
            .where(FieldOfStudy.is_active.is_(True))
            .order_by(FieldOfStudy.branch_id.asc(), FieldOfStudy.sort_order.asc(), FieldOfStudy.id.asc())
        )
    ).all()
    field_by_id = {f.id: f for f in fields}

    # Textbooks scoped to this academic year (or linked into this year) and not archived.
    textbooks = (
        await session.scalars(
            select(CatalogTextbook).where(
                CatalogTextbook.archived_at.is_(None),
                or_(
                    CatalogTextbook.academic_year_id == year.id,
                    CatalogTextbook.academic_year_id.is_(None),
                ),
            )
        )
    ).all()
    tb_by_id = {t.id: t for t in textbooks}

    links = (
        await session.scalars(
            select(CatalogCourseTextbook).where(CatalogCourseTextbook.academic_year_id == year.id)
        )
    ).all()
    active_links = [lk for lk in links if lk.textbook_id in tb_by_id]

    avail_rows = (
        await session.scalars(
            select(ProgramAvailability).where(ProgramAvailability.academic_year_id == year.id)
        )
    ).all()
    avail_by_field_id = {a.field_of_study_id: a for a in avail_rows}

    # Textbook metrics
    tb_total = len(textbooks)
    with_code = sum(1 for t in textbooks if bool(t.national_code))
    missing_code = tb_total - with_code
    with_url = sum(1 for t in textbooks if bool(t.source_url))
    missing_url = tb_total - with_url
    official_urls = sum(1 for t in textbooks if is_official_education_url(t.source_url))
    tb_status_counts: dict[str, int] = defaultdict(int)
    unassigned_grade_count = 0
    for t in textbooks:
        tb_status_counts[t.validity_status] += 1
        if t.grade_id is None:
            unassigned_grade_count += 1

    # Duplicate national_code scan within this academic year (defensive)
    slugs_by_code: dict[str, list[str]] = defaultdict(list)
    for t in textbooks:
        if t.academic_year_id == year.id and t.national_code:
            slugs_by_code[t.national_code].append(t.slug)
    duplicate_codes = [
        {
            "academic_year_id": year.id,
            "academic_year_code": year.code,
            "national_code": code,
            "count": len(slugs),
            "slugs": sorted(slugs),
        }
        for code, slugs in sorted(slugs_by_code.items())
        if len(slugs) > 1
    ]

    # Link scopes
    branch_common_tb_ids: dict[int, set[int]] = defaultdict(set)
    branch_specialist_tb_ids: dict[int, set[int]] = defaultdict(set)
    field_specialist_tb_ids: dict[int, set[int]] = defaultdict(set)
    all_specialist_tb_ids: set[int] = set()
    all_branch_common_tb_ids: set[int] = set()
    for lk in active_links:
        if lk.branch_id is not None and lk.field_of_study_id is None:
            branch_common_tb_ids[lk.branch_id].add(lk.textbook_id)
            all_branch_common_tb_ids.add(lk.textbook_id)
        elif lk.field_of_study_id is not None:
            field_obj = field_by_id.get(lk.field_of_study_id)
            b_id = lk.branch_id or (field_obj.branch_id if field_obj else None)
            if b_id is not None:
                branch_specialist_tb_ids[b_id].add(lk.textbook_id)
            field_specialist_tb_ids[lk.field_of_study_id].add(lk.textbook_id)
            branch_obj = branch_by_id.get(b_id) if b_id is not None else None
            if branch_obj and branch_obj.code in {"technical_vocational", "kar_danesh"}:
                all_specialist_tb_ids.add(lk.textbook_id)

    # Program metrics
    prog_status_counts: dict[str, int] = defaultdict(int)
    prog_with_url = 0
    prog_official_url = 0
    missing_availability = 0
    theoretical_total = 0
    tvo_total = 0
    kardanesh_total = 0
    tvo_with_specialist = 0
    kd_with_specialist = 0

    for f in fields:
        b = branch_by_id.get(f.branch_id)
        b_code = b.code if b else ""
        has_spec = bool(field_specialist_tb_ids.get(f.id))
        if b_code == "theoretical":
            theoretical_total += 1
        elif b_code == "technical_vocational":
            tvo_total += 1
            if has_spec:
                tvo_with_specialist += 1
        elif b_code == "kar_danesh":
            kardanesh_total += 1
            if has_spec:
                kd_with_specialist += 1
        avail = avail_by_field_id.get(f.id)
        if avail is None:
            missing_availability += 1
        else:
            prog_status_counts[avail.validity_status] += 1
            if avail.source_url:
                prog_with_url += 1
                if is_official_education_url(avail.source_url):
                    prog_official_url += 1

    tracked_availability = len(fields) - missing_availability
    pa_needs_verification = prog_status_counts["needs_verification"]

    # Grade coverage (1..12 + unassigned bucket if present)
    grade_buckets: dict[int | None, list[CatalogTextbook]] = defaultdict(list)
    for t in textbooks:
        g_num = grade_by_id[t.grade_id].number if (t.grade_id and t.grade_id in grade_by_id) else None
        grade_buckets[g_num].append(t)

    grade_coverage: list[dict[str, Any]] = []
    for g in grades:
        bucket = grade_buckets.get(g.number, [])
        g_total = len(bucket)
        g_code = sum(1 for t in bucket if bool(t.national_code))
        g_url = sum(1 for t in bucket if bool(t.source_url))
        g_nv = sum(1 for t in bucket if t.validity_status == "needs_verification")
        grade_coverage.append(
            {
                "grade_id": g.id,
                "grade_number": g.number,
                "title": g.title,
                "textbooks_total": g_total,
                "with_national_code": g_code,
                "missing_national_code": g_total - g_code,
                "with_source_url": g_url,
                "needs_verification": g_nv,
            }
        )
    if grade_buckets.get(None):
        unassigned = grade_buckets[None]
        grade_coverage.append(
            {
                "grade_id": None,
                "grade_number": None,
                "title": "پایهٔ نامشخص / دوره‌ای",
                "textbooks_total": len(unassigned),
                "with_national_code": sum(1 for t in unassigned if bool(t.national_code)),
                "missing_national_code": sum(1 for t in unassigned if not t.national_code),
                "with_source_url": sum(1 for t in unassigned if bool(t.source_url)),
                "needs_verification": sum(1 for t in unassigned if t.validity_status == "needs_verification"),
            }
        )

    # Branch coverage
    branch_coverage: list[dict[str, Any]] = []
    for b in branches:
        b_fields = [f for f in fields if f.branch_id == b.id]
        b_active = sum(
            1 for f in b_fields
            if (avail_by_field_id.get(f.id) and avail_by_field_id[f.id].validity_status == "active")
        )
        b_nv = sum(
            1 for f in b_fields
            if (avail_by_field_id.get(f.id) and avail_by_field_id[f.id].validity_status == "needs_verification")
        )
        b_untracked = sum(1 for f in b_fields if f.id not in avail_by_field_id)
        b_with_spec = sum(1 for f in b_fields if bool(field_specialist_tb_ids.get(f.id)))
        branch_coverage.append(
            {
                "branch_id": b.id,
                "code": b.code,
                "title": b.title,
                "programs_total": len(b_fields),
                "programs_active": b_active,
                "programs_needs_verification": b_nv,
                "programs_untracked": b_untracked,
                "common_textbooks": len(branch_common_tb_ids.get(b.id, set())),
                "program_textbooks": len(branch_specialist_tb_ids.get(b.id, set())),
                "programs_with_specialist_books": b_with_spec,
            }
        )

    # Ground coverage (4 TVO + 4 Kardanesh = 8 grounds)
    ground_coverage: list[dict[str, Any]] = []
    for gr in grounds:
        b = branch_by_id.get(gr.branch_id)
        gr_fields = [f for f in fields if f.ground_id == gr.id]
        gr_active = sum(
            1 for f in gr_fields
            if (avail_by_field_id.get(f.id) and avail_by_field_id[f.id].validity_status == "active")
        )
        gr_nv = sum(
            1 for f in gr_fields
            if (avail_by_field_id.get(f.id) and avail_by_field_id[f.id].validity_status == "needs_verification")
        )
        gr_with_spec = sum(1 for f in gr_fields if bool(field_specialist_tb_ids.get(f.id)))
        ground_coverage.append(
            {
                "ground_id": gr.id,
                "branch_code": b.code if b else None,
                "branch_title": b.title if b else None,
                "code": gr.code,
                "title": gr.title,
                "programs_total": len(gr_fields),
                "programs_active": gr_active,
                "programs_needs_verification": gr_nv,
                "programs_with_specialist_books": gr_with_spec,
            }
        )

    # Recent import runs
    runs = (
        await session.scalars(
            select(CatalogImportRun)
            .where(
                or_(
                    CatalogImportRun.academic_year_id == year.id,
                    CatalogImportRun.academic_year_id.is_(None),
                )
            )
            .order_by(CatalogImportRun.id.desc())
            .limit(10)
        )
    ).all()

    tb_nv = tb_status_counts["needs_verification"]
    ready_for_zero_gap = (
        tb_total > 0
        and missing_code == 0
        and tb_nv == 0
        and pa_needs_verification == 0
        and missing_availability == 0
        and len(duplicate_codes) == 0
    )

    return {
        "academic_year": {
            "id": year.id,
            "code": year.code,
            "title": year.title,
            "is_active": year.is_active,
        },
        "textbooks": {
            "total": tb_total,
            "with_national_code": with_code,
            "missing_national_code": missing_code,
            "code_coverage_pct": _pct(with_code, tb_total),
            "with_source_url": with_url,
            "missing_source_url": missing_url,
            "url_coverage_pct": _pct(with_url, tb_total),
            "official_domain_urls": official_urls,
            "active": tb_status_counts["active"],
            "needs_verification": tb_nv,
            "unknown": tb_status_counts["unknown"],
            "needs_verification_pct": _pct(tb_nv, tb_total),
            "vocational_specialist_count": len(all_specialist_tb_ids),
            "branch_common_count": len(all_branch_common_tb_ids),
            "unassigned_grade_count": unassigned_grade_count,
        },
        "programs": {
            "total": len(fields),
            "theoretical_total": theoretical_total,
            "tvo_total": tvo_total,
            "kardanesh_total": kardanesh_total,
            "tracked_availability": tracked_availability,
            "missing_availability": missing_availability,
            "active": prog_status_counts["active"],
            "needs_verification": pa_needs_verification,
            "stopped_development": prog_status_counts["stopped_development"],
            "redesigned": prog_status_counts["redesigned"],
            "unknown": prog_status_counts["unknown"],
            "needs_verification_pct": _pct(pa_needs_verification, tracked_availability or len(fields)),
            "with_source_url": prog_with_url,
            "official_domain_urls": prog_official_url,
            "tvo_with_specialist_books": tvo_with_specialist,
            "kardanesh_with_specialist_books": kd_with_specialist,
        },
        "grade_coverage": grade_coverage,
        "branch_coverage": branch_coverage,
        "ground_coverage": ground_coverage,
        "duplicate_national_codes": duplicate_codes,
        "recent_import_runs": [
            _serialize_import_run(
                r,
                year_code=year.code if r.academic_year_id == year.id else None,
            )
            for r in runs
        ],
        "ready_for_zero_gap": ready_for_zero_gap,
        "official_domains": list(OFFICIAL_EDUCATION_DOMAINS),
        "official_portals": list(OFFICIAL_PORTAL_SOURCES),
    }


async def quick_verification_counts(session: AsyncSession) -> dict[str, Any]:
    """Lightweight stats surfaced additively on `/api/v1/admin/catalog/overview`."""
    tb_total = int(
        await session.scalar(
            select(func.count(CatalogTextbook.id)).where(CatalogTextbook.archived_at.is_(None))
        )
        or 0
    )
    tb_missing_code = int(
        await session.scalar(
            select(func.count(CatalogTextbook.id)).where(
                CatalogTextbook.archived_at.is_(None),
                CatalogTextbook.national_code.is_(None),
            )
        )
        or 0
    )
    tb_missing_url = int(
        await session.scalar(
            select(func.count(CatalogTextbook.id)).where(
                CatalogTextbook.archived_at.is_(None),
                CatalogTextbook.source_url.is_(None),
            )
        )
        or 0
    )
    tb_nv = int(
        await session.scalar(
            select(func.count(CatalogTextbook.id)).where(
                CatalogTextbook.archived_at.is_(None),
                CatalogTextbook.validity_status == "needs_verification",
            )
        )
        or 0
    )
    pa_total = int(await session.scalar(select(func.count(ProgramAvailability.id))) or 0)
    pa_nv = int(
        await session.scalar(
            select(func.count(ProgramAvailability.id)).where(
                ProgramAvailability.validity_status == "needs_verification"
            )
        )
        or 0
    )
    import_runs = int(await session.scalar(select(func.count(CatalogImportRun.id))) or 0)
    return {
        "textbooks_total": tb_total,
        "missing_national_code": tb_missing_code,
        "missing_source_url": tb_missing_url,
        "needs_verification_textbooks": tb_nv,
        "needs_verification_programs": pa_nv,
        "program_availability_total": pa_total,
        "needs_verification_textbooks_pct": _pct(tb_nv, tb_total),
        "needs_verification_programs_pct": _pct(pa_nv, pa_total),
        "import_runs": import_runs,
    }


# ---------------------------------------------------------------------------
# Exportable verification templates (JSON & UTF-8-SIG CSV for Excel)
# ---------------------------------------------------------------------------


async def export_verification_template(
    session: AsyncSession,
    *,
    academic_year_code: str | None = None,
    fmt: str = "json",
    scope: str = "all",
) -> dict[str, Any] | str:
    """Generate a ready-to-fill manifest accepted directly by `catalog/import`."""
    if fmt not in {"json", "csv"}:
        raise HTTPException(status_code=422, detail="فرمت مجاز فقط json یا csv است.")
    if scope not in {"all", "missing_only", "textbooks", "programs"}:
        raise HTTPException(
            status_code=422,
            detail="مقدار scope باید یکی از all، missing_only، textbooks یا programs باشد.",
        )

    year = await _resolve_year(session, academic_year_code)
    grades = {g.id: g.number for g in (await session.scalars(select(Grade))).all()}
    branches = {b.id: b for b in (await session.scalars(select(EducationBranch))).all()}
    grounds = {g.id: g for g in (await session.scalars(select(EducationGround))).all()}

    textbooks = (
        await session.scalars(
            select(CatalogTextbook)
            .where(
                CatalogTextbook.archived_at.is_(None),
                or_(
                    CatalogTextbook.academic_year_id == year.id,
                    CatalogTextbook.academic_year_id.is_(None),
                ),
            )
            .order_by(CatalogTextbook.grade_id.asc().nullslast(), CatalogTextbook.id.asc())
        )
    ).all()

    tb_rows: list[dict[str, Any]] = []
    for t in textbooks:
        if scope == "missing_only" and t.national_code and t.source_url and t.validity_status == "active":
            continue
        tb_rows.append(
            {
                "slug": t.slug,
                "title_fa": t.title_fa,
                "grade_number": grades.get(t.grade_id) if t.grade_id else None,
                "national_code": t.national_code,
                "source_url": t.source_url,
                "textbook_kind": t.textbook_kind,
                "audience_variant": t.audience_variant,
                "implementation_status": t.implementation_status,
                "validity_status": t.validity_status,
                "verification_note": t.verification_note,
            }
        )

    fields = (
        await session.scalars(
            select(FieldOfStudy)
            .where(FieldOfStudy.is_active.is_(True))
            .order_by(FieldOfStudy.branch_id.asc(), FieldOfStudy.sort_order.asc(), FieldOfStudy.id.asc())
        )
    ).all()
    avail_map = {
        a.field_of_study_id: a
        for a in (
            await session.scalars(
                select(ProgramAvailability).where(ProgramAvailability.academic_year_id == year.id)
            )
        ).all()
    }
    prog_rows: list[dict[str, Any]] = []
    for f in fields:
        avail = avail_map.get(f.id)
        if scope == "missing_only" and avail and avail.validity_status == "active" and avail.source_url:
            continue
        b = branches.get(f.branch_id)
        gr = grounds.get(f.ground_id) if f.ground_id else None
        prog_rows.append(
            {
                "field_code": f.code,
                "field_title": f.title,
                "branch_code": b.code if b else None,
                "ground_code": gr.code if gr else None,
                "validity_status": avail.validity_status if avail else "needs_verification",
                "source_url": avail.source_url if avail else None,
                "valid_from_year": avail.valid_from_year if avail else year.code,
                "valid_to_year": avail.valid_to_year if avail else year.code,
                "evidence_note": avail.evidence_note if avail else None,
            }
        )

    if fmt == "json":
        return {
            "academic_year_code": year.code,
            "catalog_key": f"darsyar_iran_education_catalog_{year.code}",
            "dry_run": True,
            "strict_official_domain": False,
            "source": {
                "key": f"chap_sch_ir_{year.code}",
                "title": f"جداول رسمی کتاب‌های درسی و مصوبات رشته‌ها ({year.code})",
                "authority": "وزارت آموزش‌وپرورش — سازمان پژوهش و برنامه‌ریزی آموزشی",
                "url": "https://chap.sch.ir/",
                "notes": "پیش از ثبت نهایی با dry_run=true بررسی کنید.",
            },
            "textbooks": [] if scope == "programs" else tb_rows,
            "program_availability": [] if scope == "textbooks" else prog_rows,
            "specialist_offering_hint": (
                "برای افزودن کتاب‌های تخصصی فنی‌وحرفه‌ای یا کاردانش، هر کتاب را به فهرست textbooks "
                "اضافه کنید و آرایهٔ offerings (شامل grade_number، branch_code و field_code یا field_codes) "
                "را مشخص نمایید تا کتاب مشترک بدون تکرار به چند رشته متصل شود."
            ),
        }

    # CSV export (UTF-8 with BOM so Microsoft Excel opens Persian correctly)
    buf = io.StringIO()
    buf.write("\ufeff")
    if scope == "programs":
        cols = [
            "field_code",
            "field_title",
            "branch_code",
            "ground_code",
            "validity_status",
            "source_url",
            "valid_from_year",
            "valid_to_year",
            "evidence_note",
        ]
        writer = csv.DictWriter(buf, fieldnames=cols)
        writer.writeheader()
        for row in prog_rows:
            writer.writerow({k: "" if row.get(k) is None else row[k] for k in cols})
    else:
        cols = [
            "slug",
            "title_fa",
            "grade_number",
            "national_code",
            "source_url",
            "textbook_kind",
            "audience_variant",
            "implementation_status",
            "validity_status",
            "branch_code",
            "field_codes",
            "is_mandatory",
            "verification_note",
        ]
        writer = csv.DictWriter(buf, fieldnames=cols)
        writer.writeheader()
        for row in tb_rows:
            writer.writerow(
                {
                    **{k: "" if row.get(k) is None else row[k] for k in cols if k in row},
                    "branch_code": "",
                    "field_codes": "",
                    "is_mandatory": "true",
                }
            )
    return buf.getvalue()


# ---------------------------------------------------------------------------
# CSV parser -> canonical import payload
# ---------------------------------------------------------------------------


def parse_official_csv(
    csv_text: str,
    *,
    dataset: str,
    academic_year_code: str = DEFAULT_ACADEMIC_YEAR_CODE,
    dry_run: bool = True,
    strict_official_domain: bool = False,
    source: dict[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Convert UTF-8 (with optional BOM) CSV into a `catalog/import` payload."""
    if dataset not in {"textbooks", "programs"}:
        raise HTTPException(
            status_code=422, detail="نوع مجموعه داده (dataset) باید textbooks یا programs باشد."
        )
    cleaned = (csv_text or "").lstrip("\ufeff")
    if not cleaned.strip():
        raise HTTPException(status_code=422, detail="محتوای CSV خالی است.")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="سطر عنوان (header) در CSV یافت نشد.")

    normalized_headers = [h.strip() for h in reader.fieldnames if h is not None]

    def _row_dict(raw_row: dict[str | None, str | None]) -> dict[str, str]:
        return {
            (k.strip() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
            if k is not None and k.strip()
        }

    textbooks: list[dict[str, Any]] = []
    program_availability: list[dict[str, Any]] = []

    if dataset == "textbooks":
        if "slug" not in normalized_headers and "title_fa" not in normalized_headers:
            raise HTTPException(
                status_code=422,
                detail="فایل CSV کتاب‌ها باید دست‌کم ستون slug یا title_fa داشته باشد.",
            )
        for raw_row in reader:
            row = _row_dict(raw_row)
            if not any(row.values()):
                continue
            item: dict[str, Any] = {}
            if row.get("slug"):
                item["slug"] = row["slug"]
            if row.get("title_fa"):
                item["title_fa"] = row["title_fa"]
            if row.get("title_en"):
                item["title_en"] = row["title_en"]
            if "grade_number" in row and row["grade_number"] != "":
                try:
                    item["grade_number"] = int(row["grade_number"])
                except ValueError:
                    item["grade_number"] = row["grade_number"]  # caught by validator
            if "national_code" in row and row["national_code"] != "":
                item["national_code"] = row["national_code"]
            url_val = row.get("source_url") or row.get("official_url")
            if url_val:
                item["source_url"] = url_val
            for key in (
                "textbook_kind",
                "audience_variant",
                "audience_scope",
                "implementation_status",
                "geographic_scope",
                "alternative_group",
                "validity_status",
                "verification_note",
                "subject_code",
            ):
                if row.get(key):
                    item[key] = row[key]
            b_code = row.get("branch_code")
            f_codes_raw = row.get("field_codes") or row.get("field_code") or ""
            f_codes = [c.strip() for c in re.split(r"[;|]", f_codes_raw) if c.strip()]
            if b_code or f_codes:
                offering: dict[str, Any] = {}
                if "grade_number" in item:
                    offering["grade_number"] = item["grade_number"]
                if b_code:
                    offering["branch_code"] = b_code
                if f_codes:
                    offering["field_codes"] = f_codes
                if row.get("is_mandatory"):
                    offering["is_mandatory"] = row["is_mandatory"]
                item["offerings"] = [offering]
            textbooks.append(item)
    else:
        if "field_code" not in normalized_headers:
            raise HTTPException(
                status_code=422, detail="فایل CSV رشته‌ها باید ستون field_code داشته باشد."
            )
        for raw_row in reader:
            row = _row_dict(raw_row)
            if not any(row.values()):
                continue
            item = {"field_code": row.get("field_code", "")}
            if row.get("validity_status"):
                item["validity_status"] = row["validity_status"]
            url_val = row.get("source_url") or row.get("official_url")
            if url_val:
                item["source_url"] = url_val
            for key in ("valid_from_year", "valid_to_year", "evidence_note"):
                if row.get(key):
                    item[key] = row[key]
            program_availability.append(item)

    return {
        "academic_year_code": academic_year_code,
        "dry_run": dry_run,
        "strict_official_domain": strict_official_domain,
        "source": source,
        "notes": notes or f"CSV import ({dataset})",
        "textbooks": textbooks,
        "program_availability": program_availability,
    }


# ---------------------------------------------------------------------------
# Transactional batch official importer (JSON / CSV -> CatalogImportRun)
# ---------------------------------------------------------------------------


async def import_official_catalog(
    session: AsyncSession,
    *,
    actor: permissions.AdminActor | None,
    payload: dict[str, Any],
    source_format: str = "json",
) -> dict[str, Any]:
    """Validate and idempotently import official textbooks, codes, URLs & program statuses.

    Guarantees:
    - All validation runs before any row mutation; invalid payloads never produce
      partial writes (`dry_run=True` returns `valid=False` + `errors`; real run
      raises HTTP 422 with structured `errors`).
    - Per-year `national_code` uniqueness is enforced across both the incoming
      batch and existing DB rows (including clean in-batch code swaps).
    - Shared specialist textbooks with multiple `field_codes` create ONE
      `CatalogTextbook` and N `CatalogCourseTextbook` links keyed by `scope_code`.
    - Every real import persists a `CatalogImportRun` record (and `CatalogSource`
      when supplied) plus an `AdminActionLog` entry when called by an admin actor.
    """
    started_at = _now()
    year_code = str(payload.get("academic_year_code") or DEFAULT_ACADEMIC_YEAR_CODE).strip()
    year = await _resolve_year(session, year_code)
    dry_run = bool(payload.get("dry_run", False))
    strict_domain = bool(payload.get("strict_official_domain", False))
    catalog_key = str(
        payload.get("catalog_key") or f"darsyar_iran_education_catalog_{year.code}"
    ).strip()[:80]
    run_notes = (str(payload.get("notes")).strip() if payload.get("notes") is not None else None) or None

    raw_source = payload.get("source")
    raw_textbooks = payload.get("textbooks") or []
    raw_programs = payload.get("program_availability") or []

    if not isinstance(raw_textbooks, list) or not isinstance(raw_programs, list):
        raise HTTPException(
            status_code=422,
            detail="فیلدهای textbooks و program_availability باید آرایه (list) باشند.",
        )

    errors: list[dict[str, Any]] = []

    def _err(section: str, index: int | None, ref: str | None, field: str, message: str) -> None:
        errors.append(
            {
                "section": section,
                "index": index,
                "ref": ref,
                "field": field,
                "message": message,
            }
        )

    # Validate optional source metadata
    parsed_source: dict[str, Any] | None = None
    if raw_source is not None:
        if not isinstance(raw_source, dict):
            _err("source", None, None, "source", "اطلاعات منبع باید شیء JSON باشد.")
        else:
            s_key = str(raw_source.get("key") or "").strip()[:80]
            s_title = str(raw_source.get("title") or "").strip()[:200]
            if not s_key or not s_title:
                _err("source", None, s_key or None, "key/title", "فیلدهای key و title برای منبع الزامی است.")
            s_url: str | None = None
            if raw_source.get("url"):
                try:
                    s_url = validate_and_normalize_official_url(
                        raw_source.get("url"), require_official_domain=strict_domain
                    )
                except ValueError as exc:
                    _err("source", None, s_key or None, "url", str(exc))
            parsed_source = {
                "key": s_key,
                "title": s_title,
                "authority": (str(raw_source.get("authority")).strip()[:160] if raw_source.get("authority") else None),
                "url": s_url,
                "notes": (str(raw_source.get("notes")).strip() if raw_source.get("notes") else None),
            }

    # Preload lookup tables
    grades_by_num = {g.number: g for g in (await session.scalars(select(Grade))).all()}
    grade_num_by_id = {g.id: g.number for g in grades_by_num.values()}
    branches_by_code = {b.code: b for b in (await session.scalars(select(EducationBranch))).all()}
    branch_code_by_id = {b.id: b.code for b in branches_by_code.values()}
    fields_by_code = {f.code: f for f in (await session.scalars(select(FieldOfStudy))).all()}
    subjects_by_code = {s.code: s for s in (await session.scalars(select(Subject))).all()}

    existing_tbs = (await session.scalars(select(CatalogTextbook))).all()
    tb_by_slug = {t.slug: t for t in existing_tbs}
    tb_by_id = {t.id: t for t in existing_tbs}

    existing_links = (
        await session.scalars(
            select(CatalogCourseTextbook).where(CatalogCourseTextbook.academic_year_id == year.id)
        )
    ).all()
    link_keys_existing: set[tuple[int, str]] = {(lk.textbook_id, lk.scope_code) for lk in existing_links}

    existing_avails = {
        a.field_of_study_id: a
        for a in (
            await session.scalars(
                select(ProgramAvailability).where(ProgramAvailability.academic_year_id == year.id)
            )
        ).all()
    }

    # Parse and validate textbooks
    planned_tbs: list[dict[str, Any]] = []
    seen_batch_slugs: set[str] = set()
    # Map textbook identity -> resulting national_code in THIS academic year for full uniqueness checking
    resulting_year_codes: dict[str, str] = {}
    for t in existing_tbs:
        if t.academic_year_id == year.id and t.national_code:
            resulting_year_codes[f"id:{t.id}"] = t.national_code

    for idx, raw in enumerate(raw_textbooks):
        if not isinstance(raw, dict):
            _err("textbooks", idx, None, "row", "هر ردیف کتاب باید شیء JSON باشد.")
            continue
        tb_id_raw = raw.get("id")
        slug_raw = str(raw.get("slug") or "").strip()[:160]
        existing: CatalogTextbook | None = None
        if tb_id_raw is not None:
            try:
                existing = tb_by_id.get(int(tb_id_raw))
            except (TypeError, ValueError):
                _err("textbooks", idx, str(tb_id_raw), "id", "شناسهٔ کتاب نامعتبر است.")
                continue
            if existing is None:
                _err("textbooks", idx, str(tb_id_raw), "id", f"کتاب با شناسهٔ {tb_id_raw} یافت نشد.")
                continue
        elif slug_raw:
            existing = tb_by_slug.get(slug_raw)

        title_fa = str(raw.get("title_fa") or "").strip()[:255] if "title_fa" in raw and raw.get("title_fa") is not None else None
        if existing is None and not title_fa:
            _err("textbooks", idx, slug_raw or None, "title_fa", "برای ایجاد کتاب جدید، عنوان فارسی (title_fa) الزامی است.")
            continue

        # Grade lookup
        grade_provided = "grade_number" in raw
        grade_id: int | None = existing.grade_id if existing else None
        grade_num: int | None = grade_num_by_id.get(grade_id) if grade_id else None
        if grade_provided:
            raw_gn = raw.get("grade_number")
            if raw_gn is None or raw_gn == "":
                grade_id = None
                grade_num = None
            else:
                try:
                    gn = int(raw_gn)
                except (TypeError, ValueError):
                    _err("textbooks", idx, slug_raw or title_fa, "grade_number", f"شمارهٔ پایه نامعتبر است: {raw_gn}")
                    continue
                g_obj = grades_by_num.get(gn)
                if g_obj is None:
                    _err("textbooks", idx, slug_raw or title_fa, "grade_number", f"پایهٔ {gn} در نظام آموزشی یافت نشد.")
                    continue
                grade_id = g_obj.id
                grade_num = gn

        # Slug derivation for new books
        if existing is not None:
            slug = existing.slug
        elif slug_raw:
            slug = slug_raw
        else:
            prefix = f"g{grade_num:02d}" if grade_num is not None else "periodic"
            base_slug = f"{prefix}-{_slugify(title_fa or 'book')}"[:150]
            slug = base_slug
            counter = 2
            while slug in tb_by_slug or slug in seen_batch_slugs:
                slug = f"{base_slug}-{counter}"[:160]
                counter += 1

        if slug in seen_batch_slugs:
            _err("textbooks", idx, slug, "slug", f"slug تکراری در همین بستهٔ ورودی: {slug}")
            continue
        seen_batch_slugs.add(slug)

        # Subject lookup
        subject_provided = "subject_code" in raw
        subject_id: int | None = existing.subject_id if existing else None
        if subject_provided:
            sc = str(raw.get("subject_code") or "").strip()
            if not sc:
                subject_id = None
            elif sc not in subjects_by_code:
                _err("textbooks", idx, slug, "subject_code", f"درس با کد «{sc}» یافت نشد.")
                continue
            else:
                subject_id = subjects_by_code[sc].id

        # National code normalization
        code_provided = "national_code" in raw
        code_valid = True
        nat_code: str | None = existing.national_code if existing else None
        if code_provided:
            try:
                nat_code = normalize_national_code(raw.get("national_code"))
            except ValueError as exc:
                _err("textbooks", idx, slug, "national_code", str(exc))
                code_valid = False

        # Record resulting code uniqueness even if another field (e.g. source_url)
        # on this row fails, so dry-run surfaces ALL errors in a single pass.
        ident_key = f"id:{existing.id}" if existing else f"new:{slug}"
        target_year_id = (
            existing.academic_year_id
            if (existing and existing.academic_year_id is not None)
            else year.id
        )
        if code_valid and target_year_id == year.id:
            if nat_code is None:
                resulting_year_codes.pop(ident_key, None)
            else:
                resulting_year_codes[ident_key] = nat_code

        # Official URL normalization (accepts `source_url` or `official_url`)
        url_provided, raw_url = _extract_url_value(raw)
        source_url: str | None = existing.source_url if existing else None
        if url_provided:
            try:
                source_url = validate_and_normalize_official_url(
                    raw_url, require_official_domain=strict_domain
                )
            except ValueError as exc:
                _err("textbooks", idx, slug, "source_url", str(exc))
                continue
        if not code_valid:
            continue

        # Enum fields
        def _enum(field: str, allowed: frozenset[str], default: str) -> str | None:
            if field in raw and raw.get(field) not in (None, ""):
                val = str(raw[field]).strip()
                if val not in allowed:
                    _err(
                        "textbooks",
                        idx,
                        slug,
                        field,
                        f"مقدار «{val}» برای {field} مجاز نیست ({', '.join(sorted(allowed))}).",
                    )
                    return None
                return val
            return getattr(existing, field) if existing else default

        textbook_kind = _enum("textbook_kind", VALID_TEXTBOOK_KINDS, "student_book")
        audience_variant = _enum("audience_variant", VALID_AUDIENCE_VARIANTS, "general")
        audience_scope = _enum("audience_scope", VALID_AUDIENCE_SCOPES, "national")
        impl_status = _enum("implementation_status", VALID_IMPL_STATUSES, "confirmed")
        validity_status = _enum("validity_status", VALID_TEXTBOOK_VALIDITIES, "needs_verification")
        if None in {textbook_kind, audience_variant, audience_scope, impl_status, validity_status}:
            continue

        # Parse optional offerings (branch common & multi-program specialist links)
        raw_offerings = raw.get("offerings") or []
        if not isinstance(raw_offerings, list):
            _err("textbooks", idx, slug, "offerings", "offerings باید آرایه باشد.")
            continue
        parsed_offerings: list[dict[str, Any]] = []
        for off_idx, off in enumerate(raw_offerings):
            if not isinstance(off, dict):
                _err("textbooks", idx, slug, f"offerings[{off_idx}]", "هر offering باید شیء JSON باشد.")
                continue
            off_gn_raw = off.get("grade_number", grade_num)
            off_grade_id: int | None = None
            off_grade_num: int | None = None
            if off_gn_raw not in (None, ""):
                try:
                    off_gn = int(off_gn_raw)
                except (TypeError, ValueError):
                    _err("textbooks", idx, slug, f"offerings[{off_idx}].grade_number", "شمارهٔ پایه نامعتبر است.")
                    continue
                if off_gn not in grades_by_num:
                    _err("textbooks", idx, slug, f"offerings[{off_idx}].grade_number", f"پایهٔ {off_gn} یافت نشد.")
                    continue
                off_grade_id = grades_by_num[off_gn].id
                off_grade_num = off_gn

            off_b_code = str(off.get("branch_code") or "").strip() or None
            if off_b_code and off_b_code not in branches_by_code:
                _err("textbooks", idx, slug, f"offerings[{off_idx}].branch_code", f"شاخهٔ «{off_b_code}» یافت نشد.")
                continue

            f_codes: list[str] = []
            if off.get("field_codes"):
                if not isinstance(off["field_codes"], list):
                    _err("textbooks", idx, slug, f"offerings[{off_idx}].field_codes", "field_codes باید آرایه باشد.")
                    continue
                f_codes = [str(c).strip() for c in off["field_codes"] if str(c).strip()]
            elif off.get("field_code"):
                f_codes = [str(off["field_code"]).strip()]

            try:
                is_mandatory = _parse_bool(off.get("is_mandatory"), default=True)
            except ValueError as exc:
                _err("textbooks", idx, slug, f"offerings[{off_idx}].is_mandatory", str(exc))
                continue
            off_note = (str(off.get("note")).strip()[:400] if off.get("note") else None)

            if not f_codes:
                if off_grade_num is not None and off_grade_num < 10 and off_b_code:
                    _err("textbooks", idx, slug, f"offerings[{off_idx}].branch_code", "پایه‌های ۱ تا ۹ شاخه ندارند.")
                    continue
                b_obj = branches_by_code[off_b_code] if off_b_code else None
                parsed_offerings.append(
                    {
                        "grade_id": off_grade_id,
                        "branch_id": b_obj.id if b_obj else None,
                        "field_of_study_id": None,
                        "scope_code": _scope_code(
                            year_code=year.code,
                            grade_number=off_grade_num,
                            branch_code=off_b_code,
                            field_code=None,
                        ),
                        "is_mandatory": is_mandatory,
                        "note": off_note,
                    }
                )
            else:
                if off_grade_num is not None and off_grade_num < 10:
                    _err("textbooks", idx, slug, f"offerings[{off_idx}].field_codes", "پایه‌های ۱ تا ۹ رشته ندارند.")
                    continue
                for fc in f_codes:
                    f_obj = fields_by_code.get(fc)
                    if f_obj is None:
                        _err("textbooks", idx, slug, f"offerings[{off_idx}].field_codes", f"رشتهٔ «{fc}» یافت نشد.")
                        continue
                    derived_b_code = branch_code_by_id[f_obj.branch_id]
                    if off_b_code and off_b_code != derived_b_code:
                        _err(
                            "textbooks",
                            idx,
                            slug,
                            f"offerings[{off_idx}].field_codes",
                            f"رشتهٔ «{fc}» متعلق به شاخهٔ «{derived_b_code}» است نه «{off_b_code}».",
                        )
                        continue
                    parsed_offerings.append(
                        {
                            "grade_id": off_grade_id,
                            "branch_id": f_obj.branch_id,
                            "field_of_study_id": f_obj.id,
                            "scope_code": _scope_code(
                                year_code=year.code,
                                grade_number=off_grade_num,
                                branch_code=derived_b_code,
                                field_code=fc,
                            ),
                            "is_mandatory": is_mandatory,
                            "note": off_note,
                        }
                    )

        planned_tbs.append(
            {
                "existing": existing,
                "slug": slug,
                "title_fa": title_fa if title_fa is not None else (existing.title_fa if existing else ""),
                "title_en": (
                    (str(raw["title_en"]).strip()[:255] or None)
                    if "title_en" in raw and raw["title_en"] is not None
                    else (None if "title_en" in raw else (existing.title_en if existing else None))
                ),
                "grade_id": grade_id,
                "subject_id": subject_id,
                "academic_year_id": target_year_id,
                "national_code": nat_code,
                "source_url": source_url,
                "textbook_kind": textbook_kind,
                "audience_variant": audience_variant,
                "audience_scope": audience_scope,
                "implementation_status": impl_status,
                "geographic_scope": (
                    (str(raw["geographic_scope"]).strip()[:24] or None)
                    if "geographic_scope" in raw and raw["geographic_scope"] is not None
                    else (None if "geographic_scope" in raw else (existing.geographic_scope if existing else None))
                ),
                "alternative_group": (
                    (str(raw["alternative_group"]).strip()[:64] or None)
                    if "alternative_group" in raw and raw["alternative_group"] is not None
                    else (None if "alternative_group" in raw else (existing.alternative_group if existing else None))
                ),
                "validity_status": validity_status,
                "verification_note": (
                    (str(raw["verification_note"]).strip() or None)
                    if "verification_note" in raw and raw["verification_note"] is not None
                    else (None if "verification_note" in raw else (existing.verification_note if existing else None))
                ),
                "offerings": parsed_offerings,
            }
        )

    # Check resulting per-year national_code uniqueness across DB + entire batch
    owners_by_code: dict[str, list[str]] = defaultdict(list)
    for owner, code in resulting_year_codes.items():
        owners_by_code[code].append(owner)
    for code, owners in sorted(owners_by_code.items()):
        if len(owners) > 1:
            readable = []
            for o in owners:
                if o.startswith("id:"):
                    t_obj = tb_by_id.get(int(o[3:]))
                    readable.append(t_obj.slug if t_obj else o)
                else:
                    readable.append(o[4:])
            _err(
                "textbooks",
                None,
                code,
                "national_code",
                f"کد رسمی «{code}» در سال تحصیلی {year.code} تکراری است ({', '.join(sorted(readable))}).",
            )

    # Parse and validate program availability records
    planned_programs: list[dict[str, Any]] = []
    seen_field_codes: set[str] = set()
    for idx, raw in enumerate(raw_programs):
        if not isinstance(raw, dict):
            _err("program_availability", idx, None, "row", "هر ردیف وضعیت رشته باید شیء JSON باشد.")
            continue
        fc = str(raw.get("field_code") or "").strip()
        if not fc:
            _err("program_availability", idx, None, "field_code", "کد رشته (field_code) الزامی است.")
            continue
        if fc in seen_field_codes:
            _err("program_availability", idx, fc, "field_code", f"رشتهٔ «{fc}» در بستهٔ ورودی تکراری است.")
            continue
        seen_field_codes.add(fc)

        f_obj = fields_by_code.get(fc)
        if f_obj is None:
            _err("program_availability", idx, fc, "field_code", f"رشتهٔ «{fc}» یافت نشد.")
            continue
        existing_avail = existing_avails.get(f_obj.id)

        val_status = (
            str(raw["validity_status"]).strip()
            if raw.get("validity_status") not in (None, "")
            else (existing_avail.validity_status if existing_avail else "needs_verification")
        )
        if val_status not in VALID_PROGRAM_VALIDITIES:
            _err(
                "program_availability",
                idx,
                fc,
                "validity_status",
                f"وضعیت اعتبار «{val_status}» نامعتبر است.",
            )
            continue

        url_provided, raw_url = _extract_url_value(raw)
        p_url: str | None = existing_avail.source_url if existing_avail else None
        if url_provided:
            try:
                p_url = validate_and_normalize_official_url(
                    raw_url, require_official_domain=strict_domain
                )
            except ValueError as exc:
                _err("program_availability", idx, fc, "source_url", str(exc))
                continue

        planned_programs.append(
            {
                "field": f_obj,
                "existing": existing_avail,
                "validity_status": val_status,
                "source_url": p_url,
                "valid_from_year": (
                    (str(raw["valid_from_year"]).strip()[:24] or None)
                    if "valid_from_year" in raw and raw["valid_from_year"] is not None
                    else (None if "valid_from_year" in raw else (existing_avail.valid_from_year if existing_avail else None))
                ),
                "valid_to_year": (
                    (str(raw["valid_to_year"]).strip()[:24] or None)
                    if "valid_to_year" in raw and raw["valid_to_year"] is not None
                    else (None if "valid_to_year" in raw else (existing_avail.valid_to_year if existing_avail else None))
                ),
                "evidence_note": (
                    (str(raw["evidence_note"]).strip() or None)
                    if "evidence_note" in raw and raw["evidence_note"] is not None
                    else (None if "evidence_note" in raw else (existing_avail.evidence_note if existing_avail else None))
                ),
            }
        )

    # Estimate exact diff counts
    stats: dict[str, Any] = {
        "source_format": source_format,
        "strict_official_domain": strict_domain,
        "textbooks_received": len(raw_textbooks),
        "textbooks_created": 0,
        "textbooks_updated": 0,
        "textbooks_unchanged": 0,
        "links_created": 0,
        "links_unchanged": 0,
        "programs_received": len(raw_programs),
        "programs_created": 0,
        "programs_updated": 0,
        "programs_unchanged": 0,
    }

    _tb_compare_fields = (
        "title_fa",
        "title_en",
        "grade_id",
        "subject_id",
        "academic_year_id",
        "national_code",
        "source_url",
        "textbook_kind",
        "audience_variant",
        "audience_scope",
        "implementation_status",
        "geographic_scope",
        "alternative_group",
        "validity_status",
        "verification_note",
    )
    _prog_compare_fields = (
        "validity_status",
        "source_url",
        "valid_from_year",
        "valid_to_year",
        "evidence_note",
    )

    if errors:
        if dry_run:
            return {
                "valid": False,
                "dry_run": True,
                "academic_year_code": year.code,
                "catalog_key": catalog_key,
                "stats": stats,
                "errors": errors,
                "import_run": None,
            }
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"ورود رسمی کاتالوگ به دلیل {len(errors)} خطای اعتبارسنجی متوقف شد.",
                "errors": errors,
            },
        )

    if dry_run:
        seen_new_links: set[tuple[str, str]] = set()
        for plan in planned_tbs:
            ex = plan["existing"]
            if ex is None:
                stats["textbooks_created"] += 1
            elif any(getattr(ex, k) != plan[k] for k in _tb_compare_fields):
                stats["textbooks_updated"] += 1
            else:
                stats["textbooks_unchanged"] += 1
            for off in plan["offerings"]:
                scope = off["scope_code"]
                if ex is not None and (ex.id, scope) in link_keys_existing:
                    stats["links_unchanged"] += 1
                elif (plan["slug"], scope) in seen_new_links:
                    stats["links_unchanged"] += 1
                else:
                    seen_new_links.add((plan["slug"], scope))
                    stats["links_created"] += 1
        for plan in planned_programs:
            ex = plan["existing"]
            if ex is None:
                stats["programs_created"] += 1
            elif any(getattr(ex, k) != plan[k] for k in _prog_compare_fields):
                stats["programs_updated"] += 1
            else:
                stats["programs_unchanged"] += 1
        return {
            "valid": True,
            "dry_run": True,
            "academic_year_code": year.code,
            "catalog_key": catalog_key,
            "stats": stats,
            "errors": [],
            "import_run": None,
        }

    # --- Real transactional write ---
    source_obj: CatalogSource | None = None
    if parsed_source is not None:
        source_obj = await session.scalar(
            select(CatalogSource).where(CatalogSource.key == parsed_source["key"])
        )
        if source_obj is None:
            source_obj = CatalogSource(**parsed_source)
            session.add(source_obj)
            await session.flush()
        else:
            source_obj.title = parsed_source["title"]
            source_obj.authority = parsed_source["authority"]
            source_obj.url = parsed_source["url"]
            source_obj.notes = parsed_source["notes"]

    # If existing textbooks are swapping national_codes inside the same year,
    # clear changed codes first so SQLite/PostgreSQL unique index never trips mid-batch.
    changing_code_objs = [
        plan["existing"]
        for plan in planned_tbs
        if plan["existing"] is not None
        and plan["existing"].national_code is not None
        and plan["existing"].national_code != plan["national_code"]
    ]
    cleared_code_ids: set[int] = {obj.id for obj in changing_code_objs}
    if changing_code_objs:
        for obj in changing_code_objs:
            obj.national_code = None
        await session.flush()

    now_ts = _now()
    for plan in planned_tbs:
        ex = plan["existing"]
        if ex is None:
            obj = CatalogTextbook(
                slug=plan["slug"],
                title_fa=plan["title_fa"],
                title_en=plan["title_en"],
                grade_id=plan["grade_id"],
                subject_id=plan["subject_id"],
                academic_year_id=plan["academic_year_id"],
                national_code=plan["national_code"],
                source_url=plan["source_url"],
                textbook_kind=plan["textbook_kind"],
                audience_variant=plan["audience_variant"],
                audience_scope=plan["audience_scope"],
                implementation_status=plan["implementation_status"],
                geographic_scope=plan["geographic_scope"],
                alternative_group=plan["alternative_group"],
                validity_status=plan["validity_status"],
                verification_note=plan["verification_note"],
                catalog_source_id=source_obj.id if source_obj else None,
                verified_at=now_ts if plan["validity_status"] == "active" else None,
            )
            session.add(obj)
            await session.flush()
            stats["textbooks_created"] += 1
        else:
            changed = (ex.id in cleared_code_ids) or any(
                getattr(ex, k) != plan[k] for k in _tb_compare_fields
            )
            # Re-restore national_code even if only another row swapped with it
            for k in _tb_compare_fields:
                setattr(ex, k, plan[k])
            if changed:
                if source_obj is not None:
                    ex.catalog_source_id = source_obj.id
                if plan["validity_status"] == "active" and ex.verified_at is None:
                    ex.verified_at = now_ts
                elif plan["validity_status"] != "active":
                    ex.verified_at = None
                stats["textbooks_updated"] += 1
            else:
                stats["textbooks_unchanged"] += 1
            obj = ex

        for off in plan["offerings"]:
            key = (obj.id, off["scope_code"])
            if key in link_keys_existing:
                stats["links_unchanged"] += 1
                continue
            session.add(
                CatalogCourseTextbook(
                    textbook_id=obj.id,
                    academic_year_id=year.id,
                    grade_id=off["grade_id"],
                    branch_id=off["branch_id"],
                    field_of_study_id=off["field_of_study_id"],
                    scope_code=off["scope_code"],
                    is_mandatory=off["is_mandatory"],
                    note=off["note"],
                )
            )
            link_keys_existing.add(key)
            stats["links_created"] += 1

    for plan in planned_programs:
        ex = plan["existing"]
        if ex is None:
            session.add(
                ProgramAvailability(
                    field_of_study_id=plan["field"].id,
                    academic_year_id=year.id,
                    validity_status=plan["validity_status"],
                    source_url=plan["source_url"],
                    valid_from_year=plan["valid_from_year"],
                    valid_to_year=plan["valid_to_year"],
                    evidence_note=plan["evidence_note"],
                    catalog_source_id=source_obj.id if source_obj else None,
                    verified_at=now_ts if plan["validity_status"] == "active" else None,
                )
            )
            stats["programs_created"] += 1
        else:
            changed = any(getattr(ex, k) != plan[k] for k in _prog_compare_fields)
            if changed:
                for k in _prog_compare_fields:
                    setattr(ex, k, plan[k])
                if source_obj is not None:
                    ex.catalog_source_id = source_obj.id
                if plan["validity_status"] == "active":
                    ex.verified_at = now_ts
                else:
                    ex.verified_at = None
                stats["programs_updated"] += 1
            else:
                stats["programs_unchanged"] += 1

    if source_obj is not None:
        stats["source_id"] = source_obj.id
        stats["source_key"] = source_obj.key
        stats["source_title"] = source_obj.title
        stats["source_url"] = source_obj.url

    run = CatalogImportRun(
        catalog_key=catalog_key,
        academic_year_id=year.id,
        status="success",
        started_at=started_at,
        finished_at=_now(),
        stats=stats,
        notes=run_notes,
    )
    session.add(run)
    await session.flush()
    await session.commit()
    await session.refresh(run)

    if actor is not None:
        await admin_catalog_service.log_action(
            session,
            actor=actor,
            action="catalog_import",
            entity="import-runs",
            entity_id=run.id,
            after={"catalog_key": catalog_key, "academic_year_code": year.code, **stats},
            result="success",
        )

    return {
        "valid": True,
        "dry_run": False,
        "academic_year_code": year.code,
        "catalog_key": catalog_key,
        "stats": stats,
        "errors": [],
        "import_run": _serialize_import_run(run, year_code=year.code, source=source_obj),
    }


async def list_import_runs(
    session: AsyncSession,
    *,
    academic_year_code: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    stmt = select(CatalogImportRun)
    if academic_year_code:
        year = await _resolve_year(session, academic_year_code)
        stmt = stmt.where(CatalogImportRun.academic_year_id == year.id)
    total = int(await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    runs = (
        await session.scalars(
            stmt.order_by(CatalogImportRun.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    year_ids = {r.academic_year_id for r in runs if r.academic_year_id is not None}
    years_by_id = (
        {y.id: y.code for y in (await session.scalars(select(AcademicYear).where(AcademicYear.id.in_(year_ids)))).all()}
        if year_ids
        else {}
    )
    return {
        "items": [
            _serialize_import_run(
                r,
                year_code=years_by_id.get(r.academic_year_id) if r.academic_year_id else None,
            )
            for r in runs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


async def bulk_verify_items(
    session: AsyncSession,
    *,
    actor: permissions.AdminActor,
    entity: str,
    ids: list[int],
    validity_status: str,
    source_url: str | None = None,
    source_url_provided: bool = False,
    note: str | None = None,
    strict_official_domain: bool = False,
) -> dict[str, Any]:
    """Bulk-update validity status & official reference URL on textbooks or program availability."""
    if entity not in {"textbooks", "program-availability"}:
        raise HTTPException(
            status_code=422,
            detail="تأیید گروهی فقط برای textbooks یا program-availability مجاز است.",
        )
    unique_ids = sorted({int(i) for i in ids})
    if not unique_ids:
        raise HTTPException(status_code=422, detail="دست‌کم یک شناسه باید انتخاب شود.")
    if len(unique_ids) > 250:
        raise HTTPException(status_code=422, detail="در هر درخواست حداکثر ۲۵۰ رکورد قابل بروزرسانی است.")

    allowed = VALID_TEXTBOOK_VALIDITIES if entity == "textbooks" else VALID_PROGRAM_VALIDITIES
    if validity_status not in allowed:
        raise HTTPException(status_code=422, detail=f"وضعیت اعتبار «{validity_status}» مجاز نیست.")

    clean_url: str | None = None
    if source_url_provided:
        try:
            clean_url = validate_and_normalize_official_url(
                source_url, require_official_domain=strict_official_domain
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    model = CatalogTextbook if entity == "textbooks" else ProgramAvailability
    rows = (await session.scalars(select(model).where(model.id.in_(unique_ids)))).all()
    if not rows:
        raise HTTPException(status_code=404, detail="هیچ رکوردی با شناسه‌های ارسال‌شده یافت نشد.")

    now_ts = _now()
    clean_note = note.strip() if isinstance(note, str) and note.strip() else None
    updated_ids: list[int] = []
    for row in rows:
        row.validity_status = validity_status
        row.verified_at = now_ts if validity_status == "active" else None
        if source_url_provided:
            row.source_url = clean_url
        if clean_note is not None:
            if entity == "textbooks":
                row.verification_note = clean_note
            else:
                row.evidence_note = clean_note
        updated_ids.append(row.id)

    await session.commit()
    await admin_catalog_service.log_action(
        session,
        actor=actor,
        action="bulk_verify",
        entity=entity,
        entity_id=updated_ids[0],
        after={
            "count": len(updated_ids),
            "ids": updated_ids[:50],
            "validity_status": validity_status,
            "source_url": clean_url if source_url_provided else None,
        },
        result="success",
    )
    return {"entity": entity, "updated": len(updated_ids), "ids": updated_ids, "validity_status": validity_status}


# ---------------------------------------------------------------------------
# Student-facing official catalog textbooks selector (common + specialist)
# ---------------------------------------------------------------------------


async def list_student_catalog_textbooks(
    session: AsyncSession,
    *,
    grade_number: int,
    branch_code: str | None = None,
    field_code: str | None = None,
    academic_year_code: str | None = None,
    include_optional: bool = True,
    audience_variant: str | None = None,
) -> dict[str, Any]:
    """Return active catalog textbooks for a student's grade/track/program.

    For grades 1–9 returns grade-scoped textbooks (rejecting branch/field).
    For grades 10–12 returns BOTH branch-wide common textbooks (`branch_common`)
    AND program-specific specialist textbooks (`program_specialist`), enriched
    with official `national_code`, `source_url`/`official_url`, validity status,
    and uploaded PDF edition readiness (`books`).
    """
    if not 1 <= grade_number <= 12:
        raise HTTPException(status_code=422, detail="شمارهٔ پایه باید بین ۱ تا ۱۲ باشد.")
    if audience_variant and audience_variant not in VALID_AUDIENCE_VARIANTS:
        raise HTTPException(status_code=422, detail="گونهٔ مخاطب نامعتبر است.")

    year = await _resolve_year(session, academic_year_code)
    grade = await session.scalar(select(Grade).where(Grade.number == grade_number))
    if grade is None:
        raise HTTPException(status_code=404, detail=f"پایهٔ {grade_number} یافت نشد.")

    branch: EducationBranch | None = None
    program: FieldOfStudy | None = None
    program_avail: ProgramAvailability | None = None

    b_code = (branch_code or "").strip() or None
    f_code = (field_code or "").strip() or None

    if grade_number < 10:
        if b_code or f_code:
            raise HTTPException(
                status_code=422,
                detail="پایه‌های ۱ تا ۹ شاخه و رشته ندارند.",
            )
    else:
        if f_code:
            program = await session.scalar(
                select(FieldOfStudy).where(FieldOfStudy.code == f_code, FieldOfStudy.is_active.is_(True))
            )
            if program is None:
                raise HTTPException(status_code=404, detail=f"رشتهٔ «{f_code}» یافت نشد.")
            branch = await session.get(EducationBranch, program.branch_id)
            if b_code and branch and branch.code != b_code:
                raise HTTPException(
                    status_code=422,
                    detail="رشتهٔ انتخاب‌شده با شاخهٔ ارسالی همخوانی ندارد.",
                )
            program_avail = await session.scalar(
                select(ProgramAvailability).where(
                    ProgramAvailability.field_of_study_id == program.id,
                    ProgramAvailability.academic_year_id == year.id,
                )
            )
        elif b_code:
            branch = await session.scalar(
                select(EducationBranch).where(EducationBranch.code == b_code, EducationBranch.is_active.is_(True))
            )
            if branch is None:
                raise HTTPException(status_code=404, detail=f"شاخهٔ «{b_code}» یافت نشد.")

    stmt = (
        select(CatalogCourseTextbook, CatalogTextbook)
        .join(CatalogTextbook, CatalogTextbook.id == CatalogCourseTextbook.textbook_id)
        .where(
            CatalogCourseTextbook.academic_year_id == year.id,
            CatalogCourseTextbook.grade_id == grade.id,
            CatalogTextbook.archived_at.is_(None),
        )
    )
    if grade_number < 10:
        stmt = stmt.where(
            CatalogCourseTextbook.branch_id.is_(None),
            CatalogCourseTextbook.field_of_study_id.is_(None),
        )
    elif program is not None and branch is not None:
        stmt = stmt.where(
            or_(
                CatalogCourseTextbook.field_of_study_id == program.id,
                (CatalogCourseTextbook.branch_id == branch.id)
                & (CatalogCourseTextbook.field_of_study_id.is_(None)),
            )
        )
    elif branch is not None:
        stmt = stmt.where(
            CatalogCourseTextbook.branch_id == branch.id,
            CatalogCourseTextbook.field_of_study_id.is_(None),
        )
    else:
        stmt = stmt.where(
            CatalogCourseTextbook.branch_id.is_(None),
            CatalogCourseTextbook.field_of_study_id.is_(None),
        )

    if not include_optional:
        stmt = stmt.where(CatalogCourseTextbook.is_mandatory.is_(True))
    if audience_variant:
        stmt = stmt.where(
            CatalogTextbook.audience_variant.in_(("general", audience_variant))
        )

    joined = (await session.execute(stmt)).all()

    # Deduplicate per textbook_id, preferring program_specialist link if both exist
    by_tb: dict[int, tuple[CatalogCourseTextbook, CatalogTextbook, str]] = {}
    for link, tb in joined:
        if grade_number < 10:
            scope_level = "grade"
        elif link.field_of_study_id is not None:
            scope_level = "program_specialist"
        else:
            scope_level = "branch_common"
        prev = by_tb.get(tb.id)
        if prev is None or (prev[2] != "program_specialist" and scope_level == "program_specialist"):
            by_tb[tb.id] = (link, tb, scope_level)

    tb_ids = list(by_tb.keys())
    editions_by_tb: dict[int, list[Book]] = defaultdict(list)
    if tb_ids:
        editions = (
            await session.scalars(
                select(Book).where(Book.catalog_textbook_id.in_(tb_ids))
            )
        ).all()
        for ed in editions:
            if ed.catalog_textbook_id is not None:
                editions_by_tb[ed.catalog_textbook_id].append(ed)

    scope_rank = {"program_specialist": 0, "branch_common": 1, "grade": 0}
    ordered = sorted(
        by_tb.values(),
        key=lambda row: (scope_rank.get(row[2], 2), 0 if row[0].is_mandatory else 1, row[1].title_fa),
    )

    items: list[dict[str, Any]] = []
    specialist_count = 0
    common_count = 0
    for link, tb, scope_level in ordered:
        if scope_level == "program_specialist":
            specialist_count += 1
        elif scope_level == "branch_common":
            common_count += 1
        eds = editions_by_tb.get(tb.id, [])
        ready_ids = [ed.id for ed in eds if ed.status == BookStatus.ready]
        items.append(
            {
                "id": tb.id,
                "slug": tb.slug,
                "title_fa": tb.title_fa,
                "title_en": tb.title_en,
                "national_code": tb.national_code,
                "source_url": tb.source_url,
                "official_url": tb.source_url,
                "is_official_domain": is_official_education_url(tb.source_url),
                "textbook_kind": tb.textbook_kind,
                "audience_variant": tb.audience_variant,
                "audience_scope": tb.audience_scope,
                "implementation_status": tb.implementation_status,
                "geographic_scope": tb.geographic_scope,
                "alternative_group": tb.alternative_group,
                "validity_status": tb.validity_status,
                "is_mandatory": link.is_mandatory,
                "scope_level": scope_level,
                "scope_code": link.scope_code,
                "note": link.note,
                "edition_count": len(eds),
                "has_ready_edition": bool(ready_ids),
                "ready_book_ids": ready_ids,
            }
        )

    return {
        "academic_year_code": year.code,
        "grade_number": grade.number,
        "grade_title": grade.title,
        "branch_code": branch.code if branch else None,
        "branch_title": branch.title if branch else None,
        "field_code": program.code if program else None,
        "field_title": program.title if program else None,
        "program_validity_status": program_avail.validity_status if program_avail else None,
        "program_source_url": program_avail.source_url if program_avail else None,
        "total": len(items),
        "specialist_count": specialist_count,
        "common_count": common_count,
        "items": items,
    }
