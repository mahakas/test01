# ممیزی ۲۰ سامانه آموزشی و هوش مصنوعی (`AI_SYSTEM_AUDIT.md`)

مطابق **دستور #۲ بند E**، هر ۲۰ سامانه آموزشی و هوش مصنوعی به‌صورت مستقل با ارجاع به فایل، سرویس، جدول و خط کد واقعی بررسی شده‌اند.

---

## ۱. جدول خلاصه وضعیت ۲۰ سامانه

| # | سامانه | فایل / سرویس کلیدی | جدول(های) اصلی | وضعیت |
|---|---|---|---|---|
| 1 | معلم خصوصی AI | `tutor_service.py` (۶۳۲L)، `intent_router.py` (۱۳۸L) | `chat_sessions`, `chat_messages` | **PARTIAL** |
| 2 | گفتگو و تاریخچه | `tutor.py` (۲۰ route)، `chat_stream.py` | ۵ جدول `chat_*` (dual-write نرمال‌سازی‌شده) | **IMPLEMENTED — NOT VERIFIED** |
| 3 | RAG و پایگاه داده برداری | `retrieval_service.py` (۱٬۲۴۶L) | `book_pages` + Qdrant یا pgvector | **PARTIAL** *(صفحه‌محور، بدون chunk/reranker)* |
| 4 | پردازش PDF | `ingestion_service.py`، `kb_ingestion_service.py`، `document_parser.py` | `kb_ingestion_jobs`, `book_pages` | **PARTIAL** *(بدون Office/ZIP/URL/ایزوله‌سازی)* |
| 5 | استخراج متن/تصویر/فرمول/جدول/نمودار | `ingestion_service.py` + `extract_source_figures` | `book_pages`, `source_figures` | **PARTIAL** *(بدون جدول/نمودار/bbox ساخت‌یافته)* |
| 6 | سامانه Embedding | `retrieval_service.py`، `config.py` | Qdrant / pgvector | **IMPLEMENTED — NOT VERIFIED** *(ناسازگاری `.env.example`)* |
| 7 | مدیریت منابع رسمی و کمک‌درسی | `admin_catalog_service.py` (۸۱۳L) | `books` (`source_type`), `catalog_textbooks` (`book_kind`) | **PARTIAL** *(تضاد auto-publish vs تأیید انسانی)* |
| 8 | ارجاع (Citation) و شماره صفحه | `grounding_guard.py` (۲۰۳L)، `chat_message_citations` | `chat_message_citations` | **PARTIAL** *(بدون quote match و bbox)* |
| 9 | Answer Verification | `grounding_guard.py` + `quiz_validator.py` (۳۱۵L) | `quiz_validation_logs` | **PARTIAL** *(فقط regex صفحه + آزمون؛ بدون Verifier کامل)* |
| 10 | مدیریت AI Providers | `ai_gateway.py` (۱٬۰۲۶L)، `ai_provider_service.py`، `core/crypto.py` | `ai_providers`, `feature_model_routes` | **IMPLEMENTED — NOT VERIFIED** |
| 11 | سامانه Fallback و Circuit Breaker | `ai_gateway.py` (`_call_provider_candidates`, `_fallback_eligible`) | `feature_model_routes` (`fallback_chain_json`) | **PARTIAL** *(Fallback دارد؛ **Circuit Breaker ندارد**)* |
| 12 | مدیریت ایجنت‌ها (Agents / Skills) | `skill_seed.py`، `skills.py`، `capability_service.py` | `skills`, `skill_versions`, `capabilities` | **PARTIAL** *(۱۲ مهارت دارد؛ ۸ ایجنت/Agent Studio ندارد)* |
| 13 | حافظه گفتگو و یادگیرنده | `learner_memory_service.py` | `learner_memories` | **IMPLEMENTED — NOT VERIFIED** |
| 14 | فلش‌کارت و تکرار فاصله‌دار | `sm2.py`، `flashcards.py` (۳۱ route) | ۵ جدول `flashcard_*` | **PARTIAL** *(SM-2 به‌جای **FSRS**)* |
| 15 | آزمون و ارزیابی | `exam_service.py`، `quiz_validator.py`، `mastery_service.py` | `exam_sessions`, `mastery_*` | **PARTIAL** *(فقط MCQ A–D + میانگین وزن‌دار به‌جای **BKT**)* |
| 16 | پادکست و صوت (TTS) | `podcast_service.py` (۱٬۲۸۸L)، `podcast_worker.py` | ۴ جدول `podcast_*`, `audio_cache` | **PARTIAL** *(نقص کلید روتینگ پادکست + وابستگی `ffmpeg`)* |
| 17 | AI Credit و هزینه واقعی | `quota_service.py`، `ai_gateway.py:55` | `users.tokens_remaining`, `user_quotas`, `token_usage_logs` | **NOT IMPLEMENTED** *(بدون دفترکل و قیمت واقعی مدل)* |
| 18 | کیف‌پول پیامک (SMS Wallet) | `sms_provider.py` *(فقط ارسال OTP)* | ندارد | **NOT IMPLEMENTED** |
| 19 | بسته‌های اشتراک | `plans.py`، `auth_billing_service.py`، `payment_provider.py` | `plans`, `billing_settings`, `payment_transactions` | **PARTIAL** *(۳ پلن به‌جای ۴ پلن Blueprint)* |
| 20 | کاتالوگ آموزشی ایران | `catalog_seed.py`، `catalog_data*.py` | ۷ جدول `catalog` + ۱۵ جدول `curriculum` | **PARTIAL** *(کد ملی `NULL`، بدون کتب تخصصی فنی/کاردانش)* |

---

## ۲. تحلیل فنی عمیق تک‌تک ۲۰ سامانه

### (۱) معلم خصوصی AI
- **`tutor_service.py` (۶۳۲ خط):** دارای ۳ حالت (`TutorMode = Literal["tutor", "problem_solver", "question_designer"]`) با دستورالعمل‌های فارسی سقراطی و مرحله‌به‌مرحله در `MODE_INSTRUCTIONS`.
- **`intent_router.py` (۱۳۸ خط):** مسیریابی خودکار بین ۳ حالت با کمک LLM و fallback مبتنی بر regex فارسی.
- **کمبودها در برابر Blueprint:** عدم تفکیک ۸ ایجنت تخصصی (از جمله Coach/Planner، Parent Advisor، Exam Grader تشریحی، Verifier)، نبود موتور حل ریاضی نمادین (**SymPy / Python Sandbox**)، نبود دکمه‌های سریع تغییر سبک توضیح در UI (`ساده‌تر/عمیق‌تر/مثال بیشتر/کوتاه‌تر`)، و نبود تشخیص بار شناختی (Cognitive Load).

### (۲) گفتگو و تاریخچه
- ۵ جدول نرمال‌سازی‌شده در `models/chat.py` (`chat_sessions`, `chat_messages`, `chat_message_parts`, `chat_message_citations`, `chat_message_attachments`) با قابلیت پین جلسه (مایگریشن `c4d5e6f7a8b9`، آخرین `HEAD`).
- جریان **SSE قابل بازیابی** (`services/chat_stream.py`) روی Redis (یا حافظه در dev). نکته: `frontend/lib/tutorStream.ts` cursor را پس از رفرش کامل صفحه در storage نگه نمی‌دارد.

### (۳) RAG و پایگاه داده برداری
- **`retrieval_service.py` (۱٬۲۴۶ خط):**
  - پشتیبانی دوگانه از **Qdrant** و **pgvector** + جستجوی واژگانی PostgreSQL (`websearch_to_tsquery` با fallback SQLite) و نرمال‌سازی متون فارسی.
  - ترکیب نتایج با **Reciprocal Rank Fusion (`merge_hybrid_results`, `rrf_k=60`)**.
- **شکاف‌های حیاتی RAG:**
  1. **واحد نمایه‌سازی صرفاً صفحه‌محور است (`(book_id, pdf_page_index)`)** — تعداد ارجاعات به `chunk` در `retrieval_service.py` **صفر** است! هیچ chunking زیرصفحه‌ای (Parent-Child / Semantic / Structure-aware) انجام نمی‌شود.
  2. **بدون Reranker** (نه Cross-Encoder مانند `bge-reranker-v2-m3` و نه LLM reranker).
  3. **بدون تفکیک رتبه‌بندی منبع رسمی و کمک‌درسی** در سطح کنترل ادمین (Query Playground عمومی وجود ندارد؛ فقط `staging/physics3/{search,ask}` بدون UI).
  4. **انحراف زیرساختی:** `docker-compose.yml` روی Qdrant + `postgres:16-alpine` است ولی CI روی `pgvector/pgvector:pg16`.

### (۴) پردازش PDF و فرمت‌های ورودی
- **`document_parser.py`:** فقط `.pdf`, `.md`, `.markdown`, `.json`, `.html`, `.htm` را پشتیبانی می‌کند.
- **غایب:** `.docx` (Word)، `.pptx` (PowerPoint)، `.xlsx` (Excel)، آپلود دسته‌ای ZIP/پوشه و دریافت از URL.
- **`kb_ingestion_service.py` + `scripts/ingestion_worker.py`:** صف پایدار در `kb_ingestion_jobs` با idempotency، cancel/retry و بازیابی stale heartbeat (`900s`).
- **امنیت پردازش:** `upload_guard.py` بررسی magic bytes دارد، اما **اسکن بدافزار (ClamAV)** ندارد و `scripts/pdf_supervisor_prototype.py` (ایزوله‌سازی فرآیند رمزگشایی PDF) هنوز فقط یک prototype است و در خط اصلی استفاده نمی‌شود.

### (۵) استخراج متن، تصویر، فرمول، جدول و نمودار
- **`ingestion_service.py`:** رندر صفحه با PyMuPDF در **۲۰۰ DPI** → ارسال PNG به Vision LLM (`EXTRACTION_SYSTEM_PROMPT`) با خروجی JSON شامل `printed_page_number`، `chapter_number`، `chapter_title`، `markdown_content` (متن + LaTeX) و `visual_elements: [{label, type, scientific_description}]`، با مکانیزم escalation به مدل قوی‌تر در صورت خطا.
- تصاویر تعبیه‌شده PDF نیز با `extract_source_figures` در `storage/books/{id}/figures/` ذخیره می‌شوند (`source_figures`).
- **کمبودها:** هیچ جدول دیتابیس و اسکیمای ساخت‌یافته جداگانه‌ای برای **جداول (`tables` با ردیف/ستون JSON)**، **نمودارها (`charts` با محورها و نقاط داده)**، **فرمول‌های نمایه‌شده** و **مختصات مکانی (`bounding boxes`)** وجود ندارد.

### (۶) سامانه Embedding
- پیش‌فرض اجباری در `core/config.py`: مدل محلی **`BAAI/bge-m3`** با بُعد **۱۰۲۴** (دارای endpoint سلامت `/api/v1/admin/providers/local-bge-readiness`).
- **خطای پیکربندی:** فایل `.env.example` در ریشه مقدار `EMBEDDING_DIMENSION=1536` را نشان می‌دهد که با ۱۰۲۴ در `config.py` در تضاد است!

### (۷) مدیریت منابع رسمی و کمک‌درسی
- جدول `books` دارای فیلد **`source_type`** (از جمله `supplement`) و `catalog_textbooks` دارای **`book_kind`**, **`audience`**, **`experimental`**, **`regional`** است.
- **تضاد سیاستی با Blueprint:** کد فعلی (`test_phase10_auto_publish.py` و `admin_catalog_service.py`) از **auto-publish** پیروی می‌کند (صفحات `done` فوراً کتاب را `ready` می‌کنند و فقط صفحات `needs_review`/`failed` خارج از RAG می‌مانند)، در حالی که سند مرجع برای فرمول/جدول/نمودار/تصویر **تأیید انسانی اجباری** پیش از انتشار در RAG رسمی می‌خواهد.

### (۸) ارجاع (Citation) و شماره صفحه
- `grounding_guard.py` آماده بودن کتاب، جلوگیری از نشت میان‌کتابی (cross-book)، وضعیت `PageStatus.done`، تطابق شماره صفحه چاپی، حذف تکراری و `validate_answer_citations_strict` (با پشتیبانی ارقام فارسی) را انجام می‌دهد.
- **کمبودها:** عدم راستی‌آزمایی **تطابق نقل‌قول دقیق در متن منبع (quote-in-source)** و نبود لینک به مختصات/پاراگراف دقیق روی تصویر صفحه.

### (۹) Answer Verification (راستی‌آزمایی پاسخ)
- **وضعیت فعلی در دو بخش:**
  1. **پاسخ معلم AI (`tutor_service.py:553-565`):** فراخوانی `validate_answer_citations_strict` و در حالت strict جایگزینی پاسخ با `STRICT_REFUSAL_DETAIL` *(برخلاف ادعای کهنه `docs/REDESIGN_STATUS_MATRIX.md` که گفته بود هرگز بلاک نمی‌کند)*.
  2. **سؤالات آزمون (`quiz_validator.py`، ۳۱۵ خط):** بررسی ساختاری + LaTeX + راستی‌آزمایی دومرحله‌ای با LLM + **۱ تلاش اصلاح (repair)** + حالت **fail-closed**.
- **کمبودها در برابر Blueprint (§6 و فاز ۸):** برای پاسخ‌های معلم AI هیچ‌یک از این لایه‌ها وجود ندارد: (الف) Verifier LLM مستقل برای تشخیص توهم/تناقض، (ب) تطابق نقل‌قول در منبع، (پ) بررسی نمادین ریاضی/یکا (**SymPy**)، (ت) بررسی تناسب سطح پایه، (ث) حلقه اصلاح خودکار پاسخ پیش از نمایش، و (ج) جدول `answer_verification_logs` و داشبورد ادمین.

### (۱۰) مدیریت AI Providers
- **نقطه قوت معماری:** `ai_gateway.py` (۱٬۰۲۶ خط) تنها مرز رسمی فراخوانی SDKهای مدل (Glass-box) است و هر فراخوانی را در `ai_audit_logs` ثبت می‌کند. کلیدها با **Fernet** رمزنگاری می‌شوند و API همیشه `api_key: null` برمی‌گرداند.
- ۱۷ کلید مسیریابی (`ROUTABLE_FEATURE_KEYS`) در `ai_provider_service.py` پشتیبانی می‌شوند.

### (۱۱) سامانه Fallback و Circuit Breaker
- **Fallback Chain:** در `ai_gateway.py` (`_call_provider_candidates` و `_fallback_eligible`) پیاده شده است؛ از `fallback_chain_json` (و `fallback_provider_id` قدیمی) به‌ترتیب عبور می‌کند و هر تلاش ناموفق را در `ai_audit_logs` ثبت می‌کند.
- **Circuit Breaker:** **وجود ندارد!** در صورت خرابی یا کندی طولانی ارائه‌دهنده اصلی، هر درخواست جدید دوباره ابتدا به پروایدر خراب می‌خورد و تاخیر/timeout را تحمل می‌کند.

### (۱۲) مدیریت ایجنت‌ها (Agents / Skills)
- ۱۵ قابلیت (`SEED_CAPABILITIES`) و ۱۲ مهارت (`SEED_SKILLS` در `skill_seed.py`) با نسخه‌بندی (`skill_versions`)، rollback و تست sandbox پیاده‌سازی شده است.
- اما **۸ ایجنت مستقل** سند مرجع (Supervisor/Router، Socratic Tutor، Problem Solver، Verifier، Exam Designer، Mastery/Memory Coach، Study Planner، Parent Advisor) همراه با **Agent Studio** و Tool Binding واقعی در دیتابیس/UI پیاده نشده‌اند.

### (۱۳) حافظه گفتگو و یادگیرنده
- **`learner_memory_service.py` + `learner_memories`:** معماری سه‌لایه تمیز دارد: **L1** (رد ۱۲ نوبت اخیر)، **L2** (حقایق استخراج‌شده توسط LLM درباره یادگیرنده)، **L3** (خلاصه تجمیعی / rollup).

### (۱۴) فلش‌کارت و تکرار فاصله‌دار
- بسیار غنی از نظر عملیات (۳۱ endpoint، ۵ جدول، خروجی CSV و Anki، گزارش کارت غلط)، اما الگوریتم آن **`SM-2`** (`services/sm2.py`) است نه **`FSRS`** مورد مطالبه سند مرجع.

### (۱۵) آزمون و ارزیابی + تسلط (Mastery)
- **`exam_service.py`:** **فقط چندگزینه‌ای ۴گزینه‌ای (MCQ A–D)**؛ خوشبختانه کلید پاسخ قبل از ثبت آزمون از payload دانش‌آموز حذف می‌شود (امنیت ضدتقلب خوب). انواع سؤال تشریحی، کوتاه‌پاسخ، جای‌خالی، تطبیقی، روبریک تصحیح AI و بانک سؤال ادمین وجود ندارد.
- **`mastery_service.py`:** از میانگین وزن‌دار قاعده‌محور (`آزمون ۰٫۵ + فلش‌کارت ۰٫۳ + حل ۰٫۲`) استفاده می‌کند، نه **BKT** (`Bayesian Knowledge Tracing`).

### (۱۶) پادکست و صوت (TTS)
- **`podcast_service.py` (۱٬۲۸۸ خط) + `podcast_worker.py`:** ۴ فرمت گفتگویی/آموزشی، تولید پایدار در پس‌زمینه، سرهم‌سازی با `ffmpeg`، کش صوت (`audio_cache`)، بازخورد و پرسش از قسمت.
- **نقص فنی کشف‌شده:** `audio_podcast_script` اصلاً در `ROUTABLE_FEATURE_KEYS` نیست و نه `audio_podcast_script` و نه `audio_podcast_tts` در رابط کاربری `AdminProvidersPanel.tsx` قابل پیکربندی نیستند.

### (۱۷) AI Credit و هزینه واقعی پروایدرها
- **وضعیت:** `NOT IMPLEMENTED` در برابر سند مرجع.
- **شواهد:** (۱) در `ai_gateway.py:55` قیمت مدل سخت‌کد شده است: `_PRICE_PER_MTOK = {"default": (2.50, 10.00)}` — هیچ جدول قیمت واقعی per-model وجود ندارد! (۲) موجودی کاربر در `users.tokens_remaining` به‌صورت عدد مستقیم overwrite می‌شود و **دفترکل تغییرناپذیر (`ai_credit_ledger`)** با جداسازی «کردیت کاربر» از «هزینه واقعی پروایدر» وجود ندارد.

### (۱۸) کیف‌پول پیامک (SMS Wallet)
- **وضعیت:** `NOT IMPLEMENTED`. تنها سرویس ارسال OTP (`services/sms_provider.py` برای `demo`/`kavenegar`/`sms_ir`/`webhook`) موجود است؛ بدون کیف‌پول، بدون دفترکل، بدون تعرفه پیامک و بدون کنترل مصرف/شارژ.

### (۱۹) بسته‌های اشتراک
- **`plans.py` + `payment_provider.py` (`DemoPaymentProvider`, `ZarinpalPaymentProvider`):** ۳ بسته `normal`, `pro`, `vip` + دوره آزمایشی ۷روزه با ۱۵٬۰۰۰ توکن (`trial`). با ۴ بسته سند مرجع (`Gift`, `Basic`, `Professional`, `Premium`) و شارژ ماهانه AI Credit + SMS هم‌تراز نیست.

### (۲۰) کاتالوگ آموزشی ایران (۱۴۰۵–۱۴۰۶)
- بررسی `docs/IRAN_EDUCATION_CATALOG_1405_1406.md` و مدل‌های `catalog.py`/`curriculum.py`:
  - **موجود:** ۱۲ پایه (۱–۹ بدون رشته؛ ۱۰–۱۲ با انتخاب رشته)، ۴ رشته نظری، ۴۴ رشته فنی‌وحرفه‌ای و ۷۴ رشته کاردانش در ۴ زمینه (`education_grounds`).
  - **شکاف‌های ثبت‌شده:** تمام ۴۴+۷۴ رشته مهارتی دارای وضعیت **`needs_verification`** هستند، تمام مقادیر **`national_code`** برابر **`NULL`** هستند، کتاب‌های تخصصی فنی‌وحرفه‌ای و کاردانش عمداً seed نشده‌اند، و فرم ادمین فیلد `source_url`/`official_url` ندارد.
