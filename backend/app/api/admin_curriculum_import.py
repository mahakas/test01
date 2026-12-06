"""Admin curriculum catalog import & mastery evidence review routes (Phase 1 — T1.3)."""

from __future__ import annotations

from app.db.session import get_session
from app.models.auth import User
from app.models.curriculum import (
    AcademicYear,
    Book,
    BookCurriculumLink,
    BookPage,
    BookPageObjective,
    CurriculumUnit,
    EducationBranch,
    FieldOfStudy,
    Grade,
    LearningEvidence,
    LearningObjective,
    ObjectivePrerequisite,
    PageStatus,
    Subject,
)
from app.services.curriculum_access import is_student_visible_book
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal

from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

class CurriculumFieldInput(BaseModel):
    branch_code: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)
    sort_order: int = 0
    is_active: bool = True


class AcademicYearInput(BaseModel):
    code: str = Field(min_length=1, max_length=24)
    title: str = Field(min_length=1, max_length=80)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool = False


class SubjectInput(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    description: str | None = None
    is_active: bool = True


class LearningObjectiveInput(BaseModel):
    code: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    competency_type: str = "knowledge"
    assessment_profile: Literal["qualitative_descriptive", "written", "performance", "mixed"] = "mixed"
    source_url: str | None = None
    prerequisites: list[str] = Field(default_factory=list)


class CurriculumUnitInput(BaseModel):
    grade_number: int = Field(ge=1, le=12)
    subject_code: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=255)
    unit_type: Literal["chapter", "lesson", "topic", "skill"] = "chapter"
    parent_code: str | None = None
    academic_year_code: str | None = Field(default=None, max_length=24)
    branch_code: str | None = Field(default=None, max_length=64)
    field_code: str | None = Field(default=None, max_length=64)
    sort_order: int = 0
    source_url: str | None = None
    objectives: list[LearningObjectiveInput] = Field(default_factory=list)


class BookPageObjectiveInput(BaseModel):
    book_id: int = Field(gt=0)
    pdf_page_index: int = Field(ge=0)
    objective_code: str = Field(min_length=1, max_length=160)
    relevance: int = Field(default=100, ge=0, le=100)


class CurriculumCatalogImportBody(BaseModel):
    academic_years: list[AcademicYearInput] = Field(default_factory=list)
    fields: list[CurriculumFieldInput] = Field(default_factory=list)
    subjects: list[SubjectInput] = Field(default_factory=list)
    units: list[CurriculumUnitInput] = Field(default_factory=list)
    page_objectives: list[BookPageObjectiveInput] = Field(default_factory=list)


class LearningEvidenceReviewBody(BaseModel):
    verification_status: Literal["verified", "rejected"]
    review_note: str | None = Field(default=None, max_length=2000)


@router.get("/mastery/evidence")
async def list_learning_evidence(
    user_id: str | None = Query(default=None, max_length=36),
    book_id: int | None = Query(default=None, ge=1),
    verification_status: Literal["unverified", "verified", "rejected", "all"] = Query(default="unverified"),
    limit: int = Query(default=100, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Admin queue for reviewing student-submitted evidence, scoped to its edition."""
    statement = (
        select(LearningEvidence, User, Book, LearningObjective, CurriculumUnit, Subject, BookPage)
        .join(User, LearningEvidence.user_id == User.id)
        .join(LearningObjective, LearningEvidence.objective_id == LearningObjective.id)
        .join(CurriculumUnit, LearningObjective.unit_id == CurriculumUnit.id)
        .join(Subject, CurriculumUnit.subject_id == Subject.id)
        .outerjoin(Book, LearningEvidence.book_id == Book.id)
        .outerjoin(BookPage, LearningEvidence.book_page_id == BookPage.id)
        .order_by(LearningEvidence.observed_at.desc(), LearningEvidence.id.desc())
        .limit(limit)
    )
    if user_id:
        statement = statement.where(LearningEvidence.user_id == user_id)
    if book_id is not None:
        statement = statement.where(LearningEvidence.book_id == book_id)
    if verification_status != "all":
        statement = statement.where(LearningEvidence.verification_status == verification_status)

    rows = (await session.execute(statement)).all()
    items = []
    for evidence, student, book, objective, unit, subject, page in rows:
        items.append({
            "id": evidence.id,
            "user_id": student.id,
            "student_name": student.full_name or student.phone_number,
            "student_grade": student.grade_level,
            "book_id": evidence.book_id,
            "book_title": book.title if book is not None else None,
            "academic_year_id": book.academic_year_id if book is not None else None,
            "edition_label": book.edition_label if book is not None else None,
            "objective_id": objective.id,
            "objective_code": objective.code,
            "objective_title": objective.title,
            "unit_title": unit.title,
            "subject_title": subject.title,
            "source_type": evidence.source_type,
            "source_ref": evidence.source_ref,
            "score": evidence.score,
            "qualitative_level": evidence.qualitative_level,
            "rubric": dict(evidence.rubric_json or {}),
            "verification_status": evidence.verification_status,
            "feedback": evidence.feedback,
            "review_note": evidence.review_note,
            "reviewed_by": evidence.reviewed_by,
            "pdf_page_index": page.pdf_page_index if page is not None else None,
            "printed_page_number": page.printed_page_number if page is not None else None,
            "observed_at": evidence.observed_at.isoformat() if evidence.observed_at else None,
            "reviewed_at": evidence.reviewed_at.isoformat() if evidence.reviewed_at else None,
        })
    return {"total": len(items), "items": items}


@router.patch("/mastery/evidence/{evidence_id}/review")
async def review_learning_evidence(
    evidence_id: int,
    body: LearningEvidenceReviewBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    evidence = await session.scalar(
        select(LearningEvidence)
        .where(LearningEvidence.id == evidence_id)
        .with_for_update()
    )
    if evidence is None:
        raise HTTPException(status_code=404, detail="learning evidence not found")
    if evidence.verification_status != "unverified":
        raise HTTPException(
            status_code=409,
            detail="این شاهد قبلاً بازبینی شده است و بازبینی مجدد آن از این مسیر مجاز نیست.",
        )
    review_note = (body.review_note or "").strip()
    if body.verification_status == "rejected" and not review_note:
        raise HTTPException(
            status_code=422,
            detail="برای رد شاهد یادگیری، ثبت دلیل بازبینی الزامی است.",
        )

    # A positive decision is possible only for evidence attached to an
    # approved edition and an active curriculum objective in the same scope.
    book = await session.get(Book, evidence.book_id) if evidence.book_id is not None else None
    objective = await session.get(LearningObjective, evidence.objective_id)
    unit = await session.get(CurriculumUnit, objective.unit_id) if objective is not None else None
    if body.verification_status == "verified":
        if not is_student_visible_book(book) or objective is None or unit is None:
            raise HTTPException(
                status_code=409,
                detail="برای تأیید شاهد، کتاب رسمیِ منتشرشده و هدف برنامهٔ درسی معتبر الزامی است.",
            )
        if not objective.is_active or not unit.is_active or unit.grade_id != book.grade_id:
            raise HTTPException(
                status_code=409,
                detail="هدف یادگیری با پایه یا وضعیت کتاب انتخاب‌شده سازگار نیست.",
            )
        if unit.academic_year_id not in {None, book.academic_year_id}:
            raise HTTPException(
                status_code=409,
                detail="هدف یادگیری متعلق به سال تحصیلی این نسخهٔ کتاب نیست.",
            )
        academic_year = (
            await session.get(AcademicYear, book.academic_year_id)
            if book.academic_year_id is not None
            else None
        )
        if academic_year is not None and unit.scope_code not in {academic_year.code, "unspecified"}:
            raise HTTPException(
                status_code=409,
                detail="دامنهٔ سال تحصیلی هدف یادگیری با نسخهٔ کتاب سازگار نیست.",
            )
        book_links = (
            await session.scalars(
                select(BookCurriculumLink).where(BookCurriculumLink.book_id == book.id)
            )
        ).all()
        subject_ids = {link.subject_id for link in book_links if link.subject_id is not None}
        if not subject_ids or unit.subject_id not in subject_ids:
            raise HTTPException(
                status_code=409,
                detail="برای تأیید شاهد، درس هدف باید صریحاً به همین نسخهٔ کتاب متصل شده باشد.",
            )
        scoped_links = [link for link in book_links if link.branch_id is not None]
        if scoped_links and not (
            (unit.branch_id is None and unit.field_of_study_id is None)
            or any(
                link.branch_id == unit.branch_id
                and (
                    link.field_of_study_id is None
                    or link.field_of_study_id == unit.field_of_study_id
                )
                for link in scoped_links
            )
        ):
            raise HTTPException(
                status_code=409,
                detail="شاخه یا رشتهٔ هدف یادگیری با نسخهٔ کتاب سازگار نیست.",
            )
        page = await session.get(BookPage, evidence.book_page_id) if evidence.book_page_id else None
        if evidence.book_page_id is not None:
            if page is None or page.book_id != book.id or page.status != PageStatus.done:
                raise HTTPException(
                    status_code=409,
                    detail="صفحهٔ منبع شاهد در کتاب انتخاب‌شده آماده یا معتبر نیست.",
                )
            mapped = await session.scalar(
                select(BookPageObjective.id).where(
                    BookPageObjective.book_page_id == page.id,
                    BookPageObjective.objective_id == objective.id,
                )
            )
            if mapped is None:
                raise HTTPException(
                    status_code=409,
                    detail="هدف یادگیری به صفحهٔ منبع این شاهد متصل نیست.",
                )

    identity = getattr(request.state, "admin_identity", None) or {}
    reviewer_id = identity.get("user_id")
    reviewer_kind = str(identity.get("kind") or "admin")
    evidence.verification_status = body.verification_status
    evidence.reviewed_at = datetime.now(timezone.utc)
    evidence.reviewed_by = (f"user:{reviewer_id}" if reviewer_id else reviewer_kind)[:128]
    evidence.review_note = review_note or None
    await session.commit()
    return {
        "evidence_id": evidence.id,
        "verification_status": evidence.verification_status,
        "reviewed_at": evidence.reviewed_at.isoformat() if evidence.reviewed_at else None,
        "reviewed_by": evidence.reviewed_by,
        "review_note": evidence.review_note,
    }




def _validate_objective_unit_reuse(
    existing_unit: CurriculumUnit | None,
    target_unit: CurriculumUnit,
) -> None:
    """Never move a globally-coded objective away from its existing curriculum edition."""
    if existing_unit is None or existing_unit.id != target_unit.id:
        raise HTTPException(
            status_code=409,
            detail=(
                "کد هدف یادگیری قبلاً به واحد یا نسخهٔ برنامهٔ درسی دیگری متصل شده است؛ "
                "برای نسخهٔ جدید، کد یکتای نسخه‌دار تعریف کنید."
            ),
        )


def _prerequisite_scope_is_compatible(
    objective_unit: CurriculumUnit,
    prerequisite_unit: CurriculumUnit,
) -> bool:
    """A prerequisite may be shared upward, but cannot be narrower than its objective."""
    if objective_unit.grade_id != prerequisite_unit.grade_id:
        return False

    if objective_unit.scope_code == "unspecified":
        if prerequisite_unit.scope_code != "unspecified":
            return False
    elif prerequisite_unit.scope_code not in {objective_unit.scope_code, "unspecified"}:
        return False

    if objective_unit.academic_year_id is None:
        if prerequisite_unit.academic_year_id is not None:
            return False
    elif prerequisite_unit.academic_year_id not in {None, objective_unit.academic_year_id}:
        return False

    if objective_unit.branch_id is None:
        if prerequisite_unit.branch_id is not None:
            return False
    elif prerequisite_unit.branch_id not in {None, objective_unit.branch_id}:
        return False

    if objective_unit.field_of_study_id is None:
        if prerequisite_unit.field_of_study_id is not None:
            return False
    elif prerequisite_unit.field_of_study_id not in {None, objective_unit.field_of_study_id}:
        return False

    return True


@router.post("/curriculum/catalog/import")
async def import_curriculum_catalog(
    body: CurriculumCatalogImportBody,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Idempotently import reviewed, official curriculum catalogue rows."""
    counts = {
        "academic_years": 0,
        "fields": 0,
        "subjects": 0,
        "units": 0,
        "objectives": 0,
        "prerequisites": 0,
        "page_objectives": 0,
    }
    if sum(1 for item in body.academic_years if item.is_active) > 1:
        raise HTTPException(status_code=422, detail="در هر بار ورود کاتالوگ فقط یک سال تحصیلی می‌تواند فعال باشد.")
    if any(item.start_date and item.end_date and item.end_date < item.start_date for item in body.academic_years):
        raise HTTPException(status_code=422, detail="تاریخ پایان سال تحصیلی نمی‌تواند پیش از تاریخ آغاز آن باشد.")

    if any(item.is_active for item in body.academic_years):
        await session.execute(update(AcademicYear).values(is_active=False))
    for item in body.academic_years:
        year = await session.scalar(select(AcademicYear).where(AcademicYear.code == item.code))
        if year is None:
            year = AcademicYear(code=item.code, title=item.title)
            session.add(year)
        year.title = item.title
        year.start_date = item.start_date
        year.end_date = item.end_date
        year.is_active = item.is_active
        counts["academic_years"] += 1

    for item in body.fields:
        branch = await session.scalar(
            select(EducationBranch).where(
                EducationBranch.code == item.branch_code,
                EducationBranch.is_active.is_(True),
            )
        )
        if branch is None:
            raise HTTPException(status_code=422, detail=f"شاخهٔ نامعتبر: {item.branch_code}")
        field = await session.scalar(select(FieldOfStudy).where(FieldOfStudy.code == item.code))
        if field is not None and field.branch_id != branch.id:
            raise HTTPException(
                status_code=409,
                detail=f"رشتهٔ {item.code} قبلاً به شاخهٔ دیگری متصل شده است؛ برای حفظ سوابق، کد جدید تعریف کنید.",
            )
        if field is None:
            field = FieldOfStudy(branch_id=branch.id, code=item.code, title=item.title)
            session.add(field)
        field.branch_id = branch.id
        field.title = item.title
        field.sort_order = item.sort_order
        field.is_active = item.is_active
        counts["fields"] += 1

    for item in body.subjects:
        subject = await session.scalar(select(Subject).where(Subject.code == item.code))
        if subject is None:
            subject = Subject(code=item.code, title=item.title)
            session.add(subject)
        subject.title = item.title
        subject.description = item.description
        subject.is_active = item.is_active
        counts["subjects"] += 1

    await session.flush()
    unit_rows: list[tuple[CurriculumUnitInput, CurriculumUnit, Grade, Subject]] = []
    for item in body.units:
        grade = await session.scalar(select(Grade).where(Grade.number == item.grade_number))
        subject = await session.scalar(select(Subject).where(Subject.code == item.subject_code))
        if grade is None:
            raise HTTPException(status_code=404, detail=f"پایه یافت نشد: {item.grade_number}")
        if subject is None or not subject.is_active:
            raise HTTPException(status_code=404, detail=f"درس فعال یافت نشد: {item.subject_code}")
        unit_year = None
        if item.academic_year_code:
            unit_year = await session.scalar(
                select(AcademicYear).where(AcademicYear.code == item.academic_year_code)
            )
            if unit_year is None:
                unit_year = AcademicYear(
                    code=item.academic_year_code,
                    title=f"سال تحصیلی {item.academic_year_code}",
                    is_active=False,
                )
                session.add(unit_year)
                await session.flush()
        unit_scope = unit_year.code if unit_year is not None else "unspecified"
        unit_branch = None
        unit_field = None
        if item.branch_code:
            if grade.number < 10:
                raise HTTPException(status_code=422, detail="شاخه فقط برای پایه‌های ۱۰ تا ۱۲ معتبر است.")
            unit_branch = await session.scalar(
                select(EducationBranch).where(
                    EducationBranch.code == item.branch_code,
                    EducationBranch.is_active.is_(True),
                )
            )
            if unit_branch is None or not unit_branch.min_grade <= grade.number <= unit_branch.max_grade:
                raise HTTPException(status_code=422, detail=f"شاخهٔ نامعتبر برای پایه: {item.branch_code}")
        if item.field_code:
            if unit_branch is None:
                raise HTTPException(status_code=422, detail="برای تعیین رشته، شاخه نیز باید مشخص شود.")
            unit_field = await session.scalar(
                select(FieldOfStudy).where(
                    FieldOfStudy.code == item.field_code,
                    FieldOfStudy.branch_id == unit_branch.id,
                    FieldOfStudy.is_active.is_(True),
                )
            )
            if unit_field is None:
                raise HTTPException(status_code=422, detail=f"رشتهٔ نامعتبر برای شاخه: {item.field_code}")
        unit_stmt = select(CurriculumUnit).where(
            CurriculumUnit.grade_id == grade.id,
            CurriculumUnit.subject_id == subject.id,
            CurriculumUnit.scope_code == unit_scope,
            CurriculumUnit.code == item.code,
        )
        unit_stmt = unit_stmt.where(
            CurriculumUnit.branch_id == unit_branch.id
            if unit_branch is not None
            else CurriculumUnit.branch_id.is_(None)
        )
        unit_stmt = unit_stmt.where(
            CurriculumUnit.field_of_study_id == unit_field.id
            if unit_field is not None
            else CurriculumUnit.field_of_study_id.is_(None)
        )
        unit = await session.scalar(unit_stmt)
        if unit is None:
            unit = CurriculumUnit(
                grade_id=grade.id,
                subject_id=subject.id,
                academic_year_id=unit_year.id if unit_year is not None else None,
                branch_id=unit_branch.id if unit_branch is not None else None,
                field_of_study_id=unit_field.id if unit_field is not None else None,
                scope_code=unit_scope,
                code=item.code,
                title=item.title,
            )
            session.add(unit)
        unit.academic_year_id = unit_year.id if unit_year is not None else None
        unit.branch_id = unit_branch.id if unit_branch is not None else None
        unit.field_of_study_id = unit_field.id if unit_field is not None else None
        unit.scope_code = unit_scope
        unit.title = item.title
        unit.unit_type = item.unit_type
        unit.sort_order = item.sort_order
        unit.source_url = item.source_url
        unit_rows.append((item, unit, grade, subject))
        counts["units"] += 1

    await session.flush()
    objective_prerequisites: list[tuple[int, str]] = []
    for item, unit, grade, subject in unit_rows:
        if item.parent_code:
            parent = await session.scalar(
                select(CurriculumUnit).where(
                    CurriculumUnit.grade_id == grade.id,
                    CurriculumUnit.subject_id == subject.id,
                    CurriculumUnit.scope_code == unit.scope_code,
                    CurriculumUnit.branch_id == unit.branch_id if unit.branch_id is not None else CurriculumUnit.branch_id.is_(None),
                    CurriculumUnit.field_of_study_id == unit.field_of_study_id if unit.field_of_study_id is not None else CurriculumUnit.field_of_study_id.is_(None),
                    CurriculumUnit.code == item.parent_code,
                )
            )
            if parent is None:
                raise HTTPException(status_code=422, detail=f"والد فصل/درس یافت نشد: {item.parent_code}")
            if parent.id == unit.id:
                raise HTTPException(status_code=422, detail="یک واحد درسی نمی‌تواند والد خودش باشد.")
            unit.parent_id = parent.id
        else:
            unit.parent_id = None

        for objective_input in item.objectives:
            objective = await session.scalar(
                select(LearningObjective).where(LearningObjective.code == objective_input.code)
            )
            if objective is None:
                objective = LearningObjective(
                    unit_id=unit.id,
                    code=objective_input.code,
                    title=objective_input.title,
                )
                session.add(objective)
            else:
                existing_unit = await session.get(CurriculumUnit, objective.unit_id)
                _validate_objective_unit_reuse(existing_unit, unit)
            objective.unit_id = unit.id
            objective.title = objective_input.title
            objective.description = objective_input.description
            objective.competency_type = objective_input.competency_type
            profile = objective_input.assessment_profile
            if profile == "mixed" and item.grade_number <= 6:
                profile = "qualitative_descriptive"
            elif profile == "mixed" and objective_input.competency_type in {"skill", "practical"}:
                profile = "performance"
            objective.assessment_profile = profile
            objective.source_url = objective_input.source_url
            counts["objectives"] += 1
            objective_prerequisites.extend((objective_input.code, code) for code in objective_input.prerequisites)

    await session.flush()
    existing_edges = (
        await session.execute(
            select(ObjectivePrerequisite.objective_id, ObjectivePrerequisite.prerequisite_id)
        )
    ).all()
    dependency_graph: dict[int, set[int]] = {}
    for objective_id, prerequisite_id in existing_edges:
        dependency_graph.setdefault(objective_id, set()).add(prerequisite_id)

    def _has_dependency_path(start_id: int, target_id: int) -> bool:
        pending = [start_id]
        visited: set[int] = set()
        while pending:
            current_id = pending.pop()
            if current_id == target_id:
                return True
            if current_id in visited:
                continue
            visited.add(current_id)
            pending.extend(dependency_graph.get(current_id, set()) - visited)
        return False

    for objective_code, prerequisite_code in objective_prerequisites:
        objective = await session.scalar(
            select(LearningObjective).where(LearningObjective.code == objective_code)
        )
        prerequisite = await session.scalar(
            select(LearningObjective).where(LearningObjective.code == prerequisite_code)
        )
        if objective is None or prerequisite is None:
            raise HTTPException(
                status_code=422,
                detail=f"هدف یادگیری یا پیش‌نیاز یافت نشد: {objective_code} ← {prerequisite_code}",
            )
        if objective.id == prerequisite.id:
            raise HTTPException(status_code=422, detail="هدف یادگیری نمی‌تواند پیش‌نیاز خودش باشد.")
        objective_unit = await session.get(CurriculumUnit, objective.unit_id)
        prerequisite_unit = await session.get(CurriculumUnit, prerequisite.unit_id)
        if (
            objective_unit is None
            or prerequisite_unit is None
            or not _prerequisite_scope_is_compatible(objective_unit, prerequisite_unit)
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"پیش‌نیاز {prerequisite_code} از نظر پایه، شاخه، رشته یا سال تحصیلی "
                    f"برای هدف {objective_code} قابل استفاده نیست."
                ),
            )
        exists_link = await session.scalar(
            select(ObjectivePrerequisite.id).where(
                ObjectivePrerequisite.objective_id == objective.id,
                ObjectivePrerequisite.prerequisite_id == prerequisite.id,
            )
        )
        if exists_link is None:
            if _has_dependency_path(prerequisite.id, objective.id):
                raise HTTPException(
                    status_code=422,
                    detail=f"رابطهٔ پیش‌نیاز باعث ایجاد چرخه می‌شود: {objective_code} ← {prerequisite_code}",
                )
            dependency_graph.setdefault(objective.id, set()).add(prerequisite.id)
            session.add(ObjectivePrerequisite(objective_id=objective.id, prerequisite_id=prerequisite.id))
            counts["prerequisites"] += 1

    for item in body.page_objectives:
        page = await session.scalar(
            select(BookPage).where(
                BookPage.book_id == item.book_id,
                BookPage.pdf_page_index == item.pdf_page_index,
                BookPage.status == PageStatus.done,
            )
        )
        objective = await session.scalar(
            select(LearningObjective).where(LearningObjective.code == item.objective_code)
        )
        if page is None:
            raise HTTPException(
                status_code=404,
                detail=f"صفحهٔ {item.pdf_page_index} از کتاب {item.book_id} یافت نشد.",
            )
        if objective is None:
            raise HTTPException(status_code=404, detail=f"هدف یادگیری یافت نشد: {item.objective_code}")
        book = await session.get(Book, item.book_id)
        unit = await session.get(CurriculumUnit, objective.unit_id)
        if book is None or unit is None or unit.grade_id != book.grade_id:
            raise HTTPException(
                status_code=422,
                detail="هدف یادگیری باید متعلق به همان پایهٔ کتاب انتخاب‌شده باشد.",
            )
        scoped_subject_ids = set(
            (
                await session.scalars(
                    select(BookCurriculumLink.subject_id).where(
                        BookCurriculumLink.book_id == item.book_id,
                        BookCurriculumLink.subject_id.is_not(None),
                    )
                )
            ).all()
        )
        if scoped_subject_ids and unit.subject_id not in scoped_subject_ids:
            raise HTTPException(
                status_code=422,
                detail="درس هدف یادگیری با حوزهٔ درسی کتاب سازگار نیست.",
            )
        book_year = await session.get(AcademicYear, book.academic_year_id) if book.academic_year_id else None
        expected_year_code = book_year.code if book_year is not None else None
        if expected_year_code:
            if unit.scope_code not in {expected_year_code, "unspecified"} or unit.academic_year_id not in {
                None,
                book.academic_year_id,
            }:
                raise HTTPException(status_code=422, detail="سال تحصیلی هدف با نسخهٔ کتاب سازگار نیست.")
        elif unit.scope_code != "unspecified" or unit.academic_year_id is not None:
            raise HTTPException(status_code=422, detail="هدف نسخه‌دار به کتاب بدون سال تحصیلی متصل نمی‌شود.")
        if unit.branch_id is not None:
            book_links = (
                await session.scalars(
                    select(BookCurriculumLink).where(BookCurriculumLink.book_id == item.book_id)
                )
            ).all()
            branch_match = any(
                link.branch_id == unit.branch_id
                and (
                    (link.field_of_study_id is None and unit.field_of_study_id is None)
                    or (
                        link.field_of_study_id is not None
                        and (
                            unit.field_of_study_id is None
                            or link.field_of_study_id == unit.field_of_study_id
                        )
                    )
                )
                for link in book_links
            )
            if not branch_match:
                raise HTTPException(status_code=422, detail="شاخه یا رشتهٔ هدف با شاخه یا رشتهٔ کتاب سازگار نیست.")
        mapping = await session.scalar(
            select(BookPageObjective).where(
                BookPageObjective.book_page_id == page.id,
                BookPageObjective.objective_id == objective.id,
            )
        )
        if mapping is None:
            mapping = BookPageObjective(
                book_page_id=page.id,
                objective_id=objective.id,
                relevance=item.relevance,
            )
            session.add(mapping)
        else:
            mapping.relevance = item.relevance
        counts["page_objectives"] += 1

    await session.commit()
    return {"status": "imported", "counts": counts}

