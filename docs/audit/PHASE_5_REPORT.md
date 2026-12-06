# گزارش تکمیل و راستی‌آزمایی فاز ۵ (`PHASE_5_REPORT.md`)

**عنوان فاز:** پایپ‌لاین پیشرفتهٔ ورود و استخراج چندرسانه‌ای (Advanced Multimodal Ingestion Pipeline — `T5.1` تا `T5.3`؛ `T5.4` پیش‌تر در `P2-QA` تکمیل شده بود)  
**تاریخ تکمیل:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**شاخه توسعه:** `arena/40e89e32-test01` (پایه: `832ad240164b8676ba9d5529aefef2f7270fe0f8`، وضعیت: uncommitted روی working tree پس از `P2-QA` و فاز ۴)  
**وابستگی جدید:** **صفر (Zero new packages)** — پیاده‌سازی کامل با کتابخانه‌های موجود (`PyMuPDF 1.28.2`, `zipfile`, `defusedxml`, `httpx`).  
**وضعیت نهایی:** **`VERIFIED`** (واحد/یکپارچه‌سازی/SQLite/Subprocess واقعی + بیلد و تست کامل فرانت‌اند)

---

## ۱. خلاصهٔ اجرایی دستاوردها

| تسک | عنوان | وضعیت | شواهد کلیدی |
|---|---|---|---|
| **`T5.1`** | ایزوله‌سازی فرآیند رمزگشایی PDF در محیط عملیاتی | **`VERIFIED`** | `backend/scripts/pdf_decode_worker.py`، `backend/app/services/pdf_isolated.py`، اتصال `pdf_page_count` و `render_pdf_pages` در `ingestion_service.py` با محدودیت‌های `RLIMIT_AS`/`RLIMIT_CPU`/Timeout، محیط پاک‌سازی‌شده (`env -i` / `-I`) و خاتمهٔ `process group` (`SIGKILL`). |
| **`T5.2`** | پشتیبانی چندفرمتی Office (`DOCX`/`PPTX`/`XLSX`)، بستهٔ `ZIP` و ورود امن از `URL` | **`VERIFIED`** | پارسرهای OOXML و ZIP بدون وابستگی جدید با `defusedxml` (ضد XXE / Billion-Laughs)، `validate_zip_archive_safety` (ضد zip-bomb، `path traversal`، `symlink`، فایل رمزگذاری‌شده و ZIP تودرتو)، امضای magic-byte `PK\x03\x04`/`PK\x05\x06` در `upload_guard.py`، محافظ SSRF + بررسی تک‌تک hopهای ریدایرکت در `url_ingest_guard.py` و اندپوینت `POST /api/v1/admin/books/import-url` با گیت fail-closed `pending_review`. |
| **`T5.3`** | استخراج ساخت‌یافتهٔ فرمول‌ها، جدول‌ها و نمودارها با مختصات نرمال‌شده (`bbox_json`) | **`VERIFIED`** | ۳ جدول ORM جدید (`extracted_formulas`, `extracted_tables`, `extracted_charts`)، مایگریشن رفت‌وبرگشتی `f5a6b7c8d9e0`، سرویس قطعی `structured_extraction_service.py`، تطبیق `bbox` روی PDF از طریق worker ایزوله، ۳ اندپوینت ادمین KB و رابط کاربری بازبینی/استخراج در `/admin?tab=books` و `/admin?tab=kb`. |
| **`T5.4`** | گیت تأیید انسانی QA انتشار کتاب | **`VERIFIED` *(پیش‌تکمیل در `P2-QA`)*** | تمام ورودی‌های جدید (`DOCX`/`PPTX`/`XLSX`/`ZIP` و `import-url`) به‌صورت fail-closed با `status="created"` و `catalog_status="pending_review"` ثبت می‌شوند و پیش از تأیید انسانی در دسترس دانش‌آموزان قرار نمی‌گیرند. |

---

## ۲. تغییرات Backend و دیتابیس

### ۲.۱ تنظیمات جدید (`backend/app/core/config.py` و `.env.example`)
- `PDF_ISOLATION_ENABLED=true`، `PDF_ISOLATION_TIMEOUT_SECONDS`، `PDF_ISOLATION_MAX_MEMORY_MB`، `PDF_ISOLATION_MAX_CPU_SECONDS`
- `URL_INGEST_TIMEOUT_SECONDS`، `URL_INGEST_MAX_BYTES`، `URL_INGEST_MAX_REDIRECTS`

### ۲.۲ ایزوله‌سازی پردازش PDF (`T5.1`)
- **`backend/scripts/pdf_decode_worker.py` *(جدید)*:** اسکریپت worker مستقل با پرچم‌های `--op {count,render,bboxes}`، اعمال `RLIMIT_CPU` و `RLIMIT_AS`، خروجی JSON استاندارد و محاسبهٔ `bbox` نرمال‌شده (`x, y, w, h, page_width_pt, page_height_pt`).
- **`backend/app/services/pdf_isolated.py` *(جدید)*:** سرپرست subprocess با `start_new_session=True`، حذف متغیرهای حساس محیط (`env_stripped: true`)، پرچم ایزولهٔ `-I` پایتون، و کشتن کامل process group هنگام timeout (`SIGKILL`).
- **`backend/app/services/ingestion_service.py`:** هدایت `pdf_page_count` و `render_pdf_pages` به `pdf_isolated` (با حفظ سازگاری monkeypatch تست‌های قدیمی زمانی که `pymupdf.open` جایگزین شده باشد).

### ۲.۳ پارسرهای چندرسانه‌ای و محافظ‌های امنیتی (`T5.2`)
- **`backend/app/services/upload_guard.py`:** افزودن امضای magic-byte نوع `"zip"` (`PK\x03\x04`, `PK\x05\x06`) و نگاشت `.docx`/`.pptx`/`.xlsx`/`.zip` در `EXTENSION_KINDS` (رد فایل‌های جعلی با کد `415`) + تابع `validate_zip_archive_safety()` با بررسی:
  - `path traversal` (`..` یا مسیر مطلق)
  - `symlink` داخل آرشیو
  - فایل‌های رمزگذاری‌شده
  - آرشیو ZIP تودرتو (`forbid_nested_zip=True` در بستهٔ دسته‌ای)
  - نسبت فشرده‌سازی و سقف حجم بازشده (ضد zip-bomb)
- **`backend/app/services/url_ingest_guard.py` *(جدید)*:** اعتبارسنجی `validate_safe_ingest_url` و دریافت جریانی `fetch_safe_url_bytes`:
  - فقط `http`/`https` روی پورت‌های استاندارد `80`/`443`؛ ممنوعیت نام‌کاربری/رمز داخل URL
  - مسدودسازی `localhost`، loopback، private، link-local، CGNAT (`100.64.0.0/10`)، AWS/Cloud metadata (`169.254.169.254`)، IPv6 loopback (`::1`) و IPv4-mapped IPv6 (`::ffff:127.0.0.1`)
  - اعتبارسنجی مجدد **هر hop ریدایرکت** + سقف حجم بایت و timeout
- **`backend/app/services/document_parser.py`:**
  - `parse_docx_document`: حفظ RTL و نیم‌فاصله (`ZWNJ`) فارسی، تیترها (`Heading1`–`6` / `عنوان`)، لیست‌ها، جداول Markdown، معادلات OMML (`m:oMath` / `m:oMathPara` ← `\frac`, `^`, `_`, `\sqrt`)، `page break`، تصاویر و نمودارها؛ پارس XML با `defusedxml.ElementTree`.
  - `parse_pptx_document`: هر اسلاید ← یک `ParsedPage`، عنوان اسلاید، متن، جدول Markdown، یادداشت مدرس (`notesSlide`), تصویر و نمودار.
  - `parse_xlsx_document`: هر کاربرگ ← یک `ParsedPage` با پشتیبانی از `workbook.xml`، `sharedStrings.xml`، `inlineStr`، boolean فارسی و نمودارها (با محافظت از شیت‌های پراکنده و سقف ردیف).
  - `parse_zip_bundle_document`: ورود دسته‌ای فایل‌های مجاز (`.md`, `.txt`, `.json`, `.html`, `.docx`, `.pptx`, `.xlsx`) با نادیده‌گرفتن `__MACOSX` و فایل‌های مخفی.

### ۲.۴ مدل‌ها، مایگریشن و استخراج ساخت‌یافته (`T5.3`)
- **`backend/app/models/extraction.py` *(جدید)* و `models/__init__.py`:** افزودن ۳ جدول (**۸۰ ← ۸۳ جدول ORM**):
  - `extracted_formulas` (`latex`, `raw_text`, `is_display`, `variables_json`, `bbox_json`, `confidence`, `source_kind`, `needs_review`)
  - `extracted_tables` (`caption`, `headers_json`, `rows_json`, `row_count`, `col_count`, `markdown_source`, `bbox_json`, `confidence`, `needs_review`)
  - `extracted_charts` (`chart_type`, `title`, `x_axis_label`, `y_axis_label`, `series_json`, `description_fa`, `bbox_json`, `confidence`, `source_kind`, `needs_review`)
- **`backend/alembic/versions/f5a6b7c8d9e0_phase5_structured_extraction.py` *(جدید)*:** مایگریشن رفت‌وبرگشتی idempotent روی `down_revision = "c0d1e2f3a4b5"` (**۴۱ ← ۴۲ مایگریشن**، تک‌سرشاخه `f5a6b7c8d9e0 (head)`).
- **`backend/app/services/structured_extraction_service.py` *(جدید)*:** استخراج قطعی (بدون نیاز به فراخوانی LLM) فرمول‌های نمایشی/خطی LaTeX + متغیرها، جداول Markdown و نمودار/شکل‌ها (با استخراج خودکار برچسب محورهای افقی و عمودی فارسی) + غنی‌سازی `bbox_json` روی فایل‌های PDF با `isolated_extract_page_layout`.

### ۲.۵ اندپوینت‌های جدید OpenAPI (`321 → 325`, diff دقیق `+4 / -0`)
تمامی ۴ عملیات جدید دارای گارد اجباری `require_admin` هستند:
1. `POST /api/v1/admin/books/import-url` — دریافت امن URL با محافظ SSRF، اسکن بدافزار، پارس ساخت‌یافته، استخراج خودکار artifacts، ثبت fail-closed در صف QA (`pending_review`) و ثبت `admin_action_logs` (`book.import_url`).
2. `GET /api/v1/admin/kb/pdf-isolation/status` — وضعیت read-only پیکربندی worker ایزولهٔ PDF (بدون راه‌اندازی subprocess).
3. `POST /api/v1/admin/kb/books/{book_id}/artifacts/extract` — استخراج/بازاستخراج ساخت‌یافتهٔ فرمول‌ها، جدول‌ها و نمودارها (+ تطبیق `bbox` PDF) با ثبت `admin_action_logs` (`kb.artifacts.extract`).
4. `GET /api/v1/admin/kb/books/{book_id}/artifacts` — مشاهدهٔ artifacts کتاب با فیلتر اختیاری `page_index` و `kind` (`all|formulas|tables|charts`).

*(در مسیر موجود `POST /api/v1/admin/books/upload-and-ingest` نیز آپلود `.docx`/`.pptx`/`.xlsx`/`.zip` فعال شده و استخراج خودکار artifacts در همان تراکنش انجام و در کلید `artifacts` پاسخ برگردانده می‌شود.)*

---

## ۳. تغییرات Frontend

- **`frontend/components/admin/adminTypes.ts`:** تایپ‌های `NormalizedBbox`, `ExtractedFormulaItem`, `ExtractedTableItem`, `ExtractedChartItem`, `BookStructuredArtifactsPayload`, `PdfIsolationStatus`, `ClientDocumentFormat`, `CLIENT_FORMAT_LABELS` و گسترش `detectClientFileFormat` برای `.docx`/`.pptx`/`.xlsx`/`.zip`.
- **`frontend/components/admin/useAdminBooksState.ts`:** مدیریت فرم ورود از URL (`handleImportFromUrl` با `ensureCsrfToken`), نمایش آمار `artifacts` پس از آپلود یا ورود از URL، و اکشن‌های on-demand `loadBookArtifacts` / `handleExtractBookArtifacts`.
- **`frontend/components/admin/AdminBookUploadCard.tsx`:** به‌روزرسانی `accept` و متن‌های راهنمای آپلود برای PDF، Word، PowerPoint، Excel، ZIP، Markdown، JSON و HTML؛ نمایش `uploadMessage`؛ افزودن بخش بازشوندهٔ «دریافت کتاب از نشانی اینترنتی (URL امن با محافظ SSRF)».
- **`frontend/components/admin/AdminBookReviewSection.tsx`:** پنل بازرسی واقعی فرمول‌ها، جدول‌های ساخت‌یافته (`<table>`) و نمودارها/شکل‌ها + مختصات `bbox` نرمال‌شده (`x/y/w/h %`)، دکمه‌های «بارگذاری ساختارهای صفحه» و «استخراج مجدد (+BBox PDF)»، و نمایش کادر رنگی **BBox overlay** روی تصویر صفحهٔ PDF.
- **`frontend/components/AdminKbPanel.tsx`:** کارت on-demand «استخراج ساخت‌یافته و ایزوله‌سازی پردازش PDF» (بدون هیچ درخواست اضافی در زمان mount).

---

## ۴. نتایج راستی‌آزمایی واقعی (Verification Evidence)

| بررسی | نتیجه | جزئیات دقیق |
|---|---|---|
| `python -m compileall -q app scripts/pdf_decode_worker.py` | **PASS** | ۰ خطا |
| OpenAPI diff (`/tmp/darsyar_routes_before_p5.txt` vs `after_p5.txt`) | **PASS** | **`321 → 325` عملیات (`+4 / -0`)** |
| شمارش مدل‌های ORM | **PASS** | **`80 → 83` جدول** |
| Alembic `heads` و round-trip `up → down → up` | **PASS** | **`42` مایگریشن، تک‌سرشاخه `f5a6b7c8d9e0 (head)`** (`c0d1e2f3a4b5 ↔ f5a6b7c8d9e0`) |
| `pytest -k test_every_admin_operation_carries_require_admin` | **PASS** | **`1 passed, 816 deselected`** |
| `pytest tests/test_phase5_ingestion_pipeline.py tests/test_admin_api.py tests/test_phase07_pdf_supervisor.py` | **PASS** | **`23 passed, 0 failed`** (`9.95s`) |
| `pytest -q` (کل سوئیت بک‌اند) | **PASS** | **`802 passed, 15 skipped, 10 warnings, 0 failed`** (`402.22s` — `+6` تست جدید) |
| `npx eslint .` | **PASS** | **۰ خطا، ۰ هشدار** |
| `npx tsc --noEmit` | **PASS** | **۰ خطا** |
| `npx vitest run` (کل سوئیت فرانت‌اند) | **PASS** | **`53/53` فایل، `310/310` تست PASSED** (`73.81s` — شامل ۴ تست جدید در `Phase5IngestionUi.test.tsx`) |
| `npm run build` (`next build`) | **PASS** | **`Compiled successfully`, `43/43` صفحه** |

### محدودیت‌ها / موارد `SKIPPED` محلی
- ۱۵ تست بک‌اند وابسته به سرویس‌های خارجی (PostgreSQL زنده، Redis زنده، بستهٔ gitignored فیزیک ۳) در sandbox بدون این daemonها به‌صورت شرطی `skipped` شده‌اند (مشابه فازهای ۰ تا ۴).
- آمار فعلی ساختار مخزن: `159` فایل `backend/app/**/*.py` (`79` فایل در `app/services/*.py` شامل `__init__.py`، `39` فایل در `app/api/*.py`)، `42` مایگریشن، `83` جدول ORM، `325` عملیات OpenAPI، `43` صفحهٔ `page.tsx`.

---

## ۵. فایل‌های ایجاد / ویرایش‌شده در فاز ۵

- **جدید (Backend):** `backend/scripts/pdf_decode_worker.py`، `backend/app/services/pdf_isolated.py`، `backend/app/services/url_ingest_guard.py`، `backend/app/models/extraction.py`، `backend/app/services/structured_extraction_service.py`، `backend/alembic/versions/f5a6b7c8d9e0_phase5_structured_extraction.py`، `backend/tests/test_phase5_ingestion_pipeline.py`
- **ویرایش‌شده (Backend / Config):** `backend/app/core/config.py`، `.env.example`، `backend/app/services/ingestion_service.py`، `backend/app/services/upload_guard.py`، `backend/app/services/document_parser.py`، `backend/app/models/__init__.py`، `backend/app/api/admin_books.py`، `backend/app/api/kb.py`، `backend/tests/test_admin_api.py`
- **جدید (Frontend):** `frontend/tests/Phase5IngestionUi.test.tsx`
- **ویرایش‌شده (Frontend):** `frontend/components/admin/adminTypes.ts`، `frontend/components/admin/useAdminBooksState.ts`، `frontend/components/admin/AdminBookUploadCard.tsx`، `frontend/components/admin/AdminBookReviewSection.tsx`، `frontend/components/AdminKbPanel.tsx`
- **مستندات:** `docs/audit/PHASE_5_REPORT.md`، `docs/audit/GAP_ANALYSIS.md`، `docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md`، `.kilocode/rules/architecture.md`
