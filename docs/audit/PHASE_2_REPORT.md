# گزارش تکمیل فاز ۲ — معماری دوپنلی (`/app` + لندینگ)، ذخیره‌سازی `S3` و امنیت آپلود (`ClamAV`)

- **تاریخ گزارش:** ۲۰۲۶-۱۲-۰۶ (UTC)
- **شاخه کاری:** `arena/40e89e32-test01` (مبنا: `832ad240164b8676ba9d5529aefef2f7270fe0f8` — بدون commit/push خودکار و بدون تغییر روی پایگاه‌داده زنده Supabase)
- **محدوده اجراشده:** پاک‌سازی مصوب مخزن + تسک‌های **`T2.1`**، **`T2.2`** و **`T2.3`** (پوشش موازی پنل کاربر و پنل مدیریت، بدون افزودن هیچ وابستگی جدید به `requirements` یا `package.json` و بدون هیچ کنترل نمایشی/بی‌عملکرد)
- **وضعیت کلی فاز ۲:** **`VERIFIED`** (همه تست‌های واحد، یکپارچه، مایگریشن، `eslint`، `tsc` و `next build` با ۰ خطا پاس شدند؛ تست با سرور زنده `MinIO`/`S3` و daemon واقعی `clamd` و ۱۵ تست وابسته به PostgreSQL/Redis/staging در این sandbox **`SKIPPED / BLOCKED`** هستند و با mock پروتکل واقعی آزموده شده‌اند)

---

## ۱. ثبت تصمیمات سیاستی مصوب کاربر (۲۰۲۶-۱۲-۰۶)

| # | موضوع سیاستی | تصمیم مصوب کاربر | وضعیت اجرا |
|---|---|---|---|
| ۱ | ساختار مسیر پنل کاربری | **لندینگ عمومی در `/`** + **پنل کاربری در `/app/*`** | **اجرا و `VERIFIED` در `T2.1`** |
| ۲ | انتشار کتاب‌های درسی | **گیت تأیید انسانی (QA)** به‌جای انتشار خودکار | **ثبت شد** در `.kilocode/rules/architecture.md` و `PHASE_0_TO_3_EXECUTION_PLAN.md` *(خارج از محدوده `T2.1`–`T2.3`؛ برای حفظ قرارداد فعلی `test_phase10_auto_publish.py` تغییر داده نشد و آماده اجرا در تسک اختصاصی با تأیید شماست)* |
| ۳ | انتخاب رشته پایه‌های ۱۰ تا ۱۲ | **خوداظهاری / سلف‌سرویس دانش‌آموز** | **ثبت شد** در اسناد معماری و برنامه اجرا |
| ۴ | پاک‌سازی مخزن | حذف `frontend/pnpm-lock.yaml` و `google_drive/` | **انجام شد** (`ARC-04` ← `RESOLVED`) |

---

## ۲. خلاصه اجرایی تسک‌ها

| تسک | عنوان | پنل درگیر | وضعیت | شواهد تست کلیدی |
|---|---|---|---|---|
| **Cleanup** | حذف `frontend/pnpm-lock.yaml` و پوشه untracked `google_drive/` | مخزن / CI | **`VERIFIED`** | عدم وجود هر دو مسیر تأیید شد (`ls`) |
| **`T2.1`** | لندینگ عمومی RTL در `/` (متصل به `GET /api/v1/plans`) + انتقال پنل کاربری به `/app/*` + ۱۴ ریدایرکت قدیمی + اصلاح `callback_url` پرداخت | کاربر + بک‌اند | **`VERIFIED`** | `PublicLandingAndRedirects.test.tsx` (۳ تست)، `test_phase2_routing_callback.py` (۱ تست)، `next build` **`43/43`** |
| **`T2.2`** | لایه انتزاعی `StorageBackend` (`Local` + `S3` با AWS SigV4 خالص روی `httpx`) + مایگریشن `f7a8b9c0d1e2` + اسکریپت `migrate_storage_to_s3.py` + API و کارت سلامت ادمین | کاربر + مدیریت + زیرساخت | **`VERIFIED`** | `test_phase2_storage_backend.py` (CRUD محلی، جلوگیری از path traversal، SigV4 mock S3، dry-run/execute مهاجرت، up/down/up Alembic)، `AdminInfrastructureCards.test.tsx` |
| **`T2.3`** | اسکنر بدافزار `ClamAV` (`zPING\0` / `zINSTREAM\0` بدون وابستگی جدید) با سیاست‌های `off`/`warn`/`strict` روی ۶ مسیر آپلود + `production_warnings` + API و کارت تست زنده ادمین | امنیت + مدیریت + کاربر | **`VERIFIED`** | `test_phase2_clamav_scanner.py` (۵ تست شامل mock TCP `clamd`، رد `EICAR` با `422` در `warn`/`strict`، لاگ امنیتی `security.upload_malware_blocked`، timeout/unreachable ← `503` در `strict`، تست ۳ endpoint ادمین + مسدودیت `401/403`) |

---

## ۳. جزئیات فنی تغییرات به تفکیک تسک

### ۳.۱ پاک‌سازی مخزن
- حذف **`frontend/pnpm-lock.yaml`** برای یکتاسازی lockfile روی `frontend/package-lock.json` (`npm ci`).
- حذف پوشه ردیابی‌نشده **`google_drive/`**.

### ۳.۲ تسک `T2.1` — لندینگ عمومی `/` و انتقال پنل کاربری به `/app/*`
- **لندینگ عمومی واقعی (`frontend/app/page.tsx` + `frontend/components/PublicLandingPage.tsx`, `529L`):**
  - صفحه RTL فارسی متصل به داده زنده **`GET /api/v1/plans`** (نمایش پلن‌های فعال، سهمیه توکن، قیمت، مدت اشتراک و وضعیت starter/payment_mode) بدون هیچ دکمه یا کارت نمایشی.
  - CTAهای واقعی متصل به `/app` (ورود به فضای مطالعه) و مودال احراز هویت `AuthFlowModal`.
- **انتقال مسیرهای پنل کاربری به `/app/*` (`22` فایل `page.tsx`):**
  - صفحه اصلی پنل در `frontend/app/app/page.tsx` و انتقال ۱۲ شاخه مسیر زیر `frontend/app/app/` (`account/*`, `analytics`, `deep-solve`, `flashcards`, `living-book`, `mastery`, `mistakes`, `notebook`, `parent`, `podcast`, `progress`, `study/[bookId]`).
- **سازگاری عقب‌رو با لینک‌های قدیمی (`frontend/lib/appRoutes.ts`, `34L` + `frontend/next.config.ts`):**
  - تعریف **۱۴ ریدایرکت غیر‌دائمی** (`permanent: false`) از مسیرهای قدیمی به معادل `/app/...`.
  - لینک‌های عمدی به `/` (لندینگ عمومی) در `AppProvider.tsx`, `AdminLoginScreen.tsx` و `AdminGate.tsx` حفظ شدند؛ لینک ورود به پنل دانش‌آموز در `app/admin/page.tsx` به `/app` به‌روز شد.
  - به‌روزرسانی ۲۴ فایل غیر‌ادمین و ۱۰ فایل تست Vitest.
- **اصلاح بازگشت درگاه پرداخت در بک‌اند (`backend/app/api/plans.py:103`):**
  - `callback_url` به `f"{origin}/app/account/upgrade?payment_tx={tx.id}"` تغییر یافت و با تست یکپارچه **`backend/tests/test_phase2_routing_callback.py`** (`85L`) پوشش داده شد.

### ۳.۳ تسک `T2.2` — لایه `StorageBackend` (`Local` + `S3` SigV4)
- **سرویس جدید (`backend/app/services/storage_backend.py`, `565L`):**
  - کلاس پایه `StorageBackend` به همراه `LocalStorageBackend` و `S3StorageBackend` (امضای AWS Signature V4 خالص با کتابخانه استاندارد Python روی `httpx` موجود — سازگار با MinIO، آروان و AWS بدون افزودن `boto3`).
  - توابع `normalize_storage_key` (جلوگیری از path traversal)، `validate_s3_endpoint_url` (اعتبارسنجی scheme/host و رد `ftp://` و غیره با `422`)، `get_storage_backend` و `summarize_storage_config` (بدون افشای `s3_secret_access_key`).
- **تغییر اسکیما و مدل‌ها:**
  - مایگریشن برگشت‌پذیر **`backend/alembic/versions/f7a8b9c0d1e2_phase2_storage_backend_columns.py`** (`73L`, `down_revision = "e6f7a8b9c0d1"`): افزودن ستون‌های nullable `storage_backend` (`String(16)`) و `storage_key` (`String(1024)`) روی ۵ جدول: `books`, `user_files`, `source_figures`, `audio_cache`, `podcast_episodes`.
  - همگام‌سازی ۵ مدل ORM در `backend/app/models/{auth,curriculum,capabilities,phase6,podcast}.py`.
- **اتصال مسیرهای فعال به `StorageBackend`:**
  - `backend/app/services/account_service.py`: ذخیره فایل‌های کاربر (`save_user_file`) روی `S3` یا دیسک محلی (با `getattr(settings, "storage_backend", "local")` برای سازگاری با mockهای قدیمی).
  - `backend/app/api/account.py`: دانلود/پیش‌نمایش استریمی و حذف `UserFile` از `S3` **+ اصلاح کامل چرخه عمر آواتار در حالت S3** (`GET /profile/avatar`، حذف آواتار قبلی در `upload_profile_avatar` و حذف در `delete_profile_avatar`).
  - `backend/app/api/podcast.py`: استریم و دانلود `PodcastEpisode` از `S3`.
  - `backend/app/services/tts_service.py`: mirror کردن فایل‌های کش `audio_cache` روی `S3` هنگام فعال بودن `STORAGE_BACKEND=s3` (با `getattr` ایمن).
- **ابزار مهاجرت داده (`backend/scripts/migrate_storage_to_s3.py`, `150L`):**
  - به‌صورت پیش‌فرض **dry-run** است؛ با `--execute` فایل‌ها را به `S3` کپی و متادیتا را ثبت می‌کند و **هرگز فایل محلی را حذف نمی‌کند** (`--limit`, `--json`).
- **تنظیمات و `.env.example`:**
  - افزودن متغیرهای `STORAGE_BACKEND`, `STORAGE_LOCAL_ROOT`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_KEY_PREFIX`, `S3_FORCE_PATH_STYLE` به `backend/app/core/config.py` و `.env.example`.

### ۳.۴ تسک `T2.3` — اسکنر بدافزار آپلود (`ClamAV` `INSTREAM`)
- **کلاینت `clamd` بدون وابستگی جدید (`backend/app/services/upload_guard.py`, `442L`):**
  - پشتیبانی از اتصال TCP و Unix Socket، فرمان‌های `zPING\0` و `zINSTREAM\0` (با chunk streaming و سقف `clamav_max_stream_bytes`).
  - سه حالت سیاستی در `CLAMAV_MODE`:
    - **`off`** *(پیش‌فرض توسعه)*: رد شدن سریع با ۰ تماس شبکه (`status="skipped"`).
    - **`warn`**: فایل آلوده → **HTTP `422`** + لاگ امنیتی `security.upload_malware_blocked`؛ در دسترس نبودن daemon → ثبت هشدار `security.upload_malware_scanner_unavailable` و اجازه ادامه.
    - **`strict`** *(توصیه‌شده تولید)*: فایل آلوده → **HTTP `422`** + لاگ امنیتی؛ خطا یا timeout اسکنر → **fail-closed با HTTP `503`**.
- **پوشش ۶ مسیر آپلود:**
  1. `backend/app/api/account.py` — آپلود فایل شخصی (`UserFile`)
  2. `backend/app/api/account.py` — آپلود تصویر پروفایل (`avatar`)
  3. `backend/app/api/tutor.py` — آپلود تصویر معلم هوشمند
  4. `backend/app/api/tutor.py` — آپلود صوت معلم هوشمند
  5. `backend/app/api/admin_books.py` — آپلود فایل‌های غیر-PDF کتاب
  6. `backend/app/api/admin_books.py` — آپلود استریمی PDF کتاب (با حذف خودکار فایل موقت روی دیسک در صورت بروز `HTTPException`)
- **نگهبان تولید غیرمخرب (`backend/app/core/production_guard.py`):**
  - افزودن **`production_warnings(settings)`** (ثبت‌شده با `logger.warning` در `enforce_production_settings`) برای هشدار نسبت به `STORAGE_BACKEND=local` یا `CLAMAV_MODE=off` بدون شکستن قرارداد `production_violations(good) == []` در تست‌های موجود (`test_phase08_security_hardening.py` و `test_phase7_followup.py`).
- **تنظیمات و `.env.example`:**
  - افزودن `CLAMAV_MODE`, `CLAMAV_HOST`, `CLAMAV_PORT`, `CLAMAV_SOCKET_PATH`, `CLAMAV_TIMEOUT_SECONDS`, `CLAMAV_MAX_STREAM_BYTES`.

### ۳.۵ پنل مدیریت موازی (`T2.2` + `T2.3`)
- **۳ endpoint جدید در `backend/app/api/admin_security.py`** (دارای `dependencies=[Depends(_admin.require_admin)]`، جدا از `/settings` برای حفظ سازگاری تست‌های قدیمی):
  - `GET /api/v1/admin/settings/infrastructure` — خلاصه خواندنی وضعیت `storage` (بدون رمز) و `upload_scanner`.
  - `POST /api/v1/admin/settings/test-storage` — تست زنده دسترسی ذخیره‌سازی محلی یا S3.
  - `POST /api/v1/admin/settings/test-clamav` — ارسال زنده `zPING\0` به `clamd`.
- **کامپوننت UI جدید (`frontend/components/AdminInfrastructureCards.tsx`, `303L`)** تعبیه‌شده در **`frontend/components/AdminIntegrationsPanel.tsx`**:
  - نمایش زنده حالت فعال ذخیره‌سازی (`LOCAL` / `S3` + جزئیات غیرمحرمانه) و سیاست `ClamAV` (`OFF` / `WARN` / `STRICT` + نشانی daemon و تایم‌اوت).
  - دکمه‌های واقعی **«بروزرسانی»**، **«تست اتصال ذخیره‌سازی»** و **«تست اتصال ClamAV»** با نمایش نتیجه و خطا به‌صورت inline.
  - تنزل محترمانه (`return null`) در صورت نبود پاسخ در mockهای قدیمی.

---

## ۴. خطاهای کشف‌شده در حین تست کامل و اصلاحات انجام‌شده

1. **`tsc` پس از جابه‌جایی مسیرهای App Router (`T2.1`):** کش کهنه `.next/types/validator.ts` و ناهماهنگی تایپ `PublicPlansPayload` (ساختار تخت بدون `.settings`) برطرف شد و `ParentPortal.test.tsx` با برچسب جدید `/بازگشت به فضای مطالعه/` هم‌تراز شد.
2. **سازگاری `SimpleNamespace` در تست‌های قدیمی (`test_account_and_settings.py`):** در اولین اجرای کامل `pytest` دو تست به دلیل دسترسی مستقیم `settings.storage_backend` روی mock خطای `AttributeError` دادند؛ در `account_service.py` و `tts_service.py` به `getattr(settings, "storage_backend", "local")` اصلاح شد.
3. **چرخه عمر آواتار در حالت S3 (`account.py`):** هنگام بررسی مسیرهای حذف آواتار مشخص شد که `get_profile_avatar` و حلقه‌های حذف آواتار فقط دیسک محلی را می‌خوانند/حذف می‌کنند؛ هر سه مسیر به پشتیبانی کامل از `storage_backend == "s3"` مجهز شدند.
4. **تداخل `alembic` `fileConfig` با `caplog` در اجرای ترتیبی کامل:** `alembic/env.py` لاگرهای ساخته‌شده را در میانه سوئیت غیرفعال می‌کرد؛ تست لاگ امنیتی در `test_phase2_clamav_scanner.py` با spy مستقیم روی `_ug._scan_logger.warning` مستقل از ترتیب اجرا شد (تأییدشده با اجرای مستقیم پس از `test_phase10_data_normalization.py` و سپس در اجرای کامل).

---

## ۵. نتایج دقیق راستی‌آزمایی و شاخص‌های مخزن

### ۵.۱ مقایسه آمار مخزن (فاز ۱ ← فاز ۲)

| شاخص | پایان فاز ۱ | پایان فاز ۲ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | `299` | **`302`** | **`+3 / -0`** |
| جداول ORM | `73` | **`73`** | `0` *(۵ جدول دارای ۲ ستون جدید nullable)* |
| مایگریشن‌های Alembic | `37` (`e6f7a8b9c0d1`) | **`38`** (**`f7a8b9c0d1e2`** تک‌سر) | **`+1`** |
| فایل‌های `backend/app/**/*.py` | `146` | **`147`** | **`+1`** (`storage_backend.py`) |
| فایل‌های `frontend/app/**/page.tsx` | `42` | **`43`** (`1` `/` + `22` `/app/*` + `20` `/admin/*`) | **`+1`** |
| فایل‌ها / تست‌های `vitest` | `46` / `290` | **`48` / `294`** | **`+2` / `+4`** |
| تست‌های `pytest` پاس‌شده | `773` | **`783`** | **`+10`** |

### ۵.۲ خروجی دقیق دستورات تأیید نهایی

- **Backend:**
  - `.venv/bin/python -m compileall -q app scripts alembic/versions` → **`exit 0`**
  - `alembic heads` → **`f7a8b9c0d1e2 (head)`** (`38` فایل مایگریشن)
  - OpenAPI diff نسبت به فاز ۱ (`/tmp/darsyar_routes_before_t13.txt`) → **`302` ops (`+3 / -0`)**:
    - `+ GET /api/v1/admin/settings/infrastructure`
    - `+ POST /api/v1/admin/settings/test-clamav`
    - `+ POST /api/v1/admin/settings/test-storage`
  - `.venv/bin/pytest -q --tb=short` *(اجرای کامل پس از آخرین ویرایش)* → **`783 passed, 15 skipped, 7 warnings, 0 failed`** (`385.87s` / `0:06:25`)
- **Frontend:**
  - `npm run lint` (`eslint .`) → **`0 errors, 0 warnings`**
  - `npx tsc --noEmit` → **`0 errors`**
  - `npm test` (`vitest run`) → **`48 passed (48)` فایل / `294 passed (294)` تست / `0 failed`** (`83.81s`)
  - `npm run build` (`next build`) → **`Compiled successfully` · `Generating static pages (43/43)`**

---

## ۶. محدودیت‌های شفاف و موارد باقی‌مانده

1. **موارد `SKIPPED / BLOCKED` در sandbox:**
   - ۱۵ تست `pytest` وابسته به سرویس‌های زنده PostgreSQL (`pgvector`)، Redis و دیتاست staging فیزیک ۳ به‌صورت شرطی `skipped` ماندند (فاقد daemon در sandbox).
   - تست end-to-end با یک سرور زنده `MinIO`/`Arvan S3` و یک سرویس واقعی `clamd` در sandbox انجام نشده است (پروتکل‌های AWS SigV4 و `zPING`/`zINSTREAM` با سرورهای mock محلی آزموده شده‌اند).
2. **گسترش تدریجی نوشتن مستقیم S3 (ثبت‌شده ذیل `ARC-02` با شدت `LOW`):**
   - نوشتن مستقیم فایل‌های خروجی `podcast_service.py` و آپلود/ingestion کتاب در `admin_books.py` / `ingestion_service.py` فعلاً روی دیسک محلی می‌نویسد و از طریق `scripts/migrate_storage_to_s3.py` به S3 منتقل می‌شود؛ خواندن/استریم پادکست و چرخه کامل `UserFile` + آواتار + mirror کش TTS روی S3 فعال است.
3. **تصمیم سیاستی #۲ (گیت QA انسانی انتشار کتاب):**
   - با تأیید شما در `architecture.md` و برنامه اجرا ثبت شده، اما در کد فاز ۲ تغییر داده نشده است تا قرارداد `test_phase10_auto_publish.py` خارج از محدوده فاز ۲ شکسته نشود. در صورت تمایل می‌توانیم پیش از فاز ۳ یا همراه آن به‌صورت یک تسک مستقل اجرا کنیم.
4. **وضعیت `GAP_ANALYSIS.md` به‌روزشده:**
   - **`ARC-04`** ← `RESOLVED`
   - **`ARC-02`** ← کاهش از `HIGH` به `LOW`
   - **`SEC-04`** ← کاهش از `MEDIUM` به `LOW` *(باقی‌مانده: ایزوله‌سازی پروسه PDF)*

---

## ۷. گام بعدی (در انتظار تأیید شما)

طبق برنامه مصوب (`docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md`)، اجرای **فاز ۳ (`T3.1`–`T3.4`):**
- رجیستری ویجت‌ها در بک‌اند و دیتابیس
- ۱۱ ویجت واقعی و متصل به داده در داشبورد `/app` (شامل ترتیب/مخفی‌سازی ویجت‌های غیرقفل و استریک واقعی از `learning_events`)
- `Widget Manager` در پنل مدیریت (روشن/خاموش، ترتیب و نقش‌های مجاز)

*(و در صورت تمایل شما، افزودن تسک مستقل «گیت QA انسانی برای انتشار کتاب درسی» مطابق تصمیم سیاستی #۲.)*
