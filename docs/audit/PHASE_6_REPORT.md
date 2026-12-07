# گزارش تکمیل فاز ۶ — ارتقای هستهٔ RAG (`T6.1`–`T6.4`)

- **تاریخ:** `2026-12-06`
- **شاخه:** `arena/40e89e32-test01` (پایهٔ `cfc0d64` / ادغام PR #16 `1a8f0b7`)
- **وضعیت:** **`VERIFIED` (واحد / SQLite / API / Frontend Vitest & Production Build)**
- **سیاست همسوسازی:** پیشبرد موازی پنل ادمین و پنل کاربری، حفظ کامل رفتارهای سالم پیشین، صفر دادهٔ تزئینی/ساختگی، و صفر drift در `alembic check`.

---

## ۱. خلاصهٔ اجرایی تحویلی‌ها

| شناسه | شرح تسک | وضعیت | ماژول‌های کلیدی |
| :--- | :--- | :---: | :--- |
| **`T6.1`** | چانک‌سازی زیرصفحه‌ای ساختارمند **Parent-Child** (حفظ یکپارچگی فرمول، جدول، تمرین و شکل + لینک `bbox` به خروجی‌های فاز ۵) | **`VERIFIED`** | `backend/app/models/rag.py` (`DocumentChunk`), `backend/alembic/versions/a9b0c1d2e3f4_phase6_rag_chunks_and_benchmarks.py`, `backend/app/services/rag_chunking_service.py` |
| **`T6.2`** | لایهٔ اختیاری **Reranker** پس از Hybrid RRF با ۴ حالت (`off`, `lexical_cross`, `llm`, `http`) و کلید مسیریابی **`rag_reranker`** | **`VERIFIED`** | `backend/app/services/rag_reranker_service.py`, `backend/app/services/retrieval_service.py` (`_maybe_rerank_fused`), `backend/app/services/ai_provider_service.py` (`20` کلید), `backend/app/api/admin_providers.py`, `backend/app/core/config.py`, `.env.example` |
| **`T6.3`** | تفکیک **منبع رسمی درسی (`official`)** از **منبع کمک‌درسی (`supplement`)** با وزن‌دهی قابل تنظیم و برچسب صریح در استنادهای کاربری و ادمین | **`VERIFIED`** | `backend/app/models/curriculum.py` (`books.source_type`), `backend/app/api/admin_book_ops.py` (`PATCH /books/{id}` با sync چانک‌ها), `backend/app/services/retrieval_service.py` (`merge_hybrid_results`), `backend/app/services/tutor_service.py`, `frontend/lib/types.ts`, `frontend/lib/sourceSummary.ts` |
| **`T6.4`** | **مرکز کنترل RAG عمومی** در `/admin?tab=rag` برای همهٔ کتاب‌ها (حذف وابستگی به `staging/physics3`) با مقایسهٔ قبل/بعد Rerank و **آزمون طلایی (`Precision@k`, `Recall@k`, `HitRate@k`, `MRR`)** | **`VERIFIED`** | `backend/app/models/rag.py` (`RagBenchmarkCase`), `backend/app/services/rag_control_service.py`, `backend/app/api/admin_rag.py`, `backend/app/main.py`, `frontend/components/AdminRagControlPanel.tsx`, `frontend/components/AdminSideNav.tsx`, `frontend/components/adminTabMetadata.ts`, `frontend/app/admin/page.tsx` |

---

## ۲. جزئیات فنی تغییرات

### ۲.۱ دیتابیس و مایگریشن (`a9b0c1d2e3f4`)
- مایگریشن تک‌سرشاخه و برگشت‌پذیر **`backend/alembic/versions/a9b0c1d2e3f4_phase6_rag_chunks_and_benchmarks.py`** (بر پایهٔ `f5a6b7c8d9e0`):
  - ستون `books.source_type` (`VARCHAR(24)`, `NOT NULL`, `server_default='official'`) برای تفکیک کتاب درسی رسمی (`official`) از منبع کمک‌درسی (`supplement`).
  - جدول **`document_chunks`** با لینک به `books.id`، `book_pages.id` و خودارجاعی `parent_chunk_id → document_chunks.id` (`ON DELETE CASCADE`)، فیلدهای `chunk_level` (`parent`/`child`)، `chunk_type` (`section`/`text`/`formula`/`table`/`exercise`/`figure`)، `heading_path`، `content_markdown`، `normalized_text` (نرمال‌سازی فارسی/ارقام/نیم‌فاصله/اعراب)، `token_estimate`، `content_hash` (SHA-256)، `bbox_json` و `source_type`.
  - جدول **`rag_benchmark_cases`** برای نگهداری واقعی مجموعهٔ تست طلایی هر کتاب (`question`, `expected_page_indices_json`, `expected_printed_pages_json`, `expected_keywords_json`, `notes`, `is_active`, `created_by`).
- الگوی بدون drift رعایت شده و هیچ `UniqueConstraint` تکراری ساخته نشده است (`alembic check` روی جداول/ستون‌های فاز ۶: **صفر drift**).

### ۲.۲ چانک‌سازی ساختارمند Parent-Child (`rag_chunking_service.py`)
- هرگز داخل بلوک‌های **فرمول نمایشی** (`$$ ... $$` و `\[ ... \]`)، **جدول Markdown** (`| ... |` به‌همراه عنوان `جدول ...`) یا **تمرین/مثال/فعالیت/پرسش فارسی** (شامل زیربندهای `الف)`، `ب)`، `۱-`) نمی‌شکند.
- عناصر بصری `visual_elements` به چانک `figure` تبدیل می‌شوند.
- `rebuild_book_chunks` به‌صورت idempotent و با ۳ کوئری تجمعی (بدون N+1) مختصات `bbox_json` استخراج‌شده در فاز ۵ (`extracted_formulas`, `extracted_tables`, `extracted_charts`) را به چانک‌های فرزند متصل می‌کند.

### ۲.۳ Reranker اختیاری و وزن‌دهی رسمی vs کمک‌درسی (`rag_reranker_service.py` و `retrieval_service.py`)
- چهار حالت صریح (`RAG_RERANKER_MODE`):
  - `off`: حفظ ترتیب پایه با گزارش `rank_before`/`rank_after`/`rank_delta=0`.
  - `lexical_cross` *(پیش‌فرض، صفر وابستگی و قطعی)*: ترکیب BM25-like saturated TF-IDF محلی، پوشش کلیدواژه، تطابق دقیق عبارت/دوتایی (bigram)، پاداش نزدیکی واژه‌ها (proximity)، تطابق تیتر (`heading_path`)، تطابق نمادهای ریاضی/LaTeX، همخوانی نوع چانک با قصد پرسش (مثلاً «فرمول»←`formula`، «جدول»←`table`، «تمرین»←`exercise`، «شکل/نمودار»←`figure`) و ضرب `source_weight`.
  - `http`: اتصال به Cross-Encoder خارجی (`BAAI/bge-reranker-v2-m3` / TEI / Cohere-compatible) با بازگشت خودکار و شفاف (`fallback_used=true`) به `lexical_cross` در صورت نبود `RAG_RERANKER_URL` یا خطای شبکه.
  - `llm`: مسیریابی از طریق `ai_gateway` با کلید جدید **`rag_reranker`** (`ROUTABLE_FEATURE_KEYS`: `19 → 20`) و بازگشت خودکار به `lexical_cross` در صورت خطا.
- وزن‌دهی پیش‌فرض: `RAG_OFFICIAL_WEIGHT=1.0` در برابر `RAG_SUPPLEMENT_WEIGHT=0.72` (قابل تغییر در `.env` و در Query Playground).
- امضای `merge_hybrid_results` کاملاً سازگار با گذشته حفظ شده؛ هنگام وجود `source_type` یا وزن‌های صریح، `source_label_fa` («منبع رسمی درسی» / «منبع کمک‌درسی») و `source_weight` اعمال می‌شوند.
- در **پنل کاربری**: `tutor_service.py` فیلدهای `source_type` و `source_label_fa` را در خروجی `sources` و برچسب `[منبع کمک‌درسی]` را در `_source_label` و context LLM تزریق می‌کند؛ `frontend/lib/sourceSummary.ts` نشان شفاف «کمک‌درسی» را روی چیپ منبع دانش‌آموز نمایش می‌دهد (بدون تغییر در چیپ کتاب‌های رسمی).

### ۲.۴ APIهای جدید OpenAPI (`+8 / -0` — همگی محافظت‌شده با `require_admin`)
| متد | مسیر | توضیح | ثبت ممیزی |
| :--- | :--- | :--- | :---: |
| `GET` | `/api/v1/admin/rag/overview` | آمار واقعی پوشش چانک‌ها، تفکیک رسمی/کمک‌درسی، تنظیمات reranker و شمار تست‌های طلایی | — |
| `POST` | `/api/v1/admin/rag/books/{book_id}/chunks/rebuild` | ساخت/بازسازی idempotent چانک‌های Parent-Child و لینک `bbox` | `rag.chunks.rebuild` |
| `GET` | `/api/v1/admin/rag/books/{book_id}/chunks` | بازرسی چانک‌ها با فیلتر صفحه، سطح (`parent`/`child`) و نوع (`chunk_type`) | — |
| `POST` | `/api/v1/admin/rag/playground` | Query Playground عمومی روی هر کتاب/چندکتاب با ایزوله‌سازی سخت `book_id` و مقایسهٔ قبل/بعد Rerank | — |
| `GET` | `/api/v1/admin/rag/benchmarks` | فهرست موارد تست طلایی (`rag_benchmark_cases`) | — |
| `POST` | `/api/v1/admin/rag/benchmarks` | ثبت سؤال طلایی جدید + صفحه‌های PDF مورد انتظار | `rag.benchmark.create` |
| `DELETE` | `/api/v1/admin/rag/benchmarks/{case_id}` | حذف مورد تست طلایی | `rag.benchmark.delete` |
| `POST` | `/api/v1/admin/rag/benchmarks/run` | اجرای آزمون طلایی و محاسبهٔ واقعی `Precision@k`, `Recall@k`, `HitRate@k`, `MRR` و `delta` | — |

### ۲.۵ رابط کاربری ادمین (`AdminRagControlPanel.tsx` — `/admin?tab=rag`)
- تب ۲۰ام ادمین (`19 → 20`) با همگامی ۱:۱ در `AdminNavKey`، `ADMIN_TAB_KEYS`، `ADMIN_NAV_CATEGORIES` (زیر «پردازش دانش»)، `ADMIN_TAB_METADATA` و `app/admin/page.tsx`.
- شامل ۳ زیرتب واقعی:
  1. **Query Playground عمومی:** انتخاب چندکتاب هم‌زمان، تغییر حالت Reranker، `Top-K`، وزن رسمی/کمک‌درسی (`step="0.01"` برای پشتیبانی دقیق از `0.72`)، نمایش دو ستون قبل/بعد Rerank با نشان تغییر رتبه (`+1`/`-1`/`ثابت`)، برچسب رسمی/کمک‌درسی، `bbox` و آکاردئون بافت بخش والد.
  2. **چانک‌ها و نوع منبع کتاب‌ها:** جدول همهٔ کتاب‌ها، تغییر `source_type` (`PATCH /api/v1/admin/books/{id}` با sync خودکار چانک‌ها)، دکمهٔ ساخت/بازسازی چانک و بازرس فیلتردار چانک‌ها.
  3. **آزمون طلایی (`Precision@k` / `MRR`):** افزودن/حذف سؤال طلایی و اجرای زنده با جدول مقایسهٔ Baseline vs Reranked و `Delta`.

---

## ۳. مقایسهٔ شمارنده‌های مخزن (قبل ← بعد از فاز ۶)

| شاخص | پایه (پس از فاز ۵ / `cfc0d64`) | پس از فاز ۶ | تغییر |
| :--- | :---: | :---: | :---: |
| عملیات OpenAPI | `325` | **`333`** | **`+8 / -0`** |
| جداول ORM | `83` | **`85`** | **`+2`** (`document_chunks`, `rag_benchmark_cases`) |
| فایل‌های مایگریشن Alembic | `42` (`f5a6b7c8d9e0`) | **`43`** (`a9b0c1d2e3f4`) | **`+1`** (تک‌سرشاخه) |
| فایل‌های `backend/app/**/*.py` | `159` | **`164`** | **`+5`** |
| ماژول‌های `backend/app/services/*.py` | `79` | **`82`** | **`+3`** |
| ماژول‌های `backend/app/api/*.py` | `39` | **`40`** | **`+1`** |
| کلیدهای `ROUTABLE_FEATURE_KEYS` | `19` | **`20`** | **`+1`** (`rag_reranker`) |
| تب‌های پنل ادمین (`ADMIN_TAB_KEYS`) | `19` | **`20`** | **`+1`** (`rag`) |
| صفحات `frontend/app/**/page.tsx` | `43` | **`43`** | `0` |

---

## ۴. نتایج واقعی راستی‌آزمایی (Verification)

| بررسی | دستور | نتیجه |
| :--- | :--- | :---: |
| کامپایل پایتون | `python -m compileall -q app tests alembic/versions/a9b0c1d2e3f4_phase6_rag_chunks_and_benchmarks.py` | **PASS** (۰ خطا) |
| تک‌سرشاخه بودن Alembic | `alembic heads` | **`a9b0c1d2e3f4 (head)`** |
| بررسی drift اسکیمای فاز ۶ | `alembic upgrade head` + `alembic check` (SQLite) | **PASS** (صفر drift روی `document_chunks`, `rag_benchmark_cases`, `books.source_type`) |
| امنیت اندپوینت‌های ادمین | `pytest -k test_every_admin_operation_carries_require_admin -q` | **`1 passed`** |
| تست‌های جدید فاز ۶ | `pytest tests/test_phase6_rag_upgrade.py -q` | **`5 passed`** (شامل roundtrip مایگریشن، عدم نشت میان‌کتابی، وزن‌دهی و P@k/MRR) |
| کل مجموعه تست Backend | `backend/.venv/bin/pytest -q` | **`807 passed, 15 skipped, 11 warnings`** (`418.07s`) |
| OpenAPI diff | `diff` در برابر `/tmp/darsyar_routes_before_p6.txt` | **`325 → 333` (`+8 / -0`)** |
| ESLint کل Frontend | `npx eslint . --max-warnings=0` | **PASS** (۰ خطا، ۰ هشدار) |
| TypeScript | `npx tsc --noEmit` | **PASS** (۰ خطا) |
| Vitest کل Frontend | `npx vitest run` (+ اجرای مجدد `tests/AdminRagControlPanel.test.tsx` پس از اصلاح `step="0.01"`) | **`54/54` فایل، `314/314` تست سبز** |
| Production Build | `npm run build` (`Next.js 16.4.6` Turbopack) | **PASS (`43/43` صفحه)** |

### اشکالاتی که حین تست کشف و برطرف شدند
1. **عدم وجود برچسب `rag_reranker` در `GET /api/v1/admin/routes`:** تست فاز ۴ (`test_podcast_routes_and_admin_circuit_breaker_endpoints`) نبودِ `rag_reranker` در `FEATURE_KEY_LABELS` (`backend/app/api/admin_providers.py`) را آشکار کرد؛ برچسب فارسی «رتبه‌بندی مجدد RAG (Reranker)» اضافه شد و کل مجموعه `807/807` سبز شد.
2. **اعتبارسنجی HTML5 روی وزن پیش‌فرض `0.72`:** در `AdminRagControlPanel.tsx` ویژگی `step="0.05"` مانع ارسال فرم با مقدار پیش‌فرض `0.72` می‌شد؛ با تست `AdminRagControlPanel.test.tsx` کشف و به `step="0.01"` اصلاح شد.

---

## ۵. محدودیت‌های محیطی صادقانه (صراحت محیط)
- ۱۵ تست `skipped` در بک‌اند مربوط به نبود PostgreSQL/pgvector، Redis و PDF واقعی فیزیک ۳ در سندباکس محلی هستند (در CI روی PostgreSQL 16 + Redis 7 اجرا می‌شوند).
- حالت `http` ریرنکر برای اتصال به سرویس خارجی `BAAI/bge-reranker-v2-m3` آماده است و در نبود `RAG_RERANKER_URL` به‌صورت شفاف به `lexical_cross` fallback می‌کند.
- **گام بعدی نقشهٔ راه:** فاز ۷ — **دفترکل AI Credit، قیمت‌گذاری مدل‌ها و گزارش هزینه** (`T7.1`–`T7.4`).
