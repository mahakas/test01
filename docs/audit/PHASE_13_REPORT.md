# گزارش فاز ۱۳ — تکمیل و راستی‌آزمایی کاتالوگ آموزشی ایران (۱۴۰۵–۱۴۰۶)

- **شاخه:** `arena/40e89e32-test01`
- **کامیت پایه (فاز ۱۲):** `af5f06d`
- **تاریخ تکمیل:** `2026-12-06`
- **وظایف نقشهٔ راه (`docs/audit/IMPLEMENTATION_ROADMAP.md`):** `T13.1`، `T13.2`، `T13.3`
- **وضعیت:** **زیرساخت نرم‌افزاری، پایگاه داده، API، پایپ‌لاین ورود رسمی و رابط کاربری ۱۰۰٪ تکمیل و `VERIFIED`** · **بستهٔ دادهٔ رسمی ۱۴۰۵–۱۴۰۶ وزارت آموزش‌وپرورش (`chap.sch.ir` / بخشنامهٔ رشته‌ها): در انتظار تأمین توسط تیم محتوا (بدون تولید کد ساختگی)**

---

## ۱. خلاصهٔ اجرایی و اصل صداقت داده

طبق سیاست صریح مخزن (`backend/app/models/catalog.py` و `docs/IRAN_EDUCATION_CATALOG_1405_1406.md`) و وابستگی ثبت‌شده در `IMPLEMENTATION_ROADMAP.md` (*«منابع رسمی آموزش‌وپرورش ۱۴۰۵–۱۴۰۶ — تأمین داده توسط تیم محتوا»*)، **هیچ `national_code` رسمی یا مصوبهٔ رشته‌ای به‌صورت ساختگی تولید نشده است**. در نتیجه:

1. داده‌های پایهٔ Seed (`seed_education_catalog_1405_1406`) دست‌نخورده و سازگار با ۲۶ تست قبلی کاتالوگ باقی ماندند (`211` کتاب، `303` ارتباط، `122` رشته شامل `4` نظری + `44` فنی‌وحرفه‌ای + `74` کاردانش، `118` ردیف `program_availability`).
2. **تمامی قابلیت‌های فنی `T13.1` تا `T13.3`** پیاده‌سازی و به‌صورت End-to-End تست شدند؛ از جمله اثبات خودکار رسیدن به **`0.0%` `needs_verification` و صفر `national_code` تهی (`NULL`)** روی هر ۲۱۱ کتاب و هر ۱۲۲ رشته همراه با کتاب‌های تخصصی مشترک و اختصاصی فنی‌وحرفه‌ای/کاردانش پس از ورود بستهٔ رسمی.

---

## ۲. جزئیات تغییرات به‌تفکیک وظایف

### `T13.1` — لینک‌های رسمی (`source_url` / `official_url`) و اعتبارسنجی مراجع مصوب
- **مدل و مایگریشن (`a0b1c2d3e4f5_phase13_catalog_verification.py`):**
  - افزودن ستون اختیاری `source_url VARCHAR(1024) NULL` به `program_availability` برای ثبت لینک مستقیم بخشنامه‌ها و مصوبات رسمی رشته‌ها (به‌صورت کامل برگشت‌پذیر با `batch_alter_table`).
  - حفظ `source_url` در عملیات کپی ساختار سال تحصیلی (`copy_year_structure`).
- **ماژول مرجع رسمی (`backend/app/db/catalog_data_official.py`):**
  - فهرست دامنه‌های رسمی مصوب (`OFFICIAL_EDUCATION_DOMAINS`: `chap.sch.ir`, `oerp.ir`, `roshd.ir`, `irtextbook.ir`, `medu.ir`, `tvu.ac.ir`) و مراجع رسمی منطبق با `docs/research/curriculum_resources/source-map.md`.
  - تابع `validate_and_normalize_official_url` (فقط `http://` و `https://`، رد `javascript:`، `data:`، `ftp://`، `//`، نویسه‌های کنترلی، نام کاربری/گذرواژهٔ تعبیه‌شده و طول > ۱۰۲۴؛ پشتیبانی از حالت `require_official_domain=True`).
  - تابع `is_official_education_url` برای نشان اعتماد «رسمی» در API و رابط کاربری.
- **API و سرویس CRUD (`admin_catalog_service.py`, `academic_profile.py`):**
  - پشتیبانی دوطرفه از نام مستعار `official_url` در ورودی و خروجی `textbooks`، `program-availability` (متصل به `source_url`) و `editions` (متصل به `official_source_url`) به همراه `is_official_domain`.
  - ثبت خودکار `verified_at` هنگام تغییر `validity_status` به `active`.
  - نمایش `source_url` و `official_url` رشته‌ها در `GET /api/v1/account/academic-profile`.
  - گسترش جست‌وجو (`national_code` و `source_url`) و فیلترهای `has_national_code`، `has_source_url` و `branch_id`.
- **رابط کاربری (`frontend/lib/adminCatalog.ts`, `frontend/components/AdminCatalogManager.tsx`):**
  - افزودن ستون کلیک‌پذیر ایمن `source_url` (`target="_blank" rel="noopener noreferrer"`, محافظت‌شده با `isSafeHttpUrl`) با نشان سبز «رسمی» برای دامنه‌های مصوب در جداول `textbooks`، `audiences`، `special`، `program-availability` و ستون `official_source_url` در `editions`؛ مسدودسازی لینک‌های ناامن (`لینک نامعتبر`).
  - افزودن فیلد `type="url" dir="ltr"` با راهنمای `https://chap.sch.ir/books/...`، فیلترهای کد/لینک رسمی، و دکمهٔ میان‌بر به `/admin/education/verification`.

### `T13.2` — یکتایی `national_code` در هر سال تحصیلی و گزارش آمادگی
- **ایندکس یکتای جزئی پایگاه داده (`uq_catalog_textbook_year_national_code`):**
  - تعریف در `CatalogTextbook.__table_args__` و مایگریشن `a0b1c2d3e4f5`: یکتایی `(academic_year_id, national_code)` مشروط به `national_code IS NOT NULL AND academic_year_id IS NOT NULL` (سازگار با SQLite و PostgreSQL — امکان ثبت چند `NULL` صادقانه و امکان تکرار یک `national_code` در سال تحصیلی متفاوت مثل `1406-1407`).
- **نرمال‌سازی و اعتبارسنجی لایهٔ سرویس (`normalize_national_code`, `_check_unique`):**
  - تبدیل خودکار ارقام فارسی (`۰–۹`) و عربی (`٠–٩`) به لاتین و حذف فاصله/نیم‌فاصله بدون تولید کد ساختگی.
  - بازگشت `409 Conflict` با پیام فارسی و نام کتاب متعارض در `POST`/`PATCH` هنگام تداخل `national_code` در همان سال تحصیلی (و نیز تداخل `slug`).
  - پشتیبانی از **جابه‌جایی اتمیک کدها (code swap)** بین دو کتاب در یک بستهٔ ورود دسته‌ای بدون خطای موقت ایندکس یکتا.
- **ممیزی آمادگی و خروجی قالب (`catalog_verification_service.py`):**
  - `GET /api/v1/admin/catalog/verification/summary` — آمار دقیق پوشش `national_code` و `source_url`، نرخ `needs_verification`، ماتریس ۱۲ پایه، ۳ شاخه، ۸ زمینهٔ هنرستانی، کشف کدهای تکراری، شاخص `ready_for_zero_gap` و ۱۰ اجرای اخیر `catalog_import_runs`.
  - `GET /api/v1/admin/catalog/verification/template` — خروجی آمادهٔ JSON (قابل ارسال مستقیم به `/import`) و CSV اکسل با UTF-8 BOM (`scope=all|missing_only|textbooks|programs`).
  - افزودن کلید افزایشی `verification` به `GET /api/v1/admin/catalog/overview` بدون تغییر در ساختار قبلی `counts`/`entities`.

### `T13.3` — پایپ‌لاین ورود رسمی (`catalog/import`)، گزارش `catalog_import_runs` و انتخاب‌گر دانش‌آموز
- **پایپ‌لاین تراکنشی ورود (`POST /api/v1/admin/catalog/import` و `POST /api/v1/admin/catalog/import-csv`):**
  - اعتبارسنجی کامل پیش از نوشتن هر ردیف (جمع‌آوری هم‌زمان خطاهای `source_url` و `national_code` در یک دور `dry_run=true` بدون ثبت در دیتابیس؛ در حالت واقعی خطای `422` با جزئیات ساختاری و بدون نوشتن ناقص).
  - تکمیل/به‌روزرسانی ۲۱۱ کتاب پایه، افزودن کتاب‌های تخصصی فنی‌وحرفه‌ای و کاردانش و کتاب‌های مشترک کاردانش، و ثبت کتاب مشترک بین چند رشته (`field_codes`) به‌صورت **یک رکورد `CatalogTextbook` + N ارتباط `CatalogCourseTextbook` با `scope_code` یکتا** (Idempotent).
  - به‌روزرسانی/ایجاد وضعیت اعتبار تمام ۱۲۲ رشته (`4` نظری + `44` فنی‌وحرفه‌ای + `74` کاردانش) با `validity_status`، `source_url`/`official_url`، بازهٔ سال و `evidence_note`.
  - ذخیرهٔ خودکار `CatalogSource`، ردیف ممیزی `CatalogImportRun` (با آمار دقیق و متادیتای منبع در `stats`) و `AdminActionLog`.
  - پشتیبانی از CSV فارسی با UTF-8 BOM و `field_codes` جداشده با `;` یا `|`.
- **تأیید گروهی و تاریخچه (`POST /api/v1/admin/catalog/verification/bulk-verify`, `GET /api/v1/admin/catalog/import-runs`).**
- **ابزار خط فرمان (`backend/app/db/catalog_official_import.py`):** اجرای مستقیم با `--file pack.json|.csv --dry-run --strict-official-domain --year 1405-1406`.
- **میز کار ادمین (`/admin/education/verification` — `AdminCatalogVerificationPanel.tsx`):**
  - کارت‌های KPI، هشدار شفاف فاصله تا ۰٪ `needs_verification`، جدول پوشش ۳ شاخه و ۱۲ پایه، پیوند مراجع رسمی آموزش‌وپرورش، دانلود قالب JSON/CSV، فرم ورود با آپلود فایل/چسباندن متن + سوئیچ `strict_official_domain` + `Dry-Run` + ثبت نهایی + جدول خطاها + تاریخچهٔ `catalog_import_runs`.
  - بنر وضعیت راستی‌آزمایی در `/admin/education` (`AdminEducationIndex.tsx`).
- **انتخاب‌گر کتاب‌های دانش‌آموز (`GET /api/v1/curriculum/catalog-textbooks` + `AcademicProfilePicker.tsx`):**
  - پایه‌های ۱–۹: کتاب‌های پایه‌محور (رد `branch_code`/`field_code` با `422`).
  - پایه‌های ۱۰–۱۲: ترکیب هم‌زمان کتاب‌های مشترک شاخه (`branch_common`) و کتاب‌های تخصصی رشته (`program_specialist`) بدون تکرار، حذف خودکار کتاب‌های آرشیوشده، نمایش `national_code`، لینک رسمی ایمن و وضعیت آماده بودن نسخهٔ PDF (`has_ready_edition`).

---

## ۳. مسیرهای OpenAPI افزوده‌شده (`445 → 452`، `+7 / -0`)

| متد | مسیر | دسترسی |
|---|---|---|
| `GET` | `/api/v1/admin/catalog/verification/summary` | `require_admin` + `can_manage_education_catalog` |
| `GET` | `/api/v1/admin/catalog/verification/template` | `require_admin` + `can_manage_education_catalog` |
| `POST` | `/api/v1/admin/catalog/verification/bulk-verify` | `require_admin` + `can_manage_education_catalog` |
| `POST` | `/api/v1/admin/catalog/import` | `require_admin` + `can_manage_education_catalog` |
| `POST` | `/api/v1/admin/catalog/import-csv` | `require_admin` + `can_manage_education_catalog` |
| `GET` | `/api/v1/admin/catalog/import-runs` | `require_admin` + `can_manage_education_catalog` |
| `GET` | `/api/v1/curriculum/catalog-textbooks` | عمومی/دانش‌آموز (فقط خواندنی) |

*(هیچ مسیر موجودی حذف یا شکسته نشده است: `REMOVED=0`.)*

---

## ۴. فهرست فایل‌های تغییریافته (`17` فایل: `8` جدید، `9` ویرایش‌شده)

### فایل‌های جدید (`8`)
1. `backend/alembic/versions/a0b1c2d3e4f5_phase13_catalog_verification.py`
2. `backend/app/db/catalog_data_official.py`
3. `backend/app/db/catalog_official_import.py`
4. `backend/app/services/catalog_verification_service.py`
5. `backend/tests/test_phase13_catalog_1405_1406.py`
6. `frontend/app/admin/education/verification/page.tsx`
7. `frontend/components/AdminCatalogVerificationPanel.tsx`
8. `frontend/tests/Phase13CatalogVerification.test.tsx`

### فایل‌های ویرایش‌شده (`9`)
1. `backend/app/models/catalog.py`
2. `backend/app/services/admin_catalog_service.py`
3. `backend/app/api/admin_catalog.py`
4. `backend/app/api/curriculum.py`
5. `backend/app/api/academic_profile.py`
6. `frontend/lib/adminCatalog.ts`
7. `frontend/components/AdminCatalogManager.tsx`
8. `frontend/components/AdminEducationIndex.tsx`
9. `frontend/components/AcademicProfilePicker.tsx`

*(مستندات به‌روزشده در همین مرحله: `docs/audit/GAP_ANALYSIS.md`، `.kilocode/rules/architecture.md`، `docs/audit/PHASE_13_REPORT.md` — جمع کل فایل‌ها در `git status`: `20` فایل: `9` جدید + `11` ویرایش‌شده.)*

---

## ۵. نتایج واقعی راستی‌آزمایی و شاخص‌ها

| گیت / بررسی | نتیجه | جزئیات واقعی |
|---|---|---|
| `python -m compileall -q` | **PASS** | `0` خطای نحوی |
| Alembic round-trip (SQLite) | **PASS** | `upgrade head` (`a0b1c2d3e4f5`) → `downgrade f9a0b1c2d3e4` → `upgrade head` (`a0b1c2d3e4f5`) |
| OpenAPI diff | **PASS** | `445 → 452` (`ADDED=7, REMOVED=0`) |
| RBAC guard test | **PASS** | `test_every_admin_operation_carries_require_admin` (`1 passed, 5.42s`) |
| تست‌های هدفمند فاز ۱۳ (BE) | **PASS** | `tests/test_phase13_catalog_1405_1406.py` (`3 passed, 11.06s`) |
| **مجموعهٔ کامل تست‌های Backend** | **PASS** | **`.venv/bin/pytest -q`: `856 passed, 15 skipped, 0 failed, 13 warnings` (`623.07s`)** |
| TypeScript (`npx tsc --noEmit`) | **PASS** | `0` خطا |
| ESLint (`npx eslint --max-warnings=0 .`) | **PASS** | `0` خطا، `0` هشدار |
| **مجموعهٔ کامل تست‌های Frontend** | **PASS** | **`npx vitest run`: `61/61 files, 344/344 tests passed` (`72.86s`)** |
| Production Build (`npx next build`) | **PASS** | **`53/53` صفحه (`15.1s` compile, `1195ms` static generation)** — شامل `/admin/education/verification` |

### مقایسهٔ شاخص‌های مخزن (فاز ۱۲ → فاز ۱۳)
- **OpenAPI ops:** `445 → 452` (`+7`)
- **ORM tables:** `111 → 111` (بدون تغییر تعداد؛ افزودن `program_availability.source_url` و partial unique index)
- **Alembic migrations:** `49 → 50` (head `a0b1c2d3e4f5`)
- **Backend `app/**/*.py`:** `193 → 196` (`+3`) · **services:** `95 → 96` (incl. `__init__.py`) · **api:** `50` (incl. `__init__.py`)
- **Admin sidebar tabs:** `26` (ثابت)
- **Frontend `page.tsx` routes:** `52 → 53` (`+1`: `/admin/education/verification`)

---

## ۶. دستورالعمل عملیاتی تیم محتوا برای صفر کردن `needs_verification`

1. ورود به `/admin/education/verification` (یا فراخوانی `GET /api/v1/admin/catalog/verification/template?academic_year_code=1405-1406&format=csv&scope=textbooks` و `scope=programs`).
2. تکمیل ستون‌های `national_code` و `source_url` مطابق جداول رسمی ۱۴۰۵–۱۴۰۶ در `chap.sch.ir` و وضعیت اعتبار ۱۱۸ رشتهٔ فنی‌وحرفه‌ای/کاردانش (+ ۴ رشتهٔ نظری) مطابق بخشنامهٔ رسمی `oerp.ir` / `medu.ir`.
3. افزودن کتاب‌های تخصصی فنی‌وحرفه‌ای و کاردانش با `branch_code` و `field_codes` (در CSV با `;` جدا شوند یا در JSON داخل `offerings`).
4. اجرای **پیش‌نمایش آزمایشی (`dry_run=true`)** همراه با گزینهٔ `strict_official_domain=true` و سپس **ثبت نهایی** (از رابط کاربری یا با دستور `backend/.venv/bin/python -m app.db.catalog_official_import --file pack.json --strict-official-domain`).
5. پس از ثبت نهایی، شاخص `ready_for_zero_gap` برابر `true` شده و نرخ `needs_verification` به **`0.0%`** می‌رسد و تمامی کتاب‌های تخصصی بلافاصله در انتخاب‌گر دانش‌آموز نمایش داده می‌شوند.
