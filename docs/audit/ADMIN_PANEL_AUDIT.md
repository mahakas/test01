# ممیزی کامل پنل مدیریت (`ADMIN_PANEL_AUDIT.md`)

این سند تمام بخش‌های **پنل مدیریت (`/admin/*`)** را در برابر **۲۱+ حوزه الزامی دستور #۳**، **۱۹ گروه منوی سند مرجع (`Darsyar_Master_Blueprint_FA.md`)** و تصویر مرجع **`panel-admin.png`** بر پایه **۹ معیار دقیق** ارزیابی می‌کند.

**ساختار فعلی پنل ادمین در کد:**
- ۲۰ صفحه Next.js: `/admin` (دارای **۱۷ تب** با URL واقعی `/admin?tab=<key>` در **۹ گروه ناوبری** داخل `AdminSideNav.tsx`، تب پیش‌فرض `books`) + ۴ صفحه مستقل (`/admin/providers`, `/admin/observability`, `/admin/roles`, `/admin/users/[id]`) + ۱۵ صفحه مدیریت کاتالوگ آموزشی (`/admin/education` و ۱۴ ماژول CRUD زیر آن).
- **امنیت:** تمام روترهای بک‌اند ادمین با **`Depends(require_admin)`** محافظت می‌شوند (`VERIFIED` در سطح AST). هیچ منوی کاملاً دکوری (لینک مرده) در `AdminSideNav.tsx` وجود ندارد — هر ۱۷ تب و ۱۴ صفحه کاتالوگ به API واقعی وصل هستند؛ اما برخی بخش‌ها نسبت به سند مرجع **ناقص** یا **کاملاً غایب** هستند.

---

## ۱. ماتریس ۹معیاره تمام ۲۲ حوزه پنل مدیریت

| # | حوزه مورد بررسی (دستور #۳) | مسیر فعلی UI | ۱. صفحه | ۲. مسیر | ۳. BE | ۴. DB | ۵. RBAC | ۶. دکمه‌ها | ۷. داده واقعی | ۸. موبایل | ۹. L/E/Err | وضعیت |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **نمای کلی (Overview / Dashboard)** | `/admin?tab=overview` (`AdminOverviewPanel.tsx`) | بله | بله | `GET /admin/overview` | تجمیعی | بله | بدون فیلتر زمانی/نقش/پایه | بله (زنده) | بله | بله | **PARTIAL** *(بدون فیلتر و نمودار ERP)* |
| 2 | **کاربران** | `/admin?tab=users` + `/admin/users/[id]` | بله | بله | `admin_users.py` (۱۶) | `users`, `user_sessions` | `can_manage_user` | بله *(به جز `preview-normalize`)* | بله | بله | بله | **IMPLEMENTED — NOT VERIFIED** |
| 3 | **نقش‌ها و مجوزها** | `/admin/roles` | بله | بله *(جاافتاده از topbar `AdminGate`!)* | `rbac.py` / `permissions.py` | سخت‌کد (بدون جدول) | بله | فقط خواندنی (ماتریس ثابت) | بله | بله | بله | **PARTIAL** *(ثابت + لینک topbar ندارد)* |
| 4 | **دوره‌ها، پایه‌ها، شاخه‌ها، زمینه‌ها و رشته‌ها** | `/admin/education/{cycles,grades,branches,grounds,programs,years,validity}` | بله | بله *(باگ `401` در index)* | `admin_catalog.py` (۱۲) | `curriculum` + `catalog` | بله | بله (archive/restore) | بله *(کد ملی `NULL`)* | بله | بله | **PARTIAL** *(فقدان فیلد `official_url` + باگ index)* |
| 5 | **کتاب‌ها و منابع (رسمی و کمک‌درسی)** | `/admin?tab=books` + `/admin/education/{textbooks,editions,links,audiences,special}` | بله | بله | `admin.py` + `admin_catalog.py` | `books` (`source_type`), `catalog_textbooks` (`book_kind`) | بله | بله (با `catalog/import`) | بله *(فاقد کتب تخصصی فنی/کاردانش)* | بله | بله | **PARTIAL** *(تضاد auto-publish vs تأیید انسانی)* |
| 6 | **پردازش فایل و صف اینجست** | `/admin?tab=kb` (`AdminKbPanel.tsx`) | بله | بله | `kb.py` (۱۲) | `kb_ingestion_jobs`, `source_figures`, `book_pages` | بله | بله (ingest/cancel/retry/recover-stale/extract figures) | بله | بله | بله | **PARTIAL** *(فقط PDF/MD/JSON/HTML؛ بدون Office/ZIP/URL/ClamAV)* |
| 7 | **ارائه‌دهندگان AI (Providers)** | `/admin/providers` (`AdminProvidersPanel.tsx`) | بله | بله | `admin.py` + `ai_provider_service.py` | `ai_providers` (Fernet) | بله | بله (`api_key: null`) | بله | بله | بله | **IMPLEMENTED — NOT VERIFIED** |
| 8 | **مدل‌ها و مسیریابی + Fallback** | `/admin/providers` | بله | بله | `feature_model_routes` | `feature_model_routes` (`fallback_chain_json`) | بله | ناقص *(بدون کلیدهای پادکست)* | بله (۱۷ key) | بله | بله | **PARTIAL** *(بدون `audio_podcast_script`/`tts` و Circuit Breaker)* |
| 9 | **ایجنت‌ها و مهارت‌ها (Agent Studio / Skills)** | `/admin?tab=skills` (`AdminSkillsPanel.tsx`) | بله | بله | `skills.py` (۷) | `skills`, `skill_versions` | بله | بله (۱۲ مهارت، نسخه، rollback، sandbox) | بله | بله | بله | **PARTIAL** *(فقط Skills؛ فاقد Agent Studio ۸ ایجنت و Tool Binding)* |
| 10 | **مرکز کنترل RAG** | بخشی در `/admin?tab=kb` و `integrations` | ناقص | ناقص | `kb.py` (`reindex`, `benchmark`) + `staging/physics3` (بدون UI) | `book_pages` (صفحه‌محور) | بله | بدون Query Playground عمومی و تنظیم chunk/reranker | بله | بله | بله | **PARTIAL** *(سخت‌کد physics3؛ بدون chunking/reranker)* |
| 11 | **راستی‌آزمایی پاسخ (Answer Verification)** | بخشی در بازخورد/تست مهارت و `quiz_validation_logs` | خیر (کنسول اختصاصی ندارد) | خیر | فقط `quiz_validator` + `grounding_guard` | `quiz_validation_logs` (بدون `answer_verification_logs`) | بله | ندارد | جزئی | — | — | **PARTIAL / NOT IMPLEMENTED** |
| 12 | **آزمون‌ها و بانک سؤال** | ندارد | خیر | خیر | ندارد (ادمین آزمون ندارد) | `exam_sessions` (فقط کاربر) | — | خیر | خیر | — | — | **NOT IMPLEMENTED** |
| 13 | **بسته‌های اشتراک و مالی پایه** | `/admin?tab=billing` | بله | بله | `admin.py` (`/admin/billing*`) | `plans`, `billing_settings`, `payment_transactions` | بله | بله | بله (`normal`/`pro`/`vip`) | بله | بله | **PARTIAL** *(۳ پلن به‌جای ۴ پلن Blueprint)* |
| 14 | **AI Credit و هزینه واقعی پروایدرها** | تنظیم دستی توکن در `AdminUsersPanel` | خیر (دفترکل ندارد) | خیر | `adjust_credits` (overwrite!) | `users.tokens_remaining` *(بدون `ai_credit_ledger` و `model_pricing`)* | بله | فقط تغییر عدد | قیمت ثابت `$2.50/$10.00` | — | — | **NOT IMPLEMENTED** *(در سطح دفترکل Blueprint)* |
| 15 | **کیف‌پول پیامک (SMS Wallet)** | ندارد *(تنظیم درگاه در `integrations` هست)* | خیر | خیر | خیر | خیر | — | خیر | خیر | — | — | **NOT IMPLEMENTED** |
| 16 | **مدرسه والدین (Parent School CMS)** | ندارد | خیر | خیر | خیر | خیر | — | خیر | خیر | — | — | **NOT IMPLEMENTED** |
| 17 | **مدیریت ویجت‌های داشبورد (Widget Manager)** | ندارد | خیر | خیر | خیر | خیر | — | خیر | خیر | — | — | **NOT IMPLEMENTED** |
| 18 | **Feature Flags / Capabilities** | `/admin?tab=capabilities` (`AdminCapabilitiesPanel.tsx`) | بله | بله | `capabilities.py` (۶) | `capabilities` (۱۵ رکورد) | بله | **ناقص!** فقط `is_enabled`؛ فاقد `allowed_roles`/`allowed_plans`/POST/DELETE | بله + **متن کهنه «تا فاز ۳ غیرفعال است»** | بله | بله | **PARTIAL** |
| 19 | **گزارش‌ها، تحلیل و مشاهده‌پذیری** | `/admin/observability` + `feedback` + `chats` | بله | بله *(باگ active سخت‌کد)* | `ai_audit_logs`, `answer_feedback` | بله | بله | بله (بدون خروجی گزارش مالی/آکادمیک پیشرفته) | بله | بله | بله | **PARTIAL** |
| 20 | **امنیت و نشست‌ها** | درون `users` و `integrations` | ناقص | ناقص | `revoke-sessions` + `revoke-legacy-sessions` (**بدون UI!**) | `user_sessions`, `legacy_admin_sessions` | بله | دکمه لغو نشست‌های legacy غایب است | بله | بله | بله | **PARTIAL** |
| 21 | **لاگ ممیزی (Audit Log)** | `AdminPhase5Panel` (`/admin/action-logs`) + تب audit | بله | بله | `phase5_admin.py` + `admin_catalog_service` | `admin_action_logs` (before/after فارسی) | بله | بله | بله | بله | بله | **IMPLEMENTED — NOT VERIFIED** |
| 22 | **سلامت سیستم و یکپارچه‌سازی‌ها** | `/admin?tab=overview` + `integrations` + `phase6` + `podcast` | بله | بله | `/health`, `local-bge-readiness`, `audio-cache`, `living-book`, `podcasts/stats` | `audio_cache`, `living_book_cache`, `podcast_*` | بله | بله | بله | بله | بله | **IMPLEMENTED — NOT VERIFIED** |

---

## ۲. مقایسه ۱۹ گروه منوی سند مرجع در برابر ۹ گروه فعلی `AdminSideNav`

سند مرجع ۱۹ گروه/ماژول مدیریتی را ترسیم می‌کند (مشابه ERP در `panel-admin.png`). در وضعیت فعلی:
- **موجود و عملیاتی (کامل یا جزئی):** داشبورد نمای کلی، مدیریت کاربران، نقش‌ها (خواندنی)، نظام آموزشی و کاتالوگ (۱۴ صفحه مستقل)، کتاب‌ها و صفحات، صف اینجست دانش (KB)، ارائه‌دهندگان و مسیریابی AI، مهارت‌ها (Skills)، قابلیت‌ها (Capabilities)، تسلط و شواهد یادگیری (Phase 5)، کتاب زنده و کش صوت (Phase 6)، مدیریت پادکست، لینک‌های مفهومی (`concept-links`)، جلسات گفتگو، بازخورد کاربران، صورتحساب/پلن‌ها، یکپارچه‌سازی‌ها (`integrations`)، مشاهده‌پذیری AI (`observability`)، لاگ ممیزی (`action-logs`).
- **ماژول‌های کاملاً غایب از منو و سیستم:**
  1. **Agent Studio** (مدیریت ۸ ایجنت، ابزارها، حافظه و زنجیره اجرا)
  2. **RAG Control Center** (تنظیم chunking، reranker، playground جستجو/پرسش عمومی روی هر کتاب)
  3. **Answer Verification Center** (قوانین راستی‌آزمایی، نرخ رد/اصلاح، صف بررسی پاسخ‌های مشکوک)
  4. **مدیریت آزمون‌ها و بانک سؤال**
  5. **مرکز AI Credit و هزینه واقعی پروایدرها** (دفترکل دوطرفه، جدول قیمت مدل‌ها، نرخ تبدیل، حاشیه سود)
  6. **مدیریت کیف‌پول پیامک** (موجودی، تعرفه، لاگ ارسال، هشدار شارژ)
  7. **مدیریت کلاس‌ها و معلمان**
  8. **مدیریت والدین و مدرسه والدین (Parent School CMS)**
  9. **مدیریت ویجت‌های داشبورد (Widget Manager)**
  10. **مرکز اعلان‌ها و کمپین‌های اطلاع‌رسانی**

---

## ۳. باگ‌های مشخص کشف‌شده در پنل ادمین

| شدت | فایل و خط | شرح دقیق باگ |
|---|---|---|
| **HIGH** | `backend/app/api/dependencies.py:117` | `super_admin` و `moderator` هنگام پیش‌نمایش کتاب دانش‌آموزی خطای `409` می‌گیرند (`enforce_student_grade_level` فقط `{"teacher", "admin"}` را مستثنی کرده). |
| **MEDIUM** | `frontend/components/AdminGate.tsx:262` | کلاس `admin-tab active` روی `/admin/observability` سخت‌کد شده؛ لینک `/admin/roles` نیز از نوار بالا جا افتاده است. |
| **MEDIUM** | `frontend/components/AdminEducationIndex.tsx:18` | فراخوانی `fetch("/api/v1/admin/catalog/overview")` بدون `authHeaders` و قبل از عبور از `AdminGate` اجرا می‌شود (تولید `401` خاموش و از کار افتادن شمارنده‌ها در حالت bearer-token). |
| **MEDIUM** | `frontend/components/AdminCapabilitiesPanel.tsx` + `backend/app/services/capability_service.py:64` | عدم نمایش `allowed_roles`/`allowed_plans`/POST/DELETE در UI و وجود متن قدیمی نادرست «تا فاز ۳ غیرفعال است». |
| **MEDIUM** | `frontend/components/AdminProvidersPanel.tsx` | نبود کلیدهای `audio_podcast_script` و `audio_podcast_tts` برای مسیریابی مدل‌های پادکست. |
| **LOW** | `backend/app/api/admin.py:1074` | Endpoint امنیتی `POST /api/v1/admin/auth/revoke-legacy-sessions` هیچ دکمه‌ای در رابط کاربری ادمین ندارد. |
| **LOW** | `frontend/components/AdminCatalogManager.tsx` | فیلد `source_url` / `official_url` برای لینک منبع رسمی کتاب در فرم‌ها وجود ندارد. |
| **LOW** | `backend/app/api/admin.py` (`get_admin_overview`) | نبود پارامترهای فیلتر (بازه زمانی، نقش، پایه، شاخه، پروایدر، قابلیت). |
