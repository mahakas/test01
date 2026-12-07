# نقشه راه و برنامه اجرای فازبندی‌شده (`IMPLEMENTATION_ROADMAP.md`)

این نقشه راه دقیقاً بر پایه **فازهای ۰ تا ۱۴ سند مرجع (`Darsyar_Master_Blueprint_FA.md` v1.0)** طراحی شده و ضمن **حفظ تمام سرمایه‌های ارزشمند مخزن فعلی** (از جمله `living_book`، `web_visualize`، `deep_solve`، `podcast` و کاتالوگ ۱۴۰۵–۱۴۰۶)، تمام شکاف‌های شناسایی‌شده در `GAP_ANALYSIS.md` را به تسک‌های اجرایی، قابل‌تست و کم‌ریسک می‌شکند.

> **وضعیت اجرا:** فازهای **۰ تا ۱۴ (پایانی)** در این شاخه **پیاده‌سازی و راستی‌آزمایی شده‌اند** (گزارش‌های `docs/audit/PHASE_*_REPORT.md`؛ نتایج واقعی تست‌ها در هر گزارش). انتشار رسمی منوط به تأیید کاربر است؛ ۳ موضوع سیاستی باز بخش ۱ همچنان به تصمیم کاربر نیاز دارند.

---

## ۱. تصمیم‌های سیاستی پیش‌نیاز (پیش از شروع فاز ۱)

1. **سیاست انتشار کتاب (`auto-publish` vs تأیید انسانی):** آیا کتاب‌ها پس از اینجست همچنان به‌صورت خودکار برای صفحات `done` منتشر شوند یا حالت «تأیید انسانی اجباری برای فرمول/جدول/نمودار/تصویر» (`flag` قابل‌پیکربندی روی کتاب/سیستم) فعال شود؟ *(پیشنهاد: پشتیبانی از هر دو سیاست با پیش‌فرض `require_qa_for_visuals=True` برای منابع رسمی.)*
2. **سیاست انتخاب رشته متوسطه دوم (۱۰–۱۲):** حفظ خودخدمتی (`self-service`) دانش‌آموز با ثبت تاریخچه/محدودیت دفعات تغییر، یا افزودن تأیید اختیاری ادمین/مدرسه؟
3. **مسیر پایه پنل کاربری (`/` vs `/app`):** افزودن لندینگ عمومی در `/` و انتقال/ریدایرکت پنل کاربری به `/app/*` (با حفظ ریدایرکت ۳۰۷/۳۰۸ برای لینک‌های قدیمی).

---

## ۲. برنامه تفصیلی فاز ۰ تا فاز ۱۴

### فاز ۰ — تثبیت فوری، رفع باگ‌های کشف‌شده و هم‌ترازی محیط (Quick Wins — ۱ تا ۲ هفته)
- **هدف:** بستن باگ‌های واقعی ممیزی، یکدست‌سازی محیط توسعه/CI و آماده‌سازی baseline تست سبز بدون تغییر معماری.
- **شرح کامل و تسک‌ها:**
  - `T0.1` رفع باگ `409` پیش‌نمایش کتاب برای `super_admin` و `moderator` (`dependencies.py:117`).
  - `T0.2` حذف شماره تلفن واقعی‌نما `"09134303348"` از `config.py:108` و جایگزینی با مقدار خالی/محیطی.
  - `T0.3` رفع `AdminGate.tsx:262` (محاسبه داینامیک `active` با `usePathname()` + افزودن لینک `/admin/roles`).
  - `T0.4` رفع `fetch` بی‌توکن در `AdminEducationIndex.tsx:18` (انتقال به داخل `AdminGate` با `authHeaders`).
  - `T0.5` اصلاح `AdminCapabilitiesPanel.tsx` و حذف متن کهنه «تا فاز ۳ غیرفعال است» (`capability_service.py:64`) + نمایش `allowed_roles`/`allowed_plans`/POST/DELETE.
  - `T0.6` افزودن دکمه `POST /api/v1/admin/auth/revoke-legacy-sessions` در بخش امنیت پنل ادمین.
  - `T0.7` اصلاح `.env.example` (`EMBEDDING_DIMENSION=1024`)، یکدست‌سازی `docker-compose.yml` با تصویر `pgvector/pgvector:pg16` (در کنار profile اختیاری Qdrant)، حذف lockfile اضافه فرانت‌اند (انتخاب یکتای `npm`) و به‌روزرسانی `REDESIGN_STATUS_MATRIX.md` و `.kilocode/rules/architecture.md`.
- **تغییرات:** BE (جزئی) · FE (جزئی) · DB (**بدون مایگریشن**).
- **وابستگی‌ها:** تأیید نصب وابستگی‌های تست محلی.
- **ریسک‌ها:** بسیار کم (اصلاحات موضعی).
- **تست‌های لازم:** اجرای کامل ۷۳۹ تست `pytest` + ۲۶۸ تست `vitest` + تست‌های رگرسیون `super_admin`/`moderator` و `AdminGate`.
- **معیار پذیرش (DoD):** CI سبز، ۰ خطای `409` روی پیش‌نمایش ادمین، ۰ درخواست `401` خاموش در `/admin/education`.

---

### فاز ۱ — بازآرایی RBAC پویا، امنیت نشست و تکه‌بندی فایل‌های غول‌پیکر
- **هدف:** آماده کردن هسته امنیتی و کدبیس برای نقش‌های معلم/والد و کاهش ریسک نگهداری.
- **شرح کامل:**
  - `T1.1` تبدیل ماتریس نقش/مجوز سخت‌کد به جداول DB (`roles`, `permissions`, `role_permissions`) با cache کوتاه و seed پیش‌فرض؛ قابل‌ویرایش کردن `/admin/roles` برای `super_admin`.
  - `T1.2` باز کردن مسیر پایه نقش `guardian` (رفع قفل کامل `403` در `dependencies.py:96` و هدایت به پنل والد).
  - `T1.3` شکستن `backend/app/api/admin.py` (۴٬۲۶۰L) به زیرروترهای دامنه‌ای (`admin_overview`, `admin_books`, `admin_billing`, `admin_providers`, `admin_security`, `admin_feedback`) با حفظ ۱۰۰٪ مسیرهای `/api/v1/admin/*`.
  - `T1.4` شکستن `frontend/app/admin/page.tsx` (۳٬۵۵۵L) و `StudentApp.tsx` (۳٬۳۳۶L) به ماژول‌های مجزا بدون تغییر رفتار کاربر.
  - `T1.5` پاک‌سازی Soft Referenceهای DB (افزودن FK ایمن یا سیاست `ON DELETE SET NULL` با backfill بررسی‌شده روی `chat_sessions`, `exam_sessions`, `users.plan_code`).
- **تغییرات:** BE (روترها + `rbac.py`) · FE (`/admin/roles` + refactor) · DB (مایگریشن RBAC + FKهای ایمن).
- **وابستگی‌ها:** فاز ۰.
- **ریسک‌ها:** شکستن endpointهای قدیمی یا خطای FK روی داده‌های یتیم موجود (نیاز به اسکریپت dry-run پیش از مایگریشن).
- **تست‌های لازم:** تست قرارداد کل ۲۹۶ route + ماتریس دسترسی تمام نقش‌ها + `alembic upgrade/downgrade`.
- **معیار پذیرش:** هیچ فایل روتر/صفحه اصلی بالای ۸۰۰–۱۰۰۰ خط نباشد؛ تمامی مسیرها backward-compatible باشند.

---

### فاز ۲ — جداسازی مسیر `/app`، لندینگ عمومی و یکپارچه‌سازی S3/MinIO
- **هدف:** هم‌راستایی کامل معماری دوپنلی با سند مرجع و آماده کردن ذخیره‌سازی فایل برای مقیاس افقی.
- **شرح کامل:**
  - `T2.1` ایجاد لندینگ عمومی در `/` و انتقال workspace کاربری به `/app/*` با ریدایرکت شفاف مسیرهای قبلی (`/flashcards` ← `/app/flashcards` و غیره).
  - `T2.2` ساخت لایه `StorageBackend` (`LocalStorage` برای dev + `S3Storage` سازگار با MinIO/Arvan/AWS برای prod) جهت PDF کتاب‌ها، `source_figures`، `user_files` و فایل‌های صوتی `podcast`/`audio_cache`.
  - `T2.3` افزودن اسکن اختیاری/تولیدی بدافزار (ClamAV daemon) در `upload_guard.py`.
- **تغییرات:** BE (`services/storage_backend.py`, `upload_guard.py`) · FE (ساختار مسیر `/app/*` + `next.config.ts`) · DB (ستون `storage_key`/`bucket` اختیاری).
- **وابستگی‌ها:** تصمیم سیاستی #۳ و فاز ۱.
- **ریسک‌ها:** شکستن لینک‌های ذخیره‌شده یا مسیر تصاویر شکل‌ها (نیاز به ریدایرکت و signed URL).
- **تست‌های لازم:** تست آپلود/دانلود/حذف روی هر دو backend، تست EICAR برای ClamAV، تست ریدایرکت مسیرها.
- **معیار پذیرش:** اجرای دو instance بک‌اند هم‌زمان بدون دیسک مشترک با دسترسی سالم به فایل‌ها و صوت‌ها.

---

### فاز ۳ — سیستم داشبورد ویجتی (۱۱ ویجت دانش‌آموز + Widget Manager ادمین)
- **هدف:** پیاده‌سازی کامل داشبورد ۳ستونه ماژولار (`dashboard.png`) با رجیستری سمت سرور.
- **شرح کامل:**
  - `T3.1` ایجاد جداول `widget_definitions`، `role_default_widget_configs` و `user_dashboard_layouts`.
  - `T3.2` پیاده‌سازی APIهای خواندن/ذخیره چیدمان، فعال/غیرفعال‌سازی و API داده تجمیعی سریع (برای جلوگیری از ۱۱ درخواست آبشاری کند).
  - `T3.3` ساخت تمام **۱۱ ویجت دانش‌آموز** (هویت تحصیلی، ادامه مطالعه، برنامه امروز، کتاب‌های من، تسلط، فلش‌کارت موعددار، آزمون‌ها، بانک اشتباهات، ذخیره‌شده‌ها/دفترچه، موجودی AI Credit، پیشنهاد هوشمند معلم AI/پادکست/استریک).
  - `T3.4` ساخت صفحه **`Widget Manager`** در `/admin` برای کنترل فعال‌بودن، ترتیب پیش‌فرض، دسترسی بر اساس نقش و بسته اشتراک.
- **تغییرات:** BE (`api/widgets.py`, `services/widget_service.py`) · FE (`StudentHomeDashboard.tsx`, `components/widgets/*`, `AdminWidgetsPanel.tsx`) · DB (۳ جدول جدید).
- **وابستگی‌ها:** فاز ۱ (و فاز ۷/۱۱ برای ویجت دقیق AI Credit).
- **ریسک‌ها:** کندی بارگذاری صفحه اول (راهکار: تجمیع کوئری + cache کوتاه + skeleton per-widget).
- **تست‌های لازم:** تست نمایش نقش‌محور، ذخیره/بازنشانی چیدمان، حالت‌های Loading/Empty/Error هر ۱۱ ویجت، تست موبایل ۳۶۰px.
- **معیار پذیرش:** ادمین بتواند هر ویجت را خاموش/جابه‍جا کند و تغییر فوراً در داشبورد دانش‌آموز منعکس شود.

---

### فاز ۴ — ارتقای AI Gateway (Circuit Breaker + روتینگ پادکست) و Agent Studio (۸ ایجنت)
- **هدف:** پایداری بالا در برابر خرابی پروایدرها و گذار از ۱۲ مهارت خطی به ۸ ایجنت قابل‌مدیریت (با الگوگیری از `OpenTutor` و `DeepTutor`).
- **شرح کامل:**
  - `T4.1` افزودن **Circuit Breaker** (`closed`/`open`/`half_open` روی Redis با آستانه خطا و cooldown) درون `ai_gateway.py` (الهام از `OpenTutor/apps/api/services/llm/circuit_breaker.py`).
  - `T4.2` افزودن `audio_podcast_script` و `audio_podcast_tts` به `ROUTABLE_FEATURE_KEYS` و `AdminProvidersPanel.tsx`.
  - `T4.3` تعریف جداول `agent_definitions`, `agent_tool_bindings`, `agent_execution_traces` و پیاده‌سازی **۸ ایجنت Blueprint** (Supervisor/Router، Socratic Tutor، Problem Solver، Verifier، Exam Designer، Mastery/Memory Coach، Study Planner، Parent Advisor) روی بستر `skills` و `ai_gateway` فعلی.
  - `T4.4` ساخت رابط **Agent Studio** در `/admin` (ویرایش پرامپت، نسخه، ابزارهای مجاز، مدل/fallback، بودجه توکن، تست Sandbox و نمایش Trace).
- **تغییرات:** BE (`ai_gateway.py`, `ai_provider_service.py`, `services/agent_runtime.py`, `api/admin_agents.py`) · FE (`AdminProvidersPanel.tsx`, `AdminAgentStudioPanel.tsx`) · DB (۳ جدول جدید).
- **وابستگی‌ها:** فاز ۱.
- **ریسک‌ها:** حلقه بی‌نهایت بین ایجنت‌ها یا رشد هزینه توکن (راهکار: `max_steps` و سقف توکن سخت در هر turn).
- **تست‌های لازم:** تست قطع شبیه‌سازی‌شده پروایدر اول (تأیید پرش فوری بدون timeout تکراری)، تست محدودیت ابزار و trace.
- **معیار پذیرش:** در زمان باز بودن مدار (open)، نرخ خطا/تاخیر failover < ۲۰۰ms؛ هر ۸ ایجنت از پنل قابل تست باشند.

---

### فاز ۵ — خط لوله پیشرفته اینجست چندرسانه‌ای و صف QA انسانی
- **هدف:** پوشش فرمت‌های چندگانه، استخراج ساخت‌یافته جداول/فرمول‌ها/نمودارها و حل تضاد سیاستی انتشار.
- **شرح کامل:**
  - `T5.1` اتصال و تولیدی‌کردن `pdf_supervisor_prototype.py` (الهام از `DeepTutor/runtime/isolated_worker.py`) برای رمزگشایی ایزوله PDF با محدودیت RAM/CPU/Timeout.
  - `T5.2` توسعه `document_parser.py` برای `.docx` (`python-docx`)، `.pptx` (`python-pptx`)، `.xlsx` (`openpyxl`)، آپلود دسته‌ای ZIP (با محافظ zip-bomb) و دریافت امن URL (الهام از `lynote-ai/ai-tutor/server/app/parse.py`).
  - `T5.3` استخراج ساخت‌یافته و ذخیره در جداول `extracted_formulas`, `extracted_tables` (JSON ردیف/ستون), `extracted_charts` (محور/داده) همراه با `bounding boxes` روی تصویر صفحه.
  - `T5.4` افزودن صف **QA انسانی** (`ingestion_review_decisions`) و تنظیم سیاست انتشار دوحالته (خودکار یا نیازمند تأیید برای عناصر بصری/ریاضی).
- **تغییرات:** BE (`ingestion_service.py`, `document_parser.py`, `kb.py`, `scripts/ingestion_worker.py`) · FE (`AdminKbPanel.tsx` + صف مرور دوتکه تصویر/JSON) · DB (۴ جدول جدید).
- **وابستگی‌ها:** فاز ۲ (S3) و تصمیم سیاستی #۱.
- **ریسک‌ها:** هزینه بالای Vision LLM روی کتاب‌های طولانی (راهکار: cache hash صفحه + escalation فقط برای صفحات پیچیده).
- **تست‌های لازم:** تست با PDF خراب/فشرده، فایل‌های Office فارسی راست‌به‌چپ، تست zip-bomb و SSRF روی URL.
- **معیار پذیرش:** استخراج بدون کرش پروسه API، ثبت دقیق فرمول/جدول/شکل و جلوگیری از ورود صفحات تأییدنشده در حالت strict.

---

### فاز ۶ — ارتقای RAG (Chunking زیرصفحه‌ای + Reranker + مرکز کنترل RAG)
- **هدف:** جهش دقت بازیابی به‌ویژه در صفحات شلوغ علمی، ریاضی و جدول‌دار.
- **شرح کامل:**
  - `T6.1` ایجاد جدول `document_chunks` با الگوی **Parent-Child / Structure-aware Chunking** (حفظ یکپارچگی فرمول‌ها، جداول و تمرین‌ها، لینک به `book_page_id` و `bbox`).
  - `T6.2` افزودن لایه اختیاری **Reranker** (مانند Cross-Encoder چندزبانه `bge-reranker-v2-m3` یا LLM reranker قابل‌مسیریابی) پس از RRF هیبریدی در `retrieval_service.py`.
  - `T6.3` تفکیک وزن/اولویت منبع رسمی در برابر منبع کمک‌درسی (`source_type=supplement`) و نمایش صریح برچسب منبع در استناد.
  - `T6.4` ساخت **RAG Control Center** در `/admin` شامل Query Playground عمومی برای **همه کتاب‌ها** (حذف وابستگی به `staging/physics3` سخت‌کد)، مقایسه قبل/بعد rerank و مجموعه تست طلایی (golden benchmark).
- **تغییرات:** BE (`retrieval_service.py`, `kb.py`) · FE (`AdminRagControlPanel.tsx`) · DB (`document_chunks` + ایندکس برداری/متنی).
- **وابستگی‌ها:** فاز ۵.
- **ریسک‌ها:** نیاز به reindex کامل کتاب‌های موجود (راهکار: اجرای blue/green یا backfill صف‌بندی‌شده بدون downtime).
- **تست‌های لازم:** مقایسه Precision@k و MRR روی مجموعه سؤال فارسی رسمی، تست جلوگیری از نشت میان‌کتابی.
- **معیار پذیرش:** امکان تست و دیباگ زنده retrieval روی هر کتاب از پنل ادمین + بهبود معنادار معیار benchmark.

---

### فاز ۷ — نظام مالی دوگانه: دفترکل AI Credit و جدول هزینه واقعی پروایدرها
- **هدف:** جایگزینی قیمت سخت‌کد `$2.50/$10.00` و `users.tokens_remaining` قابل‌تغییر با حسابداری شفاف و قابل ممیزی.
- **شرح کامل:**
  - `T7.1` ایجاد جداول `model_pricing_catalog` (قیمت واقعی ورودی/خروجی/صوت/تصویر هر مدل به USD و نرخ ارز)، `credit_conversion_rules`، `ai_credit_wallets` و **`ai_credit_ledger` (append-only با `idempotency_key`)**.
  - `T7.2` حذف `_PRICE_PER_MTOK = {"default": (2.50, 10.00)}` در `ai_gateway.py:55` و محاسبه دقیق هزینه واقعی در هر رکورد `ai_audit_logs` و کسر اتمیک رزرو/تسویه (reserve → settle/refund) از دفترکل AI Credit.
  - `T7.3` مهاجرت داده‌های موجود `users.tokens_remaining` به تراکنش افتتاحیه (`opening_balance`) در `ai_credit_ledger`.
  - `T7.4` افزودن کنسول مالی AI Credit و گزارش سود/زیان واقعی (درآمد تومان vs هزینه واقعی پروایدر) در `/admin` و صورتحساب شفاف در `/app/account/billing`.
- **تغییرات:** BE (`services/credit_ledger_service.py`, `ai_gateway.py`, `quota_service.py`, `admin_user_service.py`) · FE (`AdminCreditsPanel.tsx`, `/app/account/billing`, `/app/account/usage`) · DB (۴ جدول).
- **وابستگی‌ها:** فاز ۱.
- **ریسک‌ها:** race condition در کسر هم‌زمان (راهکار: `SELECT ... FOR UPDATE` یا atomic ledger constraint + idempotency key).
- **تست‌های لازم:** تست هم‌زمانی (۱۰ درخواست موازی با موجودی محدود)، تست بازگشت وجه هنگام خطای پروایدر، تست عدم امکان ویرایش/حذف ردیف‌های دفترکل.
- **معیار پذیرش:** مجموع ردیف‌های `ai_credit_ledger` برای هر کاربر همیشه برابر موجودی کیف‌پول باشد؛ ۰ قیمت سخت‌کد باقی بماند.

---

### فاز ۸ — سامانه جامع Answer Verification (راستی‌آزمایی چندمرحله‌ای پاسخ)
- **هدف:** تحقق استاندارد ضدتوهم سند مرجع برای پاسخ‌های معلم AI (با الگوگیری از `lynote-ai/ai-tutor` و توسعه `quiz_validator.py`).
- **شرح کامل:**
  - `T8.1` پیاده‌سازی پایپ‌لاین ۵لایه در `services/answer_verifier.py`:
    1. بررسی استناد صفحه چاپی (`grounding_guard.py` فعلی).
    2. **تطابق نقل‌قول در متن منبع (`quote-in-source`)** با نرمال‌سازی دقیق فارسی (نیم‌فاصله، ی/ک، اعراب، ارقام فارسی/انگلیسی).
    3. **راستی‌آزمایی ریاضی/فیزیک نمادین با `SymPy`** (با timeout و بدون `eval` ناامن!).
    4. **Verifier LLM مستقل** (تشخیص تناقض با کتاب درسی و تناسب با پایه تحصیلی).
    5. **حلقه اصلاح خودکار (۱ retry repair)** یا رد شفاف (`fail-closed`).
  - `T8.2` ذخیره کامل نتایج در جدول `answer_verification_logs` و اتصال به `answer_feedback`.
  - `T8.3` ساخت **Answer Verification Center** در `/admin` (تنظیم آستانه سخت‌گیری به تفکیک درس/پایه، نمودار نرخ pass/repair/refuse، صف بررسی انسانی).
- **تغییرات:** BE (`services/answer_verifier.py`, `services/math_verifier.py`, `tutor_service.py`) · FE (نشان اطمینان/استناد روی پیام معلم + `AdminVerificationPanel.tsx`) · DB (`answer_verification_logs`).
- **وابستگی‌ها:** فاز ۴ و فاز ۶.
- **ریسک‌ها:** افزایش latency چت (راهکار: اجرای موازی لایه‌های سبک + streaming محافظت‌شده یا تنظیم سطح verification بر اساس درس).
- **تست‌های لازم:** مجموعه تست عمدی توهم/محاسبه غلط ریاضی/شماره صفحه جعلی/فراتر از پایه.
- **معیار پذیرش:** شناسایی و رد/اصلاح > ۹۵٪ خطاهای ساختگی ریاضی و استناد جعلی در مجموعه تست طلایی.

---

### فاز ۹ — ارتقای علوم یادگیری: FSRS، BKT و آزمون جامع تشریحی
- **هدف:** ارتقای موتورهای آموزشی با الگوریتم‌های استاندارد (با الگوگیری از `OpenTutor` و `OATutor`).
- **شرح کامل:**
  - `T9.1` پیاده‌سازی **FSRS** در `services/fsrs.py` (در کنار `sm2.py` با feature flag و مهاجرت نرم داده‌های `flashcard_reviews`).
  - `T9.2` پیاده‌سازی **BKT** (`services/bkt.py`, جدول `bkt_skill_states`) در حالت shadow-mode و سپس ترکیب/جایگزینی با میانگین وزن‌دار فعلی در `mastery_service.py`.
  - `T9.3` توسعه `exam_service.py` و `ExamRunner` برای پشتیبانی از سؤالات **تشریحی، کوتاه‌پاسخ، جای‌خالی و تطبیقی** همراه با روبریک تصحیح AI (الهام از PR #115 `free-response-grading-guard` در `OpenTutor`) + صفحه مستقل `/app/exams`.
  - `T9.4` ساخت **پنل ادمین آزمون‌ها و بانک سؤال** (`question_bank_items`, `exam_rubrics`).
  - `T9.5` افزودن دکمه‌های اقدام سریع روی `MessageActions.tsx` (`ساده‌تر`, `عمیق‌تر`, `مثال بیشتر`, `کوتاه‌تر`, `تبدیل به فلش‌کارت`, `ذخیره در دفترچه`, `تولید مجدد`) و بومی‌سازی مهارت‌های پداگوژی (`BloomTutor`: فاینمن، بلوم، اوکام).
- **تغییرات:** BE (`fsrs.py`, `bkt.py`, `exam_service.py`, `api/admin_exams.py`) · FE (`FlashcardsWorkspace`, `Mastery`, `/app/exams`, `MessageActions`, `AdminExamsPanel`) · DB (ستون‌های FSRS + `bkt_skill_states` + `question_bank_items` + `exam_rubrics`).
- **وابستگی‌ها:** فاز ۴ و فاز ۸.
- **ریسک‌ها:** برهم‌خوردن برنامه مرور کاربران قدیمی هنگام سوئیچ از SM-2 به FSRS (راهکار: تخمین اولیه `stability`/`difficulty` از `interval`/`ease_factor`).
- **تست‌های لازم:** property-based tests (تأیید یکنوایی FSRS و محدوده `[0,1]` در BKT)، تست ضدتقلب کلید آزمون و تست prompt-injection روی پاسخ تشریحی.
- **معیار پذیرش:** تمام ۴ نوع سؤال جدید تولید، ثبت و تصحیح شوند؛ FSRS و BKT روی داده واقعی بدون شکست اجرا شوند.

---

### فاز ۱۰ — پنل معلم، پنل والد، برنامه‌ریز مطالعه، تخته سفید و مرکز اعلان‌ها
- **هدف:** تکمیل وعده «سه نقش کاربری واقعی» و ابزارهای کلیدی تجربه مطالعه (`teacher-ai.png`).
- **شرح کامل:**
  - `T10.1` **پنل معلم (`/app/teacher/*`):** مدیریت کلاس‌ها (`classrooms`, `classroom_members` با کد عضویت)، تکالیف و تصحیح (`assignments`, `assignment_submissions`)، آزمون کلاسی و کارنامه جمعی + ماژول نظارت در `/admin`.
  - `T10.2` **پنل والد/ولی (`/app/parent/*`):** اتصال امن والد به فرزند (`parent_student_links` با تأیید دوطرفه)، گزارش هفتگی پیشرفت و نقاط ضعف، تنظیم سقف مصرف AI Credit و مشاهده هشدارها.
  - `T10.3` **برنامه‌ریز مطالعه (`/app/planner`):** تولید و پیگیری برنامه هفتگی (`study_plans`, `study_plan_tasks`) متصل به ویجت «برنامه امروز» و تاریخ امتحانات.
  - `T10.4` **تخته سفید تعاملی (Whiteboard):** نمای split-screen در `/app/study/[bookId]` با امکان رسم/ارسال تصویر به `vision_solver` + ذخیره `tutorStream` cursor در `sessionStorage`.
  - `T10.5` **مرکز اعلان‌ها (Notification Inbox + Delivery):** جداول `notifications` و `notification_deliveries`، زنگوله اعلان در هدر، و اتصال واقعی ترجیحات `/app/account/settings/notifications` به ارسال پیامک/ایمیل/داخل‌برنامه‌ای.
- **تغییرات:** BE (روترهای `teacher.py`, `parent.py`, `planner.py`, `notifications.py`) · FE (صفحات و منوهای نقش‌محور) · DB (~۱۲ جدول جدید).
- **وابستگی‌ها:** فاز ۱ (RBAC)، فاز ۳ (ویجت‌ها)، فاز ۷ (سقف مصرف)، فاز ۹ (BKT/آزمون).
- **ریسک‌ها:** نشت اطلاعات یک دانش‌آموز به والد یا معلم غیرمجاز (نیاز به تست‌های سخت‌گیرانه IDOR).
- **تست‌های لازم:** تست IDOR کامل بین کلاس‌ها و خانواده‌ها، تست ریسپانسیو موبایل برای والدین، تست قطع ارسال اعلان هنگام خاموش بودن ترجیح.
- **معیار پذیرش:** ورود واقعی هر ۳ نقش (`student`, `teacher`, `guardian`) بدون خطای ۴۰۳ و با داده‌های ایزوله.

---

### فاز ۱۱ — بسته‌های ۴گانه اشتراک و کیف‌پول پیامک مستقل (SMS Wallet)
- **هدف:** هم‌ترازسازی کامل مدل تجاری با Blueprint.
- **شرح کامل:**
  - `T11.1` بازنگری/افزودن ۴ بسته رسمی (`Gift`, `Basic`, `Professional`, `Premium`) با نگهداری نگاشت ایمن برای مشترکین قدیمی (`normal`/`pro`/`vip`)؛ اتصال هر بسته به شارژ ماهانه AI Credit، سهمیه پیامک و دسترسی قابلیت‌ها.
  - `T11.2` ساخت **کیف‌پول پیامک مستقل (`sms_wallets`, `sms_ledger`, `sms_delivery_logs`, `sms_tariff_rules`)**، اتصال `sms_provider.py` به کسر اتمیک و هشدار کمبود موجودی، و افزودن صفحه مدیریت در `/admin`.
- **تغییرات:** BE (`services/sms_wallet_service.py`, `sms_provider.py`, `plans.py`, `api/admin_sms.py`) · FE (`AdminSmsWalletPanel.tsx`, به‌روزرسانی `billing`) · DB (۴ جدول + seed پلن‌ها).
- **وابستگی‌ها:** فاز ۷.
- **ریسک‌ها:** اختلال در ورود OTP در صورت اتمام موجودی کیف‌پول سامانه (راهکار: تفکیک بودجه حیاتی OTP از پیامک‌های تبلیغاتی/گزارشی + هشدار زودهنگام).
- **تست‌های لازم:** تست پرداخت Zarinpal (sandbox/mock)، تست idempotency وریفای پرداخت، تست کسر/بازگشت پیامک ناموفق.
- **معیار پذیرش:** ثبت ۱۰۰٪ پیامک‌های ارسالی با هزینه و وضعیت تحویل؛ مهاجرت بدون خطای پلن‌های قبلی.

---

### فاز ۱۲ — مدرسه والدین (Parent School)
- **هدف:** راه‌اندازی سامانه آموزش و توانمندسازی والدین در پنل کاربری و CMS آن در پنل مدیریت.
- **شرح کامل:**
  - `T12.1` ایجاد جداول `parent_school_courses`, `parent_school_lessons`, `parent_school_progress`.
  - `T12.2` ساخت CMS مدیریت دوره‌ها/درس‌ها (متن، ویدئو/صوت، فایل، چک‌لیست، آزمون کوتاه، گروه سنی/پایه فرزند) در `/admin/parent-school`.
  - `T12.3` ساخت تجربه یادگیری برای والد در `/app/parent/school` به همراه دستیار `Parent Advisor` (از فاز ۴).
- **تغییرات:** BE (`api/parent_school.py`, `api/admin_parent_school.py`) · FE (`/app/parent/school/*`, `/admin/parent-school/*`) · DB (۳ جدول).
- **وابستگی‌ها:** فاز ۱۰ و فاز ۴.
- **ریسک‌ها:** تولید محتوای باکیفیت و مناسب سن کودک (نیاز به گارد ایمنی روانشناختی/تربیتی روی `Parent Advisor`).
- **تست‌های لازم:** تست CRUD، پیشرفت مطالعه، کنترل دسترسی بر اساس بسته/نقش.
- **معیار پذیرش:** انتشار یک دوره نمونه از ادمین و تکمیل آن توسط حساب والد با ثبت پیشرفت واقعی.

---

### فاز ۱۳ — تکمیل و راستی‌آزمایی کاتالوگ آموزشی ایران (۱۴۰۵–۱۴۰۶)
- **هدف:** رفع تمام علامت‌های `needs_verification` و تکمیل پوشش فنی‌وحرفه‌ای و کاردانش.
- **شرح کامل:**
  - `T13.1` افزودن فیلد `official_url`/`source_url` (لینک رسمی `chap.sch.ir` و مصوبات) در `AdminCatalogManager.tsx` و API کاتالوگ.
  - `T13.2` تکمیل `national_code` رسمی برای تمام کتاب‌های پایه ۱ تا ۱۲ (حذف مقادیر `NULL`).
  - `T13.3` راستی‌آزمایی رسمی ۴۴ رشته فنی‌وحرفه‌ای و ۷۴ رشته کاردانش و ورود کاتالوگ کتاب‌های تخصصی آن‌ها از طریق پایپ‌لاین `catalog/import` همراه با گزارش `catalog_import_runs`.
- **تغییرات:** BE (`admin_catalog_service.py`, `catalog_data*.py`) · FE (`AdminCatalogManager.tsx`) · DB (به‌روزرسانی داده از طریق import/seed).
- **وابستگی‌ها:** منابع رسمی آموزش‌وپرورش ۱۴۰۵–۱۴۰۶ (تأمین داده توسط تیم محتوا).
- **ریسک‌ها:** تغییر کد یا عنوان کتاب توسط سازمان پژوهش در ابتدای سال تحصیلی (راهکار: نسخه‌بندی بر اساس `academic_years`).
- **تست‌های لازم:** تست یکتایی `national_code` در هر سال تحصیلی، تست پوشش تمام پایه‌ها و شاخه‌ها.
- **معیار پذیرش:** نرخ `needs_verification` برابر ۰٪ برای رشته‌های فعال و نمایش صحیح تمام کتب تخصصی در انتخاب‌گر دانش‌آموز.

---

### فاز ۱۴ — داشبورد ERP ادمین، تست بار، سخت‌سازی تولید و آمادگی انتشار
- **هدف:** رساندن داشبورد ادمین به تراز `panel-admin.png` و تضمین پایداری/امنیت پیش از لانچ عمومی.
- **شرح کامل:**
  - `T14.1` افزودن فیلترهای بازه زمانی، نقش، پایه، شاخه، پروایدر و قابلیت به `GET /api/v1/admin/overview` و `AdminOverviewPanel.tsx` + خروجی CSV/PDF گزارش‌های مالی و آموزشی.
  - `T14.2` تست بار (Locust/k6) برای SSE هم‌زمان، بازیابی RAG و صف اینجست/پادکست.
  - `T14.3` ممیزی امنیتی (OWASP ASVS / تست نفوذ IDOR، XSS، CSRF، SSRF، Prompt Injection، Rate Limit).
  - `T14.4` راه‌اندازی مانیتورینگ، Alerting، Backup/Restore خودکار PostgreSQL+S3 و Runbook عملیاتی.
- **تغییرات:** BE (`admin_overview`, metrics/OpenTelemetry) · FE (`AdminOverviewPanel`, نمودارها) · Ops (CI/CD, backup, load tests).
- **وابستگی‌ها:** تکمیل فازهای ۰ تا ۱۳.
- **ریسک‌ها:** گلوگاه کوئری‌های تحلیلی روی جدول بزرگ `ai_audit_logs` و `learning_events` (راهکار: پارتیشن‌بندی ماهانه یا Materialized View).
- **تست‌های لازم:** E2E کامل Playwright برای ۳ نقش + ادمین (دسکتاپ و موبایل)، تست بازیابی بکاپ، تست بار.
- **معیار پذیرش:** p95 پاسخ APIهای عادی < ۳۰۰ms، ۰ آسیب‌پذیری Critical/High، ۱۰۰٪ تست‌های واحد/یکپارچه/E2E سبز.
