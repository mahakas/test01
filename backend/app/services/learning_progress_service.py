"""Phase 13 — Personal Curriculum Evidence Coverage (read-only vertical slice).

A personal, evidence-based view of curriculum progress for one student over the
REAL catalog structure of one book:

``Book → Chapter (CurriculumUnit) → LearningObjective → LearningEvidence``

Repository audit (2026-11-25) that this slice is built on:

- ``CurriculumUnit`` has **no** ``book_id`` — the canonical chapter tree is
  grade/subject scoped. The established Book↔Objective contract lives in
  ``mastery_service.objective_tree``: unit matches the book's grade, academic
  year scope and branch/field scope, and relevance is authoritative page
  mapping (``BookPageObjective``) when present, else the book's linked
  subjects (``BookCurriculumLink``). This service mirrors those exact
  conditions so the "Eligible Objectives" denominator is the same set the
  existing mastery contract produces (proven by a set-equality test).
- A "chapter" here is the canonical ``CurriculumUnit`` (``unit_type ==
  "chapter"`` or the nearest chapter ancestor of the objective's unit) —
  NOT ``BookPage.chapter_number``, which is PDF layout without an objective
  relation.
- ``LearningEvidence`` (``curriculum.py``) is the current-state evidence
  store: ``observed_at``/``created_at`` are real timestamps; upserts of an
  existing row are revisions without a revision identifier and emit no
  events, so the Learning Events ledger is NOT a change history of evidence.
  This view reads the table only — it never reconstructs history from
  events (ADR §4-B) and emits nothing (read-only).

Evidence Coverage counts objectives with at least one evidence record owned
by the current user. **Having evidence is not mastery** — no mastery score,
threshold or status is computed here (ADR §6, §11).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.curriculum import (
    AcademicYear,
    Book,
    BookCurriculumLink,
    BookPage,
    BookPageObjective,
    CurriculumUnit,
    LearningEvidence,
    LearningObjective,
    PageStatus,
    Subject,
)
from app.services.curriculum_access import is_student_visible_book

# §9: caps from day one. Pagination bounds live in the API layer; these bound
# the resolved structure sizes in one response.
MAX_CHAPTERS = 100
MAX_UNVERIFIABLE_LISTED = 50
DEFAULT_OBJECTIVES_LIMIT = 20
MAX_OBJECTIVES_LIMIT = 100


def _coverage(percent_numerator: int, denominator: int) -> float | None:
    """Coverage percent, or None when the denominator is not (yet) provable.

    The eligible-objective set is complete by construction (same authoritative
    conditions as ``objective_tree``), so the only "incomplete" case is a book
    whose curriculum structure has not been established at all (denominator 0).
    """
    if denominator <= 0:
        return None
    return round(percent_numerator / denominator * 100, 1)


async def _eligible_rows(
    session: AsyncSession, book: Book
) -> tuple[list[Any], str | None]:
    """Objectives eligible for ``book`` under the established contract.

    Mirrors ``mastery_service.objective_tree`` exactly: grade match, active
    unit/objective, academic-year scope, branch/field scope, subject links via
    ``BookCurriculumLink``, and authoritative ``BookPageObjective`` page
    mappings when present. Returns ``(rows, year_code)`` with rows of
    ``(LearningObjective, CurriculumUnit, Subject)`` ordered like the existing
    tree (``Subject.title, unit.sort_order, objective.code``).
    """
    year_code = None
    if book.academic_year_id is not None:
        year = await session.get(AcademicYear, book.academic_year_id)
        year_code = year.code if year is not None else None
    scope_condition = (
        CurriculumUnit.scope_code.in_([year_code, "unspecified"])
        if year_code
        else CurriculumUnit.scope_code == "unspecified"
    )
    book_links = (
        await session.scalars(
            select(BookCurriculumLink).where(BookCurriculumLink.book_id == book.id)
        )
    ).all()
    subject_ids = {link.subject_id for link in book_links if link.subject_id is not None}
    branch_terms = []
    for link in book_links:
        if link.branch_id is None:
            continue
        branch_conditions = [CurriculumUnit.branch_id == link.branch_id]
        if link.field_of_study_id is None:
            branch_conditions.append(CurriculumUnit.field_of_study_id.is_(None))
        else:
            branch_conditions.append(
                or_(
                    CurriculumUnit.field_of_study_id == link.field_of_study_id,
                    CurriculumUnit.field_of_study_id.is_(None),
                )
            )
        branch_terms.append(and_(*branch_conditions))
    branch_scope_condition = (
        or_(
            and_(CurriculumUnit.branch_id.is_(None), CurriculumUnit.field_of_study_id.is_(None)),
            *branch_terms,
        )
        if branch_terms
        else and_(CurriculumUnit.branch_id.is_(None), CurriculumUnit.field_of_study_id.is_(None))
    )
    mapped_objective_ids = set(
        (
            await session.scalars(
                select(BookPageObjective.objective_id)
                .join(BookPage, BookPageObjective.book_page_id == BookPage.id)
                .join(LearningObjective, BookPageObjective.objective_id == LearningObjective.id)
                .join(CurriculumUnit, LearningObjective.unit_id == CurriculumUnit.id)
                .where(
                    BookPage.book_id == book.id,
                    BookPage.status == PageStatus.done,
                    CurriculumUnit.grade_id == book.grade_id,
                    CurriculumUnit.is_active.is_(True),
                    LearningObjective.is_active.is_(True),
                    scope_condition,
                    branch_scope_condition,
                    CurriculumUnit.subject_id.in_(subject_ids) if subject_ids else True,
                    (
                        or_(
                            CurriculumUnit.academic_year_id.is_(None),
                            CurriculumUnit.academic_year_id == book.academic_year_id,
                        )
                        if book.academic_year_id is not None
                        else CurriculumUnit.academic_year_id.is_(None)
                    ),
                )
            )
        ).all()
    )
    # Page-to-objective mappings are authoritative when present — same rule as
    # the existing mastery tree (an OR with subject-wide objectives would
    # nullify these mappings and widen coverage).
    relevance_terms = []
    if mapped_objective_ids:
        relevance_terms.append(LearningObjective.id.in_(mapped_objective_ids))
    elif subject_ids:
        relevance_terms.append(CurriculumUnit.subject_id.in_(subject_ids))
    if not relevance_terms:
        return [], year_code

    rows = (
        await session.execute(
            select(LearningObjective, CurriculumUnit, Subject)
            .join(CurriculumUnit, LearningObjective.unit_id == CurriculumUnit.id)
            .join(Subject, CurriculumUnit.subject_id == Subject.id)
            .where(
                CurriculumUnit.grade_id == book.grade_id,
                CurriculumUnit.is_active.is_(True),
                LearningObjective.is_active.is_(True),
                scope_condition,
                (
                    and_(
                        CurriculumUnit.academic_year_id.is_(None),
                        CurriculumUnit.scope_code == "unspecified",
                    )
                    if book.academic_year_id is None
                    else and_(
                        or_(
                            CurriculumUnit.academic_year_id.is_(None),
                            CurriculumUnit.academic_year_id == book.academic_year_id,
                        ),
                        scope_condition,
                    )
                ),
                branch_scope_condition,
                or_(*relevance_terms),
            )
            .order_by(Subject.title, CurriculumUnit.sort_order, LearningObjective.code)
        )
    ).all()
    return list(rows), year_code


async def _resolve_chapter(
    session: AsyncSession, unit: CurriculumUnit
) -> CurriculumUnit:
    """Walk up to the nearest chapter unit (the objective's own unit if it is
    already a chapter). Parent chains are short (chapter → lesson); the loop is
    bounded defensively."""
    current = unit
    for _depth in range(10):
        if current.unit_type == "chapter" or current.parent_id is None:
            return current
        parent = await session.get(CurriculumUnit, current.parent_id)
        if parent is None:
            return current
        current = parent
    return current


async def _aggregate_evidence(
    session: AsyncSession, *, user_id: str, book_id: int, objective_ids: list[int]
) -> tuple[dict[int, int], dict[int, str | None], dict[int, dict[str, int]]]:
    """Per-objective evidence aggregates computed by the DATABASE (§13).

    Three grouped queries — counts, latest observation and per-source-type
    counts — never the evidence rows themselves. Ownership is enforced in the
    WHERE clause (``user_id`` + ``book_id``)."""
    if not objective_ids:
        return {}, {}, {}
    count_rows = (
        await session.execute(
            select(
                LearningEvidence.objective_id,
                func.count(LearningEvidence.id),
                func.max(LearningEvidence.observed_at),
            )
            .where(
                LearningEvidence.user_id == user_id,
                LearningEvidence.book_id == book_id,
                LearningEvidence.objective_id.in_(objective_ids),
            )
            .group_by(LearningEvidence.objective_id)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in count_rows}
    latest = {row[0]: row[2] for row in count_rows}
    source_rows = (
        await session.execute(
            select(
                LearningEvidence.objective_id,
                LearningEvidence.source_type,
                func.count(LearningEvidence.id),
            )
            .where(
                LearningEvidence.user_id == user_id,
                LearningEvidence.book_id == book_id,
                LearningEvidence.objective_id.in_(objective_ids),
            )
            .group_by(LearningEvidence.objective_id, LearningEvidence.source_type)
        )
    ).all()
    by_source: dict[int, dict[str, int]] = {}
    for objective_id, source_type, count in source_rows:
        by_source.setdefault(objective_id, {})[source_type] = int(count)
    return counts, latest, by_source


def _objective_node(
    objective: LearningObjective,
    unit: CurriculumUnit,
    subject: Subject,
    *,
    evidence_count: int,
    latest_observed_at: Any,
    by_source: dict[str, int],
) -> dict[str, Any]:
    """Safe per-objective payload (ADR §7): structure identity, evidence
    counters and source-type summary only — no score, rubric, feedback,
    review note, prompt or page content."""
    return {
        "id": objective.id,
        "code": objective.code,
        "title": objective.title,
        "competency_type": objective.competency_type,
        "assessment_profile": objective.assessment_profile,
        "unit": {"id": unit.id, "code": unit.code, "title": unit.title, "type": unit.unit_type},
        "subject": {"code": subject.code, "title": subject.title},
        "status": "evidence_recorded" if evidence_count > 0 else "no_evidence",
        "evidence_count": evidence_count,
        "latest_observed_at": latest_observed_at.isoformat() if latest_observed_at else None,
        "source_summary": [
            {"source_type": source_type, "count": count}
            for source_type, count in sorted(by_source.items())
        ],
    }


async def _chapter_index(
    session: AsyncSession, rows: list[Any]
) -> dict[int, CurriculumUnit]:
    """Map each eligible objective's unit to its resolved chapter unit."""
    chapter_by_unit_id: dict[int, CurriculumUnit] = {}
    units_by_id: dict[int, CurriculumUnit] = {}
    pending: set[int] = set()
    for _objective, unit, _subject in rows:
        units_by_id[unit.id] = unit
        pending.add(unit.id)
    # Fetch ancestor chains level by level (catalog metadata, bounded depth).
    for _level in range(10):
        if not pending:
            break
        parents_needed = {
            units_by_id[uid].parent_id
            for uid in pending
            if units_by_id[uid].unit_type != "chapter" and units_by_id[uid].parent_id is not None
        }
        parents_needed -= set(units_by_id)
        if not parents_needed:
            break
        for parent in (
            await session.scalars(
                select(CurriculumUnit).where(CurriculumUnit.id.in_(parents_needed))
            )
        ):
            units_by_id[parent.id] = parent
        pending = parents_needed
    for _objective, unit, _subject in rows:
        current = unit
        for _depth in range(10):
            if current.unit_type == "chapter" or current.parent_id is None:
                break
            parent = units_by_id.get(current.parent_id)
            if parent is None:
                break
            current = parent
        chapter_by_unit_id[unit.id] = current
    return chapter_by_unit_id


async def book_evidence_overview(
    session: AsyncSession, *, user_id: str, book_id: int
) -> dict[str, Any]:
    """Level 1 — Book Evidence Overview (counters + chapter list)."""
    book = await session.get(Book, book_id)
    if not is_student_visible_book(book):
        raise HTTPException(status_code=404, detail="کتاب آماده و منتشرشده یافت نشد.")

    rows, year_code = await _eligible_rows(session, book)
    if not rows:
        return {
            "book": {"id": book.id, "title": book.title},
            "academic_year_code": year_code,
            "eligible_objectives": 0,
            "objectives_with_evidence": 0,
            "objectives_without_evidence": 0,
            "evidence_records": 0,
            "unverifiable_evidence_records": 0,
            "coverage_percent": None,
            "coverage_available": False,
            "message": "برای این کتاب هنوز درس یا پیوند هدف یادگیری وارد نشده است.",
            "chapters": [],
            "unverifiable_objectives": [],
        }

    eligible_ids = [objective.id for objective, _unit, _subject in rows]
    counts, latest, by_source = await _aggregate_evidence(
        session, user_id=user_id, book_id=book.id, objective_ids=eligible_ids
    )

    # Evidence that exists for this user/book but on objectives the current
    # contract cannot verify (deactivated objective/unit, scope drift, …) —
    # reported separately, never counted into coverage (ADR §5.1, §6).
    unverifiable_counts, _unverifiable_latest, unverifiable_sources = (
        await _aggregate_not_eligible(session, user_id=user_id, book_id=book.id,
                                      eligible_ids=eligible_ids)
    )

    with_evidence = sum(1 for oid in eligible_ids if counts.get(oid, 0) > 0)
    chapters_map: dict[int, dict[str, Any]] = {}
    chapter_by_unit_id = await _chapter_index(session, rows)
    for objective, unit, _subject in rows:
        chapter = chapter_by_unit_id[unit.id]
        entry = chapters_map.setdefault(
            chapter.id,
            {
                "chapter_id": chapter.id,
                "code": chapter.code,
                "title": chapter.title,
                "unit_type": chapter.unit_type,
                "eligible_objectives": 0,
                "objectives_with_evidence": 0,
                "evidence_records": 0,
                "coverage_percent": None,
            },
        )
        entry["eligible_objectives"] += 1
        if counts.get(objective.id, 0) > 0:
            entry["objectives_with_evidence"] += 1
        entry["evidence_records"] += counts.get(objective.id, 0)
    chapters = sorted(chapters_map.values(), key=lambda c: (c["title"], c["chapter_id"]))
    for entry in chapters:
        entry["coverage_percent"] = _coverage(
            entry["objectives_with_evidence"], entry["eligible_objectives"]
        )
    truncated = len(chapters) > MAX_CHAPTERS
    if truncated:
        chapters = chapters[:MAX_CHAPTERS]

    eligible_count = len(eligible_ids)
    return {
        "book": {"id": book.id, "title": book.title},
        "academic_year_code": year_code,
        "eligible_objectives": eligible_count,
        "objectives_with_evidence": with_evidence,
        "objectives_without_evidence": eligible_count - with_evidence,
        "evidence_records": sum(counts.values()),
        "unverifiable_evidence_records": sum(unverifiable_counts.values()),
        "coverage_percent": _coverage(with_evidence, eligible_count),
        "coverage_available": True,
        "chapters_truncated": truncated,
        "chapters": chapters,
        "unverifiable_objectives": await _unverifiable_nodes(
            session, unverifiable_counts, unverifiable_sources
        ),
    }


async def _aggregate_not_eligible(
    session: AsyncSession, *, user_id: str, book_id: int, eligible_ids: list[int]
) -> tuple[dict[int, int], dict[int, Any], dict[int, dict[str, int]]]:
    """Aggregates for evidence rows outside the eligible set (single grouped
    query with a NOT IN filter — the aggregation stays in the database)."""
    not_rows = (
        await session.execute(
            select(
                LearningEvidence.objective_id,
                func.count(LearningEvidence.id),
                func.max(LearningEvidence.observed_at),
            )
            .where(
                LearningEvidence.user_id == user_id,
                LearningEvidence.book_id == book_id,
                LearningEvidence.objective_id.not_in(eligible_ids),
            )
            .group_by(LearningEvidence.objective_id)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in not_rows}
    latest = {row[0]: row[2] for row in not_rows}
    source_rows = (
        await session.execute(
            select(
                LearningEvidence.objective_id,
                LearningEvidence.source_type,
                func.count(LearningEvidence.id),
            )
            .where(
                LearningEvidence.user_id == user_id,
                LearningEvidence.book_id == book_id,
                LearningEvidence.objective_id.not_in(eligible_ids),
            )
            .group_by(LearningEvidence.objective_id, LearningEvidence.source_type)
        )
    ).all()
    by_source: dict[int, dict[str, int]] = {}
    for objective_id, source_type, count in source_rows:
        by_source.setdefault(objective_id, {})[source_type] = int(count)
    return counts, latest, by_source


async def _unverifiable_nodes(
    session: AsyncSession,
    counts: dict[int, int],
    by_source: dict[int, dict[str, int]],
) -> list[dict[str, Any]]:
    """Objectives holding evidence but failing the current eligibility
    contract → ``not_available`` (ADR §6). Listed bounded, never counted."""
    if not counts:
        return []
    nodes: list[dict[str, Any]] = []
    for objective in (
        await session.scalars(
            select(LearningObjective).where(LearningObjective.id.in_(list(counts)))
        )
    ):
        nodes.append(
            {
                "id": objective.id,
                "code": objective.code,
                "title": objective.title,
                "status": "not_available",
                "evidence_count": counts[objective.id],
                "source_summary": [
                    {"source_type": source_type, "count": count}
                    for source_type, count in sorted(by_source.get(objective.id, {}).items())
                ],
            }
        )
    nodes.sort(key=lambda node: node["code"])
    return nodes[:MAX_UNVERIFIABLE_LISTED]


async def chapter_evidence_overview(
    session: AsyncSession, *, user_id: str, book_id: int, chapter_id: int,
    limit: int = 20, offset: int = 0,
) -> dict[str, Any]:
    """Level 2 — Chapter Evidence Overview with paginated objectives."""
    limit = max(1, min(int(limit), MAX_OBJECTIVES_LIMIT))
    offset = max(0, int(offset))
    book = await session.get(Book, book_id)
    if not is_student_visible_book(book):
        raise HTTPException(status_code=404, detail="کتاب آماده و منتشرشده یافت نشد.")

    rows, _year_code = await _eligible_rows(session, book)
    chapter_by_unit_id = await _chapter_index(session, rows)
    chapter_rows = [
        (objective, unit, subject)
        for objective, unit, subject in rows
        if chapter_by_unit_id[unit.id].id == chapter_id
    ]
    if not chapter_rows:
        # Either an unknown unit or a unit that carries no eligible objective
        # for this book — both are "no such chapter in this book's structure".
        raise HTTPException(status_code=404, detail="فصل مورد نظر در ساختار این کتاب یافت نشد.")
    chapter_unit = chapter_by_unit_id[chapter_rows[0][1].id]

    chapter_rows.sort(key=lambda r: (r[1].sort_order, r[0].code))
    total = len(chapter_rows)
    page_rows = chapter_rows[offset : offset + limit]
    eligible_ids = [objective.id for objective, _unit, _subject in chapter_rows]
    counts, latest, by_source = await _aggregate_evidence(
        session, user_id=user_id, book_id=book.id, objective_ids=eligible_ids
    )
    objectives = [
        _objective_node(
            objective, unit, subject,
            evidence_count=counts.get(objective.id, 0),
            latest_observed_at=latest.get(objective.id),
            by_source=by_source.get(objective.id, {}),
        )
        for objective, unit, subject in page_rows
    ]
    with_evidence = sum(1 for oid in eligible_ids if counts.get(oid, 0) > 0)
    return {
        "book": {"id": book.id, "title": book.title},
        "chapter": {
            "chapter_id": chapter_unit.id,
            "code": chapter_unit.code,
            "title": chapter_unit.title,
        },
        "eligible_objectives": total,
        "objectives_with_evidence": with_evidence,
        "objectives_without_evidence": total - with_evidence,
        "evidence_records": sum(counts.values()),
        "coverage_percent": _coverage(with_evidence, total),
        "objectives": objectives,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": total,
            "has_more": offset + limit < total,
        },
    }
