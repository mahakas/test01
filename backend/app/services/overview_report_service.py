"""Overview filter parsing, financial/education report aggregation & CSV/print-HTML export.

Phase 14 — T14.1: filter dimensions (date range, role, grade, branch, provider,
capability) shared by ``GET /api/v1/admin/overview`` and
``GET /api/v1/admin/overview/export``.  Report rows are aggregated in Python over
bounded result sets so the code stays portable across SQLite and PostgreSQL; the
operations runbook documents the monthly-partition / materialized-view path for
very large ``ai_audit_logs`` / ``learning_events`` tables.

CSV exports are UTF-8 with BOM (Excel-friendly Persian headers).  ``format=pdf``
returns a standalone, print-optimized RTL HTML document which the browser's
print pipeline saves as PDF — zero extra binary dependencies, honest Persian
shaping through the browser's own font stack.
"""

from __future__ import annotations

import csv
import html
import io
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import PaymentTransaction, TokenUsageLog, User
from app.models.curriculum import (
    Book,
    BookCurriculumLink,
    BookPage,
    EducationBranch,
    FieldOfStudy,
    Grade,
    PageStatus,
)

KNOWN_ROLE_OPTIONS: tuple[str, ...] = (
    "super_admin",
    "admin",
    "moderator",
    "teacher",
    "student",
    "guardian",
)
MAX_REPORT_ROWS = 20_000


class OverviewFilterError(ValueError):
    """Raised when a filter parameter cannot be parsed; mapped to HTTP 422."""


@dataclass(frozen=True)
class OverviewFilters:
    date_from: datetime | None = None
    date_to: datetime | None = None
    role: str | None = None
    grade: int | None = None
    branch: str | None = None
    provider: str | None = None
    capability: str | None = None

    @property
    def is_active(self) -> bool:
        return any(
            (
                self.date_from is not None,
                self.date_to is not None,
                self.role is not None,
                self.grade is not None,
                self.branch is not None,
                self.provider is not None,
                self.capability is not None,
            )
        )

    def echo(self) -> dict[str, Any]:
        return {
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
            "role": self.role,
            "grade": self.grade,
            "branch": self.branch,
            "provider": self.provider,
            "capability": self.capability,
        }


def _parse_moment(raw: str, *, end_of_day: bool) -> datetime:
    text = raw.strip()
    try:
        if len(text) == 10:  # YYYY-MM-DD
            moment = datetime.combine(date.fromisoformat(text), time.min)
        else:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OverviewFilterError(f"بازهٔ تاریخ نامعتبر است: {raw!r}") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    if end_of_day and len(text) == 10:
        moment = moment + timedelta(days=1) - timedelta(microseconds=1)
    return moment


def parse_overview_filters(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    role: str | None = None,
    grade: int | None = None,
    branch: str | None = None,
    provider: str | None = None,
    capability: str | None = None,
) -> OverviewFilters:
    """Validate & normalize raw query parameters into :class:`OverviewFilters`."""
    dt_from = _parse_moment(date_from, end_of_day=False) if date_from else None
    dt_to = _parse_moment(date_to, end_of_day=True) if date_to else None
    if dt_from and dt_to and dt_from > dt_to:
        raise OverviewFilterError("تاریخ شروع بازه نباید بعد از تاریخ پایان باشد.")

    clean_role = role.strip().lower() if role else None
    if clean_role and clean_role not in KNOWN_ROLE_OPTIONS:
        raise OverviewFilterError(f"نقش ناشناخته است: {clean_role}")

    clean_branch = branch.strip() if branch else None
    if clean_branch and len(clean_branch) > 64:
        raise OverviewFilterError("کد شاخه بیش از حد طولانی است.")
    clean_provider = provider.strip().lower() if provider else None
    if clean_provider and len(clean_provider) > 32:
        raise OverviewFilterError("کد پروایدر بیش از حد طولانی است.")
    clean_capability = capability.strip().lower() if capability else None
    if clean_capability and len(clean_capability) > 64:
        raise OverviewFilterError("کد قابلیت بیش از حد طولانی است.")
    if grade is not None and not (1 <= grade <= 12):
        raise OverviewFilterError("پایه باید بین ۱ تا ۱۲ باشد.")

    return OverviewFilters(
        date_from=dt_from,
        date_to=dt_to,
        role=clean_role,
        grade=grade,
        branch=clean_branch,
        provider=clean_provider,
        capability=clean_capability,
    )


def _window_clauses(column: Any, f: OverviewFilters) -> list[Any]:
    clauses: list[Any] = []
    if f.date_from is not None:
        clauses.append(column >= f.date_from)
    if f.date_to is not None:
        clauses.append(column <= f.date_to)
    return clauses


async def filter_options(session: AsyncSession) -> dict[str, Any]:
    """Distinct values powering the FE filter dropdowns (cheap indexed selects)."""
    roles = [
        row
        for row in (
            await session.execute(
                select(User.role).distinct().where(User.role.is_not(None)).order_by(User.role)
            )
        ).scalars()
    ]
    providers = [
        row
        for row in (
            await session.execute(
                select(PaymentTransaction.provider).distinct().order_by(PaymentTransaction.provider)
            )
        ).scalars()
    ]
    capabilities = [
        row
        for row in (
            await session.execute(
                select(TokenUsageLog.action).distinct().order_by(TokenUsageLog.action)
            )
        ).scalars()
    ]
    branches = (
        await session.execute(
            select(EducationBranch.code, EducationBranch.title)
            .where(EducationBranch.is_active.is_(True))
            .order_by(EducationBranch.sort_order, EducationBranch.id)
        )
    ).all()
    grades = (
        await session.execute(select(Grade.number, Grade.title).order_by(Grade.number))
    ).all()
    return {
        "roles": [str(r) for r in roles],
        "providers": [str(p) for p in providers],
        "capabilities": [str(c) for c in capabilities],
        "branches": [{"code": code, "title": title} for code, title in branches],
        "grades": [{"number": int(num), "title": title} for num, title in grades],
    }


def _day_key(moment: datetime | None) -> str:
    if moment is None:
        return "نامشخص"
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.date().isoformat()


async def build_overview_report(
    session: AsyncSession, f: OverviewFilters
) -> dict[str, Any]:
    """Build the financial & education report blocks under the given filters."""
    # ---------------------------------------------------------------- financial
    tx_stmt = (
        select(
            PaymentTransaction.created_at,
            PaymentTransaction.amount_toman,
            PaymentTransaction.tokens_granted,
            PaymentTransaction.provider,
            PaymentTransaction.plan_code,
            PaymentTransaction.plan_name,
        )
        .join(User, PaymentTransaction.user_id == User.id)
        .where(
            PaymentTransaction.status == "paid",
            PaymentTransaction.provider != "admin_grant",
        )
        .order_by(PaymentTransaction.created_at.desc())
        .limit(MAX_REPORT_ROWS)
    )
    tx_stmt = tx_stmt.where(*_window_clauses(PaymentTransaction.created_at, f))
    if f.provider:
        tx_stmt = tx_stmt.where(PaymentTransaction.provider == f.provider)
    if f.role:
        tx_stmt = tx_stmt.where(User.role == f.role)
    tx_rows = (await session.execute(tx_stmt)).all()

    daily_map: dict[str, dict[str, Any]] = {}
    provider_map: dict[str, dict[str, Any]] = {}
    plan_map: dict[str, dict[str, Any]] = {}
    revenue_total = 0
    tokens_granted_total = 0
    for created_at, amount, granted, provider, plan_code, plan_name in tx_rows:
        day = _day_key(created_at)
        bucket = daily_map.setdefault(
            day, {"date": day, "revenue_toman": 0, "paid_count": 0, "tokens_granted": 0}
        )
        bucket["revenue_toman"] += int(amount or 0)
        bucket["paid_count"] += 1
        bucket["tokens_granted"] += int(granted or 0)

        prov = provider_map.setdefault(
            provider, {"provider": provider, "revenue_toman": 0, "paid_count": 0}
        )
        prov["revenue_toman"] += int(amount or 0)
        prov["paid_count"] += 1

        plan = plan_map.setdefault(
            plan_code,
            {
                "plan_code": plan_code,
                "plan_name": plan_name,
                "revenue_toman": 0,
                "paid_count": 0,
                "tokens_granted": 0,
            },
        )
        plan["revenue_toman"] += int(amount or 0)
        plan["paid_count"] += 1
        plan["tokens_granted"] += int(granted or 0)

        revenue_total += int(amount or 0)
        tokens_granted_total += int(granted or 0)

    # --------------------------------------------------------------- education
    usage_stmt = (
        select(
            TokenUsageLog.created_at,
            TokenUsageLog.total_tokens,
            TokenUsageLog.cost_toman,
            TokenUsageLog.action,
            TokenUsageLog.book_id,
            Grade.number.label("grade_number"),
        )
        .join(User, TokenUsageLog.user_id == User.id)
        .outerjoin(Book, TokenUsageLog.book_id == Book.id)
        .outerjoin(Grade, Book.grade_id == Grade.id)
        .order_by(TokenUsageLog.created_at.desc())
        .limit(MAX_REPORT_ROWS)
    )
    usage_stmt = usage_stmt.where(*_window_clauses(TokenUsageLog.created_at, f))
    if f.capability:
        usage_stmt = usage_stmt.where(TokenUsageLog.action == f.capability)
    if f.role:
        usage_stmt = usage_stmt.where(User.role == f.role)
    if f.grade is not None:
        usage_stmt = usage_stmt.where(Grade.number == f.grade)
    if f.branch:
        branch_id_row = (
            await session.execute(
                select(EducationBranch.id).where(EducationBranch.code == f.branch)
            )
        ).first()
        if branch_id_row is not None:
            usage_stmt = usage_stmt.where(
                TokenUsageLog.book_id.in_(
                    select(BookCurriculumLink.book_id).where(
                        BookCurriculumLink.branch_id == branch_id_row[0]
                    )
                )
            )
    usage_rows = (await session.execute(usage_stmt)).all()

    grade_usage: dict[int, dict[str, Any]] = {}
    branch_usage: dict[str, dict[str, Any]] = {}
    branch_of_book: dict[int, set[str]] = {}
    if f.branch or usage_rows:
        book_ids = {row.book_id for row in usage_rows if row.book_id is not None}
        if book_ids:
            link_rows = (
                await session.execute(
                    select(BookCurriculumLink.book_id, EducationBranch.code)
                    .join(EducationBranch, BookCurriculumLink.branch_id == EducationBranch.id)
                    .where(BookCurriculumLink.book_id.in_(book_ids))
                )
            ).all()
            for book_id, code in link_rows:
                branch_of_book.setdefault(book_id, set()).add(code)

    for row in usage_rows:
        tokens = int(row.total_tokens or 0)
        cost = int(row.cost_toman or 0)
        if row.grade_number is not None:
            g = grade_usage.setdefault(
                int(row.grade_number),
                {"usage_count": 0, "tokens": 0, "cost_toman": 0},
            )
            g["usage_count"] += 1
            g["tokens"] += tokens
            g["cost_toman"] += cost
        if row.book_id is not None:
            for code in branch_of_book.get(row.book_id, ()):
                b = branch_usage.setdefault(
                    code, {"usage_count": 0, "tokens": 0, "cost_toman": 0}
                )
                b["usage_count"] += 1
                b["tokens"] += tokens
                b["cost_toman"] += cost

    grade_rows: list[dict[str, Any]] = []
    grade_stmt = select(
        Grade.id,
        Grade.number,
        Grade.title,
        func.count(func.distinct(Book.id)).label("books_total"),
    ).outerjoin(Book, Book.grade_id == Grade.id)
    if f.grade is not None:
        grade_stmt = grade_stmt.where(Grade.number == f.grade)
    grade_stmt = grade_stmt.group_by(Grade.id, Grade.number, Grade.title).order_by(Grade.number)
    grade_base = (await session.execute(grade_stmt)).all()
    page_stats: dict[int, tuple[int, int]] = {}
    if grade_base:
        page_rows = (
            await session.execute(
                select(
                    Grade.id,
                    func.count(BookPage.id),
                    func.coalesce(
                        func.sum(
                            case((BookPage.status == PageStatus.done, 1), else_=0)
                        ),
                        0,
                    ),
                )
                .select_from(Book)
                .join(Grade, Book.grade_id == Grade.id)
                .outerjoin(BookPage, BookPage.book_id == Book.id)
                .group_by(Grade.id)
            )
        ).all()
        page_stats = {gid: (int(total or 0), int(done or 0)) for gid, total, done in page_rows}

    for gid, number, title, books_total in grade_base:
        pages_total, pages_done = page_stats.get(gid, (0, 0))
        usage = grade_usage.get(int(number), {"usage_count": 0, "tokens": 0, "cost_toman": 0})
        grade_rows.append(
            {
                "grade": int(number),
                "title": title,
                "books_total": int(books_total or 0),
                "pages_total": pages_total,
                "pages_done": pages_done,
                "usage_count": usage["usage_count"],
                "tokens": usage["tokens"],
                "cost_toman": usage["cost_toman"],
            }
        )

    branch_rows: list[dict[str, Any]] = []
    branch_stmt = (
        select(
            EducationBranch.id,
            EducationBranch.code,
            EducationBranch.title,
            func.count(func.distinct(FieldOfStudy.id)).label("fields_total"),
            func.count(func.distinct(BookCurriculumLink.book_id)).label("books_linked"),
        )
        .outerjoin(FieldOfStudy, FieldOfStudy.branch_id == EducationBranch.id)
        .outerjoin(BookCurriculumLink, BookCurriculumLink.branch_id == EducationBranch.id)
        .group_by(EducationBranch.id, EducationBranch.code, EducationBranch.title)
        .order_by(EducationBranch.sort_order, EducationBranch.id)
    )
    if f.branch:
        branch_stmt = branch_stmt.where(EducationBranch.code == f.branch)
    for _bid, code, title, fields_total, books_linked in (await session.execute(branch_stmt)).all():
        usage = branch_usage.get(code, {"usage_count": 0, "tokens": 0, "cost_toman": 0})
        branch_rows.append(
            {
                "branch_code": code,
                "title": title,
                "fields_total": int(fields_total or 0),
                "books_linked": int(books_linked or 0),
                "usage_count": usage["usage_count"],
                "tokens": usage["tokens"],
                "cost_toman": usage["cost_toman"],
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "filters": f.echo(),
        "row_caps": {"max_rows_per_query": MAX_REPORT_ROWS},
        "financial": {
            "totals": {
                "revenue_toman": revenue_total,
                "paid_count": len(tx_rows),
                "tokens_granted": tokens_granted_total,
            },
            "daily": sorted(daily_map.values(), key=lambda item: item["date"]),
            "by_provider": sorted(
                provider_map.values(), key=lambda item: -item["revenue_toman"]
            ),
            "by_plan": sorted(plan_map.values(), key=lambda item: -item["revenue_toman"]),
        },
        "education": {
            "by_grade": grade_rows,
            "by_branch": branch_rows,
            "usage_totals": {
                "usage_count": sum(int(r.total_tokens or 0) > 0 for r in usage_rows),
                "tokens": sum(int(r.total_tokens or 0) for r in usage_rows),
                "cost_toman": sum(int(r.cost_toman or 0) for r in usage_rows),
            },
        },
    }


# --------------------------------------------------------------------- exports

_FINANCIAL_DAILY_HEADERS = ["تاریخ", "درآمد (تومان)", "تعداد پرداخت موفق", "توکن اعطا شده"]
_FINANCIAL_PROVIDER_HEADERS = ["پروایدر", "درآمد (تومان)", "تعداد پرداخت موفق"]
_FINANCIAL_PLAN_HEADERS = ["کد پلن", "نام پلن", "درآمد (تومان)", "تعداد پرداخت", "توکن اعطا شده"]
_EDUCATION_GRADE_HEADERS = [
    "پایه",
    "عنوان",
    "کتاب‌ها",
    "صفحات (کل)",
    "صفحات (آماده)",
    "مصرف (بار)",
    "توکن",
    "هزینه (تومان)",
]
_EDUCATION_BRANCH_HEADERS = [
    "شاخه",
    "عنوان",
    "رشته‌ها",
    "کتاب‌های مرتبط",
    "مصرف (بار)",
    "توکن",
    "هزینه (تومان)",
]


def build_csv_bytes(report: Literal["financial", "education"], payload: dict[str, Any]) -> bytes:
    """Excel-friendly CSV (UTF-8 BOM) with stacked report sections."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    if report == "financial":
        fin = payload["financial"]
        writer.writerow(["گزارش مالی داشبورد مدیریت دیار"])
        writer.writerow([f"زمان تولید: {payload['generated_at']}"])
        writer.writerow([])
        writer.writerow(_FINANCIAL_DAILY_HEADERS)
        for row in fin["daily"]:
            writer.writerow([row["date"], row["revenue_toman"], row["paid_count"], row["tokens_granted"]])
        writer.writerow([])
        writer.writerow(_FINANCIAL_PROVIDER_HEADERS)
        for row in fin["by_provider"]:
            writer.writerow([row["provider"], row["revenue_toman"], row["paid_count"]])
        writer.writerow([])
        writer.writerow(_FINANCIAL_PLAN_HEADERS)
        for row in fin["by_plan"]:
            writer.writerow(
                [row["plan_code"], row["plan_name"], row["revenue_toman"], row["paid_count"], row["tokens_granted"]]
            )
    else:
        edu = payload["education"]
        writer.writerow(["گزارش آموزشی داشبورد مدیریت دیار"])
        writer.writerow([f"زمان تولید: {payload['generated_at']}"])
        writer.writerow([])
        writer.writerow(_EDUCATION_GRADE_HEADERS)
        for row in edu["by_grade"]:
            writer.writerow(
                [
                    row["grade"],
                    row["title"],
                    row["books_total"],
                    row["pages_total"],
                    row["pages_done"],
                    row["usage_count"],
                    row["tokens"],
                    row["cost_toman"],
                ]
            )
        writer.writerow([])
        writer.writerow(_EDUCATION_BRANCH_HEADERS)
        for row in edu["by_branch"]:
            writer.writerow(
                [
                    row["branch_code"],
                    row["title"],
                    row["fields_total"],
                    row["books_linked"],
                    row["usage_count"],
                    row["tokens"],
                    row["cost_toman"],
                ]
            )
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _table(headers: list[str], rows: list[list[object]]) -> str:
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _bar_chart(daily: list[dict[str, Any]], key: str, label: str) -> str:
    if not daily:
        return f'<p class="empty">داده‌ای برای نمودار «{_esc(label)}» وجود ندارد.</p>'
    peak = max(int(row.get(key, 0) or 0) for row in daily) or 1
    bars = []
    for row in daily:
        value = int(row.get(key, 0) or 0)
        height = max(2, round(100 * value / peak))
        bars.append(
            f'<div class="bar-col"><div class="bar" style="height:{height}%" '
            f'title="{_esc(row["date"])}: {_esc(value)}"></div>'
            f'<small>{_esc(str(row["date"])[5:])}</small></div>'
        )
    return (
        f'<section class="chart"><h3>{_esc(label)}</h3>'
        f'<div class="bar-chart">{"".join(bars)}</div></section>'
    )


def build_print_html(report: Literal["financial", "education"], payload: dict[str, Any]) -> str:
    """Standalone RTL print-optimized HTML (browser Save-as-PDF). All dynamic
    values are HTML-escaped — the Phase 14 security audit pins this."""
    title = "گزارش مالی" if report == "financial" else "گزارش آموزشی"
    f_echo = payload.get("filters", {})
    filter_bits = " · ".join(
        f"{_esc(k)}: {_esc(v)}" for k, v in f_echo.items() if v is not None
    ) or "بدون فیلتر (کل بازه)"

    if report == "financial":
        fin = payload["financial"]
        sections = [
            f'<h2>خلاصه</h2><p class="kpi">درآمد کل: <b>{_esc(fin["totals"]["revenue_toman"])} تومان</b> · '
            f'پرداخت موفق: <b>{_esc(fin["totals"]["paid_count"])}</b> · توکن اعطا شده: '
            f'<b>{_esc(fin["totals"]["tokens_granted"])}</b></p>',
            _bar_chart(fin["daily"], "revenue_toman", "روند روزانهٔ درآمد (تومان)"),
            "<h2>درآمد روزانه</h2>",
            _table(
                _FINANCIAL_DAILY_HEADERS,
                [[r["date"], r["revenue_toman"], r["paid_count"], r["tokens_granted"]] for r in fin["daily"]],
            ),
            "<h2>تفکیک پروایدر</h2>",
            _table(
                _FINANCIAL_PROVIDER_HEADERS,
                [[r["provider"], r["revenue_toman"], r["paid_count"]] for r in fin["by_provider"]],
            ),
            "<h2>تفکیک پلن</h2>",
            _table(
                _FINANCIAL_PLAN_HEADERS,
                [
                    [r["plan_code"], r["plan_name"], r["revenue_toman"], r["paid_count"], r["tokens_granted"]]
                    for r in fin["by_plan"]
                ],
            ),
        ]
    else:
        edu = payload["education"]
        sections = [
            "<h2>پوشش و مصرف پایه‌ها</h2>",
            _table(
                _EDUCATION_GRADE_HEADERS,
                [
                    [r["grade"], r["title"], r["books_total"], r["pages_total"], r["pages_done"], r["usage_count"], r["tokens"], r["cost_toman"]]
                    for r in edu["by_grade"]
                ],
            ),
            "<h2>پوشش و مصرف شاخه‌ها</h2>",
            _table(
                _EDUCATION_BRANCH_HEADERS,
                [
                    [r["branch_code"], r["title"], r["fields_total"], r["books_linked"], r["usage_count"], r["tokens"], r["cost_toman"]]
                    for r in edu["by_branch"]
                ],
            ),
        ]

    return f"""<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<title>{_esc(title)} — داشبورد مدیریت دیار</title>
<style>
  body {{ font-family: Vazirmatn, Tahoma, Arial, sans-serif; color: #16202c; margin: 24px; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  h2 {{ font-size: 15px; border-bottom: 1px solid #d7dee8; padding-bottom: 4px; margin-top: 22px; }}
  h3 {{ font-size: 13px; margin: 0 0 8px; }}
  .meta {{ color: #5b6b7d; font-size: 12px; }}
  .kpi {{ background: #f2f6fb; border: 1px solid #d7dee8; border-radius: 8px; padding: 10px 14px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin: 8px 0 16px; }}
  th, td {{ border: 1px solid #d7dee8; padding: 5px 8px; text-align: right; }}
  th {{ background: #eef3f9; }}
  .bar-chart {{ display: flex; align-items: flex-end; gap: 3px; height: 130px; border-bottom: 1px solid #d7dee8; padding: 0 2px; }}
  .bar-col {{ flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; }}
  .bar {{ width: 100%; background: #2f6fed; border-radius: 2px 2px 0 0; }}
  .bar-col small {{ font-size: 9px; color: #5b6b7d; }}
  .empty {{ color: #8a97a5; font-size: 12px; }}
  @media print {{ body {{ margin: 12mm; }} .no-print {{ display: none; }} }}
</style>
</head>
<body>
<h1>دیار — {_esc(title)} داشبورد مدیریت</h1>
<p class="meta">زمان تولید: {_esc(payload.get("generated_at"))} · فیلترها: {filter_bits}</p>
{"".join(sections)}
</body>
</html>"""
