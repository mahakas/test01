"""Idempotent seeding of curriculum reference data."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, get_settings
from app.db.base import Base
from app.db.catalog_data import GROUND_SPECS
from app.db.catalog_seed import program_specs
from app.db.session import async_session_factory, engine
from app.models.auth import BillingSettings, Plan
from app.models.catalog import EducationGround
from app.models.curriculum import (
    Book,
    BookCurriculumLink,
    BookPage,
    BookStatus,
    EducationBranch,
    EducationCycle,
    FieldOfStudy,
    Grade,
    Major,
    PageStatus,
)

GRADE_TITLES: dict[int, str] = {
    1: "اول دبستان",
    2: "دوم دبستان",
    3: "سوم دبستان",
    4: "چهارم دبستان",
    5: "پنجم دبستان",
    6: "ششم دبستان",
    7: "هفتم (دوره اول متوسطه)",
    8: "هشتم (دوره اول متوسطه)",
    9: "نهم (دوره اول متوسطه)",
    10: "دهم (دوره دوم متوسطه)",
    11: "یازدهم (دوره دوم متوسطه)",
    12: "دوازدهم (دوره دوم متوسطه)",
}

MAJORS: list[tuple[str, str]] = [
    ("math_physics", "ریاضی‌فیزیک"),
    ("experimental", "علوم تجربی"),
    ("humanities", "علوم انسانی"),
]

# Phase 11 (T11.1): 4 official Blueprint subscription tiers + 3 active legacy aliases
# preserved verbatim so existing subscribers and API contracts (`normal`/`pro`/`vip`) stay safe.
DEFAULT_PLANS: list[dict[str, object]] = [
    {
        "code": "gift",
        "name": "هدیه (Gift)",
        "description": "بستهٔ خوش‌آمد و آشنایی رایگان با معلم هوشمند، فلش‌کارت FSRS و برنامه‌ریز مطالعه — ۱۴ روز",
        "price_toman": 0,
        "token_quota": 20_000,
        "monthly_ai_credits": 2_000,
        "monthly_sms_quota": 5,
        "storage_quota_bytes": 50 * 1024 * 1024,
        "duration_days": 14,
        "tier": "gift",
        "legacy_alias_of": None,
        "is_legacy": False,
        "badge_fa": "رایگان / هدیه",
        "features_json": [
            "۲٬۰۰۰ AI Credit هدیه برای گفتگو و حل تمرین مستند",
            "۵ سهمیه پیامک یادآور و اطلاع‌رسانی",
            "۵۰ مگابایت فضای دفترچه و فایل‌های درسی",
            "دسترسی به کتاب درسی تعاملی و برنامه‌ریز مطالعه",
        ],
        "sort_order": 1,
    },
    {
        "code": "basic",
        "name": "پایه (Basic)",
        "description": "مناسب مرور روزانه درس‌ها، حل تمرین و آزمون فصل‌به‌فصل — ۴۹۰٬۰۰۰ تومان برای ۳۰ روز",
        "price_toman": 490_000,
        "token_quota": 500_000,
        "monthly_ai_credits": 50_000,
        "monthly_sms_quota": 25,
        "storage_quota_bytes": 150 * 1024 * 1024,
        "duration_days": 30,
        "tier": "basic",
        "legacy_alias_of": None,
        "is_legacy": False,
        "badge_fa": "اقتصادی",
        "features_json": [
            "۵۰٬۰۰۰ AI Credit ماهانه با قیمت واقعی هر مدل",
            "۲۵ پیامک ماهانه (یادآور آزمون و گزارش والد)",
            "۱۵۰ مگابایت فضای ذخیره‌سازی شخصی",
            "معلم سقراطی، فلش‌کارت FSRS و بانک اشتباهات",
        ],
        "sort_order": 2,
    },
    {
        "code": "professional",
        "name": "حرفه‌ای (Professional)",
        "description": "سهمیه بالا برای حل تصویری با تخته سفید، پادکست، آزمون تشریحی و تحلیل BKT — ۸۹۰٬۰۰۰ تومان برای ۳۰ روز",
        "price_toman": 890_000,
        "token_quota": 1_200_000,
        "monthly_ai_credits": 120_000,
        "monthly_sms_quota": 60,
        "storage_quota_bytes": 500 * 1024 * 1024,
        "duration_days": 30,
        "tier": "professional",
        "legacy_alias_of": None,
        "is_legacy": False,
        "badge_fa": "پیشنهاد محبوب",
        "features_json": [
            "۱۲۰٬۰۰۰ AI Credit ماهانه + اولویت راستی‌آزمایی SymPy",
            "۶۰ پیامک ماهانه (گزارش هفتگی والد و هشدار تکلیف)",
            "۵۰۰ مگابایت فضای ذخیره‌سازی",
            "آزمون ۵‌نوعه با تصحیح روبریک، پادکست آموزشی و تخته سفید",
        ],
        "sort_order": 3,
    },
    {
        "code": "premium",
        "name": "ویژه (Premium)",
        "description": "بیشترین سهمیه AI Credit و پیامک برای آمادگی مستمر، نهایی و کنکور — ۱٬۵۹۰٬۰۰۰ تومان برای ۳۰ روز",
        "price_toman": 1_590_000,
        "token_quota": 2_500_000,
        "monthly_ai_credits": 250_000,
        "monthly_sms_quota": 150,
        "storage_quota_bytes": 2 * 1024 * 1024 * 1024,
        "duration_days": 30,
        "tier": "premium",
        "legacy_alias_of": None,
        "is_legacy": False,
        "badge_fa": "ویژه نهایی و کنکور",
        "features_json": [
            "۲۵۰٬۰۰۰ AI Credit ماهانه برای تمام ایجنت‌ها و حل عمیق",
            "۱۵۰ پیامک ماهانه برای خانواده، کلاس و یادآورهای هوشمند",
            "۲ گیگابایت فضای ذخیره‌سازی ابری",
            "دسترسی کامل به تحلیل چندپایه کنکور و پشتیبانی ویژه",
        ],
        "sort_order": 4,
    },
    # Legacy aliases (kept active with original prices/quotas for backward compatibility)
    {
        "code": "normal",
        "name": "اقتصادی",
        "description": "مناسب مرور روزانه درس‌ها و حل تمرین — ۵۰۰٬۰۰۰ تومان برای ۳۰ روز",
        "price_toman": 500_000,
        "token_quota": 500_000,
        "monthly_ai_credits": 50_000,
        "monthly_sms_quota": 25,
        "storage_quota_bytes": 100 * 1024 * 1024,
        "duration_days": 30,
        "tier": "basic",
        "legacy_alias_of": "basic",
        "is_legacy": True,
        "badge_fa": "نسخه قبلی پایه",
        "features_json": ["معادل رسمی: بستهٔ پایه (Basic)", "۵۰٬۰۰۰ AI Credit + ۲۵ پیامک"],
        "sort_order": 101,
    },
    {
        "code": "pro",
        "name": "حرفه‌ای",
        "description": "سهمیهٔ توکن بیشتر برای پرسش تصویری، صوتی و آزمون — ۹۰۰٬۰۰۰ تومان برای ۳۰ روز",
        "price_toman": 900_000,
        "token_quota": 1_200_000,
        "monthly_ai_credits": 120_000,
        "monthly_sms_quota": 60,
        "storage_quota_bytes": 250 * 1024 * 1024,
        "duration_days": 30,
        "tier": "professional",
        "legacy_alias_of": "professional",
        "is_legacy": True,
        "badge_fa": "نسخه قبلی حرفه‌ای",
        "features_json": ["معادل رسمی: بستهٔ حرفه‌ای (Professional)", "۱۲۰٬۰۰۰ AI Credit + ۶۰ پیامک"],
        "sort_order": 102,
    },
    {
        "code": "vip",
        "name": "هوشمندانه",
        "description": "بیشترین سهمیهٔ توکن برای آمادگی مستمر و کنکور — ۲٬۷۵۰٬۰۰۰ تومان برای ۹۰ روز",
        "price_toman": 2_750_000,
        "token_quota": 4_000_000,
        "monthly_ai_credits": 400_000,
        "monthly_sms_quota": 250,
        "storage_quota_bytes": 1024 * 1024 * 1024,
        "duration_days": 90,
        "tier": "premium",
        "legacy_alias_of": "premium",
        "is_legacy": True,
        "badge_fa": "نسخه قبلی ویژه",
        "features_json": ["معادل رسمی: بستهٔ ویژه (Premium)", "۴۰۰٬۰۰۰ AI Credit + ۲۵۰ پیامک (۹۰ روز)"],
        "sort_order": 103,
    },
]


async def seed_plans(session: AsyncSession) -> None:
    existing_rows = {
        plan.code: plan for plan in (await session.scalars(select(Plan))).all()
    }
    for item in DEFAULT_PLANS:
        code = str(item["code"])
        existing = existing_rows.get(code)
        if existing is None:
            session.add(
                Plan(
                    code=code,
                    name=str(item["name"]),
                    description=str(item["description"]),
                    price_toman=int(item["price_toman"]),  # type: ignore[arg-type]
                    token_quota=int(item["token_quota"]),  # type: ignore[arg-type]
                    monthly_ai_credits=int(item["monthly_ai_credits"]),  # type: ignore[arg-type]
                    monthly_sms_quota=int(item["monthly_sms_quota"]),  # type: ignore[arg-type]
                    storage_quota_bytes=int(item["storage_quota_bytes"]),  # type: ignore[arg-type]
                    duration_days=int(item["duration_days"]),  # type: ignore[arg-type]
                    tier=str(item["tier"]),
                    legacy_alias_of=item["legacy_alias_of"],  # type: ignore[arg-type]
                    is_legacy=bool(item["is_legacy"]),
                    badge_fa=item["badge_fa"],  # type: ignore[arg-type]
                    features_json=list(item["features_json"]),  # type: ignore[arg-type]
                    sort_order=int(item["sort_order"]),  # type: ignore[arg-type]
                    is_active=True,
                )
            )
        else:
            # Safe idempotent backfill of new Phase 11 metadata on pre-existing rows without overwriting edits.
            if (existing.tier or "legacy") == "legacy" and item["tier"] != "legacy":
                existing.tier = str(item["tier"])
            if int(existing.monthly_ai_credits or 0) == 0 and int(item["monthly_ai_credits"]) > 0:  # type: ignore[arg-type]
                existing.monthly_ai_credits = int(item["monthly_ai_credits"])  # type: ignore[arg-type]
            if int(existing.monthly_sms_quota or 0) == 0 and int(item["monthly_sms_quota"]) > 0:  # type: ignore[arg-type]
                existing.monthly_sms_quota = int(item["monthly_sms_quota"])  # type: ignore[arg-type]
            if existing.legacy_alias_of is None and item["legacy_alias_of"] is not None:
                existing.legacy_alias_of = str(item["legacy_alias_of"])
                existing.is_legacy = bool(item["is_legacy"])
            if not existing.badge_fa and item["badge_fa"]:
                existing.badge_fa = str(item["badge_fa"])
            if not existing.features_json and item["features_json"]:
                existing.features_json = list(item["features_json"])  # type: ignore[arg-type]


async def seed_billing_settings(session: AsyncSession) -> None:
    existing = await session.get(BillingSettings, 1)
    if existing is None:
        session.add(
            BillingSettings(
                id=1,
                token_price_per_1k_toman=1000,
                starter_tokens=15_000,
                starter_duration_days=7,
                starter_storage_bytes=25 * 1024 * 1024,
            )
        )


async def seed_grades(session: AsyncSession) -> None:
    existing = set((await session.scalars(select(Grade.number))).all())
    for number in range(1, 13):
        if number not in existing:
            session.add(
                Grade(number=number, title=GRADE_TITLES[number], has_major=number >= 10)
            )


async def seed_majors(session: AsyncSession) -> None:
    existing = set((await session.scalars(select(Major.code))).all())
    for code, title in MAJORS:
        if code not in existing:
            session.add(Major(title=title, code=code))


async def seed_curriculum_taxonomy(session: AsyncSession) -> None:
    """Seed the stable K-12 structure every install needs for the academic picker.

    Branches, the four theoretical programs and the vocational/Kardanesh
    «شاخه → زمینه → رشته» tree come from the owner reference list in
    ``catalog_data``. Year-specific validity, textbooks and subjects are still
    imported separately by ``catalog_seed`` (which reuses the same codes).
    """
    cycle_specs = [
        ("primary", "ابتدایی", 1),
        ("lower_secondary", "متوسطهٔ اول", 2),
        ("upper_secondary", "متوسطهٔ دوم", 3),
    ]
    branch_specs = [
        ("theoretical", "نظری", 1),
        ("technical_vocational", "فنی‌وحرفه‌ای", 2),
        ("kar_danesh", "کاردانش", 3),
    ]

    cycles_by_code = {
        item.code: item
        for item in (await session.scalars(select(EducationCycle))).all()
    }
    for code, title, order in cycle_specs:
        if code not in cycles_by_code:
            item = EducationCycle(code=code, title=title, sort_order=order)
            session.add(item)
            cycles_by_code[code] = item
    branches_by_code = {
        item.code: item
        for item in (await session.scalars(select(EducationBranch))).all()
    }
    for code, title, order in branch_specs:
        if code not in branches_by_code:
            item = EducationBranch(
                code=code,
                title=title,
                min_grade=10,
                max_grade=12,
                sort_order=order,
                is_active=True,
            )
            session.add(item)
            branches_by_code[code] = item
    await session.flush()

    theoretical = branches_by_code["theoretical"]
    existing_fields = set((await session.scalars(select(FieldOfStudy.code))).all())
    legacy_majors = (await session.scalars(select(Major).order_by(Major.id))).all()
    field_specs = [(major.code, major.title) for major in legacy_majors]
    field_specs.append(("islamic_studies", "علوم و معارف اسلامی"))
    for sort_order, (code, title) in enumerate(field_specs, start=1):
        if code not in existing_fields:
            session.add(
                FieldOfStudy(
                    branch_id=theoretical.id,
                    code=code,
                    title=title,
                    sort_order=sort_order,
                    is_active=True,
                )
            )
    await session.flush()

    # فنی‌وحرفه‌ای / کاردانش: شاخه → زمینه → رشته. Without these rows the picker
    # offered the two non-theoretical tracks but «زمینه» stayed empty and «رشته»
    # permanently disabled, so nothing could be selected. Codes match
    # ``catalog_seed.program_specs()`` so the 1405–1406 import only adds the
    # year/validity rows instead of duplicating programs.
    grounds_by_key: dict[tuple[int, str], EducationGround] = {
        (ground.branch_id, ground.code): ground
        for ground in (await session.scalars(select(EducationGround))).all()
    }
    ground_order: dict[str, int] = {}
    for branch_code, ground_code, ground_title in GROUND_SPECS:
        branch = branches_by_code.get(branch_code)
        if branch is None or (branch.id, ground_code) in grounds_by_key:
            continue
        ground_order[branch_code] = ground_order.get(branch_code, 0) + 1
        ground = EducationGround(
            branch_id=branch.id,
            code=ground_code,
            title=ground_title,
            sort_order=ground_order[branch_code],
            is_active=True,
        )
        session.add(ground)
        grounds_by_key[(branch.id, ground_code)] = ground
    await session.flush()

    existing_fields = set((await session.scalars(select(FieldOfStudy.code))).all())
    for sort_order, (branch_code, ground_code, code, title) in enumerate(program_specs(), start=100):
        branch = branches_by_code.get(branch_code)
        ground = grounds_by_key.get((branch.id, ground_code)) if branch is not None else None
        if code in existing_fields or branch is None or ground is None:
            continue
        session.add(
            FieldOfStudy(
                branch_id=branch.id,
                code=code,
                title=title,
                ground_id=ground.id,
                sort_order=sort_order,
                is_active=True,
            )
        )
    await session.flush()

    cycle_for_grade = {
        **{n: cycles_by_code["primary"] for n in range(1, 7)},
        **{n: cycles_by_code["lower_secondary"] for n in range(7, 10)},
        **{n: cycles_by_code["upper_secondary"] for n in range(10, 13)},
    }
    grades = (await session.scalars(select(Grade))).all()
    for grade in grades:
        expected_cycle = cycle_for_grade.get(grade.number)
        if expected_cycle is not None:
            grade.cycle_id = expected_cycle.id


DEMO_BOOK_TITLE = "فیزیک ۳ — کتاب آزمایشی"
DEMO_PAGES = [
    {
        "printed_page_number": 8,
        "chapter_number": 1,
        "chapter_title": "حرکت بر خط راست",
        "markdown_content": (
            "# حرکت یکنواخت\n\nدر حرکت یکنواخت، سرعت ثابت است و مکان با زمان تغییر می‌کند. "
            "رابطهٔ سرعت متوسط برابر است با $v_{avg}=\\frac{\\Delta x}{\\Delta t}$.\n\n"
            "اگر جسم در هر بازهٔ زمانی مساوی، جابه‌جایی مساوی داشته باشد، حرکت یکنواخت است."
        ),
        "visual_elements": [],
    },
    {
        "printed_page_number": 9,
        "chapter_number": 1,
        "chapter_title": "حرکت بر خط راست",
        "markdown_content": (
            "# شتاب متوسط\n\nشتاب متوسط از تقسیم تغییرات سرعت بر بازهٔ زمانی به دست می‌آید: "
            "$a_{avg}=\\frac{\\Delta v}{\\Delta t}$.\n\n"
            "واحد شتاب در دستگاه SI، متر بر مجذور ثانیه است."
        ),
        "visual_elements": [],
    },
    {
        "printed_page_number": 10,
        "chapter_number": 1,
        "chapter_title": "حرکت بر خط راست",
        "markdown_content": (
            "# نمودار مکان ـ زمان\n\nشیب نمودار مکان ـ زمان، سرعت را نشان می‌دهد. "
            "شیب خط راست برابر نسبت تغییر مکان به تغییر زمان است.\n\n"
            "در نمودار مکان بر حسب زمان، محور افقی زمان و محور عمودی مکان را نشان می‌دهد."
        ),
        "visual_elements": [
            {"label": "نمودار مکان ـ زمان", "type": "graph", "scientific_description": "خط راست؛ شیب خط بیانگر سرعت است."}
        ],
    },
]


def _ensure_demo_assets() -> tuple[str, list[str]]:
    """Create clearly labelled synthetic PDF/page images; never real textbook content."""
    storage = BACKEND_DIR / "storage" / "demo"
    storage.mkdir(parents=True, exist_ok=True)
    pdf_path = storage / "sample_physics.pdf"
    page_paths: list[str] = []
    document = pymupdf.open()
    for index, page_data in enumerate(DEMO_PAGES, start=1):
        page = document.new_page(width=595, height=842)
        page.insert_text((48, 70), "Iran AI Tutor - DEMO SAMPLE", fontsize=16)
        page.insert_text((48, 110), f"Synthetic page {index} (not an official textbook)", fontsize=12)
        page.insert_text((48, 165), f"Sample lesson page {index}", fontsize=18)
        page.insert_text((48, 205), "Static demo asset; educational responses use the seeded database fixture.", fontsize=11)
        image_path = storage / f"sample_physics_page_{index}.png"
        image = Image.new("RGB", (595, 842), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 20, 575, 822), outline="#4d9a84", width=3)
        draw.text((45, 60), "DEMO ONLY - synthetic sample, not textbook content", fill="#177e77")
        draw.text((45, 115), f"Sample page {index}: {page_data['chapter_title']}", fill="#33443c")
        image.save(image_path)
        page_paths.append(str(image_path))
    document.save(pdf_path)
    document.close()
    return str(pdf_path), page_paths


async def _seed_demo_book(session: AsyncSession, *, grade: Grade, major: Major) -> None:
    existing = await session.scalar(select(Book).where(Book.title == DEMO_BOOK_TITLE))
    if existing is not None:
        return
    pdf_path, image_paths = _ensure_demo_assets()
    book = Book(
        title=DEMO_BOOK_TITLE,
        grade_id=grade.id,
        major_id=major.id,
        pdf_file_path=pdf_path,
        total_pdf_pages=len(DEMO_PAGES),
        status=BookStatus.ready,
        catalog_status="demo",
    )
    session.add(book)
    await session.flush()
    field = await session.scalar(select(FieldOfStudy).where(FieldOfStudy.code == "math_physics"))
    branch = await session.scalar(select(EducationBranch).where(EducationBranch.code == "theoretical"))
    if field is not None and branch is not None:
        session.add(
            BookCurriculumLink(
                book_id=book.id,
                branch_id=branch.id,
                field_of_study_id=field.id,
                scope_code="field:math_physics",
            )
        )
    for index, page_data in enumerate(DEMO_PAGES, start=1):
        session.add(
            BookPage(
                book_id=book.id,
                pdf_page_index=index,
                printed_page_number=page_data["printed_page_number"],
                chapter_number=page_data["chapter_number"],
                chapter_title=page_data["chapter_title"],
                markdown_content=page_data["markdown_content"],
                visual_elements=page_data["visual_elements"],
                page_image_path=image_paths[index - 1],
                status=PageStatus.done,
                warnings=[],
                extraction_model="deterministic-demo-fixture",
            )
        )


async def _ensure_sqlite_demo_columns(connection) -> None:
    """Safely add newly introduced columns when upgrading an existing SQLite demo DB."""
    if connection.dialect.name != "sqlite":
        return
    billing_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(billing_settings)"))).fetchall()
    }
    if billing_cols and "admin_preferences" not in billing_cols:
        await connection.execute(
            text("ALTER TABLE billing_settings ADD COLUMN admin_preferences JSON NOT NULL DEFAULT '{}'")
        )
    if billing_cols and "system_config" not in billing_cols:
        await connection.execute(
            text("ALTER TABLE billing_settings ADD COLUMN system_config JSON NOT NULL DEFAULT '{}'")
        )
    grade_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(grades)"))).fetchall()
    }
    if grade_cols and "cycle_id" not in grade_cols:
        await connection.execute(text("ALTER TABLE grades ADD COLUMN cycle_id INTEGER"))

    unit_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(curriculum_units)"))).fetchall()
    }
    if unit_cols and "branch_id" not in unit_cols:
        await connection.execute(text("ALTER TABLE curriculum_units ADD COLUMN branch_id INTEGER"))
    if unit_cols and "field_of_study_id" not in unit_cols:
        await connection.execute(text("ALTER TABLE curriculum_units ADD COLUMN field_of_study_id INTEGER"))

    book_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(books)"))).fetchall()
    }
    book_additions = {
        "academic_year_id": "INTEGER",
        "edition_label": "VARCHAR(80)",
        "print_year": "INTEGER",
        "publisher": "VARCHAR(180)",
        "official_source_url": "VARCHAR(1024)",
        "source_checksum": "VARCHAR(128)",
        "catalog_status": "VARCHAR(32) NOT NULL DEFAULT 'legacy_unverified'",
        "approved_at": "DATETIME",
        "qa_reviewed_by": "VARCHAR(128)",
        "qa_note": "TEXT",
    }
    for column, sql_type in book_additions.items():
        if book_cols and column not in book_cols:
            await connection.execute(text(f"ALTER TABLE books ADD COLUMN {column} {sql_type}"))

    for table_name in ("chat_sessions", "exam_sessions"):
        columns = {
            row[1]
            for row in (
                await connection.execute(text(f"PRAGMA table_info({table_name})"))
            ).fetchall()
        }
        if columns and "branch_code" not in columns:
            await connection.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN branch_code VARCHAR(64)")
            )
        if table_name == "chat_sessions" and columns and "pinned" not in columns:
            await connection.execute(
                text("ALTER TABLE chat_sessions ADD COLUMN pinned BOOLEAN NOT NULL DEFAULT 0")
            )

    page_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(book_pages)"))).fetchall()
    }
    if page_cols and "original_markdown_content" not in page_cols:
        await connection.execute(
            text("ALTER TABLE book_pages ADD COLUMN original_markdown_content TEXT")
        )
    # Phase 1 RBAC columns on `users` (existing demo SQLite files).
    user_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(users)"))).fetchall()
    }
    if user_cols:
        if "grade_level" not in user_cols:
            await connection.execute(text("ALTER TABLE users ADD COLUMN grade_level INTEGER"))
        if "major" not in user_cols:
            await connection.execute(text("ALTER TABLE users ADD COLUMN major VARCHAR(64)"))
        if "plan_id" not in user_cols:
            await connection.execute(text("ALTER TABLE users ADD COLUMN plan_id INTEGER"))
        # Phone/password auth + soft delete (hotfix 2026-11-22). Mirrors the Alembic
        # migration so an existing local demo file keeps working without a reset.
        user_auth_additions = {
            "password_hash": "VARCHAR(255)",
            "phone_verified_at": "DATETIME",
            "last_password_change_at": "DATETIME",
            "deleted_at": "DATETIME",
            "deleted_by": "VARCHAR(128)",
        }
        for column, sql_type in user_auth_additions.items():
            if column not in user_cols:
                await connection.execute(text(f"ALTER TABLE users ADD COLUMN {column} {sql_type}"))
    otp_cols = {
        row[1]
        for row in (await connection.execute(text("PRAGMA table_info(otp_codes)"))).fetchall()
    }
    if otp_cols and "purpose" not in otp_cols:
        await connection.execute(
            text("ALTER TABLE otp_codes ADD COLUMN purpose VARCHAR(24) NOT NULL DEFAULT 'login'")
        )


async def seed_database() -> None:
    """Create demo schema when requested and seed curriculum reference data."""
    settings = get_settings()
    if settings.demo_mode:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await _ensure_sqlite_demo_columns(connection)
    async with async_session_factory() as session:
        await seed_grades(session)
        await seed_majors(session)
        await seed_curriculum_taxonomy(session)
        await seed_plans(session)
        await seed_billing_settings(session)
        # Phase 2: capability registry + skills + Phase 1 dynamic RBAC (idempotent, admin-safe).
        from app.services.capability_service import seed_capabilities
        from app.services.rbac_matrix_service import seed_rbac
        from app.services.skill_seed import seed_skills

        await seed_rbac(session)
        await seed_capabilities(session)
        await seed_skills(session)
        await session.flush()
        if settings.demo_mode:
            grade = await session.scalar(select(Grade).where(Grade.number == 12))
            major = await session.scalar(select(Major).where(Major.code == "math_physics"))
            if grade is not None and major is not None:
                await _seed_demo_book(session, grade=grade, major=major)
        await session.commit()
        # Phase 4 (hotfix): environment-controlled development test account. No-op unless
        # DEV_SEED_ENABLED=true, and refused outright in production.
        from app.db.dev_seed import seed_development_account

        await seed_development_account(session)
        await session.commit()
