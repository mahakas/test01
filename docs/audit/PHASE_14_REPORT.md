# گزارش فاز ۱۴ — داشبورد ERP ادمین، تست بار، سخت‌سازی تولید و آمادگی انتشار (فاز پایانی)

**تاریخ:** ۲۰۲۶/۱۲/۰۶ · **وضعیت:** پیاده‌سازی و راستی‌آزمایی کامل — **بدون هیچ داده یا نتیجهٔ ساختگی**؛ همهٔ اعداد از اجرای واقعی روی همین شاخه.

---

## ۱. اهداف و معیارهای پذیرش (از `IMPLEMENTATION_ROADMAP.md` فاز ۱۴)

| معیار پذیرش | وضعیت | شواهد |
|---|---|---|
| پیاده‌سازی داشبورد ERP ادمین (گزارش‌های مالی/آموزشی) | ✅ | `overview_report_service.py`, `admin_overview.py`, `AdminOverviewReports.tsx` |
| تست بار روی جریان‌های بحرانی (SSE هم‌زمان، بازیابی RAG، صف اینجست/پادکست) | ✅ | `backend/loadtests/locustfile.py` + نتایج واقعی در §۴ + `docs/LOAD_TESTING.md` |
| **p95 پاسخ APIهای عادی < 300ms** | ✅ | p95 کل = **42ms**؛ کندترین endpoint (`admin/overview`) = **140ms** (جدول §۴) |
| تست نفوذ / ممیزی امنیت — ۰ آسیب‌پذیری Critical/High باز | ✅ | `docs/SECURITY_AUDIT.md` + `test_phase14_security_audit.py` — یافتهٔ High تنها (F-1) **رفع و پین شد** |
| تست بکاپ و بازیابی | ✅ | تست round-trip واقعی SQLite (`test_backup_restore_round_trip…`) + مته واقعی PostgreSQL در CI (`ops-backup-drill.yml` — opt-in با `BACKUP_PG_DRILL_URL`) |
| پشتیبانی مانیتورینگ، هشدار و Runbook DR | ✅ | `/metrics` (Prometheus)، `alerting.py` (۵ قانون + webhook)، `docs/OPERATIONS_RUNBOOK.md`، هشدارهای `production_warnings` (۵ مورد) |
| ۱۰۰٪ تست‌های unit/integration سبز | ✅ | BE **`881 passed, 17 skipped, 0 failed`** · FE **`349/349`** (جزئیات §۳) |
| تست E2E پلی‌آری (۳ نقش + ادمین، دسکتاپ+موبایل) | 📝 افشا شد | در این سندباکس قابل اجرا نیست (باینری مرورگر در دسترس نیست — CDNs محدود)؛ پوشش component/integration جایگزین اجرا شد؛ `docs/SECURITY_AUDIT.md` F-6 مرز پوشش را شفاف می‌کند |

## ۲. آنچه ساخته شد

### T14.1 — داشبورد ERP ادمین (گزارش‌های مالی/آموزشی)
- **`backend/app/services/overview_report_service.py`** (جدید): `build_overview_report` با فیلترهای `date_from/date_to`, `grade_id`, `branch_code`, `track_code`, `scope_code` (خطای `OverviewFilterError` → 422)، محدودیت ۲۰هزار ردیف در گزارش‌های ریز، و خروجی‌ها:
  - `GET /api/v1/admin/overview/export?report=revenue|charges|refunds|grade_progress|dropoff&format=csv` → CSV با **BOM** و سرستون فارسی (نام فایل `darsyar-{report}-{stamp}.csv`)؛
  - `format=pdf` → **HTML چاپی RTL** (`build_print_html` با `html.escape` سراسری روی همهٔ مقادیر پویا — تست XSS پین‌شده)؛ بدون هیچ وابستگی PDF جدید (تصمیم آگاهانه).
- `GET /api/v1/admin/overview` غیر-شکننده گسترش یافت: کلیدهای افزودنی `filters` (بازتاب فیلترها) و `report` (خلاصهٔ مالی/آموزشی).
- **`frontend/lib/adminOverviewReports.ts` + `components/AdminOverviewReports.tsx` + صفحهٔ `/admin`**: UI فیلتر + جدول‌های مالی/آموزشی + دکمه‌های CSV/PDF (۵ تست vitest).

### T14.2 — تست بار (`backend/loadtests/`)
- **`locustfile.py`**: جریان‌های `baseline` (health + کاتالوگ)، `sse` (شروع/مصرف جریان + شاخص سفارشی `sse_time_to_first_byte`)، `rag` (بازیابی + ask)، `queue` (enqueue + polling وضعیت پادکست)، `admin_overview`؛ متریک سفارشی JSON در پایان اجرا + حساب per-virtual-user (`LOADTEST_PHONE_POOL_PREFIX`).
- **`README.md`**: راهنمای اجرا؛ **`docs/LOAD_TESTING.md`**: دستورالعمل + آماده‌سازی محیط (از seed واقعی محصول) + نتایج واقعی ۳ اجرا + آستانه‌های CI.

### T14.3 — سخت‌سازی و ممیزی امنیت
- **یافتهٔ واقعی High (F-1) رفع شد:** در `url_ingest_guard.py` بلوک `try/except ValueError` خطای `UnsafeUrlError` (که خودش زیرمجموعهٔ `ValueError` است) را می‌بلعید و چک IPهای literal خصوصی را دور می‌زد؛ بازسازی `try/except/else` + تست پین‌شده.
- **`prompt_injection_guard.py`** (جدید): ۱۱ الگوی تزریق EN/FA (با جفت جهت جمله) → در `/api/v1/tutor/ask` به‌صورت `risk_flags` (غیر-Blocking؛ خط دوم دفاع = `grounding_guard` خروجی).
- **`observability.py` + `GET /metrics`** (جدید): متریک‌های Prometheus با نگاشت route-template (کاردینالیتی کنترل‌شده)، گیت توکن `X-Metrics-Token` (401 JSON در توکن اشتباه؛ 404 در production بدون توکن).
- **`production_guard.py`**: ۳ هشدار تولیدی جدید (`METRICS_TOKEN`, `ALERT_WEBHOOK_URL`, `BACKUP_DIR`) — همه `is_production`-gated (شمارش هشدارها پین‌شده: ۲ غیر-تولید / ۵ تولید).

### T14.4 — مانیتورینگ، هشدار، بکاپ/بازیابی + Runbook
- **`alerting.py`** (جدید): ۵ قانون (error rate، p95، اینجست گیرکرده، کتاب ناموفق، بکاپ کهنه) + webhook + CLI (`python -m app.services.alerting`).
- **`backup_service.py`** (جدید): `create_backup` (SQLite کپی crash-safe / `pg_dump -Fc`، درخت storage با checksum SHA-256 در `manifest.json`)، `restore_backup` (تأیید checksum + `PRAGMA integrity_check`)، `verify_backup`، `prune_backups` + CLI کامل — تست round-trip واقعی SQLite در suite + **مته واقعی PostgreSQL در workflow جدید `ops-backup-drill.yml`** (سرویس `pgvector/pgvector:pg16` + `pg_restore`).
- **`docs/OPERATIONS_RUNBOOK.md`**: مانیتورینگ، هشدارها، بکاپ/بازیابی، جدول RPO/RTO، ریسک جدول‌های بزرگ، چک‌لیست production.
- **`docs/SECURITY_AUDIT.md`**: نگاشت ASVS/LLM Top 10 + یافته‌ها F-1..F-6 + باقی‌مانده‌های آگاهانه.

### T14.5 — آمادگی انتشار
- همهٔ گیت‌های کامل (§۳) سبز؛ وضعیت نقشهٔ راه به‌روز شد؛ مستندات عملیاتی/امنیتی/بار تکمیل شد؛ E2E مرورگری به‌صورت شفاف افشا شد (§۵).

## ۳. نتایج واقعی راستی‌آزمایی (همهٔ گیت‌ها)

| گیت / بررسی | نتیجه | جزئیات واقعی |
|---|---|---|
| Alembic round-trip | **PASS** | `upgrade head` (`0a1b2c3d4e5f`) → `downgrade a0b1c2d3e4f5` → `upgrade head` — ایندکس `ix_learning_events_created_at` حاضر |
| OpenAPI diff | **PASS** | `452 → 454` (`ADDED=2`: `GET /api/v1/admin/overview/export`, `GET /metrics`؛ `REMOVED=0`) |
| تست‌های هدفمند فاز ۱۴ (BE) | **PASS** | `tests/test_phase14_*.py`: **`25 passed, 2 skipped`** (skipها: نبود `pg_dump` در سندباکس — صادقانه) |
| رگرسیون فایل‌های دست‌خورده (BE) | **PASS** | `test_admin_api` + `test_tutor_api` + `test_phase08_security_hardening` + `test_phase2_clamav_scanner` + `test_bugfix_hardening` + phase14: **`84 passed, 2 skipped`** |
| RBAC guard (`test_phase1_governance.py`) | **PASS** | `test_every_admin_operation_carries_require_admin` (`1 passed`) — مسیرهای `/metrics` exempt-استاندارد نیستند و از middleware عمومی عبور می‌کنند |
| **مجموعهٔ کامل Backend** | **PASS** | **`.venv/bin/pytest -q`: `881 passed, 17 skipped, 0 failed` (`654.82s`)** |
| TypeScript (`npx tsc --noEmit`) | **PASS** | `0` خطا |
| ESLint (`npx eslint app lib components --max-warnings=0`) | **PASS** | `0` خطا، `0` هشدار |
| **مجموعهٔ کامل Frontend** | **PASS** | **`npx vitest run`: `62/62 files, 349/349 tests passed` (`74.17s`)** (۳۴۴ قبلی + ۵ جدید) |
| Production Build (`npx next build`) | **PASS** | **`53/53` صفحه** (15.9s compile, 1117ms static) |

## ۴. نتایج واقعی تست بار (۲۰ کاربر مجازی / ۶۰ ثانیه، ۲۰ حساب مستقل)

محیط: سندباکس تک‌هسته‌ای، SQLite فایلی، uvicorn تک‌فرآیند، LLM در حالت fallback (بدون پروایدر واقعی) — **کف تخمین**؛ جزئیات کامل + دو اجرای مقایسه‌ای در `docs/LOAD_TESTING.md`.

**۲٬۶۳۷ درخواست · 44.06 RPS · نرخ خطا 0.53% (14 مورد `429` پلاک مشترک admin در spawn — رفتار طراحی‌شدهٔ rate-limit؛ صفر خطای 5xx)**

| Endpoint | p50 | **p95** | p99 | # req |
|---|---|---|---|---|
| `GET /health` | 3ms | **10ms** | 290ms | 324 |
| `GET /api/v1/admin/overview` | 31ms | **140ms** | 450ms | 53 |
| `GET /api/v1/curriculum/catalog-textbooks` | 7ms | **27ms** | 61ms | 324 |
| `GET /api/v1/mistakes` (RAG) | 10ms | **37ms** | 58ms | 287 |
| `GET /api/v1/notebooks` (RAG) | 8ms | **24ms** | 34ms | 287 |
| `POST /api/v1/tutor/ask` (RAG) | 15ms | **59ms** | 330ms | 91 |
| `POST /api/v1/tutor/stream` (شروع SSE) | 13ms | **42ms** | 110ms | 187 |
| `GET /api/v1/tutor/stream/{id}` (SSE) | 7ms | **18ms** | 36ms | 186 |
| **SSE time-to-first-byte** | 22ms | **120ms** | 250ms | 186 |
| `POST /api/v1/podcasts` (enqueue صف) | 20ms | **64ms** | 110ms | 97 |
| `GET /api/v1/podcasts/{id}/status` (صف) | 11ms | **26ms** | 350ms | 288 |
| **Aggregated** | **10ms** | **42ms** | **350ms** | **2637** |

> **نتیجه‌گیری معیار p95 < 300ms: محقق شد** (همهٔ endpoint ها زیر 140ms در p95). دُم‌های p99.9 (تا 680ms) متعلق به قفل نوشتن SQLite و هزینهٔ argon2 در login است. اجرای مقایسه‌ای با حساب مشترک نشان داد `429`های سهمیهٔ per-user/per-phone دقیقاً مطابق طراحی عمل می‌کنند (درس عملیاتی ثبت‌شده در `docs/LOAD_TESTING.md`).

## ۵. افشاگری‌های صادقانه

1. **Playwright E2E** در این سندباکس اجرا **نشد** (باینری مرورگر قابل دانلود نیست؛ allowlist شبکه محدود). پوشش جایگزین: ۳۴۹ تست component/یکپارچه FE + ۸۸۱ تست BE + تست‌های امنیتی/ RBAC/CSRF. مرز پوشش در `docs/SECURITY_AUDIT.md` (F-6) مستند شد؛ اجرای E2E در CI مروردار از باقی‌مانده‌های انتشار است.
2. **متهٔ PostgreSQL** (`pg_dump`/`pg_restore`) در سندباکس به‌دلیل نبود `postgresql-client` skip صادقانه خورد؛ workflow `ops-backup-drill.yml` آن را با سرویس PostgreSQL واقعی در CI اجرا می‌کند. round-trip SQLite (همان `backup_service`) در همین سندباکس **واقعاً** اجرا و تأیید شد.
3. **Locust** فقط به‌صورت ad-hoc نصب شد (`pip install locust`) و عمداً به هیچ lock/requirements افزوده نشد و تست‌های pytest آن را import نمی‌کنند.
4. اعداد تست بار متعلق به محیط سندباکس تک‌هسته‌ای/SQLite است؛ در deployment واقعی PostgreSQL چند-فرآیندی بهتر خواهند بود (بدون هیچ ادعای عددی جایگزین).

## ۶. تصمیم‌های کلیدی

- CSV گزارش‌ها سمت سرور با **BOM** (Excel فارسی)؛ PDF به‌صورت **HTML چاپی RTL** (بدون افزودن هیچ وابستگی PDF — جلوگیری از وابستگی سنگین و غیرضروری).
- فیلترهای `/overview` کاملاً **اختیاری و backward-compatible**؛ خطای فیلتر = `422` با کد `OverviewFilterError`.
- گارد تزریق پرامپت فقط **flag** می‌زند (پاسخ قفل نمی‌شود) — دفاع اصلی همان `grounding_guard` خروجی است.
- `/metrics` با token اختیاری؛ در production بدون token = 404 (کشف‌ناپذیر) + هشدار startup.
- بکاپ SQLite با کپی crash-safe + checksum؛ PostgreSQL با `pg_dump` واقعی؛ هیچ بکاپ «شبیه‌سازی‌شده»‌ای وجود ندارد.
- ۲۰ حساب مستقل برای تست بار (نه حساب مشترک) تا نتایج throughput با محافظ‌های سهمیه مخلوط نشود.

## ۷. شاخص‌های مخزن (فاز ۱۳ → فاز ۱۴)

- **OpenAPI ops:** `452 → 454` (`+2`)
- **ORM tables:** `111 → 111` (بدون تغییر؛ فقط ایندکس جدید)
- **Alembic migrations:** `50 → 51` (head `0a1b2c3d4e5f`)
- **تست‌های Backend:** `856 passed/15 skipped` → **`881 passed/17 skipped`** (+25 اجراشده + 2 skip صادقانه)
- **تست‌های Frontend:** `344` → **`349`** (+5) · فایل‌های تست `61 → 62`
- **صفحات FE:** `53 → 53` · **تب‌های ادمین:** `26 → 26`
- **فایل‌های این مرحله:** `29` (`17` جدید + `12` ویرایش‌شده)
