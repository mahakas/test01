# گزارش نهایی فاز ۳ — سیستم داشبورد ویجتی ماژولار و `Widget Manager` ادمین (`PHASE_3_REPORT.md`)

**تاریخ تکمیل:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**شاخه کاری:** `arena/40e89e32-test01` (پایه: `832ad240164b8676ba9d5529aefef2f7270fe0f8` — بدون `commit`/`push` خودکار)  
**وضعیت کلی فاز ۳ (`T3.1`–`T3.4`):** **`VERIFIED`** *(بک‌اند کامل، فرانت‌اند کامل، مایگریشن رفت‌وبرگشتی، قرارداد OpenAPI بدون حذف، `eslint`/`tsc`/`next build` سبز؛ بدون افزودن هیچ وابستگی جدید)*  
**پایان برنامه فازهای ۰ تا ۳:** هر ۴ فاز برنامه‌ریزی‌شده در `docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md` (`T0.1`–`T0.8`، `T1.1`–`T1.5`، `T2.1`–`T2.3` و `T3.1`–`T3.4`) با موفقیت پیاده‌سازی و راستی‌آزمایی شدند.

---

## ۱. خلاصه اجرایی تغییر شاخص‌های مخزن

| شاخص | پس از فاز ۲ | پس از فاز ۳ | تغییر |
|---|---:|---:|---|
| عملیات OpenAPI (`app.openapi()`) | `302` | **`307`** | **`+5 / -0`** (صفر endpoint شکسته/حذف‌شده) |
| جداول ORM (`Base.metadata.tables`) | `73` | **`76`** | **`+3`** (`widget_definitions`, `role_default_widget_configs`, `user_dashboard_layouts`) |
| مایگریشن‌های Alembic | `38` (`f7a8b9c0d1e2`) | **`39` (`a8b9c0d1e2f3`)** | **`+1`** تک‌head و رفت‌وبرگشتی (`upgrade`/`downgrade`/`upgrade`) |
| ماژول‌های `backend/app/**/*.py` | `147` | **`150`** | **`+3`** (`models/widgets.py`, `services/widget_service.py`, `api/widgets.py`) |
| ماژول‌های `app/api/*.py` (به‌جز `__init__`) | `36` | **`37`** | **`+1`** (`widgets.py`) |
| ماژول‌های `app/services/*.py` (به‌جز `__init__`) | `71` | **`72`** | **`+1`** (`widget_service.py`) |
| صفحات `frontend/app/**/page.tsx` | `43` | **`43`** | تب جدید `/admin?tab=widgets` + ارتقای `/app` (`43/43` static worker) |
| تست‌های Backend (`pytest`) | `783 passed, 15 skipped` | **`788 passed, 15 skipped, 0 failed`** | **`+5` تست جدید** (`test_phase3_widgets.py`) |
| تست‌های Frontend (`vitest`) | `48 files / 294 tests` | **`50 files / 300 tests, 0 failed`** | **`+2` فایل / `+6` تست جدید** |
| خطا/هشدار `eslint` و `tsc --noEmit` | `0 / 0` | **`0 / 0`** | بدون رگرسیون |
| وابستگی جدید (`package.json` / `requirements*`) | `0` | **`0`** | بدون وابستگی جدید |

---

## ۲. شرح تسک‌های انجام‌شده (هر دو پنل کاربری و مدیریت)

### `T3.1` — رجیستری ویجت، مایگریشن دیتابیس و ۵ API (`VERIFIED`)
- **فایل‌های جدید:**
  - `backend/app/models/widgets.py` (`96L`): تعریف ۳ جدول `widget_definitions`، `role_default_widget_configs` (کلید یکتای `(widget_key, role)`) و `user_dashboard_layouts` (کلید یکتای `user_id` با ستون JSON چیدمان شخصی).
  - `backend/alembic/versions/a8b9c0d1e2f3_phase3_dashboard_widgets.py` (`114L`): مایگریشن رفت‌وبرگشتی با `down_revision = "f7a8b9c0d1e2"` و شاخص‌ها/کلیدهای خارجی کامل.
  - `backend/app/services/widget_service.py` (`1461L`):
    - سید Idempotent برای **۱۱ ویجت واقعی** (`SEED_WIDGETS`).
    - بررسی هوشمند وجود کلیدها در `_load_allowed_definitions` (فقط در صورت کمبود کلیدهای سیدشده، `seed_capabilities` / `seed_widgets` فراخوانی می‌شود — کاهش تعداد کوئری‌های `GET /api/v1/dashboard/widgets` از `37` به **`<= 24`**).
    - اتصال مستقیم به `is_capability_allowed(cap, *, role=..., plan_code=...)` برای فیلتر خودکار بر اساس قابلیت‌ها، نقش و پلن.
    - تجمیع یک‌باره و بدون N+1 برای تمام ۱۱ ویجت از جداول واقعی دیتابیس (بدون هیچ درصد/عدد/استریک ساختگی برای کاربر جدید).
    - محاسبه واقعی استریک مطالعه از `learning_events` (تعداد روزهای متوالی تا امروز/دیروز + روزهای فعال ۷ روز اخیر) و اتصال اختیاری به `podcast_episodes` در صورت فعال‌بودن `audio_podcast`.
    - ثبت خودکار `AdminActionLog` در `admin_update_widget`.
  - `backend/app/api/widgets.py` (`141L`): ۵ endpoint جدید (روتر ادمین self-guarded با `dependencies=[Depends(_admin.require_admin)]`، روتر کاربر با `require_student` که نقش `guardian` را با `403` مسدود می‌کند):
    1. `GET /api/v1/dashboard/widgets`
    2. `PUT /api/v1/dashboard/layout`
    3. `POST /api/v1/dashboard/layout/reset`
    4. `GET /api/v1/admin/widgets` *(با پشتیبانی از `preview_role` و `preview_plan`)*
    5. `PUT /api/v1/admin/widgets/{widget_key}`
  - `backend/tests/test_phase3_widgets.py` (`676L`): ۵ تست جامع (سید idempotent، تجمیع واقعی ۱۱ ویجت، فیلتر نقش/پلن/قابلیت + اعتبارسنجی چیدمان + `admin_action_logs`، رفت‌وبرگشت Alembic `a8b9c0d1e2f3`، کاربر جدید بدون داده ساختگی + سقف `<= 24` کوئری SQL + `403` برای `guardian`).
- **فایل‌های ویرایش‌شده:** `backend/app/models/__init__.py`، `backend/app/main.py`.

### `T3.2` — ۶ ویجت هسته دانش‌آموز + `WidgetFrame` + گرید ۳ ستونه RTL (`VERIFIED`)
- **فایل‌های جدید:**
  - `frontend/lib/dashboardWidgets.ts` (`322L`): تایپ‌های کامل کلاینت/ادمین و توابع `fetchDashboardWidgets`، `saveDashboardLayout` و `resetDashboardLayout` با `ensureCsrfToken` و `detailToMessage`.
  - `frontend/components/widgets/WidgetFrame.tsx` (`183L`): قاب مشترک ویجت‌ها با آیکون، نشانگر قفل `is_pinned`، کنترل‌های دسترس‌پذیر حالت ویرایش (جابه‌جایی بالا/پایین، تغییر ستون `۱`/`۲`/`۳`، مخفی‌سازی)، و وضعیت‌های استاندارد `WidgetEmptyState`، `WidgetErrorState` (+ دکمه تلاش مجدد) و `WidgetSkeletonGrid`.
  - **۶ ویجت هسته:**
    1. `IdentityWidget.tsx` (`81L`) — پایه، شاخه، رشته و سال تحصیلی از `student_academic_profiles` (قفل‌شده `is_pinned`) + لینک `/app/account/profile`.
    2. `ContinueWidget.tsx` (`126L`) — آخرین گفت‌وگو/آزمون واقعی از `chat_sessions` / `exams` (قفل‌شده `is_pinned`).
    3. `TodayWidget.tsx` (`107L`) — تعداد واقعی فلش‌کارت سررسید، اشتباه حل‌نشده و آزمون فعال با لینک/اکشن مستقیم.
    4. `MyBooksWidget.tsx` (`49L`) — کتاب‌های آماده مطالعه متناسب با پایه/رشته از `books` با لینک `/app/study/[bookId]`.
    5. `MasterySummaryWidget.tsx` (`69L`) — درصد تسلط واقعی و فصل‌های رصدشده از `mastery_chapter_progress` (در نبود داده: وضعیت خالی صادقانه بدون `٪`).
    6. `DueFlashcardsWidget.tsx` (`65L`) — شمارش واقعی SM-2 (`due`/`new`/`mastered`) و دسته‌ها از `flashcard_reviews` با لینک `/app/flashcards`.

### `T3.3` — ۵ ویجت تکمیلی + شخصی‌سازی چیدمان و Auto-Hide قابلیت‌ها (`VERIFIED`)
- **۵ ویجت تکمیلی:**
  7. `RecentExamsWidget.tsx` (`78L`) — آزمون‌های فعال/ارسال‌شده و میانگین آمادگی واقعی با قابلیت ادامه مستقیم آزمون.
  8. `MistakesWidget.tsx` (`76L`) — اشتباهات حل‌نشده (`status != "mastered"`) با deep-link دقیق به صفحه چاپی کتاب (`/app/study/[bookId]?page=N`).
  9. `SavedNotebookWidget.tsx` (`77L`) — دفترچه‌های یادگیری و تعداد بلاک‌های واقعی با لینک `/app/notebook`.
  10. `PlanQuotaWidget.tsx` (`65L`) — پلن فعلی، توکن کل/باقی‌مانده/مصرف امروز (`get_user_today_tokens`) و روزهای باقی‌مانده (آماده توسعه به دفترکل AI Credit در فاز ۷).
  11. `SmartSuggestionsWidget.tsx` (`148L`) — استریک واقعی از `learning_events`، پیشنهادهای مبتنی بر داده واقعی و بخش پادکست‌های اخیر (که با خاموش‌شدن قابلیت `audio_podcast` به‌صورت خودکار مخفی می‌شود).
- **ارتقای `frontend/components/StudentHomeDashboard.tsx` (`570L`) و `frontend/app/student-redesign.css`:**
  - گرید ۳ ستونه RTL واکنش‌گرا (`3` ستون دسکتاپ، `2` ستون `<=1080px`، `1` ستون `<=760px`).
  - نوار ابزار «شخصی‌سازی داشبورد»: جابه‌جایی بالا/پایین، تغییر ستون، مخفی‌کردن ویجت‌های غیرقفل‌شده (دکمه مخفی برای ویجت‌های `is_pinned` غیرفعال است)، نوار چیپ‌های بازگردانی «ویجت‌های مخفی» و دکمه «بازنشانی پیش‌فرض» (`POST /api/v1/dashboard/layout/reset`).
  - حفظ کامل سازگاری با حالت مهمان و تست‌های قبلی `StudentHomeDashboard.test.tsx` (`8/8` سبز).
  - رعایت کامل قوانین React 19 ESLint (`react-hooks/set-state-in-effect` بدون فراخوانی `setState` همگام در `useEffect`).
- **تست جدید:** `frontend/tests/DashboardWidgets.test.tsx` (`525L`, **۴ تست** شامل رندر ۱۱ ویجت با لینک و اکشن، قفل `is_pinned` + مخفی/ذخیره/بازنشانی، خاموش‌بودن `audio_podcast` + retry روی خطای `503`، و وضعیت‌های خالی صادقانه بدون `٪` + جابه‌جایی بالا و ذخیره ترتیب).

### `T3.4` — `Widget Manager` در پنل مدیریت `/admin?tab=widgets` (`VERIFIED`)
- **فایل جدید:** `frontend/components/AdminWidgetsPanel.tsx` (`592L`):
  - نمایش آمار زنده (کل ویجت‌ها، فعال، قفل‌شده).
  - **پیش‌نمایش زنده ساختار هر نقش و پلن** (`GET /api/v1/admin/widgets?preview_role=...&preview_plan=...`) با نمایش دقیق دلیل مخفی‌بودن هر ویجت از سمت سرور (`disabled_globally`، `role_restricted`، `plan_restricted`، `capability_disabled` و ...).
  - کارت مدیریت هر ۱۱ ویجت با کلیدهای فعال/غیرفعال (`is_enabled`)، قفل (`is_pinned`)، عنوان فارسی، ستون پیش‌فرض (`1`–`3`)، عرض (`span`)، ترتیب (`default_order`)، انتخاب قابلیت پیش‌نیاز (`required_capability` با نشانگر `(OFF)` در صورت خاموش‌بودن)، چک‌باکس‌های `allowed_roles` و `allowed_plans`، ذخیره با CSRF و پیام موفقیت/خطای درون‌خطی و مدیریت `401`.
- **اتصال به مسیریابی ادمین:** `frontend/components/AdminSideNav.tsx`، `frontend/components/adminTabMetadata.ts`، `frontend/app/admin/page.tsx`.
- **تست جدید:** `frontend/tests/AdminWidgetsPanel.test.tsx` (`181L`, **۲ تست** شامل تغییر وضعیت/قفل/ستون/ترتیب، `PUT`، پیش‌نمایش نقش، خطای `422` درون‌خطی و `onUnauthorized` روی `401`) همراه با عبور کامل `adminNav.test.tsx` (`8/8`) و `adminTabMetadata.test.ts` (`2/2`).

---

## ۳. شواهد کامل اجرای تست‌ها و راستی‌آزمایی

| دستور اجراشده | نتیجه واقعی | وضعیت |
|---|---|---|
| `.venv/bin/python -m compileall -q app scripts alembic/versions` | `exit 0` | **`VERIFIED`** |
| OpenAPI diff vs `/tmp/darsyar_routes_before_p3.txt` (`302` ops) | **`307 ops` (`+5 / -0`)** | **`VERIFIED`** |
| `.venv/bin/alembic heads` | `a8b9c0d1e2f3 (head)` — `39` مایگریشن | **`VERIFIED`** |
| `.venv/bin/pytest -q --tb=short` (کل بک‌اند) | **`788 passed, 15 skipped, 7 warnings in 372.63s`** (`0 failed`) | **`VERIFIED`** |
| `npm run lint` (`eslint .`) | **`0 errors, 0 warnings`** | **`VERIFIED`** |
| `npx tsc --noEmit` | **`0 errors`** | **`VERIFIED`** |
| `npm test` (`vitest run` — کل فرانت‌اند) | **`50 passed (50)` files / `300 passed (300)` tests in `79.42s`** (`0 failed`) | **`VERIFIED`** |
| `npm run build` (`next build` — Next.js 16.4.6 Turbopack) | **`Compiled successfully` · `43/43` static pages** | **`VERIFIED`** |

> **موارد `SKIPPED/BLOCKED` محلی (شفافیت):** ۱۵ تست بک‌اند نیازمند daemonهای زنده PostgreSQL / Redis / محیط staging فیزیک ۳ هستند که در این sandbox نصب نیستند؛ وضعیت آن‌ها تغییری نسبت به فازهای ۰ تا ۲ نداشته و تا اجرا در محیط دارای PostgreSQL/Redis `SKIPPED` باقی می‌مانند.

---

## ۴. به‌روزرسانی مستندات هم‌راستا
- `.kilocode/rules/architecture.md` — هم‌ترازی آمار مخزن (`39` مایگریشن، `307` عملیات OpenAPI، `76` جدول، `37` API، `72` سرویس، ۱۱ ویجت + `/admin?tab=widgets`).
- `docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md` — به‌روزرسانی جدول پیگیری زنده (`T3.1`–`T3.4` → **`VERIFIED`**).
- `docs/audit/GAP_ANALYSIS.md` — تغییر وضعیت ردیف‌های ۸ (داشبورد ۱۱ ویجتی) و ۹ (`Widget Manager` ادمین) به **`VERIFIED` (واحد/SQLite)**.

---

## ۵. گام بعدی پیشنهادی (در انتظار تصمیم شما)
با تکمیل ۱۰۰٪ **فاز ۰ تا فاز ۳**، گزینه‌های بعدی مطابق `docs/audit/IMPLEMENTATION_ROADMAP.md` عبارت‌اند از:
1. **تدوین برنامه اجرایی دقیق و شروع فاز ۴:** ارتقای AI Gateway (`Circuit Breaker` + روتینگ مدل‌های پادکست) و `Agent Studio` (۸ ایجنت) در پنل مدیریت و بک‌اند.
2. **اجرای مستقل تصمیم سیاستی #۲ (گیت تأیید انسانی QA برای انتشار کتاب‌های درسی)** یا ادغام آن در فاز ۵ (خط لوله اینجست چندرسانه‌ای و صف QA انسانی).
3. **بازبینی/ثبت `git commit`** تغییرات انباشته فازهای ۰ تا ۳ روی شاخه فعلی `arena/40e89e32-test01` (در صورت تأیید شما).
