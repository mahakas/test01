# REDESIGN — گزارش فاز ۰۷: Job پایدار پردازش کتاب و قابلیت اطمینان Worker

> **تاریخ:** ۲۰۲۶-۱۱-۲۴ · **شاخه:** `main` (بدون commit؛ تغییرات در working tree) · **پایه:** وضعیت پایان فاز ۰۶
> **حکم نهایی: PASS — DURABLE INGESTION VERIFIED** (تمام معیارهای §۱۷ با شواهد اجرای واقعی تأیید شدند؛ پردازش PDF واقعی کتاب‌های درسی طبق محدودهٔ فاز بدون Gate مجاز اجرا نشد و در QA با فیکسچر مصنوعی + vendor فیک پوشش شد)

## ۱) خلاصهٔ اجرایی

پردازش کتاب تا دیروز به عمر فرایند API وابسته بود: سه مسیر (upload، trigger، reprocess) کار را با `BackgroundTasks` داخل پروسهٔ HTTP اجرا می‌کردند؛ ری‌استارت API یعنی مرگ بی‌صدای Job و قفل‌شدن کتاب در `ingesting`. در این فاز، چرخهٔ Job به یک سامانهٔ پایدار مبتنی بر دیتابیس (الگوی مصوب همان repo در `podcast_service`) منتقل شد: ثبت durable در یک تراکنش با کتاب، claim اتمیک با rowcount-guard و `FOR UPDATE SKIP LOCKED` روی PostgreSQL، heartbeat واقعی در هر تیک صفحه، stale recovery برای Worker مرده، retry محدود با وضعیت `retrying`، cancel واقعی بین صفحات، ثبت idempotent با `idempotency_key` و نمای مدیریتی کامل با audit. قوانین انتشار خودکار (`Book.status == ready`)، صفحهٔ مجاز RAG (`done`)، Worker پادکست و همهٔ فازهای قبلی بدون تغییر ماندند.

## ۲) Git Audit

- **حادثهٔ sandbox:** در ابتدای فاز، محتوا و `.git` دایرکتوری `iran-tutor-main` به‌خاطر recycle شدن sandbox از بین رفته بود. بازیابی کامل از `download/phase06/iran-tutor-phase06-complete.zip` انجام شد (commit پایهٔ `7db4f35` + تمام ۴۳ تغییر untracked فازهای قبل) و صحت با `git log`/`git status` تأیید شد.
- `git status --short --branch` پس از بازیابی: `## main` + تغییرات فازهای قبل دست‌نخورده.
- Patch پشتیبانِ «فقط تغییرات این فاز»: `download/phase07/backup/phase07_changes.patch` (reverse dry-run: OK).
- هیچ commit/push انجام نشده است.

## ۳) Inventory قبلی BackgroundTasks

| نقطه | فایل:خط | کار | وضعیت قبلی | وضعیت جدید |
|---|---|---|---|---|
| upload-and-ingest | `app/api/admin.py` (~1268) | اجرای ingest بعد از پاسخ HTTP | `BackgroundTasks` در پروسهٔ API | حذف dispatch؛ Job در همان تراکنش کتاب ثبت و برای Worker می‌ماند |
| trigger ingestion | `app/api/kb.py` (59) | اجرای job triggered | `BackgroundTasks` | حذف dispatch؛ ثبت idempotent + durable |
| reprocess | `app/api/admin.py` (~2598) | اجرای پردازش مجدد | `BackgroundTasks` | حذف dispatch؛ Job صف می‌شود |
| سایر `BackgroundTasks` در `tutor.py`/کاربر | — | عملیات کوتاه درون‌درخواستی | — | دست‌نخورده (حذف کور ممنوع) |
| podcast worker | `scripts/podcast_worker.py` | Jobهای پادکست | durable (الگوی مرجع) | بدون تغییر |

## ۴) معماری نهایی Job

**Database به‌عنوان منبع حقیقت** — جدول موجود `kb_ingestion_jobs` توسعه یافت؛ بدون Redis، بدون صف حافظه‌ای، بدون Scheduler/Cron جدید. Worker مستقل (`backend/scripts/ingestion_worker.py`) با polling دیتابیس، دقیقاً همان الگوی مصوب `podcast_worker.py` است. آستانهٔ staleness مطابق podcast = `STALE_AFTER_SECONDS=900`.

## ۵) ADR (کوتاه)

- **زمینه:** نیاز به Job پایدار برای پردازش طولانی کتاب، بدون بازنویسی Worker پادکست و بدون وابستگی جدید.
- **گزینه‌ها:** (۱) Outbox جدولی جدید + publisher؛ (۲) توسعهٔ جدول Job موجود + Worker مستقل polling؛ (۳) صف خارجی (Redis/Celery/ARQ).
- **تصمیم:** گزینهٔ ۲. هیچ جدول Outbox در repo وجود نداشت (کاوش کامل §۲)؛ نزدیک‌ترین «معادل مناسب» مصوب، الگوی podcast است که خودش دیتابیس را منبع حقیقت می‌داند. صف خارجی وابستگی جدید می‌خواست و منبع حقیقت را از دیتابیس می‌برد (نقض صریح فاز).
- **پیامدها:** ثبت Job و کتاب در یک تراکنش = معادل Transactional Outbox برای این جریان؛ «Publisher مجاز فقط Manual One-Shot» به Worker polling دستی نگاشت می‌شود (هیچ cron/schedule اضافه نشد؛ `batch_size` موضوع جدول outbox نبود و جدولی نساخته شد تا policy آن دست‌نخورده بماند). اگر در آینده Outbox جدولی تأیید شود، ستون `idempotency_key` همان کلید پیوند است.

## ۶) مدل و State Machine

- ستون‌های جدید `kb_ingestion_jobs`: `job_type, attempt_count, max_attempts, heartbeat_at, claimed_by, current_stage, idempotency_key, safe_error_code, result_reference` + ایندکس‌های `(status, created_at)` و `idempotency_key`.
- وضعیت‌ها: قرارداد قبلی (`queued/running/completed/failed/cancelled`) بدون شکست حفظ شد و فقط `retrying` اضافه شد (تلاش برنامه‌ریزی‌شده‌ای که Worker آن را claim می‌کند).
- خطا: `safe_error_code` (worker_lost / processing_error / book_missing) + `error_log` کوتاه‌شده — بدون secret و بدون محتوای PDF.
- نتیجه: `result_reference = "book:{id}"`.

## ۷) Outbox و Dispatch

معادل مصوب = ثبت در تراکنش: مسیر upload، ردیف Job را **قبل از commit مشترک** با کتاب می‌سازد (`create_ingestion_job(..., commit=False)`)؛ سناریوی A (مرگ API بین ثبت و پردازش) از لحظهٔ commit بعدی عملاً ناممکن می‌شود. Duplicate enqueue/redelivery با `idempotency_key` (کلیدهای `upload:{checksum}:{range}` و `trigger:{book}:{range}`) در حالت فعال (queued/running/retrying) no-op است؛ پس از پایان، کلید جدید اجازهٔ Job تازه می‌دهد. حذف Job دارای تاریخچه توسط این فاز پیاده نشده و Archive مستقل Outbox هم نشده (طبق محدوده).

## ۸) Worker و Claim

- `scripts/ingestion_worker.py`: startup sweep (بازیابی stale) → حلقهٔ claim → `run_ingestion_job(job_id, worker_id)`؛ `INGESTION_WORKER_CONCURRENCY` پیش‌فرض **1** (محافظ RAM/CPU/Provider؛ §۱۱) و `POLL_SECONDS=5`.
- Claim دو مرحله‌ای اما اتمیک: `claim_next_ingestion_job` با `UPDATE … WHERE status IN (queued,retrying)` و تصمیم با rowcount (برندهٔ واقعی) + روی PostgreSQL انتخاب نامزد با `FOR UPDATE SKIP LOCKED`؛ سپس `run_ingestion_job` با guard دوم فقط takeover claim خودِ همان `worker_id` را تأیید می‌کند (بدون شمارش دوبارهٔ تلاش). دو Worker هرگز یک Job را هم‌زمان اجرا نمی‌کنند (تست PG §۱۷).

## ۹) Heartbeat و Stale Recovery

- هر تیک صفحه → commit `processed_pages/failed_pages + heartbeat_at + current_stage` (پیشرفت واقعی، نه ساختگی).
- `recover_stale_ingestion_jobs`: Jobهای `running` با heartbeat قدیم‌تر از ۹۰۰ ثانیه (یا NULL) → `retrying` اگر بودجهٔ تلاش مانده باشد، وگرنه `failed(worker_lost)` + کتاب → `failed`. Jobهای `queued` هرگز لمس نمی‌شوند. Sweep در startup Worker و به‌صورت دستی از پنل (`POST /admin/kb/jobs/recover-stale`, audited) اجرا می‌شود — بدون هیچ scheduler.

## ۱۰) Retry و Idempotency

- خطا در حین پردازش → `retrying` تا `max_attempts` (پیش‌فرض ۳)؛ اتمام بودجه → `failed` + کتاب `failed` (هرگز ready).
- Checkpoint امن: صفحاتی که `done` شده‌اند در اجرای بعدی skip می‌شوند (`ingest_book_pages` بدون force) — Retry هزینهٔ OCR/Embedding تکراری برای صفحات انجام‌شده ندارد.
- Retry مدیریتی: `attempt_count=0` (بودجهٔ تازه و محدود) + پاک‌سازی خطا + audit؛ idempotent روی job فعال.
- Cancel واقعی: `cancel_check` بین صفحات به `ingest_book_pages` اضافه شد؛ صفحاتِ نوشته‌شده وضعیت صادق خود را نگه می‌دارند و Job → `cancelled`.

## ۱۱) Process Supervisor (PDFium Prototype)

محدوده: **فقط Synthetic Isolated Prototype**. `scripts/pdf_supervisor_prototype.py` + `scripts/synthetic_pdf_decoder_child.py`: فرزند با `python -I` و env ساختگی مینیمال (`PATH/LC_ALL/PYTHONIOENCODING` — هیچ secret/DB env منتقل نمی‌شود)، `start_new_session=True` (گروه پروسه → بدون یتیم)، timeout → SIGTERM → grace → SIGKILL گروهی، تشخیص crash و بازیابی والد. تست‌ها (۶ مورد): success/crash/timeout/recovery/no-orphan/no-secret-env — همگی روی فیکسچر مصنوعی. اجرای PDF واقعی کتاب‌های درسی نیازمند Gate و تصمیم معماری جداگانه است و **اجرا نشد**.

## ۱۲) Upload و File Security

- قانون حجم به‌صورت server-side: مسیر upload کتاب admin-only است و **PDF برای مدیر بدون سقف محصولی** است؛ فایل به‌صورت **streaming** (چانک ۱MiB) روی دیسک نوشته می‌شود و کل فایل هرگز در RAM نمی‌ماند. Magic bytes روی بایت‌های واقعی قبل از ذخیره (`verify_pdf` روی head) و اعتبارسازی نهایی با `pdf_page_count` (خطا → cleanup فایل ناقص).
- سند ساختاریافته (md/json/html) باید در RAM پارس شود: سقف زیرساختی **۱۰۰MiB برای آن باقی ماند** (محدودیت RAM ثبت‌شده؛ برای غیرمدیر همان قانون ۱۰۰MiB است).
- مسیرهای غیرمدیر از قبل سخت‌گیرانه‌ترند و حفظ شدند: avatar 5MiB، فایل شخصی 25MiB، تصویر 10MiB، صوت 25MiB.
- نام ذخیره: `uuid4().hex` — نام کلاینت هرگز استفاده نمی‌شود؛ path traversal از ابتدا بی‌اثر است (تست اختصاصی).
- هیچ Job/Page/Progress ساختگی تولید نمی‌شود؛ همهٔ اعداد در QA از دیتابیس واقعی خوانده شدند.

## ۱۳) Admin UI و Audit

- `AdminKbPanel`: وضعیت‌ها با برچسب فارسی + `retrying`، بودجهٔ تلاش (`تلاش n/m`)، مرحلهٔ جاری، آخرین heartbeat، کد خطای امن (فارسی)، دکمه‌های «تلاش مجدد» و «بازیابی جاب‌های رهاشده» (هر دو action واقعی backend با audit) + لغو برای همهٔ وضعیت‌های فعال.
- Audit (زیرساخت مشترک `admin_action_log.py` فاز ۰۶، بدون منطق موازی): `book.upload`، `book.reprocess` (فاز ۰۶)، `kb.job.trigger`، `kb.job.retry`، `kb.job.cancel`، `kb.job.recover_stale` — payload بدون secret/PDF content.
- تست frontend جدید: ۴ سنجهٔ رندر و اکشن (۴/۴ سبز).

## ۱۴) Auto Publish

قانون بدون تغییر و در تست‌ها تثبیت شد: تنها مسیر تغییر کتاب به `ready`، موفقیت واقعی pipeline است (`_set_book_status(book, BookStatus.ready)` فقط بعد از report موفق). شکست/stale-exhaustion کتاب را `failed` می‌کند؛ `catalog_status` هیچ override ای نمی‌کند و هیچ Approval Gate جدیدی اضافه نشد (تست‌های `test_phase10_auto_publish` و phase2 سبز ماندند).

## ۱۵) Page Status و RAG

`should_process` و نوشتن وضعیت صفحات دست‌نخورده ماند: فقط `done` وارد Retrieval می‌شود (`_filter_qdrant_points` تست خودش را دارد)، `needs_review/failed` هرگز؛ هیچ مرحله‌ای برای کامل‌شدن progress صفحهٔ نامعتبر را `done` نمی‌کند — cancel دقیقاً قبل از پردازش صفحهٔ بعدی می‌ایستد و وضعیت‌های نوشته‌شده صادق می‌مانند.

## ۱۶) Quota و AI Gateway

- همهٔ فراخوانی‌های مدل همان مسیرهای مرکزی قبلی را طی می‌کنند (`vision_json_via_gateway` → `ai_gateway`) — مسیر مستقیم جدیدی اضافه نشد؛ فیک provider QA فقط جای vendor خارجی ایستاده است.
- عملیات شبکه داخل تراکنش طولانی نیست (الگوی claim/tick با commitهای کوتاه) و idempotency صفحات مانع مصرف دوبارهٔ توکن OCR برای صفحات انجام‌شده می‌شود.

## ۱۷) PostgreSQL Tests

`PHASE7_PG_URL` gated — **۶/۶ سبز** روی PostgreSQL واقعی (pgserver، دیتابیس ایزوله `darsyar_qa07`، chain کامل Alembic تا head):
دو Worker یک Job (برندهٔ واحد با SKIP LOCKED) · claim هم‌زمان ۴ Job بدون deadlock و بدون claim دوبله · ثبت Job+کتاب در تراکنش مشترک · duplicate enqueue بین دو connection = یک Job · heartbeat بین‌connection + stale recovery → retrying → claim دوباره · سیکل کامل restart/retry تا exhausted → failed(worker_lost) + کتاب failed.

## ۱۸) SQLite Tests

`cd backend && pytest -q tests` → **541 passed, 8 skipped, 0 failed** (مدت ۴:۰۴؛ skipها: ۲ skip قدیمی opt-in + ۶ تست PG که فقط با `PHASE7_PG_URL` اجرا می‌شوند). تست‌های جدید فاز: durable ۱۴، supervisor ۶، PG ۶، upload-security ۶.

## ۱۹) Frontend Tests

```text
npx vitest run → 20 فایل / 169 passed (قبلی 165؛ +4 پنل KB)
npx tsc --noEmit → پاک
npx eslint .   → exit 0
npm run build  → BUILD_OK (BACKEND_ORIGIN=http://127.0.0.1:8000)
```

## ۲۰) Browser QA (production build + backend واقعی + vendor فیک)

`scripts/qa07/qa_ingestion.py` → **11/11 PASS** (شواهد: `download/phase07/evidence/`):
ورود ادمین → بخش ingestion · آپلود PDF مصنوعی ۳ صفحه از فرم واقعی پنل · ثبت durable (queued) و بقا پس از Refresh با همان شناسه · Worker مستقل claim و تکمیل واقعی (3/3 صفحه، ۳ فراخوانی vision واقعی به vendor فیک) · **ری‌استارت API**: ردیف Job یکسان ماند · **کشتن Worker حین پردازش**: Job در `running` رها شد · Worker جدید با startup sweep بازیابی و تکمیل (processed=3/3) · لغو از UI → خروج از صف قابل‌claim · ردیف‌های audit (`book.upload`=12، `kb.job.cancel`=2) از سطح action-log موجود · صفر خطای hard کنسول (فقط ۵۰۰های پنجرهٔ عمدی ری‌استارت) · بدون افشای secret.

## ۲۱) فایل‌های تغییرکرده و جدید

| فایل | نوع |
|---|---|
| `backend/alembic/versions/d9e0f1a2b3c4_durable_kb_ingestion_jobs.py` | جدید (Migration) |
| `backend/scripts/ingestion_worker.py` | جدید (Worker مستقل) |
| `backend/scripts/pdf_supervisor_prototype.py` + `synthetic_pdf_decoder_child.py` | جدید (Prototype) |
| `backend/app/models/capabilities.py` | M (ستون‌های durable) |
| `backend/app/services/kb_ingestion_service.py` | M (claim/heartbeat/retry/stale/cancel/idempotency) |
| `backend/app/services/ingestion_service.py` | M (پارامتر `cancel_check` + گزارش `cancelled`) |
| `backend/app/api/kb.py` | M (trigger idempotent + retry/recover-stale + audit، حذف BackgroundTasks) |
| `backend/app/api/admin.py` | M (upload streaming + ثبت تراکنشی Job، حذف dispatch) |
| `backend/tests/test_phase07_*.py` ×۴ | جدید (۳۲ تست) |
| `backend/tests/test_phase2_capabilities_kb.py` | M (سازگاری با قرارداد tuple/new-state — بدون تضعیف) |
| `frontend/components/AdminKbPanel.tsx` | M (نمای durable + retry/recover) |
| `frontend/tests/AdminKbPanel.test.tsx` | جدید (۴ سنجه) |
| `docs/REDESIGN_PHASE_07_REPORT.md` | جدید |

## ۲۲) Migrationها

- **یک Migration مستقل و برگشت‌پذیر:** `d9e0f1a2b3c4` (down_revision `b5c6d7e8f9a0` = head قبلی). فقط add_column ایندکس‌دار — سازگار با SQLite و PostgreSQL؛ روی PG واقعی upgrade→downgrade→upgrade roundtrip شد (`PG_ROUNDTRIP_OK`).
- **یادداشت صادق:** زنجیرهٔ کامل Alembic روی **SQLite** از قبل (فاز 04C، migration `f3a4b5c6d7e8`) با خطای `ALTER of constraints` ناسازگار بود — این وضعیت از قبل موجود و خارج از محدودهٔ این فاز است؛ مسیر Production همین repo = PostgreSQL، و تست‌های SQLite با `create_all` کار می‌کنند. روی دیتابیس Production هیچ اجرایی انجام نشد.
- شناسهٔ تکراری `c7d8e9f0a1b2` (متعلق به phase1) کشف و به `d9e0f1a2b3c4` اصلاح شد.

## ۲۳) ریسک‌ها و موارد PARTIAL

1. **PDF واقعی کتاب‌های درسی:** طبق فاز، فقط prototype مصنوعی؛ نکتهٔ معلوم: `pdf_page_count` روی PDFهای append-padded کار می‌کند (تست streaming)، ولی decode واقعی PDFium نیازمند Gate مجاز است.
2. **آستانهٔ staleness ۹۰۰s:** هم‌ارز podcast؛ QA با ageing صریح heartbeat گذر زمان را شبیه‌سازی کرد (فقط در محیط QA). اگر عملیات بخواهد سریع‌تر بازیابی کند، sweep دستی پنل موجود است.
3. **Cancel حین یک صفحهٔ در حال پردازش:** مرز لغو، بین صفحات است (در صفحاتِ طولانی تا boundary بعدی صبر می‌کند).
4. **Concurrency پیش‌فرض Worker = 1:** برای throughput بالاتر، تصمیم عملیاتی با تنظیم env لازم است (عمداً default جدید تعریف نشد).
5. **سقف ۱۰۰MiB برای اسناد ساختاریافته مدیر:** محدودیت RAM ثبت‌شده؛ PDF مشمول نیست (streaming).

## ۲۴) Rollback

```bash
cd /home/z/my-project/iran-tutor-main
patch -p1 -R < /home/z/my-project/download/phase07/backup/phase07_changes.patch
# و در صورت نیاز، برگشت اسکیمای آزمایشی:
DATABASE_URL="<qa-pg-url>" alembic downgrade -1
```
فقط ۱۷ مسیرِ این فاز را برمی‌گرداند؛ تغییرات فازهای ۰۰–۰۶ دست‌نخورده می‌ماند (dry-run معکوس: OK). هیچ commit/push انجام نشده است.

## ۲۵) چک‌لیست دستی مدیر

1. `python backend/scripts/ingestion_worker.py` را کنار API اجرا کنید (پنجرهٔ جدا؛ بدون systemd/cron).
2. `/admin?tab=kb` → آپلود PDF → Job «در صف» فوراً دیده می‌شود؛ Refresh → همان Job.
3. پیشرفت واقعی: شمارندهٔ صفحات، «مرحله»، «آخرین تپش قلب» هر ۳ ثانیه بروز می‌شود.
4. ری‌استارت API در میانهٔ کار → پس از بالا آمدن، Job با همان شناسه ادامه می‌یابد.
5. کشتن Worker → «بازیابی جاب‌های رهاشده» → وضعیت «در انتظار تلاش مجدد» → Worker دوباره برمی‌دارد.
6. «لغو» روی Job فعال → در مرز صفحهٔ بعد می‌ایستد و «لغو شده» می‌شود.
7. «تلاش مجدد» روی Job ناموفق → بودجهٔ تازه؛ صفحات done دوباره پردازش نمی‌شوند.
8. audit: `/admin?tab=deep_learning` → ردیف‌های `book.upload` / `kb.job.*`.
9. انتشار خودکار: فقط پس از اتمام واقعی و سالم، کتاب `ready` و برای دانش‌آموز در دسترس است.

## ۲۶) حکم نهایی

**PASS — DURABLE INGESTION VERIFIED.** مبنای هر معیار §۱۷ با اجرای واقعی اثبات شد: بقا پس از Restart (API و Worker)، Claim اتمیک (PG + SQLite)، Idempotency در enqueue/redelivery، Heartbeat/پیشرفت واقعی، Stale Recovery امن، Retry محدود، امنیت فایل سمت سرور، RBAC و Audit عملیات حساس، Auto-publish و RAG محافظت‌شده، رگرسیون صفر (541 + 169 سبز) و QA مرورگر ۱۱/۱۱ — بدون commit/push و بدون هیچ داده یا وضعیت ساختگی.
