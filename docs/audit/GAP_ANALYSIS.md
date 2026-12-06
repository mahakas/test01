# تحلیل شکاف، ماتریس تطبیق و رجیستری ریسک‌ها (`GAP_ANALYSIS.md`)

این سند تمام نیازمندی‌های مرجع (`Darsyar_Master_Blueprint_FA.md` v1.0، `chat.md` و ۳ تصویر `dashboard.png` / `teacher-ai.png` / `panel-admin.png`) را با کد واقعی مخزن `mahakas/test01` (کمیت `832ad24`) تطبیق می‌دهد.

**تعریف دقیق ۵ برچسب اجباری تطبیق (دستور #۶ بند ۸):**
- **`VERIFIED`**: در همین محیط محلی با اجرای مستقیم ابزار تأیید شده است (تنها برای بررسی‌های نحوی/ایستا و متادیتای CI).
- **`IMPLEMENTED — NOT VERIFIED`**: پیاده‌سازی کامل در کد (FE/BE/DB/Test) موجود و CI گیت‌هاب (`47182000224`) سبز است، اما اجرای زنده/تست محلی در این sandbox به دلیل نبود `.venv`/`node_modules`/دیتابیس انجام نشده است.
- **`PARTIAL`**: بخش مهمی پیاده شده، اما با الزامات سند مرجع فاصله، نقص کارکردی یا باگ مشخص دارد.
- **`NOT IMPLEMENTED`**: در کد واقعی وجود ندارد (۰ پیاده‌سازی واقعی).
- **`BLOCKED`**: اجرای بررسی/تست در این محیط به دلیل محدودیت زیرساخت یا قید عدم نصب وابستگی مسدود است.

---

## ۱. ماتریس کامل تطبیق سند مرجع در برابر کد واقعی

| # | حوزه / الزام سند مرجع | برچسب وضعیت | فایل‌ها / APIها / جداول کلیدی | شواهد و توضیح شکاف |
|---|---|---|---|---|
| 1 | سلامت نحوی کل کد پایتون بک‌اند | **`VERIFIED`** | ۱۴۶ فایل `backend/app/**/*.py` + `scripts/` + `alembic/versions/` | `compileall` با **۰ خطا** در پایان فاز ۱ اجرا شد |
| 2 | تک‌سرشاخه بودن مایگریشن‌های Alembic | **`VERIFIED`** | ۳۷ فایل در `backend/alembic/versions/` | همگرا به سرشاخه واحد `e6f7a8b9c0d1` (+۲ مایگریشن فاز ۱: `d5e6f7a8b9c0` و `e6f7a8b9c0d1`؛ با ناهنجاری قدیمی نام `a1b2c3d4e5f6_curriculum_unit_branch_scope.py`) |
| 3 | نبود `TODO`/`FIXME` و `localhost` سخت‌کد | **`VERIFIED`** | `backend/app`, `frontend/{app,components,lib}` | ۰ مورد واقعی TODO/FIXME؛ ۰ فراخوانی شبکه به `localhost` |
| 4 | اجرای محلی `pytest` / `vitest` / `eslint` / `next build` | **`PARTIAL` (`VERIFIED` واحد/API · `BLOCKED` PG/Redis زنده)** | `backend/tests/` (`773 passed, 15 skipped`)، `frontend/tests/` (`46 files / 290 passed`) | در پایان فاز ۱ اجرا شد: کل تست‌های SQLite/unit بک‌اند (`773`)، فرانت‌اند (`290`)، `eslint .` (`0/0` بدون override)، `tsc` (`0`) و `next build` (`42/42`) سبز شدند. ۱۵ تست PG/Redis زنده و بسته gitignored فیزیک ۳ همچنان نیازمند سرویس‌های خارجی هستند (`PHASE_1_REPORT.md`). |
| 5 | احراز هویت امن (Argon2id + OTP + HMAC session + CSRF) | **`VERIFIED` (واحد/SQLite)** | `auth.py` (۱۴ route)، `core/{passwords,csrf,production_guard}.py`، `user_sessions` | `test_user_auth_admin.py` و `test_phase08_security_hardening.py` در suite کامل فاز ۱ سبز شدند؛ ارسال SMS واقعی و تست Redis زنده همچنان نیازمند سرویس واقعی است |
| 6 | RBAC و محافظت از روترهای ادمین | **`VERIFIED` (پایه پویا + `guardian`)** | `models/rbac.py`، `rbac_matrix_service.py`، `admin_roles.py`، `rbac_deps.py`، `dependencies.py`، `/admin/roles` | **فاز ۰ (`T0.1`) و فاز ۱ (`T1.1` و `T1.2`) `VERIFIED`:** جداول `roles`/`permissions`/`role_permissions`، ماتریس قابل‌ویرایش در `/admin/roles` با کش ۳۰ثانیه‌ای و audit log، رفع قفل `guardian` با `require_guardian` و گارد مستقیم `require_admin` روی تمام ۸ زیرروتر ادمین (`T1.3`). |
| 7 | جداسازی دو پنل (`/app` کاربری + `/admin` مدیریت + لندینگ) | **`PARTIAL`** | `frontend/app/` | `/admin` مستقل است، اما پنل کاربری در ریشه `/` است (نه `/app`) و لندینگ عمومی مجزا ندارد |
| 8 | داشبورد دانش‌آموز با ۱۱ ویجت و رجیستری سرور | **`VERIFIED` (واحد/SQLite)** | `widget_service.py`، `api/widgets.py`، `StudentHomeDashboard.tsx`، `components/widgets/*` | **فاز ۳ (`T3.1`–`T3.3`):** ۱۱ ویجت واقعی متصل به دیتابیس، گرید ۳ ستونه RTL واکنش‌گرا، شخصی‌سازی چیدمان (`user_dashboard_layouts`)، رعایت قفل `is_pinned`، auto-hide بر اساس قابلیت‌ها و صفر متریک ساختگی (`<=24` کوئری در هر درخواست) |
| 9 | مدیریت ویجت‌های داشبورد در ادمین (Widget Manager) | **`VERIFIED` (واحد/SQLite)** | `AdminWidgetsPanel.tsx` (`/admin?tab=widgets`)، `GET/PUT /api/v1/admin/widgets*` | **فاز ۳ (`T3.4`):** فعال/غیرفعال، قفل `is_pinned`، ستون/عرض/ترتیب، `allowed_roles`/`allowed_plans`، قابلیت پیش‌نیاز، پیش‌نمایش زنده نقش/پلن و ثبت `admin_action_logs` |
| 10 | معلم خصوصی AI (حالت سقراطی، حل مسئله، طراحی سؤال) | **`PARTIAL`** | `tutor_service.py`، `intent_router.py`، `StudentApp.tsx`، `MessageActions.tsx` | ۳ حالت + auto-routing هست؛ دکمه‌های سریع تغییر سبک توضیح، تشخیص بار شناختی و تخته سفید غایب‌اند |
| 11 | گفتگو، تاریخچه نرمال‌سازی‌شده و SSE قابل بازیابی | **`IMPLEMENTED — NOT VERIFIED`** | `tutor.py` (۲۰)، `chat_stream.py`، `chat_*` (۵ جدول) | کامل با پین جلسه؛ نکته کوچک: `tutorStream.ts` cursor را پس از refresh در storage ذخیره نمی‌کند |
| 12 | دفترچه یادگیری، کتاب زنده، بانک اشتباهات، حل عمیق | **`IMPLEMENTED — NOT VERIFIED`** | `phase5.py`, `phase6.py`, `/notebook`, `/living-book`, `/mistakes`, `/deep-solve` | کامل (مزایای ارزشمند مخزن فعلی — `living_book` و `web_visualize` باید حفظ شوند) |
| 13 | RAG هیبریدی (Vector + Lexical + RRF) | **`PARTIAL`** | `retrieval_service.py` (۱٬۲۴۶L) | Qdrant/pgvector + PG lexical + RRF (`rrf_k=60`) دارد؛ **صفحه‌محور است (۰ chunking)** و **Reranker ندارد** |
| 14 | مرکز کنترل RAG و Playground ادمین | **`PARTIAL`** | `kb.py`، `AdminKbPanel.tsx`، `staging/physics3/*` | `reindex` و `benchmark` هست؛ Playground فقط برای `physics3` سخت‌کد و بدون UI است |
| 15 | پردازش PDF و فرمت‌های چندگانه (Word/PPTX/Excel/ZIP/URL) | **`VERIFIED` (واحد/SQLite/Subprocess)** | `pdf_decode_worker.py`، `pdf_isolated.py`، `ingestion_service.py`، `document_parser.py`، `upload_guard.py`، `url_ingest_guard.py`، `admin_books.py` | **فاز ۵ (`T5.1`–`T5.2`):** رمزگشایی PDF در subprocess ایزوله با `RLIMIT_AS`/`RLIMIT_CPU`/Timeout و `env -i`؛ پشتیبانی بدون وابستگی جدید از `.docx`/`.pptx`/`.xlsx`/`.zip` (با `defusedxml` ضد XXE و `validate_zip_archive_safety` ضد zip-bomb/traversal/symlink/nested-zip) و `POST /api/v1/admin/books/import-url` با محافظ SSRF و بررسی هر hop ریدایرکت (+ ClamAV از `T2.3`). |
| 16 | استخراج متن، تصویر، فرمول، جدول، نمودار و bbox | **`VERIFIED` (واحد/SQLite)** | `models/extraction.py`، `structured_extraction_service.py`، `api/kb.py`، `AdminBookReviewSection.tsx`، `AdminKbPanel.tsx` | **فاز ۵ (`T5.3`):** جداول `extracted_formulas`, `extracted_tables`, `extracted_charts` (مایگریشن `f5a6b7c8d9e0`)، استخراج قطعی فرمول‌های LaTeX/OMML، جداول Markdown و نمودارها + تطبیق `bbox_json` نرمال‌شده روی PDF ایزوله، APIهای ادمین KB و نمایش بازبینی + overlay روی تصویر صفحه. |
| 17 | Embedding (`BAAI/bge-m3`، ۱۰۲۴ بعدی) | **`IMPLEMENTED — NOT VERIFIED`** | `config.py`، `local-bge-readiness` | آماده؛ `.env.example` به اشتباه `1536` نوشته است |
| 18 | مدیریت منابع رسمی و کمک‌درسی + سیاست انتشار | **`VERIFIED` (واحد/SQLite)** | `book_qa_service.py`، `curriculum_access.py`، `ingestion_review_decisions`، `AdminBookQaQueueCard.tsx`، `AdminBookStatusCard.tsx` | **تصمیم سیاستی #۲ اجرا و راستی‌آزمایی شد:** انتشار خودکار حذف شد؛ گیت fail-closed تأیید انسانی QA (`status == ready` و `catalog_status in ("approved", "demo")`)، پرچم‌گذاری خودکار عناصر بصری/جدول/فرمول (`REQUIRE_QA_FOR_VISUALS=true`)، صف QA ادمین، `approve`/`reject`/`unpull`، پرچم‌گذاری صفحه و تاریخچه `ingestion_review_decisions` + `admin_action_logs` |
| 19 | ارجاع (Citation) و شماره صفحه چاپی | **`PARTIAL`** | `grounding_guard.py`، `chat_message_citations` | بررسی شماره صفحه چاپی و ارقام فارسی هست؛ تطابق نقل‌قول در متن (`quote-in-source`) و هایلایت bbox ندارد |
| 20 | Answer Verification چندمرحله‌ای (LLM + Quote + SymPy + Grade-fit) | **`PARTIAL`** | `grounding_guard.py`، `quiz_validator.py`، `tutor_service.py:553` | برای آزمون LLM validator + repair دارد و برای چت regex strict دارد؛ Verifier مستقل پاسخ معلم، SymPy و کنسول ادمین ندارد |
| 21 | مدیریت AI Providers و خزانه کلید رمزنگاری‌شده | **`IMPLEMENTED — NOT VERIFIED`** | `ai_gateway.py`، `ai_provider_service.py`، `core/crypto.py`، `/admin/providers` | Fernet vault (`api_key: null`)، مرز واحد SDK، `ai_audit_logs` |
| 22 | مسیریابی مدل‌ها + Fallback + Circuit Breaker | **`VERIFIED` (واحد/SQLite)** | `circuit_breaker.py`، `ai_gateway.py`، `ai_provider_service.py`، `AdminProvidersPanel.tsx` | **فاز ۴ (`T4.1`–`T4.2`):** Circuit Breaker (`closed`/`open`/`half_open`، Redis با fallback حافظه، failover سریع `<200ms` در تکمیل و استریم، API و دکمه reset دستی) + افزودن `audio_podcast_script` و `audio_podcast_tts` و کل ۱۹ کلید به UI |
| 23 | ۸ ایجنت مستقل و Agent Studio | **`VERIFIED` (واحد/SQLite)** | `models/agents.py`، `agent_runtime.py`، `admin_agents.py`، `AdminAgentStudioPanel.tsx` | **فاز ۴ (`T4.3`–`T4.4`):** جداول `agent_definitions`/`agent_tool_bindings`/`agent_execution_traces` (مایگریشن `c0d1e2f3a4b5`)، ۸ ایجنت پایه Blueprint + ۱۲ ابزار مجاز، گاردهای سخت گام/ابزار/بودجه، Sandbox (`dry_run`/`live`)، Trace و رابط `/admin?tab=agents` |
| 24 | Feature Flags / Capabilities کامل | **`VERIFIED` (واحد/SQLite)** | `capabilities.py` (۱۵ قابلیت)، `AdminCapabilitiesPanel.tsx` | **فاز ۰ (`T0.5`):** `KNOWN_ROLES` با ۶ نقش هم‌تراز شد، متن کهنه فاز ۳ حذف شد، `AdminActionLog` برای `POST`/`DELETE` اضافه شد و UI کامل `allowed_roles`/`allowed_plans`/`POST`/`DELETE` پیاده و با ۳۹ تست BE + ۳ تست FE تأیید شد |
| 25 | حافظه سه‌لایه یادگیرنده (L1/L2/L3) | **`IMPLEMENTED — NOT VERIFIED`** | `learner_memory_service.py`، `learner_memories` | L1 (۱۲ نوبت)، L2 (LLM facts)، L3 (rollup) پیاده شده |
| 26 | فلش‌کارت با الگوریتم **FSRS** | **`PARTIAL`** | `sm2.py`، `flashcards.py` (۳۱ route) | سیستم بسیار غنی ولی مبتنی بر **SM-2** (نه **FSRS**) |
| 27 | تخمین تسلط با الگوریتم **BKT** | **`PARTIAL`** | `mastery_service.py`، `mastery_*` | مبتنی بر میانگین وزن‌دار (`0.5/0.3/0.2`)، نه **BKT** |
| 28 | آزمون جامع (تستی + تشریحی + روبریک + بانک سؤال ادمین) | **`PARTIAL`** | `exam_service.py`، `exams.py` (۴ route) | **فقط MCQ (A–D)**؛ بدون تشریحی و بدون پنل ادمین آزمون |
| 29 | پادکست آموزشی و TTS | **`PARTIAL`** | `podcast_service.py` (۱٬۲۸۸L)، `podcast_worker.py`، `/podcast` | ۴ فرمت کامل؛ نقص کلید روتینگ پادکست + وابستگی به نصب `ffmpeg` |
| 30 | بسته‌های ۴گانه (`Gift`/`Basic`/`Professional`/`Premium`) | **`PARTIAL`** | `plans.py`، `payment_provider.py` (Zarinpal/Demo) | فقط ۳ بسته `normal`/`pro`/`vip` + `trial` ۷روزه |
| 31 | دفترکل **AI Credit** و هزینه واقعی per-model | **`NOT IMPLEMENTED`** | `ai_gateway.py:55`، `users.tokens_remaining` | قیمت ثابت `$2.50/$10.00`؛ بدون `ai_credit_ledger` و `model_pricing_catalog` |
| 32 | کیف‌پول پیامک مستقل (**SMS Wallet**) | **`NOT IMPLEMENTED`** | فقط `sms_provider.py` برای OTP | بدون جدول کیف‌پول، دفترکل، تعرفه و UI مدیریت |
| 33 | کاتالوگ آموزشی ایران (۱۴۰۵–۱۴۰۶) | **`PARTIAL`** | `catalog_seed.py`، `/admin/education/*` (۱۴ ماژول) | ۴ رشته نظری + ۴۴ فنی + ۷۴ کاردانش (`needs_verification`)؛ `national_code=NULL`؛ کتب تخصصی مهارتی seed نشده؛ `official_url` در UI نیست |
| 34 | پنل معلم (کلاس‌ها، تکالیف، کارنامه کلاسی) | **`NOT IMPLEMENTED`** | — | هیچ جدول، API یا صفحه‌ای ندارد |
| 35 | پنل والد/ولی (اتصال فرزند، گزارش هفتگی، سقف مصرف) | **`PARTIAL` (پایه `guardian` `VERIFIED`)** | `api/parent.py`، `app/parent/page.tsx`، `GET /api/v1/account/me` | **فاز ۱ (`T1.2`):** قفل `403` نقش `guardian` برداشته شد و `/parent` و خودخدمتی حساب فعال شدند. اتصال فرزند (`parent_student_links`)، گزارش هفتگی و سقف مصرف در فاز بعدی پنل والد ساخته می‌شوند. |
| 36 | مدرسه والدین (**Parent School**) | **`NOT IMPLEMENTED`** | — | هیچ جدول، API، صفحه یا CMS ندارد |
| 37 | برنامه‌ریز مطالعه (Study Planner) و تخته سفید (Whiteboard) | **`NOT IMPLEMENTED`** | — | وجود ندارد |
| 38 | سامانه اعلان‌ها (Inbox + ایمیل/پیامک) | **`NOT IMPLEMENTED`** | `/account/settings/notifications` فقط boolean ذخیره می‌کند | هیچ موتور ارسال یا صندوق اعلان وجود ندارد |
| 39 | ذخیره‌سازی شی‌محور (**S3 / MinIO**) | **`NOT IMPLEMENTED`** | دیسک محلی `backend/storage/` | تنها فایل‌سیستم محلی پشتیبانی می‌شود |
| 40 | لاگ ممیزی ادمین (`admin_action_logs`) و داشبورد نمای کلی | **`PARTIAL`** | `admin_action_logs`، `GET /admin/overview` | لاگ ممیزی کامل (before/after فارسی)؛ داشبورد نمای کلی فاقد فیلترهای زمانی/نقش/پایه/پروایدر |

---

## ۲. تفکیک سریع قابلیت‌ها

- **آماده و قوی (`IMPLEMENTED — NOT VERIFIED` — نیازمند اجرای تست زنده پس از تأیید نصب deps):** احراز هویت Argon2id+OTP+HMAC، گاردهای امنیتی (`csrf`, `crypto`, `production_guard`, `upload_guard`, `visual_safety`, `rate_limiter`)، `ai_gateway` و Fernet vault، گفتگوی نرمال‌سازی‌شده + SSE قابل بازیابی، حافظه سه‌لایه یادگیرنده، دفترچه بلوکی یادگیری، کتاب زنده (`living_book`)، نمودارساز امن (`web_visualize`)، بانک اشتباهات، حل عمیق، پیشرفت و تحلیل، مدیریت کاربران و لاگ ممیزی ادمین، ۱۴ ماژول CRUD کاتالوگ آموزشی.
- **ناقص (`PARTIAL`):** داشبورد دانش‌آموز (۳ کارت به‌جای ۱۱ ویجت)، RAG (صفحه‌محور، بدون chunk/reranker/playground عمومی)، پردازش فایل (بدون Office/ZIP/URL/ClamAV/isolation)، استخراج (بدون جدول/نمودار/bbox)، Answer Verification، Fallback (بدون Circuit Breaker)، روتینگ مدل‌های پادکست، Skills (به‌جای Agent Studio)، `AdminCapabilitiesPanel`، نقش‌ها (ثابت + باگ `409` و `403`)، فلش‌کارت (SM-2 به‌جای FSRS)، تسلط (وزن‌دار به‌جای BKT)، آزمون (فقط MCQ)، پلن‌ها (۳ به‌جای ۴)، کاتالوگ مهارتی (بدون کتب تخصصی و کد ملی)، داشبورد ادمین (بدون فیلتر)، صفحه اعلان‌ها (فقط ذخیره boolean).
- **ساخته‌نشده (`NOT IMPLEMENTED`):** پنل معلم و کلاس‌ها، پنل والد و اتصال فرزند، مدرسه والدین، دفترکل AI Credit و قیمت واقعی مدل‌ها، کیف‌پول پیامک، Widget Registry و Widget Manager، Agent Studio، کنسول Answer Verification، پنل ادمین آزمون/بانک سؤال، برنامه‌ریز مطالعه، تخته سفید، Notification Inbox/Delivery، SymPy solver، ذخیره S3/MinIO، لندینگ عمومی و مسیر `/app`.

---

## ۳. رجیستری جامع ایرادات و ریسک‌ها

| شناسه | دسته | شدت | مکان دقیق | شرح ایراد / ریسک |
|---|---|---|---|---|
| **SEC-01** | امنیتی / RBAC | ~~HIGH~~ **RESOLVED (فاز ۰)** | `backend/app/api/dependencies.py:117` | برطرف شد (`T0.1` — `VERIFIED`): `moderator` و `super_admin` به معافیت پیش‌نمایش افزوده شدند. |
| **SEC-02** | امنیتی / RBAC | ~~HIGH~~ **RESOLVED (فاز ۱)** | `backend/app/api/{dependencies,parent,account,auth}.py`, `frontend/app/parent/page.tsx` | برطرف شد (`T1.2` — `VERIFIED`): `require_guardian`، `GET /api/v1/parent/me`، `GET /api/v1/account/me`، صفحه `/parent` و ریدایرکت خودکار ورود فعال شدند (مسیرهای دانش‌آموز و ادمین همچنان `403`). |
| **SEC-03** | امنیتی / PII | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `backend/app/core/config.py:108` | برطرف شد (`T0.2` — `VERIFIED`): پیش‌فرض `dev_seed_phone` و `dev_seed_name` خالی شدند. |
| **SEC-04** | امنیتی / فایل | ~~LOW~~ **RESOLVED (فاز ۲ + ۵)** | `upload_guard.py`, `pdf_isolated.py`, `pdf_decode_worker.py`, `url_ingest_guard.py` | اسکن بدافزار `ClamAV` در `T2.3`، ایزوله‌سازی فرآیند رمزگشایی PDF با `RLIMIT_AS`/`RLIMIT_CPU`/Timeout و `env -i` در `T5.1`، محافظ‌های XXE/zip-bomb/traversal/symlink/nested-zip و محافظ SSRF + redirect-hop برای ورود از URL در `T5.2` پیاده و `VERIFIED` شدند. |
| **SEC-05** | امنیتی / عملیات | ~~LOW~~ **RESOLVED (فاز ۰)** | `AdminIntegrationsPanel.tsx` | برطرف شد (`T0.6` — `VERIFIED`): دکمه واقعی با تأیید دومرحله‌ای به `POST /api/v1/admin/auth/revoke-legacy-sessions` متصل شد. |
| **FIN-01** | مالی | **CRITICAL** | `ai_gateway.py:55`, `users.tokens_remaining` | نبود دفترکل immutable `ai_credit_ledger` و سخت‌کد بودن هزینه مدل روی `$2.50/$10.00` — ریسک زیان مالی واقعی یا عدم تطابق حسابداری. |
| **FIN-02** | مالی | **HIGH** | `sms_provider.py` | نبود کیف‌پول و سقف مصرف پیامک — ریسک هزینه کنترل‌نشده OTP/اعلان. |
| **AI-01** | هوش مصنوعی / دقت | **HIGH** | `grounding_guard.py`, `tutor_service.py` | نبود Verifier مستقل LLM، نبود تطابق نقل‌قول و نبود SymPy برای صحت محاسبات ریاضی/فیزیک. |
| **AI-02** | هوش مصنوعی / RAG | **HIGH** | `retrieval_service.py` | نمایه‌سازی صرفاً صفحه‌محور (۰ chunk) و نبود Reranker باعث افت دقت بازیابی در صفحات شلوغ و پرجدول می‌شود. |
| **AI-03** | پایداری / عملکرد | **MEDIUM** | `ai_gateway.py` | نبود Circuit Breaker باعث افزایش latency در هر درخواست هنگام خرابی پروایدر اول می‌شود. |
| **AI-04** | پیکربندی AI | **MEDIUM** | `ai_provider_service.py`, `AdminProvidersPanel.tsx` | کلیدهای `audio_podcast_script` و `audio_podcast_tts` در UI مسیریابی وجود ندارند. |
| **ARC-01** | معماری / نگهداری | **LOW** *(بهبودیافته در فاز ۱)* | `FlashcardsWorkspace.tsx` (۲٬۱۶۵L) | `admin.py` (**۴٬۲۶۰←۴۰۵L**)، `admin/page.tsx` (**۳٬۵۵۵←۷۲۸L**) و `StudentApp.tsx` (**۳٬۳۳۶←۵۴۷L**) در `T1.3`/`T1.4` ماژولار و `VERIFIED` شدند؛ `FlashcardsWorkspace.tsx` باقی است. |
| **ARC-02** | معماری / مقیاس | **LOW** *(عمدتاً برطرف‌شده در فاز ۲)* | `storage_backend.py`, `alembic/versions/f7a8b9c0d1e2`, `scripts/migrate_storage_to_s3.py` | در `T2.2` (`VERIFIED`) لایه `StorageBackend` (`Local` + `S3` SigV4)، ستون‌های `storage_backend`/`storage_key` روی ۵ جدول، مسیرهای خواندن/نوشتن/حذف فایل‌های کاربر و آواتار، mirror کش TTS، استریم پادکست از S3، اسکریپت مهاجرت dry-run و تست زنده ادمین ساخته شد. نوشتن مستقیم تولید پادکست و آپلود/ingestion کتاب روی S3 (همراه با تست با MinIO واقعی) به گام عملیاتی بعد موکول است. |
| **ARC-03** | محیط اجرا | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `docker-compose.yml` vs `.github/workflows/ci.yml` | برطرف شد (`T0.8` — `VERIFIED` YAML): تصویر `postgres` به `pgvector/pgvector:pg16` ارتقا یافت (با حفظ `qdrant` و `redis`). |
| **ARC-04** | بسته‌ها | ~~LOW~~ **RESOLVED (فاز ۲)** | `frontend/package-lock.json` | برطرف شد با تأیید سیاستی کاربر (۲۰۲۶-۱۲-۰۶): `frontend/pnpm-lock.yaml` حذف شد و `package-lock.json` تک lockfile مخزن است (پوشه untracked `google_drive/` نیز پاک شد). |
| **DB-01** | دیتابیس | **LOW** *(عمدتاً برطرف‌شده در فاز ۱)* | `alembic/versions/e6f7a8b9c0d1`, `scripts/check_orphan_refs.py` | در `T1.5` (`VERIFIED`) چهار FK با `ON DELETE SET NULL` (`users.plan_id`, `chat_sessions.user_id`, `exam_sessions.user_id`, `ai_audit_logs.user_id`) اضافه شد و `check_orphan_refs.py` ساخته شد. `users.plan_code` (`"trial"` مجازی) و `learning_events.user_id` (append-only `NOT NULL`) صرفاً ممیزی می‌شوند. |
| **DB-02** | دیتابیس | **LOW** | `backend/alembic/versions/` | هم‌پوشانی پیشوند نام فایل `a1b2c3d4e5f6_curriculum_unit_branch_scope.py` با `a1b2c3d4e5f6_phase5_deep_learning.py` (در حالی که `rev=d1e2f3a4b5c6`). |
| **UX-01** | UX / ادمین | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `AdminGate.tsx` | برطرف شد (`T0.3` — `VERIFIED`): `active` پویا via `usePathname()` + افزودن لینک‌های `/admin/education` و `/admin/roles`. |
| **UX-02** | UX / ادمین | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `AdminEducationIndex.tsx` | برطرف شد (`T0.4` — `VERIFIED`): فچ شمارنده‌ها به داخل `AdminGate` با `authHeaders` منتقل شد. |
| **UX-03** | UX / ادمین | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `AdminCapabilitiesPanel.tsx`, `capability_service.py` | برطرف شد (`T0.5` — `VERIFIED`): فرم کامل `allowed_roles`/`allowed_plans`/`POST`/`DELETE` و حذف متن کهنه فاز ۳. |
| **UX-04** | UX / دانش‌آموز | ~~LOW~~ **RESOLVED (فاز ۰)** | `frontend/lib/tutorStream.ts` | برطرف شد (`T0.7` — `VERIFIED`): ذخیره checkpoint با TTL ۱۰دقیقه در `sessionStorage` و پاک‌سازی خودکار روی `end`/`404`/`stop`. |
| **EDU-01** | محتوای آموزشی | **HIGH** | `catalog_seed.py`, `catalog_data*.py` | `national_code=NULL`، ۱۱۸ رشته مهارتی با وضعیت `needs_verification` و نبود کتب تخصصی فنی‌وحرفه‌ای/کاردانش. |
| **DOC-01** | مستندات / تنظیمات | ~~MEDIUM~~ **RESOLVED (فاز ۰)** | `.env.example`, `REDESIGN_STATUS_MATRIX.md`, `.kilocode/rules/architecture.md` | برطرف شد (`T0.8` — `VERIFIED`): `EMBEDDING_DIMENSION=1024` و به‌روزرسانی اسناد داخلی. |
