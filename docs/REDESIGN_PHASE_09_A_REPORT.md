# Darsyar — Phase 09-A Report
## PostgreSQL RAG Verification & Source Quality Closure

**تاریخ:** 2026-11-24 · **محدوده:** راستی‌آزمایی فنی Phase 09 روی PostgreSQL واقعی، سازگاری Scope/Citation با Database، QA واقعی رابط کاربری، و اصلاحات کوچک UI — بدون تغییر معماری Retrieval.

**حکم نهایی:** **PASS — POSTGRESQL RAG VERIFICATION COMPLETE** (بخش ۲۱) — هستهٔ RAG (Scope، Page Status، Citation، Consistency) و مسیرهای اصلی UI روی PostgreSQL واقعی 16.2 + pgvector 0.6.2 اثبات شد؛ موارد محیطی/مالکی باقی‌مانده در بخش ۱۹ PARTIAL ثبت شده و مانع ورود به Phase 10 نیست.

---

## 1. Git Audit

- `git status --short --branch` → `## main` + فایل‌های modified/untracked کارهای فازهای 00 تا 09 (دست‌نخورده حفظ شد).
- `git log -1 --oneline` → `7db4f35 Baseline: iran-tutor phase04B snapshot`؛ `git diff --cached` خالی.
- Patch پشتیبان مستقل این فاز: `scripts/phase09a_pre_backup.patch` (5,323 خط، وضعیت کامل working tree قبل از 09-A).
- هیچ commit/push/merge/deploy انجام نشد؛ هیچ reset/clean/checkout استفاده نشد.

## 2. محیط PostgreSQL

- **PostgreSQL واقعی 16.2** (`PostgreSQL 16.2 on x86_64-pc-linux-gnu`) از باینری‌های bunde شدهٔ pgserver، به‌صورت instance مستقل با data-dir اختصاصی این فاز: `scripts/phase09a/pgdata` (socket داخل همان دایرکتوری + TCP 127.0.0.1:5433). اسکریپت راه‌اندازی قابل تکرار: `scripts/phase09a_start_pg.sh`.
- **دیتابیس مستقل QA:** `darsyar_qa09a` (fresh initdb — هیچ اشتراکی با darsyar_qa08 فاز قبل). اتصال: `postgresql+asyncpg://postgres@/darsyar_qa09a?host=.../pgdata&port=5433`.
- دیتابیس Production لمس نشد؛ SQLite جایگزین هیچ آزمون این فاز نشده است (Golden Set فاز 09 با همان runner قبلی و روی همان SQLite QA خودش، فقط به‌عنوان regression تکرار شد).

## 3. Migration و Schema

- `alembic upgrade d9e0f1a2b3c4` روی `darsyar_qa09a` → **`alembic current` = `d9e0f1a2b3c4 (head)`** ✓ (زنجیرهٔ کامل از base تا Phase 07 KB ingestion jobs اجرا شد).
- `alembic heads` در همان DB → `d9e0f1a2b3c4` ✓ (target = head).
- جداول کلیدی تأییدشده: `books`, `book_pages`, `book_curriculum_links`, `curriculum_units`, `book_page_objectives`, `catalog_textbooks`, `catalog_course_textbooks`, `catalog_import_runs`, `catalog_sources`.
- **Constraintها:** `uq_bookpage_book_page (book_id, pdf_page_index)` UNIQUE ✓، `uq_book_curriculum_scope (book_id, scope_code)` UNIQUE ✓، `ck_book_curriculum_field_requires_branch` CHECK ✓، FKهای grade/major/academic_year/branch/field/subject ✓.
- **Enumها:** `book_status = created, ingesting, ready, failed` · `page_status = pending, done, failed, needs_review` ✓.
- ثبت محیط: `scripts/phase09a_env_record.py` (خروجی کامل در لاگ گزارش).

## 4. وضعیت pgvector و Indexها

- **pgvector 0.6.2** نصب و فعال (`CREATE EXTENSION vector` توسط مسیر واقعی `_ensure_pgvector_table`).
- جدول واقعی `public.book_page_embeddings` (UNIQUE `book_page_id`، ستون `embedding vector`، `embedding_model`) + ایندکس scope `ix_book_page_embeddings_scope (book_id, grade_number, major_code)` — هر دو توسط کد واقعی production ساخته شدند، نه دستی.
- ایندکس‌های btree موجود روی books/book_pages/book_curriculum_links (PKها، FKها، uniqueها) در بخش ۳ ثبت شد.
- ایندکس HNSW/IVF روی ستون vector ساخته نشده (در مقیاس QA، جست‌وجوی دقیق کسینوسی استفاده شد؛ افزودن HNSW تصمیم مقیاس‌پذیری مالک است — بخش ۱۹).

## 5. نتایج Lexical Search (PostgreSQL FTS واقعی)

مسیر واقعی `_search_postgres_scopes` روی PG (نه شاخهٔ demo/SQLite): `to_tsvector('simple', …)` + `websearch_to_tsquery('simple', …)` + `ts_rank_cd`:

| آزمون | نتیجه |
|---|---|
| «سرعت نور» روی کتاب دهم QA | صفحات `[1, 2]` (فقط صفحات done)؛ rank برتر صفحهٔ ۱ |
| پرسش شامل متن صفحهٔ needs_review | صفحهٔ ۳ در نتایج **نیست** ✓ |
| پرسش شامل متن صفحهٔ failed | صفحهٔ ۴ در نتایج **نیست** ✓ |
| scope clause | `Book.id == scope.book_id AND Book.status=='ready' AND Grade.number==…` (+فصل اختیاری) در خود SQL |

## 6. نتایج Vector Search (pgvector واقعی)

مسیر واقعی `_search_pgvector_scopes` با embed قطعی QA (fakedown مقید در گزارش — فقط اثبات مکانیک PG، نه کیفیت مدل):

| آزمون | نتیجه |
|---|---|
| «سرعت نور» | فقط صفحهٔ ۱ (score کسینوسی ≥ 0.15) |
| فیلتر status | `bp.status='done' AND b.status='ready'` **داخل SQL واقعی** تأیید شد |
| وکتور قدیمی پس از تغییر status | در جدول می‌ماند ولی **هیچ‌گاه surface نمی‌شود** (flip test بخش ۹/۱۰) |
| `embedding_model` | فقط سطرهای هم‌مدل برگردانده می‌شوند |
| `index_book` | فقط صفحات `done` ایندکس شدند (۳ از ۵؛ needs_review/failed skip) — تعداد سطرها=۵ برای دو کتاب ✓ |

## 7. نتایج Hybrid Search (RRF واقعی)

- `search_textbook_scopes` (تلفیق RRF با k=60، هر دو کانال واقعی روی PG): برترین نتیجه برای «سرعت نور» = صفحهٔ ۱ با هر دو رتبهٔ `vector_rank` و `lexical_rank` ✓.
- پرسش بدون شواهد («موج گرانشی کوانتومی حلقهٔ بسته») → صفر نتیجه در هر دو کانال (پیش‌شرط no-answer) ✓.
- **Qdrant:** در sandbox در دسترس نیست (`http://127.0.0.1:6333` unreachable) و طبق config، backend برداری فعال پروژه `pgvector` است؛ کانال Qdrant فاقد اجرای زنده در این فاز ماند (بخش ۱۹) — آشتی‌سازی payload با DB (`_filter_qdrant_points`) پوشش unit-test قبلی خود را دارد.

## 8. Scope Integrity (Curriculum Scope Resolution)

`resolve_curriculum_book_ids` روی PG واقعی:

| سناریو | نتیجه |
|---|---|
| پایه‌های 10-12 + نظری/ریاضی‌فیزیک + فیزیک + سال 1405-1406 | فقط `فیزیک دهم QA` ✓ |
| N1 cross-subject (زیست) | excluded ✓ |
| N2 سال تحصیلی دیگر | فقط نسخهٔ همان سال ✓ |
| N3 درخواست کتاب خارج از سکوپ | `ScopeError` ✓ |
| N4 cross-field | excluded ✓ |
| پایهٔ ۹ (خارج از 10-12) | `ScopeError` ✓ |
| کتاب failed در requested_ids | `ScopeError` ✓ |
| UI: لیست کتاب دانش‌آموز پس از پروفایل دهم/نظری/ریاضی‌فیزیک | فقط دو نسخهٔ فیزیک؛ بدون زیست و بدون کتاب failed ✓ (سناریوهای 7/9 مرورگر) |

## 9. Page Status (فقط done قابل Retrieval)

- Lexical و vector هر دو `done` را در SQL الزام می‌کنند ✓ (بخش ۵/۶).
- `lookup_pages` فقط `done` برمی‌گرداند (printed=30 → صفحهٔ pdf 1؛ printed=32/needs_review → خالی) ✓.
- `index_book` فقط `done` را embed می‌کند ✓.
- فلش‌کارت‌ها: needs_review رد، done قبول (Golden F1/F2) ✓.
- **فلیپ زندهٔ وضعیت (بدون restart/cache):**
  - صفحهٔ ۱ `done→needs_review` → lexical و vector هم‌زمان حذفش کردند؛ grounding همان لحظه `page_not_done`؛ بازگردانی → بازگشت به نتایج ✓.
  - کتاب `ready→failed` → هر دو کانال صفر نتیجه؛ grounding `book_not_ready`؛ بازگردانی → بازیابی کامل ✓.
  - **هیچ دادهٔ کهنه از Transaction Isolation یا Cache وارد پاسخ نشد** (سطح ایزولیشن پیش‌فرض READ COMMITTED — بخش ۱۱).

## 10. Citation Validation (سناریوهای ۱ تا ۱۰ روی PG)

با `check_textbook_grounding` + `validate_answer_citations_strict` + `lookup_pages`:

| # | سناریو | نتیجه |
|---|---|---|
| ۱ | Citation معتبر همان کتاب/صفحه با printed صحیح | `ok` ✓ |
| ۲ | Citation از کتاب دیگر | `cross_book` ✓ |
| ۳ | صفحهٔ ناموجود (pdf=99) | `page_missing` ✓ |
| ۴ | صفحهٔ needs_review | `page_not_done` ✓ |
| ۵ | صفحهٔ failed | `page_not_done` ✓ |
| ۶ | فلیپ done→needs_review | retrieval + grounding هم‌زمان با DB ✓ |
| ۷ | فلیپ ready→failed | `book_not_ready` + توقف تحویل ✓ |
| ۸ | Printed نامعتبر (777) | `printed_page_mismatch` ✓ |
| ۹ | PDF/Printed متفاوت (pdf=1 با printed=31) | `printed_page_mismatch` ✓ |
| ۱۰ | Citation تکراری همان صفحه | `duplicate_citation` + dedupe به یک entry ✓ |
| + | ارجاع متنی جعلی «صفحهٔ ۹۹» در پاسخ مدل | `invalid_page_refs=[99]` — تحویل مسدود ✓ |

## 11. Concurrency و Consistency (دو اتصال واقعی PostgreSQL)

| آزمون | نتیجه |
|---|---|
| A. خواننده در tx باز + UPDATE و COMMIT اتصال دوم | READ COMMITTED: خوانندهٔ بعدی همان tx مقدار **جدید** را دید (بدون stale snapshot) ✓ |
| B. pg_locks حین tx باز UPDATE روی book_pages | `AccessShareLock` + `RowExclusiveLock` مشاهده شد ✓ |
| C. REPEATABLE READ | snapshot ثابت داخل tx (رفتار موتور، مستند) — app روی READ COMMITTED است ✓ |
| D. retrieval هم‌زمان با فلیپ وضعیت | بدون هیچ SQLSTATE؛ خروجی سازگار با state committed ✓ |
| E. دو retrieval هم‌زمان | مجموعه صفحات یکسان (بدون torn read) ✓ |
| تغییر Academic Profile هم‌زمان با resolve | هر statement snapshot سازگار خودش را دید؛ خطایی رخ نداد ✓ |

SQLite جایگزین هیچ‌کدام از این آزمون‌ها نبود.

## 12. Golden Set

- **Runner فاز 09 بدون هیچ تغییری در سؤال‌ها** (`scripts/phase09_golden_set.py`) دوباره اجرا شد: **14/14 OK**؛ متریک‌ها عین Final قبلی: hit rate=1.0، leakage=0، wrong-page=0، duplicate=0، no-answer accuracy=1.0، strict enforcement=true. خروجی: `backend/storage/phase09a_golden_results.json`.
- **مجموعهٔ PG (این فاز):** `scripts/phase09a_pg_verification.py` — **43/43 check PASS، exit 0** (`backend/storage/phase09a_pg_results.json`).

**تعریف دقیق Metricها (بدون دستکاری مخرج):**

| Metric | تعریف عملیاتی | مقدار (PG) |
|---|---|---|
| Retrieval Hit Rate | سهم موارد مثبتِ دارای expected page که صفحهٔ مورد انتظار در نتایج بود | 1.000 |
| Recall@K | همان تعریف با K=5 (پیش‌فرض سیستم) | 1.000 |
| Citation Precision | سهم citationهای تحویلیِ معتبر در برابر DB (book/page/printed) | 1.000 |
| Citation Validity | همهٔ citationهای تحویلی معتبر **و** هیچ ارجاع متنی جعلی | 1.000 |
| No-Answer Accuracy | رفتار صحیح در نبود منبع (بدون call مدل) + پاسخ مستند با منبع | 1.000 |
| Scope Leakage | صفحات/کتاب‌های خارج از سکوپ در نتایج | 0 |
| Wrong-Page Citation | ارجاع متنی به صفحه‌ای که در citationهای تحویلی نیست | 0 |
| Duplicate Citation | duplicates / citationهای تحویلی | 0 |

## 13. Semantic Grounding

- **E5 (خودکار):** در نبود شواهد کافی، مسیر واقعی tutor روی PG پاسخ صادقانهٔ no-answer داد با **صفر call به مدل** ✓.
- **E1–E4 (supported / dropped-evidence / overreach / contradiction):** قضاوت معنایی نیازمند داور واقعی (انسانی یا LLM provider) است؛ fixtureهای مصنوعی با Expected Answer Evidence ثبت شدند (`backend/scripts/phase09a_quality_gates.py` → `backend/storage/phase09a_quality_gates.json`) و حکم آن‌ها صریحاً `requires_real_judge` گذاشته شد — **هیچ Fake Provider verdictی تولید نشد** و هیچ ادعای کیفیت مدل واقعی مطرح نیست. پروتکل QA دستی در همان JSON آمده است.

## 14. OCR و PDF QA

- **دروازه‌های کیفیت ingestion واقعی** روی fixture مصنوعی اجرا و سبز شد: پیوستگی شمارهٔ چاپی (+1 بدون هشدار، +2 هشدار)، ارتقای صفحات شکل‌دار، رتبه‌بندی outcome (done<needs_review با تعداد warning)، بالانس `$` فرمول‌ها، و انتخابگر escalation (نگه‌داشتن نتیجهٔ اکیداً بهتر) — 5/5 ✓.
- **OCR روی کتاب واقعی: PARTIAL** — بدون مجوز مستقل، هیچ PDF واقعی پردازش نشد (Gate مجوز دور زده نشد؛ هیچ کتابی صرفاً برای سبزشدن فاز پردازش نشد). برنامهٔ Manual QA (در `phase09a_quality_gates.json`): ingest یک فصل مجوزدار → تطبیق متن با اسکن، رندر فرمول ($…$)، completeness برچسب/توضیح علمی اشکال، ساختار جدول، و بازبینی فیلد warnings هر صفحه پیش از تأیید done.

## 15. Browser QA (Production Build + Backend واقعی PostgreSQL)

Production build فرانت (`npm run build` + `next start`) با پروکسی `/api` به backend واقعی روی PG 16.2 + Redis واقعی (rate limit در QA غیرفعال برای ایزوله‌کردن رفتار RAG). لاگین واقعی دانش‌آموز با password login. شواهد: `backend/storage/browser_qa/*.png` (15 اسکرین‌شات) + لاگ‌های network/console در متن گزارش.

| # | سناریو | نتیجه |
|---|---|---|
| ۱ | سؤال کتاب‌محور با منبع معتبر | پاسخ مستند با ۳ citation واقعی از DB (صفحات 30/31/34 چاپی؛ pdf 1/2/5) ✓ |
| ۲ | نمایش Citation واقعی + کلیک | `.source-pill` با `href=/study/9?page=1` → کلیک باز کرد `/study/9?page=1` با محتوای همان صفحه ✓ |
| ۳ | بازشدن دقیق صفحه با `?page=` | خوانندهٔ زنده دقیقاً روی صفحهٔ ۱ با متن done ✓ |
| ۴ | سؤال بدون منبع → No-Answer | پیام صادقانه «منبع کافی … پیدا نکردم» روی backend بدون Provider (بدون call مدل) ✓ |
| ۵ | شبیه‌سازی Citation جعلی («صفحهٔ ۹۹») | ارجاع جعلی **تحویل نشد** (`fabricated-not-delivered`) ✓ |
| ۶ | جلوگیری از تحویل پاسخ نامعتبر | پیام strict: «منبع معتبر و تأییدشده‌ای … پیدا نکردم» + صفر pill ✓ |
| ۷ | فیلتر پایه و رشته | لیست کتاب فقط نسخه‌های فیزیک همان پایه/رشته/سال؛ زیست دوازدهم حذف ✓ |
| ۸ | استفاده از کتاب ready | مطالعه + گفت‌وگو + citation روی کتاب ready ✓ |
| ۹ | جلوگیری از کتاب failed | کتاب failed از لیست دانش‌آموز **غایب**؛ در سطح سرویس هم ScopeError (بخش ۸) ✓ |
| ۱۰ | رفتار Streaming | اسکرین‌شات mid-stream + `GET /api/v1/tutor/stream/…=200` ✓ |
| ۱۱ | RTL/LTR در Citationها | pill حاوی برچسب لاتین «QA» در RTL: `dir="auto"` + `unicode-bidi: plaintext` در build نهایی ✓ |
| ۱۲ | Console و Network | کنسول بدون خطا؛ تنها 404 موردانتظار تصویر صفحهٔ fixture (پیام «تصویر در دسترس نیست») — degradation محترمانه ✓ |

## 16. Deep Link و RTL (اصلاحات کوچک UI)

- **ExamRunner:** دکمهٔ «منبع کتاب» در کارنامه اکنون به اولین سؤال غلط/بی‌پاسخ با `?page=` می‌رود وقتی source دارای `pdf_page_index` است، وگرنه لینک سطح کتاب (fallback). تست: `frontend/tests/Phase09AUi.test.tsx` (deep link + fallback) ✓.
- **Source Pills bidi:** `dir="auto"` روی هر pill + `unicode-bidi: plaintext` در CSS `.source-pill`؛ در build نهایی زنده تأیید شد (`dir=auto` در DOM + رشتهٔ chunk). تست regression CSS/دومسنگی اضافه شد ✓.
- **Mistakes / Deep-Solve:** همچنان لینک سطح کتاب — payload این دو سطح `pdf_page_index` ندارد (فقط chapter/printed) و افزودن آن مستلزم تغییر مدل/serializer/ذخیره‌سازی است که «اصلاح ساده و کم‌ریسک» نیست؛ طبق دستور فاز انجام نشد و در بخش ۱۹ ماند.

## 17. Backend و Frontend Tests (اعداد واقعی)

| مجموعه | نتیجه | Exit Code |
|---|---|---|
| Backend کامل `pytest -q` | 578 passed, 10 skipped, 0 failed | 0 |
| Golden Set (14 مورد، بدون تغییر سؤال) | 14/14 OK | 0 |
| PG verification (43 check) | 43/43 PASS | 0 |
| Quality gates (semantic+OCR) | 10/10 recorded | 0 |
| Frontend `npx vitest run` | 172 passed (21 فایل — 169 قبلی + 3 تست جدید 09-A) | 0 |
| Frontend `npx tsc --noEmit` | 0 خطا | 0 |
| Frontend `npx eslint .` | 0 خطا | 0 |
| Frontend `npm run build` | موفق (production، دوبار — بار دوم با اصلاحات UI) | 0 |
| Browser QA | 12/12 سناریو ✓ (بخش ۱۵) | — |

10 skip باقی‌مانده همان متغیر-محورهای PG فازهای قبل است (هیچ تستی حذف/ضعیف نشد).

## 18. فایل‌های تغییرکرده / جدید

**جدید:**
- `backend/scripts/phase09a_start_pg.sh` — راه‌اندازی PG مستقل QA
- `backend/scripts/phase09a_pg_verification.py` — راستی‌آزمایی 43-check روی PG (lexical/vector/hybrid/scope/citation 1-10/فلیپ/concurrency/metricها)
- `backend/scripts/phase09a_qa_backend.py` — backend QA با gateway قطعی (فقط plumbing مرورگر)
- `backend/scripts/phase09a_quality_gates.py` — semantic grounding (E1-E4 manual/E5 auto) + دروازه‌های OCR
- `backend/tests/test_phase09a_postgres_rag.py` — *(ایجاد نشد؛ اثبات PG به‌صورت script قابل تکرار با JSON ماند — الگوی فازهای 08/09)*
- `backend/storage/phase09a_pg_results.json` · `phase09a_golden_results.json` · `phase09a_quality_gates.json` · `browser_qa/*.png`
- `frontend/tests/Phase09AUi.test.tsx` — تست deep link کارنامه + bidi pill
- `docs/REDESIGN_PHASE_09_A_REPORT.md` — همین گزارش

**تغییرکرده:**
- `frontend/components/ExamRunner.tsx` — deep link کارنامه (fallback-safe)
- `frontend/components/StudentApp.tsx` — `dir="auto"` روی source pillها
- `frontend/app/globals.css` — `unicode-bidi: plaintext` روی `.source-pill`

**بدون تغییر (عمداً):** هرگونه الگوریتم Retrieval/RRF، اعداد و پنجره‌ها، قوانین Scope/Auto-Publish/Page Status، مدل‌ها و Migrationها.

## 19. موارد PARTIAL (صریح)

1. **OCR کیفیت واقعی کتاب** — نیازمند PDF مجوزدار؛ برنامهٔ manual در JSON ثبت شد.
2. **قضاوت معنایی E1–E4** — نیازمند داور واقعی؛ بدون fake verdict.
3. **کانال Qdrant** — در sandbox اجرا نشد (backend فعال پروژه pgvector است؛ `_filter_qdrant_points` پوشش unit دارد).
4. **ایندکس HNSW روی embedding** — تصمیم مقیاس‌پذیری مالک؛ در مقیاس QA جست‌وجوی دقیق کافی و سبز است.
5. **Deep link صفحه در Mistakes و Deep-Solve** — نیازمند افزودن `pdf_page_index` به payload/ذخیره‌سازی آن دو سطح (تغییر غیرکم‌ریسک؛ طبق دستور انجام نشد).
6. **ارزیابی معنایی با Provider واقعی** — در sandbox در دسترس نبود؛ هیچ ادعای کیفیت مدل واقعی مطرح نشده است.

## 20. Rollback (فقط تغییرات همین زیرفاز)

```bash
# بازگردانی سه فایل UI از پشتیبان (قبل از 09-A):
patch -R -p1 < scripts/phase09a_pre_backup.patch   # در ریشهٔ repo — فایل‌های تغییرکرده UI را برمی‌گرداند
# حذف فایل‌های جدید:
rm backend/scripts/phase09a_start_pg.sh backend/scripts/phase09a_pg_verification.py \
   backend/scripts/phase09a_qa_backend.py backend/scripts/phase09a_quality_gates.py \
   frontend/tests/Phase09AUi.test.tsx docs/REDESIGN_PHASE_09_A_REPORT.md
rm -rf backend/storage/phase09a_pg_results.json backend/storage/phase09a_golden_results.json \
       backend/storage/phase09a_quality_gates.json backend/storage/browser_qa
# توقف زیرساخت QA:
/home/z/my-project/scripts/phase08a_venv/lib/python3.12/site-packages/pgserver/pginstall/bin/pg_ctl \
  -D /home/z/my-project/scripts/phase09a/pgdata stop
```

پشتیبان: `scripts/phase09a_pre_backup.patch` (diff کامل قبل از فاز). هیچ فایل فازهای 00 تا 09 حذف یا بازنویسی نشده است.

## 21. آمادگی Phase 10 و حکم نهایی

**PASS — POSTGRESQL RAG VERIFICATION COMPLETE**

- Scope (پایه/شاخه/رشته/سال/کتاب/موضوع)، Page Status (فقط done)، Citation Validation (۱۰/۱۰)، Consistency در تغییر وضعیت و هم‌زمانی (بدون stale read، بدون SQLSTATE) و مسیرهای اصلی UI (سؤال مستند، citation pill با deep link، no-answer صادقانه، streaming، فیلترها) همگی روی **PostgreSQL واقعی 16.2 + pgvector 0.6.2 + Redis واقعی** با Production build اثبات شدند.
- Golden Set 14/14 با همان سؤال‌ها؛ regression کامل backend/frontend سبز؛ هیچ تستی حذف یا ضعیف نشد.
- این حکم شامل تأیید کیفیت OCR روی کتاب واقعی یا کیفیت مدل embedding/LLM واقعی **نیست** (بخش ۱۳/۱۴/۱۹) — موارد مذکور مستند و با برنامهٔ manual/مالک باقی‌مانده‌اند و مانع فنی ورود به Phase 10 نیستند.
- هیچ Citation، صفحه، Chunk یا Metric ساختگی تولید نشده؛ هیچ قانون Scope/Auto-Publish/Page Status تضعیف نشده؛ هیچ Commit/Push انجام نشده است.
