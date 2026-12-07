"""Phase 13 acceptance tests: Iran Education Catalog 1405–1406 verification & import.

Covers T13.1 (`official_url`/`source_url` provenance & safety), T13.2 (per-year
`national_code` uniqueness at API, batch-import, and DB partial-unique-index
layers + cross-year allowance), and T13.3 (transactional JSON/CSV import of all
44 TVO + 74 Kardanesh + 4 theoretical programs and specialist textbooks,
`catalog_import_runs` audit log, 0% `needs_verification` readiness, full 12-grade
& 3-branch & 8-ground coverage, and student specialist textbook selector).

Note: synthetic codes inside this test module (prefixed ``TEST-...``) exercise
pipeline constraints only and never modify the honest NULL defaults of
``seed_education_catalog_1405_1406``.
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.catalog import (
    CatalogCourseTextbook,
    CatalogImportRun,
    CatalogSource,
    CatalogTextbook,
    ProgramAvailability,
)
from app.models.curriculum import AcademicYear, Book, BookStatus, FieldOfStudy, Grade
from tests.test_admin_catalog_management import _catalog_env, _make_student, _student_headers
from tests.test_user_auth_admin import admin_headers, build_env, client


@pytest.mark.asyncio
async def test_t13_1_official_url_alias_safety_filters_and_year_copy(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _catalog_env(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            years = (await cl.get("/api/v1/admin/catalog/academic-years", headers=headers)).json()["items"]
            y1405 = next(y for y in years if y["code"] == "1405-1406")
            grades = (await cl.get("/api/v1/admin/catalog/grades?page_size=20", headers=headers)).json()["items"]
            g10 = next(g for g in grades if g["number"] == 10)

            # Reject unsafe URL schemes & embedded credentials
            for bad_url in (
                "javascript:alert(1)",
                "data:text/html,<script>alert(1)</script>",
                "ftp://chap.sch.ir/book.pdf",
                "https://user:pass@chap.sch.ir/books/1",
                "//evil.example/book",
            ):
                bad = await cl.post(
                    "/api/v1/admin/catalog/textbooks",
                    headers=headers,
                    json={"title_fa": "آزمایش لینک ناامن", "official_url": bad_url},
                )
                assert bad.status_code == 422, f"Expected 422 for {bad_url}, got {bad.status_code}: {bad.text}"

            # Accept `official_url` alias on textbook create & serialize both keys + domain badge
            created = await cl.post(
                "/api/v1/admin/catalog/textbooks",
                headers=headers,
                json={
                    "title_fa": "کتاب آزمون لینک رسمی",
                    "grade_id": g10["id"],
                    "academic_year_id": y1405["id"],
                    "national_code": "۹۹۰۱۰۱",  # Persian digits normalized -> 990101
                    "official_url": "https://chap.sch.ir/books/990101",
                    "validity_status": "active",
                },
            )
            assert created.status_code == 201, created.text
            tb = created.json()
            assert tb["national_code"] == "990101"
            assert tb["source_url"] == "https://chap.sch.ir/books/990101"
            assert tb["official_url"] == "https://chap.sch.ir/books/990101"
            assert tb["is_official_domain"] is True
            assert tb["verified_at"] is not None

            # Search by national_code and filter by has_national_code / has_source_url
            found = (await cl.get("/api/v1/admin/catalog/textbooks?q=990101", headers=headers)).json()
            assert found["total"] == 1 and found["items"][0]["id"] == tb["id"]

            with_code = (
                await cl.get("/api/v1/admin/catalog/textbooks?has_national_code=true", headers=headers)
            ).json()
            assert with_code["total"] == 1
            with_url = (
                await cl.get("/api/v1/admin/catalog/textbooks?has_source_url=true", headers=headers)
            ).json()
            assert with_url["total"] == 1

            # Non-official https domain is allowed when strict_official_domain=False, flagged False
            patched = await cl.patch(
                f"/api/v1/admin/catalog/textbooks/{tb['id']}",
                headers=headers,
                json={"official_url": "https://example.org/syllabus.pdf"},
            )
            assert patched.status_code == 200
            assert patched.json()["is_official_domain"] is False

            # ProgramAvailability accepts `official_url`, surfaces in academic-profile & survives copy-structure
            avails = (
                await cl.get("/api/v1/admin/catalog/program-availability?page_size=5", headers=headers)
            ).json()["items"]
            pa = avails[0]
            pa_patch = await cl.patch(
                f"/api/v1/admin/catalog/program-availability/{pa['id']}",
                headers=headers,
                json={
                    "validity_status": "active",
                    "official_url": "https://www.oerp.ir/approvals/1405-tvo",
                    "evidence_note": "مصوبهٔ آزمایشی",
                },
            )
            assert pa_patch.status_code == 200, pa_patch.text
            pa_data = pa_patch.json()
            assert pa_data["source_url"] == "https://www.oerp.ir/approvals/1405-tvo"
            assert pa_data["official_url"] == "https://www.oerp.ir/approvals/1405-tvo"
            assert pa_data["is_official_domain"] is True
            assert pa_data["verified_at"] is not None

            # Copy academic year structure preserves source_url on program_availability
            y1406 = (
                await cl.post(
                    "/api/v1/admin/catalog/academic-years",
                    headers=headers,
                    json={"code": "1406-1407", "title": "سال تحصیلی ۱۴۰۶–۱۴۰۷", "is_active": False},
                )
            ).json()
            copied = await cl.post(
                f"/api/v1/admin/catalog/academic-years/{y1406['id']}/copy-structure",
                headers=headers,
                json={"source_year_id": y1405["id"]},
            )
            assert copied.status_code == 200
            copied_pa = (
                await cl.get(
                    f"/api/v1/admin/catalog/program-availability?academic_year_id={y1406['id']}&field_of_study_id={pa['field_of_study_id']}",
                    headers=headers,
                )
            ).json()["items"][0]
            assert copied_pa["source_url"] == "https://www.oerp.ir/approvals/1405-tvo"

            # Editions expose `official_url` alias backed by `official_source_url`
            ed = await cl.post(
                "/api/v1/admin/catalog/editions",
                headers=headers,
                json={
                    "title": "نسخهٔ آزمون ۱۴۰۵",
                    "grade_id": g10["id"],
                    "catalog_textbook_id": tb["id"],
                    "academic_year_id": y1405["id"],
                    "official_url": "https://chap.sch.ir/files/990101.pdf",
                },
            )
            assert ed.status_code == 201, ed.text
            assert ed.json()["official_source_url"] == "https://chap.sch.ir/files/990101.pdf"
            assert ed.json()["official_url"] == "https://chap.sch.ir/files/990101.pdf"
            assert ed.json()["is_official_domain"] is True

            # Student academic-profile options expose program source_url
            await _make_student(env)
            s_headers = await _student_headers(cl, env)
            prof = (await cl.get("/api/v1/account/academic-profile", headers=s_headers)).json()
            matching_prog = next(p for p in prof["options"]["programs"] if p["code"] == pa_data["field_code"])
            assert matching_prog["validity_status"] == "active"
            assert matching_prog["source_url"] == "https://www.oerp.ir/approvals/1405-tvo"
            assert matching_prog["official_url"] == "https://www.oerp.ir/approvals/1405-tvo"
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_t13_2_national_code_uniqueness_per_academic_year_and_db_index(tmp_path, monkeypatch):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _catalog_env(env)
        async with client() as cl:
            headers = await admin_headers(cl)
            years = (await cl.get("/api/v1/admin/catalog/academic-years", headers=headers)).json()["items"]
            y1405 = next(y for y in years if y["code"] == "1405-1406")
            y1406 = (
                await cl.post(
                    "/api/v1/admin/catalog/academic-years",
                    headers=headers,
                    json={"code": "1406-1407", "title": "سال تحصیلی ۱۴۰۶–۱۴۰۷", "is_active": False},
                )
            ).json()

            b1 = await cl.post(
                "/api/v1/admin/catalog/textbooks",
                headers=headers,
                json={"title_fa": "کتاب اول", "academic_year_id": y1405["id"], "national_code": "110501"},
            )
            assert b1.status_code == 201, b1.text

            # Same year + same code (even with Persian numerals) -> 409 Conflict
            dup = await cl.post(
                "/api/v1/admin/catalog/textbooks",
                headers=headers,
                json={"title_fa": "کتاب دوم تکراری", "academic_year_id": y1405["id"], "national_code": "۱۱۰۵۰۱"},
            )
            assert dup.status_code == 409, dup.text

            # Create with NULL code, then PATCH to duplicate code -> 409 Conflict
            b2 = (
                await cl.post(
                    "/api/v1/admin/catalog/textbooks",
                    headers=headers,
                    json={"title_fa": "کتاب دوم", "academic_year_id": y1405["id"]},
                )
            ).json()
            assert b2["national_code"] is None
            dup_patch = await cl.patch(
                f"/api/v1/admin/catalog/textbooks/{b2['id']}",
                headers=headers,
                json={"national_code": "110501"},
            )
            assert dup_patch.status_code == 409, dup_patch.text

            # Same national_code in a DIFFERENT academic year (1406-1407) -> ALLOWED (201)
            next_year = await cl.post(
                "/api/v1/admin/catalog/textbooks",
                headers=headers,
                json={
                    "slug": "y1406-book-1",
                    "title_fa": "کتاب اول (نسخه ۱۴۰۶)",
                    "academic_year_id": y1406["id"],
                    "national_code": "110501",
                },
            )
            assert next_year.status_code == 201, next_year.text

            # Assign distinct code to b2, then SWAP codes atomically in a single batch import
            ok_patch = await cl.patch(
                f"/api/v1/admin/catalog/textbooks/{b2['id']}",
                headers=headers,
                json={"national_code": "110502"},
            )
            assert ok_patch.status_code == 200
            swap = await cl.post(
                "/api/v1/admin/catalog/import",
                headers=headers,
                json={
                    "academic_year_code": "1405-1406",
                    "dry_run": False,
                    "notes": "atomic code swap",
                    "textbooks": [
                        {"slug": b1.json()["slug"], "national_code": "110502"},
                        {"slug": b2["slug"], "national_code": "110501"},
                    ],
                },
            )
            assert swap.status_code == 200, swap.text
            assert swap.json()["stats"]["textbooks_updated"] == 2

            # Direct DB partial unique index rejects duplicate (academic_year_id, national_code)
            async with env.factory() as session:
                session.add(
                    CatalogTextbook(
                        slug="direct-db-dup",
                        title_fa="تکراری مستقیم DB",
                        academic_year_id=y1405["id"],
                        national_code="110501",
                    )
                )
                with pytest.raises(IntegrityError):
                    await session.commit()
                await session.rollback()

                # Multiple NULL national_codes in same academic year remain allowed
                session.add(
                    CatalogTextbook(
                        slug="direct-db-null-extra",
                        title_fa="بدون کد معتبر",
                        academic_year_id=y1405["id"],
                        national_code=None,
                    )
                )
                await session.commit()
    finally:
        await env.close()


@pytest.mark.asyncio
async def test_t13_3_full_catalog_import_zero_needs_verification_and_student_selector(
    tmp_path, monkeypatch
):
    env = await build_env(tmp_path, monkeypatch, seed_admin_super=True)
    try:
        await _catalog_env(env)
        async with client() as cl:
            headers = await admin_headers(cl)

            # 1) Baseline audit summary matches honest seeded state (211 books, 4+44+74=122 programs)
            base_sum = (
                await cl.get(
                    "/api/v1/admin/catalog/verification/summary?academic_year_code=1405-1406",
                    headers=headers,
                )
            ).json()
            assert base_sum["ready_for_zero_gap"] is False
            assert base_sum["textbooks"]["total"] == 211
            assert base_sum["textbooks"]["missing_national_code"] == 211
            assert base_sum["textbooks"]["needs_verification_pct"] == 100.0
            assert base_sum["programs"]["total"] == 122
            assert base_sum["programs"]["theoretical_total"] == 4
            assert base_sum["programs"]["tvo_total"] == 44
            assert base_sum["programs"]["kardanesh_total"] == 74
            assert base_sum["programs"]["needs_verification"] == 118
            assert len([g for g in base_sum["grade_coverage"] if g["grade_number"] is not None]) == 12
            assert len(base_sum["branch_coverage"]) == 3
            assert len(base_sum["ground_coverage"]) == 8

            # Additive overview key stays intact
            ov = (await cl.get("/api/v1/admin/catalog/overview", headers=headers)).json()
            assert ov["counts"]["grades"] == 12
            assert ov["verification"]["missing_national_code"] == 211

            # 2) Export JSON & Excel-safe UTF-8-SIG CSV templates
            tpl_json = (
                await cl.get(
                    "/api/v1/admin/catalog/verification/template?academic_year_code=1405-1406&format=json&scope=all",
                    headers=headers,
                )
            ).json()
            assert len(tpl_json["textbooks"]) == 211
            assert len(tpl_json["program_availability"]) == 122

            tpl_csv = await cl.get(
                "/api/v1/admin/catalog/verification/template?academic_year_code=1405-1406&format=csv&scope=programs",
                headers=headers,
            )
            assert tpl_csv.status_code == 200
            assert tpl_csv.text.startswith("\ufefffield_code,")

            # 3) Pick concrete TVO & Kardanesh programs from template
            tvo_fields = [p["field_code"] for p in tpl_json["program_availability"] if p["branch_code"] == "technical_vocational"]
            kd_fields = [p["field_code"] for p in tpl_json["program_availability"] if p["branch_code"] == "kar_danesh"]
            assert len(tvo_fields) == 44
            assert len(kd_fields) == 74

            # 4) Reject strict_official_domain violation & intra-batch duplicate code in dry-run (0 writes)
            bad_dry = await cl.post(
                "/api/v1/admin/catalog/import",
                headers=headers,
                json={
                    "academic_year_code": "1405-1406",
                    "dry_run": True,
                    "strict_official_domain": True,
                    "textbooks": [
                        {
                            "slug": tpl_json["textbooks"][0]["slug"],
                            "national_code": "TEST-DUP",
                            "source_url": "https://unofficial.example/book",
                        },
                        {
                            "slug": tpl_json["textbooks"][1]["slug"],
                            "national_code": "TEST-DUP",
                            "source_url": "https://chap.sch.ir/books/2",
                        },
                    ],
                },
            )
            assert bad_dry.status_code == 200
            assert bad_dry.json()["valid"] is False
            err_fields = {e["field"] for e in bad_dry.json()["errors"]}
            assert "source_url" in err_fields
            assert "national_code" in err_fields

            # Same invalid payload with dry_run=False -> HTTP 422, zero mutations
            bad_commit = await cl.post(
                "/api/v1/admin/catalog/import",
                headers=headers,
                json={
                    "academic_year_code": "1405-1406",
                    "dry_run": False,
                    "strict_official_domain": True,
                    "textbooks": [
                        {
                            "slug": tpl_json["textbooks"][0]["slug"],
                            "national_code": "TEST-ONLY-BAD",
                            "source_url": "https://unofficial.example/book",
                        }
                    ],
                },
            )
            assert bad_commit.status_code == 422

            # 5) Build complete verification package for ALL 211 textbooks + ALL 122 programs
            #    + shared TVO specialist book (1 textbook -> 2 programs!) + Kardanesh specialist & common books
            verified_books = [
                {
                    "slug": row["slug"],
                    "national_code": f"TEST-B-{idx:04d}",
                    "official_url": f"https://chap.sch.ir/books/1405-{idx:04d}",
                    "validity_status": "active",
                    "verification_note": "تأیید تستی پایپ‌لاین ۱۴۰۵–۱۴۰۶",
                }
                for idx, row in enumerate(tpl_json["textbooks"], start=1)
            ]
            verified_books.extend(
                [
                    {
                        "slug": "g11-tvo-spec-shared-test",
                        "title_fa": "کارگاه تخصصی مشترک فنی (آزمون)",
                        "grade_number": 11,
                        "national_code": "TEST-TVO-211901",
                        "source_url": "https://chap.sch.ir/books/tvo-211901",
                        "textbook_kind": "student_book",
                        "validity_status": "active",
                        "offerings": [
                            {
                                "grade_number": 11,
                                "branch_code": "technical_vocational",
                                "field_codes": [tvo_fields[0], tvo_fields[1]],
                                "is_mandatory": True,
                                "note": "کتاب مشترک بین دو رشته بدون تکرار رکورد",
                            }
                        ],
                    },
                    {
                        "slug": "g10-kd-common-test",
                        "title_fa": "الزامات محیط کار کاردانش (آزمون)",
                        "grade_number": 10,
                        "national_code": "TEST-KD-310001",
                        "source_url": "https://chap.sch.ir/books/kd-310001",
                        "validity_status": "active",
                        "offerings": [
                            {"grade_number": 10, "branch_code": "kar_danesh", "is_mandatory": True}
                        ],
                    },
                    {
                        "slug": "g10-kd-spec-test",
                        "title_fa": "استاندارد مهارت تخصصی کاردانش (آزمون)",
                        "grade_number": 10,
                        "national_code": "TEST-KD-310501",
                        "source_url": "https://chap.sch.ir/books/kd-310501",
                        "validity_status": "active",
                        "offerings": [
                            {
                                "grade_number": 10,
                                "branch_code": "kar_danesh",
                                "field_code": kd_fields[0],
                                "is_mandatory": True,
                            }
                        ],
                    },
                ]
            )
            verified_programs = [
                {
                    "field_code": p["field_code"],
                    "validity_status": "active",
                    "official_url": f"https://oerp.ir/approvals/1405/{idx}",
                    "valid_from_year": "1405-1406",
                    "valid_to_year": "1405-1406",
                    "evidence_note": "مصوبهٔ رسمی آزمون ۱۴۰۵–۱۴۰۶",
                }
                for idx, p in enumerate(tpl_json["program_availability"], start=1)
            ]
            pack = {
                "academic_year_code": "1405-1406",
                "strict_official_domain": True,
                "source": {
                    "key": "chap_sch_ir_1405_1406_test",
                    "title": "بستهٔ رسمی آزمون ۱۴۰۵–۱۴۰۶",
                    "authority": "سازمان پژوهش و برنامه‌ریزی آموزشی",
                    "url": "https://chap.sch.ir/",
                },
                "notes": "ورود کامل پایپ‌لاین فاز ۱۳",
                "textbooks": verified_books,
                "program_availability": verified_programs,
            }

            # Dry-run first: reports exact counts, writes 0 rows
            dry = (
                await cl.post(
                    "/api/v1/admin/catalog/import",
                    headers=headers,
                    json={**pack, "dry_run": True},
                )
            ).json()
            assert dry["valid"] is True
            assert dry["dry_run"] is True
            assert dry["import_run"] is None
            assert dry["stats"]["textbooks_updated"] == 211
            assert dry["stats"]["textbooks_created"] == 3
            assert dry["stats"]["links_created"] == 4  # 2 shared TVO + 1 KD common + 1 KD specialist
            assert dry["stats"]["programs_created"] == 4  # 4 theoretical rows added
            assert dry["stats"]["programs_updated"] == 118  # 44 TVO + 74 KD verified

            # Real commit
            committed = await cl.post(
                "/api/v1/admin/catalog/import",
                headers=headers,
                json={**pack, "dry_run": False},
            )
            assert committed.status_code == 200, committed.text
            c_data = committed.json()
            assert c_data["valid"] is True
            assert c_data["import_run"]["status"] == "success"
            assert c_data["import_run"]["source_key"] == "chap_sch_ir_1405_1406_test"

            # Re-importing exact same package is 100% idempotent (0 creates, 0 updates)
            rerun = (
                await cl.post(
                    "/api/v1/admin/catalog/import",
                    headers=headers,
                    json={**pack, "dry_run": False},
                )
            ).json()
            assert rerun["stats"]["textbooks_created"] == 0
            assert rerun["stats"]["textbooks_updated"] == 0
            assert rerun["stats"]["links_created"] == 0
            assert rerun["stats"]["programs_created"] == 0
            assert rerun["stats"]["programs_updated"] == 0

            # Shared specialist book is ONE CatalogTextbook row with TWO CatalogCourseTextbook links
            async with env.factory() as session:
                shared_tbs = (
                    await session.scalars(
                        select(CatalogTextbook).where(CatalogTextbook.slug == "g11-tvo-spec-shared-test")
                    )
                ).all()
                assert len(shared_tbs) == 1
                shared_links = await session.scalar(
                    select(func.count(CatalogCourseTextbook.id)).where(
                        CatalogCourseTextbook.textbook_id == shared_tbs[0].id
                    )
                )
                assert shared_links == 2
                src_count = await session.scalar(
                    select(func.count(CatalogSource.id)).where(
                        CatalogSource.key == "chap_sch_ir_1405_1406_test"
                    )
                )
                assert src_count == 1
                # Attach a ready PDF edition to test student readiness badge
                g11 = await session.scalar(select(Grade).where(Grade.number == 11))
                y1405 = await session.scalar(select(AcademicYear).where(AcademicYear.code == "1405-1406"))
                session.add(
                    Book(
                        title="کارگاه تخصصی مشترک فنی چاپ ۱۴۰۵",
                        grade_id=g11.id,
                        catalog_textbook_id=shared_tbs[0].id,
                        academic_year_id=y1405.id,
                        pdf_file_path="/tmp/dummy.pdf",
                        total_pdf_pages=120,
                        status=BookStatus.ready,
                    )
                )
                await session.commit()

            # 6) Post-import readiness audit -> 0.0% needs_verification, 0 NULL codes, ready_for_zero_gap=True!
            after_sum = (
                await cl.get(
                    "/api/v1/admin/catalog/verification/summary?academic_year_code=1405-1406",
                    headers=headers,
                )
            ).json()
            assert after_sum["ready_for_zero_gap"] is True
            assert after_sum["textbooks"]["total"] == 214
            assert after_sum["textbooks"]["missing_national_code"] == 0
            assert after_sum["textbooks"]["code_coverage_pct"] == 100.0
            assert after_sum["textbooks"]["url_coverage_pct"] == 100.0
            assert after_sum["textbooks"]["needs_verification"] == 0
            assert after_sum["textbooks"]["needs_verification_pct"] == 0.0
            assert after_sum["textbooks"]["vocational_specialist_count"] == 2
            assert after_sum["programs"]["active"] == 122
            assert after_sum["programs"]["needs_verification"] == 0
            assert after_sum["programs"]["needs_verification_pct"] == 0.0
            assert after_sum["programs"]["tvo_with_specialist_books"] == 2
            assert after_sum["programs"]["kardanesh_with_specialist_books"] == 1
            assert after_sum["duplicate_national_codes"] == []

            # 7) Import runs audit history lists the recorded runs
            runs_res = (
                await cl.get(
                    "/api/v1/admin/catalog/import-runs?academic_year_code=1405-1406",
                    headers=headers,
                )
            ).json()
            assert runs_res["total"] >= 2
            assert runs_res["items"][0]["status"] == "success"

            # 8) CSV importer (Excel UTF-8 BOM + semicolon multi-program field_codes)
            csv_payload = (
                "\ufeffslug,title_fa,grade_number,national_code,source_url,validity_status,branch_code,field_codes\n"
                f"g12-kd-csv-book,پودمان پروژه پایانی کاردانش,12,TEST-KD-312999,https://chap.sch.ir/books/312999,active,kar_danesh,{kd_fields[0]};{kd_fields[1]}\n"
            )
            csv_res = await cl.post(
                "/api/v1/admin/catalog/import-csv",
                headers=headers,
                json={
                    "dataset": "textbooks",
                    "academic_year_code": "1405-1406",
                    "dry_run": False,
                    "strict_official_domain": True,
                    "csv_text": csv_payload,
                },
            )
            assert csv_res.status_code == 200, csv_res.text
            assert csv_res.json()["stats"]["textbooks_created"] == 1
            assert csv_res.json()["stats"]["links_created"] == 2

            # 9) Bulk-verify endpoint updates status & URL cleanly
            kd_tb = (
                await cl.get("/api/v1/admin/catalog/textbooks?q=TEST-KD-312999", headers=headers)
            ).json()["items"][0]
            bv = await cl.post(
                "/api/v1/admin/catalog/verification/bulk-verify",
                headers=headers,
                json={
                    "entity": "textbooks",
                    "ids": [kd_tb["id"]],
                    "validity_status": "needs_verification",
                    "official_url": "https://chap.sch.ir/books/312999-v2",
                    "note": "بازبینی مجدد",
                },
            )
            assert bv.status_code == 200 and bv.json()["updated"] == 1

            # 10) Student catalog-textbooks selector displays BOTH common & specialist books
            # Grade 1–9 rejects branch_code
            bad_g5 = await cl.get("/api/v1/curriculum/catalog-textbooks?grade_number=5&branch_code=theoretical")
            assert bad_g5.status_code == 422

            g5 = (await cl.get("/api/v1/curriculum/catalog-textbooks?grade_number=5")).json()
            assert g5["total"] == 8
            assert all(item["scope_level"] == "grade" for item in g5["items"])
            assert all(item["national_code"] for item in g5["items"])

            # Grade 11 TVO returns 11 common + 1 shared specialist (with ready edition!)
            tvo_sel = (
                await cl.get(
                    f"/api/v1/curriculum/catalog-textbooks?grade_number=11&branch_code=technical_vocational&field_code={tvo_fields[0]}"
                )
            ).json()
            assert tvo_sel["common_count"] == 11
            assert tvo_sel["specialist_count"] == 1
            assert tvo_sel["program_validity_status"] == "active"
            assert tvo_sel["program_source_url"].startswith("https://oerp.ir/")
            spec_item = next(i for i in tvo_sel["items"] if i["slug"] == "g11-tvo-spec-shared-test")
            assert spec_item["scope_level"] == "program_specialist"
            assert spec_item["national_code"] == "TEST-TVO-211901"
            assert spec_item["is_official_domain"] is True
            assert spec_item["has_ready_edition"] is True

            # Grade 10 Kardanesh returns common + specialist
            kd_sel = (
                await cl.get(
                    f"/api/v1/curriculum/catalog-textbooks?grade_number=10&field_code={kd_fields[0]}"
                )
            ).json()
            assert kd_sel["branch_code"] == "kar_danesh"
            assert kd_sel["common_count"] == 1
            assert kd_sel["specialist_count"] == 1
            assert {i["slug"] for i in kd_sel["items"]} == {"g10-kd-common-test", "g10-kd-spec-test"}

            # Grade 12 Kardanesh returns CSV-imported specialist book for BOTH linked programs
            kd12_b = (
                await cl.get(
                    f"/api/v1/curriculum/catalog-textbooks?grade_number=12&field_code={kd_fields[1]}"
                )
            ).json()
            assert kd12_b["specialist_count"] == 1
            assert kd12_b["items"][0]["slug"] == "g12-kd-csv-book"

            # Archived textbooks are hidden from the student selector
            arch = await cl.post(f"/api/v1/admin/catalog/textbooks/{kd_tb['id']}/archive", headers=headers)
            assert arch.status_code == 200
            kd12_after = (
                await cl.get(
                    f"/api/v1/curriculum/catalog-textbooks?grade_number=12&field_code={kd_fields[1]}"
                )
            ).json()
            assert kd12_after["total"] == 0

            # 11) RBAC: anonymous and student users are blocked from every new admin endpoint
            await _make_student(env)
            async with client() as anon_cl:
                for method, path in (
                    ("GET", "/api/v1/admin/catalog/verification/summary"),
                    ("GET", "/api/v1/admin/catalog/verification/template"),
                    ("POST", "/api/v1/admin/catalog/verification/bulk-verify"),
                    ("POST", "/api/v1/admin/catalog/import"),
                    ("POST", "/api/v1/admin/catalog/import-csv"),
                    ("GET", "/api/v1/admin/catalog/import-runs"),
                ):
                    anon_res = await anon_cl.request(method, path, json={} if method == "POST" else None)
                    assert anon_res.status_code == 401, f"anon {method} {path}: {anon_res.status_code}"
            async with client() as stu_cl:
                s_headers = await _student_headers(stu_cl, env)
                for method, path in (
                    ("GET", "/api/v1/admin/catalog/verification/summary"),
                    ("GET", "/api/v1/admin/catalog/verification/template"),
                    ("POST", "/api/v1/admin/catalog/verification/bulk-verify"),
                    ("POST", "/api/v1/admin/catalog/import"),
                    ("POST", "/api/v1/admin/catalog/import-csv"),
                    ("GET", "/api/v1/admin/catalog/import-runs"),
                ):
                    stu_res = await stu_cl.request(
                        method, path, headers=s_headers, json={} if method == "POST" else None
                    )
                    assert stu_res.status_code in {401, 403}, f"student {method} {path}: {stu_res.status_code}"
    finally:
        await env.close()
