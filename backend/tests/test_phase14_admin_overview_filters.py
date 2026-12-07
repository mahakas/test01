"""Phase 14 — T14.1 acceptance tests: admin overview filters & CSV/PDF exports.

Covers the filter dimensions (date range, role, grade, branch, provider, capability)
on ``GET /api/v1/admin/overview`` plus ``GET /api/v1/admin/overview/export``
(CSV with UTF-8 BOM & print-ready PDF/HTML), backward compatibility of the
unfiltered response, and RBAC on both routes.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

import pytest

from app.models.auth import PaymentTransaction, TokenUsageLog, User
from app.models.curriculum import (
    Book,
    BookCurriculumLink,
    EducationBranch,
    FieldOfStudy,
    Grade,
)
from tests.test_user_auth_admin import _settings, admin_headers, build_env, client

NOV = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
DEC = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


async def _seed(env):
    """Insert deterministic users/transactions/usage/books for the filters."""
    async with env.factory() as session:
        grade12 = await session.scalar(select_grade(12))
        assert grade12 is not None, "seed_grades must provide grade 12"

        student = User(
            phone_number="09120001001", role="student", is_active=True,
            password_hash="$argon2id$test-placeholder",
        )
        teacher = User(
            phone_number="09120001002", role="teacher", is_active=True,
            password_hash="$argon2id$test-placeholder",
        )
        session.add_all([student, teacher])
        await session.flush()

        book = Book(title="فیزیک ۱۲ — گزارش", grade_id=grade12.id, pdf_file_path="b.pdf", total_pdf_pages=3)
        session.add(book)
        await session.flush()

        branch = EducationBranch(
            code="sci-test", title="شاخهٔ آزمایشی", min_grade=10, max_grade=12, sort_order=1
        )
        session.add(branch)
        await session.flush()
        session.add(FieldOfStudy(branch_id=branch.id, code="mp-test", title="ریاضی-فیزیک آزمایشی"))
        session.add(BookCurriculumLink(book_id=book.id, branch_id=branch.id, scope_code="branch:sci-test"))

        session.add_all(
            [
                PaymentTransaction(
                    user_id=student.id, plan_code="basic", plan_name="پایه",
                    amount_toman=50_000, tokens_granted=1000, duration_days=30,
                    provider="zarinpal", status="paid", created_at=DEC,
                ),
                PaymentTransaction(
                    user_id=student.id, plan_code="basic", plan_name="پایه",
                    amount_toman=70_000, tokens_granted=2000, duration_days=30,
                    provider="zarinpal", status="paid", created_at=NOV,
                ),
                PaymentTransaction(
                    user_id=student.id, plan_code="professional", plan_name="حرفه‌ای",
                    amount_toman=30_000, tokens_granted=500, duration_days=30,
                    provider="admin_grant", status="paid", created_at=DEC,
                ),
                PaymentTransaction(
                    user_id=student.id, plan_code="basic", plan_name="پایه",
                    amount_toman=20_000, tokens_granted=0, duration_days=30,
                    provider="demo", status="pending", created_at=DEC,
                ),
                TokenUsageLog(
                    user_id=student.id, action="tutor_ask", book_id=book.id,
                    prompt_tokens=10, completion_tokens=20, total_tokens=30,
                    cost_toman=3, created_at=DEC,
                ),
                TokenUsageLog(
                    user_id=teacher.id, action="tutor_image", book_id=book.id,
                    prompt_tokens=5, completion_tokens=5, total_tokens=10,
                    cost_toman=1, created_at=NOV,
                ),
            ]
        )
        await session.commit()
        return {"book_id": book.id, "branch_code": branch.code}


def select_grade(number: int):
    from sqlalchemy import select

    return select(Grade).where(Grade.number == number)


@pytest.mark.asyncio
async def test_overview_unfiltered_backward_compatible_plus_report_blocks(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _seed(env)
        async with client() as cl:
            headers = await admin_headers(cl)
            res = await cl.get("/api/v1/admin/overview", headers=headers)
            assert res.status_code == 200
            payload = res.json()
            for key in ("system", "counts", "needs_review_pages", "recent_transactions", "recent_usage_logs"):
                assert key in payload
            assert payload["counts"]["revenue_toman"] == 120_000  # 50k Dec + 70k Nov (paid, non-grant)
            assert payload["filters"]["active"] is False
            assert payload["filters"]["options"]["branches"], "branch options must be listed"
            report = payload["report"]
            assert report["financial"]["totals"]["revenue_toman"] == 120_000
            assert report["financial"]["totals"]["paid_count"] == 2
            grade_rows = {row["grade"]: row for row in report["education"]["by_grade"]}
            assert 12 in grade_rows
            assert grade_rows[12]["books_total"] >= 1
            branch_rows = {row["branch_code"]: row for row in report["education"]["by_branch"]}
            assert "sci-test" in branch_rows
            assert branch_rows["sci-test"]["books_linked"] == 1
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_overview_date_range_provider_and_capability_filters(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _seed(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            res = await cl.get(
                "/api/v1/admin/overview",
                params={"date_from": "2026-11-15", "date_to": "2026-12-31", "provider": "zarinpal"},
                headers=headers,
            )
            payload = res.json()
            assert payload["filters"]["active"] is True
            assert payload["counts"]["revenue_toman"] == 50_000  # December payment only
            assert payload["counts"]["tokens_used_total"] == 30  # December tutor_ask only
            for tx in payload["recent_transactions"]:
                assert tx["amount_toman"] != 70_000
            assert payload["report"]["financial"]["totals"]["paid_count"] == 1

            res = await cl.get(
                "/api/v1/admin/overview", params={"capability": "tutor_image"}, headers=headers
            )
            payload = res.json()
            assert payload["counts"]["tokens_used_total"] == 10
            for log in payload["recent_usage_logs"]:
                assert log["action"] == "tutor_image"

            res = await cl.get(
                "/api/v1/admin/overview",
                params={"date_from": "2027-01-01"},
                headers=headers,
            )
            assert res.json()["counts"]["revenue_toman"] == 0
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_overview_role_grade_and_branch_filters(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        seeded = await _seed(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            res = await cl.get("/api/v1/admin/overview", params={"role": "teacher"}, headers=headers)
            payload = res.json()
            assert payload["counts"]["users_total"] == 1
            assert payload["counts"]["tokens_used_total"] == 10
            for log in payload["recent_usage_logs"]:
                assert log["full_name"] is None  # teacher row only

            res = await cl.get("/api/v1/admin/overview", params={"grade": 12}, headers=headers)
            payload = res.json()
            grade_rows = {row["grade"]: row for row in payload["report"]["education"]["by_grade"]}
            assert set(grade_rows) == {12}
            assert grade_rows[12]["usage_count"] == 2  # both usage rows ride the grade-12 book

            res = await cl.get(
                "/api/v1/admin/overview", params={"branch": seeded["branch_code"]}, headers=headers
            )
            payload = res.json()
            branch_rows = {row["branch_code"]: row for row in payload["report"]["education"]["by_branch"]}
            assert set(branch_rows) == {"sci-test"}
            assert branch_rows["sci-test"]["usage_count"] == 2
            assert payload["counts"]["books_total"] == 1

            res = await cl.get("/api/v1/admin/overview", params={"grade": 11}, headers=headers)
            assert res.json()["counts"]["tokens_used_total"] == 0
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_overview_export_csv_bom_headers_and_values(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _seed(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            res = await cl.get(
                "/api/v1/admin/overview/export", params={"report": "financial", "format": "csv"}, headers=headers
            )
            assert res.status_code == 200
            assert res.headers["content-type"].startswith("text/csv")
            assert "attachment" in res.headers["content-disposition"]
            raw = res.content
            assert raw.startswith(b"\xef\xbb\xbf"), "CSV must carry the UTF-8 BOM for Excel"
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
            flat = [cell for row in rows for cell in row]
            assert "درآمد (تومان)" in flat
            assert "50000" in flat or "120000" in flat  # daily or plan totals
            assert "zarinpal" in flat

            res = await cl.get(
                "/api/v1/admin/overview/export", params={"report": "education", "format": "csv"}, headers=headers
            )
            text = res.content.decode("utf-8-sig")
            rows = list(csv.reader(io.StringIO(text)))
            flat = [cell for row in rows for cell in row]
            assert "پایه" in flat
            assert "sci-test" in flat
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_overview_export_pdf_print_html_and_validation(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _seed(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            res = await cl.get(
                "/api/v1/admin/overview/export",
                params={"report": "financial", "format": "pdf", "provider": "zarinpal"},
                headers=headers,
            )
            assert res.status_code == 200
            assert res.headers["content-type"].startswith("text/html")
            body = res.text
            assert body.lstrip().lower().startswith("<!doctype html>")
            assert 'dir="rtl"' in body
            assert "گزارش مالی" in body
            assert "zarinpal" in body
            assert "bar-chart" in body  # print-optimized chart markup

            bad = await cl.get(
                "/api/v1/admin/overview/export",
                params={"date_from": "not-a-date"},
                headers=headers,
            )
            assert bad.status_code == 422

            bad = await cl.get(
                "/api/v1/admin/overview", params={"role": "hacker"}, headers=headers
            )
            assert bad.status_code == 422

            bad = await cl.get(
                "/api/v1/admin/overview", params={"grade": 13}, headers=headers
            )
            assert bad.status_code == 422
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_overview_routes_require_admin(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        async with client() as cl:
            anon = await cl.get("/api/v1/admin/overview")
            assert anon.status_code in (401, 403)
            anon = await cl.get("/api/v1/admin/overview/export")
            assert anon.status_code in (401, 403)
    finally:
        await env.close()
