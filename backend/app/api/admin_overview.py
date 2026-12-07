"""Admin preferences, global search & overview dashboard metrics routes (Phase 1 — T1.3)."""

from __future__ import annotations

from app.core.runtime_config import get_runtime_overrides
from app.models.auth import PaymentTransaction, Plan, TokenUsageLog, User, UserFile, UserSession
from app.models.chat import ChatSession
from app.models.curriculum import (
    Book,
    BookCurriculumLink,
    BookPage,
    BookStatus,
    EducationBranch,
    Grade,
    Major,
    PageStatus,
)
from app.services.overview_report_service import (
    OverviewFilterError,
    build_csv_bytes,
    build_overview_report,
    build_print_html,
    filter_options,
    parse_overview_filters,
)
from app.services.curriculum_access import PUBLISHED_CATALOG_STATUSES, QA_STATUS_REJECTED
from app.models.exam import ExamSession
from app.services.account_service import (
    default_preferences,
    merge_preferences,
    normalize_preferences,
)
from app.services.auth_billing_service import get_or_init_billing_settings, utc_iso
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text as sql_text
from typing import Any, Literal
from app.api import admin as _admin

router = APIRouter(dependencies=[Depends(_admin.require_admin)])

class AdminPreferencesPatchBody(BaseModel):
    general: dict[str, Any] | None = None
    appearance: dict[str, Any] | None = None
    notifications: dict[str, Any] | None = None
    privacy: dict[str, Any] | None = None


class AdminPreferencesResetBody(BaseModel):
    section: Literal["all", "general", "appearance", "notifications", "privacy"] = "appearance"


@router.get("/preferences")
async def get_admin_preferences(response: Response) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        await session.commit()
        return {"preferences": normalize_preferences(billing.admin_preferences, strict=False)}


@router.put("/preferences")
async def update_admin_preferences(
    body: AdminPreferencesPatchBody,
    response: Response,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    patch: dict[str, Any] = {}
    for section in ("general", "appearance", "notifications", "privacy"):
        val = getattr(body, section)
        if val is not None:
            patch[section] = val

    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        try:
            updated = merge_preferences(billing.admin_preferences, patch)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        billing.admin_preferences = updated
        await session.commit()
        return {"preferences": updated}


@router.post("/preferences/reset")
async def reset_admin_preferences(
    body: AdminPreferencesResetBody,
    response: Response,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    defaults = default_preferences()
    async with _admin.async_session_factory() as session:
        billing = await get_or_init_billing_settings(session)
        if body.section == "all":
            billing.admin_preferences = defaults
        else:
            current = normalize_preferences(billing.admin_preferences, strict=False)
            current[body.section] = defaults[body.section]
            billing.admin_preferences = current
        await session.commit()
        return {"preferences": normalize_preferences(billing.admin_preferences, strict=False)}


def _build_snippet(text: str | None, term: str, max_len: int = 120) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return ""
    idx = clean.lower().find(term.lower())
    if idx < 0:
        return clean[:max_len] + ("…" if len(clean) > max_len else "")
    start = max(0, idx - 32)
    end = min(len(clean), idx + len(term) + 64)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


@router.get("/search")
async def search_admin(
    response: Response,
    q: str = Query(default="", max_length=120),
    category: Literal["all", "books", "pages", "users", "plans"] = Query("all"),
    limit: int = Query(default=12, ge=1, le=30),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    term = q.strip()
    pattern = f"%{term}%" if term else None
    numeric_term = int(term) if term and term.isdigit() else None

    books_out: list[dict[str, object]] = []
    pages_out: list[dict[str, object]] = []
    users_out: list[dict[str, object]] = []
    plans_out: list[dict[str, object]] = []

    async with _admin.async_session_factory() as session:
        if category in ("all", "books"):
            book_stmt = (
                select(Book, Grade.number, Grade.title, Major.title)
                .join(Grade, Book.grade_id == Grade.id)
                .outerjoin(Major, Book.major_id == Major.id)
            )
            if pattern is not None:
                book_filters = [Book.title.ilike(pattern), Grade.title.ilike(pattern)]
                if numeric_term is not None:
                    book_filters.append(Book.id == numeric_term)
                    book_filters.append(Grade.number == numeric_term)
                book_stmt = book_stmt.where(or_(*book_filters))
            book_rows = (await session.execute(book_stmt.order_by(Book.id.desc()).limit(limit))).all()
            books_out = [
                {
                    "id": book.id,
                    "title": book.title,
                    "grade_number": grade_num,
                    "grade_title": grade_title,
                    "major_title": major_title,
                    "total_pdf_pages": book.total_pdf_pages,
                    "status": book.status.value if hasattr(book.status, "value") else book.status,
                }
                for book, grade_num, grade_title, major_title in book_rows
            ]

        if category in ("all", "pages"):
            page_stmt = select(BookPage, Book.title).join(Book, BookPage.book_id == Book.id)
            if pattern is not None:
                page_filters = [
                    BookPage.chapter_title.ilike(pattern),
                    BookPage.markdown_content.ilike(pattern),
                ]
                if numeric_term is not None:
                    page_filters.append(BookPage.pdf_page_index == numeric_term)
                    page_filters.append(BookPage.printed_page_number == numeric_term)
                page_stmt = page_stmt.where(or_(*page_filters))
            page_rows = (
                await session.execute(
                    page_stmt.order_by(BookPage.book_id.desc(), BookPage.pdf_page_index.asc()).limit(limit)
                )
            ).all()
            pages_out = [
                {
                    "book_id": page.book_id,
                    "book_title": book_title,
                    "pdf_page_index": page.pdf_page_index,
                    "printed_page_number": page.printed_page_number,
                    "chapter_number": page.chapter_number,
                    "chapter_title": page.chapter_title,
                    "status": page.status.value if hasattr(page.status, "value") else page.status,
                    "edited_by_human": bool(page.edited_by_human),
                    "snippet": _build_snippet(page.markdown_content or page.chapter_title, term) if term else _build_snippet(page.markdown_content or page.chapter_title, ""),
                }
                for page, book_title in page_rows
            ]

        if category in ("all", "users"):
            user_stmt = select(User)
            if pattern is not None:
                user_stmt = user_stmt.where(
                    or_(
                        User.phone_number.ilike(pattern),
                        User.full_name.ilike(pattern),
                        User.email.ilike(pattern),
                        User.plan_code.ilike(pattern),
                        User.plan_title.ilike(pattern),
                    )
                )
            user_rows = (await session.scalars(user_stmt.order_by(User.created_at.desc()).limit(limit))).all()
            users_out = [
                {
                    "id": u.id,
                    "phone_number": u.phone_number,
                    "full_name": u.full_name,
                    "plan_code": u.plan_code,
                    "plan_title": u.plan_title,
                    "tokens_remaining": u.tokens_remaining,
                    "is_active": u.is_active,
                }
                for u in user_rows
            ]

        if category in ("all", "plans"):
            plan_stmt = select(Plan)
            if pattern is not None:
                plan_stmt = plan_stmt.where(
                    or_(
                        Plan.name.ilike(pattern),
                        Plan.code.ilike(pattern),
                        Plan.description.ilike(pattern),
                    )
                )
            plan_rows = (await session.scalars(plan_stmt.order_by(Plan.sort_order.asc()).limit(limit))).all()
            plans_out = [
                {
                    "code": p.code,
                    "name": p.name,
                    "price_toman": p.price_toman,
                    "token_quota": p.token_quota,
                    "duration_days": p.duration_days,
                    "is_active": p.is_active,
                }
                for p in plan_rows
            ]

    return {
        "query": term,
        "books": books_out,
        "pages": pages_out,
        "users": users_out,
        "plans": plans_out,
    }


# ---------------------------------------------------------------------------
# All-in-one Admin Control Center: Overview, Book Lifecycle, Sessions & AI/Gateways
# ---------------------------------------------------------------------------


@router.get("/overview")
async def get_admin_overview(
    response: Response,
    date_from: str | None = Query(default=None, max_length=40, description="ISO date/datetime range start (UTC)"),
    date_to: str | None = Query(default=None, max_length=40, description="ISO date/datetime range end (UTC)"),
    role: str | None = Query(default=None, max_length=32),
    grade: int | None = Query(default=None, ge=1, le=12),
    branch: str | None = Query(default=None, max_length=64),
    provider: str | None = Query(default=None, max_length=32),
    capability: str | None = Query(default=None, max_length=64),
) -> dict[str, object]:
    """Return full live system health, operational counts, review queue & recent telemetry.

    Phase 14 (T14.1): optional filter dimensions — date range, role, grade, branch,
    provider, capability — constrain the telemetry lists and time-scoped aggregates
    and feed the additive ``report`` block (financial/education reports). Without
    filters the legacy sections are computed exactly as in Phases 1–13.
    """
    response.headers["Cache-Control"] = "no-store"
    settings = _admin.get_settings()
    try:
        filters = parse_overview_filters(
            date_from=date_from,
            date_to=date_to,
            role=role,
            grade=grade,
            branch=branch,
            provider=provider,
            capability=capability,
        )
    except OverviewFilterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    overrides = get_runtime_overrides()
    now = datetime.now(timezone.utc)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _win(col: Any) -> list[Any]:
        out: list[Any] = []
        if filters.date_from is not None:
            out.append(col >= filters.date_from)
        if filters.date_to is not None:
            out.append(col <= filters.date_to)
        return out

    async with _admin.async_session_factory() as session:
        await session.execute(sql_text("SELECT 1"))

        book_cond: list[Any] = []
        if filters.grade is not None:
            book_cond.append(Book.grade_id.in_(select(Grade.id).where(Grade.number == filters.grade)))
        if filters.branch:
            book_cond.append(
                Book.id.in_(
                    select(BookCurriculumLink.book_id)
                    .join(EducationBranch, BookCurriculumLink.branch_id == EducationBranch.id)
                    .where(EducationBranch.code == filters.branch)
                )
            )

        books_total = int(await session.scalar(select(func.count()).select_from(Book).where(*book_cond)) or 0)
        book_status_rows = (
            await session.execute(select(Book.status, func.count()).where(*book_cond).group_by(Book.status))
        ).all()
        book_by_status = {
            (st.value if hasattr(st, "value") else str(st)): int(cnt)
            for st, cnt in book_status_rows
        }

        page_status_rows = (
            await session.execute(
                select(BookPage.status, func.count())
                .join(Book, BookPage.book_id == Book.id)
                .where(*book_cond)
                .group_by(BookPage.status)
            )
        ).all()
        page_by_status = {
            (st.value if hasattr(st, "value") else str(st)): int(cnt)
            for st, cnt in page_status_rows
        }
        pages_total = sum(page_by_status.values())

        role_clause: list[Any] = [User.role == filters.role] if filters.role else []
        users_total = int(await session.scalar(select(func.count()).select_from(User).where(*role_clause)) or 0)
        users_active = int(
            await session.scalar(
                select(func.count()).select_from(User).where(User.is_active.is_(True), *role_clause)
            )
            or 0
        )
        from app.services.auth_billing_service import PAID_PLAN_CODES

        users_paid = int(
            await session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.plan_code.in_(PAID_PLAN_CODES), *role_clause)
            )
            or 0
        )
        sess_stmt = (
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.revoked_at.is_(None), UserSession.expires_at > now, *_win(UserSession.created_at))
        )
        if filters.role:
            sess_stmt = sess_stmt.join(User, UserSession.user_id == User.id).where(User.role == filters.role)
        active_sessions = int(await session.scalar(sess_stmt) or 0)
        chats_stmt = select(func.count()).select_from(ChatSession).where(*_win(ChatSession.created_at))
        if filters.role:
            chats_stmt = chats_stmt.join(User, ChatSession.user_id == User.id).where(User.role == filters.role)
        chats_total = int(await session.scalar(chats_stmt) or 0)
        exams_stmt = select(func.count()).select_from(ExamSession).where(*_win(ExamSession.created_at))
        if filters.role:
            exams_stmt = exams_stmt.join(User, ExamSession.user_id == User.id).where(User.role == filters.role)
        exams_total = int(await session.scalar(exams_stmt) or 0)

        files_agg = (
            await session.execute(
                select(
                    func.count(UserFile.id),
                    func.coalesce(func.sum(UserFile.size_bytes), 0),
                ).where(UserFile.status == "active")
            )
        ).first()
        user_files_count = int((files_agg[0] if files_agg else 0) or 0)
        user_files_bytes = int((files_agg[1] if files_agg else 0) or 0)

        if filters.is_active:
            usage_cond = _win(TokenUsageLog.created_at)
            if filters.capability:
                usage_cond.append(TokenUsageLog.action == filters.capability)
            if filters.grade is not None:
                usage_cond.append(
                    TokenUsageLog.book_id.in_(
                        select(Book.id).join(Grade, Book.grade_id == Grade.id).where(Grade.number == filters.grade)
                    )
                )
            if filters.branch:
                usage_cond.append(
                    TokenUsageLog.book_id.in_(
                        select(BookCurriculumLink.book_id)
                        .join(EducationBranch, BookCurriculumLink.branch_id == EducationBranch.id)
                        .where(EducationBranch.code == filters.branch)
                    )
                )
            usage_base = select(func.coalesce(func.sum(TokenUsageLog.total_tokens), 0)).where(*usage_cond)
            if filters.role:
                usage_base = usage_base.join(User, TokenUsageLog.user_id == User.id).where(User.role == filters.role)
            tokens_used_total = int(await session.scalar(usage_base) or 0)
            today_stmt = select(func.coalesce(func.sum(TokenUsageLog.total_tokens), 0)).where(
                *usage_cond, TokenUsageLog.created_at >= start_of_day
            )
            if filters.role:
                today_stmt = today_stmt.join(User, TokenUsageLog.user_id == User.id).where(User.role == filters.role)
            tokens_used_today = int(await session.scalar(today_stmt) or 0)
            rev_cond = [
                PaymentTransaction.status == "paid",
                PaymentTransaction.provider != "admin_grant",
                *_win(PaymentTransaction.created_at),
            ]
            if filters.provider:
                rev_cond.append(PaymentTransaction.provider == filters.provider)
            rev_stmt = select(func.coalesce(func.sum(PaymentTransaction.amount_toman), 0)).where(*rev_cond)
            if filters.role:
                rev_stmt = rev_stmt.join(User, PaymentTransaction.user_id == User.id).where(User.role == filters.role)
            revenue_toman = int(await session.scalar(rev_stmt) or 0)
        else:
            tokens_used_total = int(
                await session.scalar(select(func.coalesce(func.sum(User.tokens_used_total), 0))) or 0
            )
            tokens_used_today = int(
                await session.scalar(
                    select(func.coalesce(func.sum(TokenUsageLog.total_tokens), 0)).where(
                        TokenUsageLog.created_at >= start_of_day
                    )
                )
                or 0
            )
            revenue_toman = int(
                await session.scalar(
                    select(func.coalesce(func.sum(PaymentTransaction.amount_toman), 0)).where(
                        PaymentTransaction.status == "paid",
                        PaymentTransaction.provider != "admin_grant",
                    )
                )
                or 0
            )

        books_pending_qa = int(
            await session.scalar(
                select(func.count())
                .select_from(Book)
                .where(
                    Book.status != BookStatus.failed,
                    Book.catalog_status.notin_(
                        tuple(sorted(PUBLISHED_CATALOG_STATUSES | {QA_STATUS_REJECTED}))
                    ),
                    *book_cond,
                )
            )
            or 0
        )

        review_rows = (
            await session.execute(
                select(BookPage, Book.title)
                .join(Book, BookPage.book_id == Book.id)
                .where(BookPage.status.in_([PageStatus.needs_review, PageStatus.failed]), *book_cond)
                .order_by(BookPage.book_id.desc(), BookPage.pdf_page_index.asc())
                .limit(15)
            )
        ).all()
        needs_review_pages = [
            {
                "book_id": p.book_id,
                "book_title": b_title,
                "pdf_page_index": p.pdf_page_index,
                "printed_page_number": p.printed_page_number,
                "chapter_title": p.chapter_title,
                "status": p.status.value if hasattr(p.status, "value") else str(p.status),
                "warnings": p.warnings or [],
                "error_message": p.error_message,
            }
            for p, b_title in review_rows
        ]

        tx_rows = (
            await session.execute(
                select(PaymentTransaction, User.phone_number, User.full_name)
                .join(User, PaymentTransaction.user_id == User.id)
                .where(
                    *_win(PaymentTransaction.created_at),
                    *([PaymentTransaction.provider == filters.provider] if filters.provider else []),
                    *([User.role == filters.role] if filters.role else []),
                )
                .order_by(PaymentTransaction.created_at.desc())
                .limit(15)
            )
        ).all()
        recent_transactions = [
            {
                "id": tx.id,
                "user_id": tx.user_id,
                "phone_number": phone,
                "full_name": full_name,
                "plan_code": tx.plan_code,
                "plan_name": tx.plan_name,
                "amount_toman": tx.amount_toman,
                "tokens_granted": tx.tokens_granted,
                "duration_days": tx.duration_days,
                "provider": tx.provider,
                "status": tx.status,
                "ref_id": tx.ref_id,
                "created_at": utc_iso(tx.created_at),
                "paid_at": utc_iso(tx.paid_at),
            }
            for tx, phone, full_name in tx_rows
        ]

        usage_rows = (
            await session.execute(
                select(TokenUsageLog, User.phone_number, User.full_name, Book.title)
                .join(User, TokenUsageLog.user_id == User.id)
                .outerjoin(Book, TokenUsageLog.book_id == Book.id)
                .outerjoin(Grade, Book.grade_id == Grade.id)
                .where(
                    *_win(TokenUsageLog.created_at),
                    *([TokenUsageLog.action == filters.capability] if filters.capability else []),
                    *([User.role == filters.role] if filters.role else []),
                    *([Grade.number == filters.grade] if filters.grade is not None else []),
                    *(
                        [
                            TokenUsageLog.book_id.in_(
                                select(BookCurriculumLink.book_id)
                                .join(EducationBranch, BookCurriculumLink.branch_id == EducationBranch.id)
                                .where(EducationBranch.code == filters.branch)
                            )
                        ]
                        if filters.branch
                        else []
                    ),
                )
                .order_by(TokenUsageLog.created_at.desc())
                .limit(20)
            )
        ).all()
        recent_usage_logs = [
            {
                "id": log.id,
                "user_id": log.user_id,
                "phone_number": phone,
                "full_name": full_name,
                "action": log.action,
                "book_id": log.book_id,
                "book_title": b_title,
                "prompt_tokens": log.prompt_tokens,
                "completion_tokens": log.completion_tokens,
                "total_tokens": log.total_tokens,
                "cost_toman": log.cost_toman,
                "created_at": utc_iso(log.created_at),
            }
            for log, phone, full_name, b_title in usage_rows
        ]

    return {
        "system": {
            "status": "ok",
            "mode": "demo" if settings.demo_mode else "production",
            "database": "sqlite" if str(getattr(settings, "database_url", "")).startswith("sqlite") else "postgresql",
            "vector_backend": getattr(settings, "vector_backend", "qdrant"),
            "sms_provider": getattr(settings, "sms_provider", "demo"),
            "payment_provider": getattr(settings, "payment_provider", "demo"),
            "llm_base_url": getattr(settings, "llm_base_url", None),
            "tutor_model": getattr(settings, "tutor_model", None),
            "vision_model_primary": getattr(settings, "vision_model_primary", None),
            "vision_model_escalation": getattr(settings, "vision_model_escalation", None),
            "speech_to_text_model": getattr(settings, "speech_to_text_model", None),
            "embedding_model": getattr(settings, "embedding_model", None),
            "has_llm_api_key": bool(getattr(settings, "llm_api_key", "")),
            "override_count": len(overrides),
        },
        "counts": {
            "books_total": books_total,
            "books_ready": book_by_status.get("ready", 0),
            "books_pending_qa": books_pending_qa,
            "books_ingesting": book_by_status.get("ingesting", 0),
            "books_failed": book_by_status.get("failed", 0),
            "pages_total": pages_total,
            "pages_done": page_by_status.get("done", 0),
            "pages_needs_review": page_by_status.get("needs_review", 0),
            "pages_failed": page_by_status.get("failed", 0),
            "pages_pending": page_by_status.get("pending", 0),
            "users_total": users_total,
            "users_active": users_active,
            "users_paid": users_paid,
            "active_sessions": active_sessions,
            "chats_total": chats_total,
            "exams_total": exams_total,
            "user_files_count": user_files_count,
            "user_files_bytes": user_files_bytes,
            "tokens_used_total": tokens_used_total,
            "tokens_used_today": tokens_used_today,
            "revenue_toman": revenue_toman,
        },
        "needs_review_pages": needs_review_pages,
        "recent_transactions": recent_transactions,
        "recent_usage_logs": recent_usage_logs,
        "filters": {
            "active": filters.is_active,
            **filters.echo(),
            "options": await filter_options(session),
        },
        "report": await build_overview_report(session, filters),
    }


@router.get("/overview/export")
async def export_admin_overview(
    report: Literal["financial", "education"] = Query(default="education"),
    format: Literal["csv", "pdf"] = Query(default="csv"),
    date_from: str | None = Query(default=None, max_length=40),
    date_to: str | None = Query(default=None, max_length=40),
    role: str | None = Query(default=None, max_length=32),
    grade: int | None = Query(default=None, ge=1, le=12),
    branch: str | None = Query(default=None, max_length=64),
    provider: str | None = Query(default=None, max_length=32),
    capability: str | None = Query(default=None, max_length=64),
) -> Response:
    """CSV / PDF export of the filtered financial & education reports (Phase 14 — T14.1).

    ``format=csv`` returns an Excel-friendly UTF-8-BOM CSV. ``format=pdf`` returns a
    standalone print-optimized RTL HTML document that the browser print pipeline
    saves as PDF (no binary PDF dependency; Persian shaping via the browser fonts).
    """
    try:
        filters = parse_overview_filters(
            date_from=date_from,
            date_to=date_to,
            role=role,
            grade=grade,
            branch=branch,
            provider=provider,
            capability=capability,
        )
    except OverviewFilterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with _admin.async_session_factory() as session:
        payload = await build_overview_report(session, filters)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if format == "csv":
        return Response(
            content=build_csv_bytes(report, payload),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="darsyar-{report}-{stamp}.csv"',
                "Cache-Control": "no-store",
            },
        )
    return Response(
        content=build_print_html(report, payload),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="darsyar-{report}-{stamp}.html"',
            "Cache-Control": "no-store",
        },
    )

