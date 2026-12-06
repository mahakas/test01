# گزارش تکمیل فاز ۱۰ — پنل معلم، پنل والد، برنامه‌ریز مطالعه، تخته سفید و مرکز اعلان‌ها (`PHASE_10_REPORT.md`)

- **تاریخ:** 2026-12-06
- **شاخه:** `arena/40e89e32-test01` (پایه `main` `832ad24` · کامیت قبلی فاز ۹: `9cfd1d8`)
- **وضعیت:** **`VERIFIED`** (همهٔ گیت‌های بک‌اند، مایگریشن Alembic، OpenAPI، فرانت‌اند و بیلد تولید سبز)

---

## ۱. خلاصهٔ اجرایی و معیارهای کلیدی

فاز ۱۰ (`T10.1` تا `T10.5` از `docs/audit/IMPLEMENTATION_ROADMAP.md`) وعدهٔ **سه نقش واقعی و ایزوله** (`student`، `teacher`، `guardian`) را در کنار ابزارهای کلیدی تجربهٔ مطالعه (برنامه‌ریز هوشمند هفتگی، تخته سفید تعاملی متصل به Vision Solver و مرکز اعلان‌های مقید به ترجیحات کاربر) تکمیل کرد.

| شاخص | پیش از فاز ۱۰ (`9cfd1d8`) | پس از فاز ۱۰ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | `369` | **`414`** | **`+45 / -0`** (صفر مسیر حذف‌شده) |
| جداول ORM | `94` | **`104`** | **`+10`** |
| مایگریشن‌های Alembic | `46` (`e3f4a5b6c7d8`) | **`47` (`f4a5b6c7d8e9`)** | **`+1`** (تک‌سرشاخه، **۰ drift**) |
| فایل‌های `backend/app/**/*.py` | `177` | **`186`** | `+9` |
| ماژول‌های `backend/app/services/*.py` | `89` (`88` غیر `__init__`) | **`93` (`92` غیر `__init__`)** | `+4` |
| ماژول‌های `backend/app/api/*.py` | `43` (`42` غیر `__init__`) | **`47` (`46` غیر `__init__`)** | `+4` |
| صفحات Next.js (`page.tsx`) | `46` | **`50`** | **`+4`** (`/app/{teacher,classes,planner,notifications}`) |
| ریدایرکت‌های legacy (`lib/appRoutes.ts` ↔ `next.config.ts`) | `15` | **`19`** | **`+4`** (`/{teacher,classes,planner,notifications}`) |
| تب‌های پنل ادمین (`ADMIN_TAB_KEYS`) | `23` | **`24`** | **`+1`** (`classrooms`) |

---

## ۲. دستاوردها به تفکیک تسک‌های فاز ۱۰

### `T10.1` — پنل معلم، کلاس‌های دانش‌آموز و نظارت ادمین
- **دیتابیس (`roles_hub.py` + `f4a5b6c7d8e9`):** جداول `classrooms`، `classroom_members`، `assignments` و `assignment_submissions`.
- **گارد دسترسی (`api/dependencies.py`):** افزودن `require_teacher` (`teacher` / `admin` / `super_admin`؛ سایر نقش‌ها `403`).
- **سرویس (`services/teacher_service.py`) و روتر (`api/teacher.py`):**
  - ایجاد/ویرایش/آرشیو کلاس، تولید کد عضویت یکتا (`DR-XXXXXX`) و بازتولید کد (باطل‌کردن فوری کد قبلی).
  - عضویت دانش‌آموز (`/api/v1/classes/join` بدون افشای `join_code`)، مشاهدهٔ فهرست اعضا و حذف دانش‌آموز.
  - تعریف/انتشار تکلیف و آزمون کلاسی با ارسال اعلان خودکار به اعضای فعال، ارسال پاسخ دانش‌آموز (و نمره‌دهی خودکار هنگام اتصال `exam_session_id` ثبت‌شده)، نمره‌دهی و بازخورد معلم با کنترل بازهٔ `[0, max_score]` و ارسال اعلان به دانش‌آموز.
  - **کارنامهٔ جمعی کلاس** (`GET /api/v1/teacher/classrooms/{id}/report`) با محاسبهٔ واقعی میانگین از ۲۰، نرخ تحویل تکالیف و نقاط ضعف جمعی کلاس از جدول واقعی `bkt_skill_states`.
  - **ایزوله‌سازی کامل IDOR:** تمام عملیات معلم به `classroom.teacher_id == current_user.id` و عملیات دانش‌آموز به عضویت فعال مقید هستند و در صورت عدم مالکیت/عضویت `404` برمی‌گردانند (ضد enumeration).
- **نظارت ادمین (`api/admin_classrooms.py` + `AdminClassroomsPanel.tsx`):** تب ۲۴ام ادمین (`/admin?tab=classrooms`) با گارد مستقیم `Depends(_admin.require_admin)` و ثبت `log_admin_action` برای آمار کلی، آرشیو/بازگردانی کلاس‌ها، نظارت و لغو اتصالات والد-فرزند، و ارسال اطلاعیهٔ همگانی مقید به ترجیحات کاربران.
- **فرانت‌اند:** `TeacherWorkspace.tsx` (`/app/teacher`) و `StudentClassesWorkspace.tsx` (`/app/classes`).

### `T10.2` — پنل والد / ولی با اتصال امن دوطرفه و سقف واقعی AI Credit
- **دیتابیس:** جدول `parent_student_links` با فیلدهای `verification_code_hash` (SHA-256)، `code_expires_at` (TTL ۲۴ ساعته)، `failed_attempts` (سقف ۵ تلاش)، `daily_credit_limit`، `monthly_credit_limit`، `alert_on_low_score` و `alert_on_credit_pct`.
- **سرویس (`services/parent_service.py`) و روتر (`api/parent.py`):**
  - ارتقای `GET /api/v1/parent/me` به‌صورت سازگار با گذشته (`linking.enabled: true` + `linked_students` + `pending_links`).
  - **جریان تأیید دوطرفه:** والد شماره موبایل دانش‌آموز را ثبت می‌کند (`POST /api/v1/parent/links`) ← کد ۶ رقمی **هرگز** به والد برگردانده نمی‌شود و صرفاً در صندوق اعلان درون‌برنامه‌ای دانش‌آموز قرار می‌گیرد ← تا زمان تأیید صریح دانش‌آموز (`POST /api/v1/parent/student/links/{id}/respond`) هیچ داده‌ای (حتی `student_id` و نام) نمایش داده نمی‌شود و همهٔ مسیرهای گزارش/سقف `404` می‌دهند.
  - **گزارش پیشرفت هفتگی واقعی** (`GET /api/v1/parent/children/{id}/report`): آمار آزمون‌های ۷ روز اخیر و میانگین از ۲۰، تعداد مرور فلش‌کارت (FSRS)، اشتباهات حل‌نشده، درصد انجام برنامه‌ریز هفتگی، نقاط ضعف و قوت از `bkt_skill_states`، موجودی و مصرف روزانه/ماهانه از `ai_credit_wallets` و `ai_credit_ledger` و هشدارهای هوشمند افت نمره / آستانهٔ مصرف.
  - **اعمال واقعی سقف مصرف AI Credit:** تعریف `ParentCreditLimitError(InsufficientCreditsError)` و فراخوانی `check_parent_credit_cap` درون `credit_ledger_service.reserve_credits`؛ هر رزرو مازاد بر سقف روزانه یا ماهانهٔ سخت‌گیرانه‌ترین والد فعال به‌صورت اتمیک مسدود می‌شود.
  - لغو اتصال توسط دانش‌آموز، والد یا ادمین (`DELETE /api/v1/parent/links/{id}`) با قطع فوری دسترسی.
- **فرانت‌اند (`app/app/parent/page.tsx`):** پوستهٔ مستقل و واکنش‌گرا (موبایل‌محور) برای والدین با زنگ اعلان در هدر، فرم اتصال دوطرفه، سوییچر فرزندان، کارت‌های KPI، هشدارها، نقاط ضعف BKT و فرم تنظیم سقف AI Credit (با حفظ ۱۰۰٪ قراردادهای `ParentPortal.test.tsx`).

### `T10.3` — برنامه‌ریز مطالعهٔ هفتگی متصل به ویجت «برنامه امروز»
- **دیتابیس:** جداول `study_plans`، `study_plan_tasks` و `study_exam_targets`.
- **سرویس (`services/planner_service.py`) و روتر (`api/planner.py`):**
  - CRUD کامل برنامه‌ها، فعالیت‌ها و تاریخ امتحانات پیشِ‌رو.
  - **مولد هوشمند قطعی ۷روزه** (`POST /api/v1/planner/plans/generate`) مبتنی بر شواهد واقعی دیتابیس: فلش‌کارت‌های سررسید (FSRS)، اشتباهات باز (`mistake_bank_items`)، ضعیف‌ترین مهارت‌های `bkt_skill_states`، تکالیف کلاسی ارسال‌نشده و نزدیک‌ترین هدف امتحانی.
- **اتصال به داشبورد (`widget_service.py` + `TodayWidget.tsx` + `StudentHomeDashboard.tsx`):** غنی‌سازی `today_plan` با **یک کوئری تجمیعی واحد** (`planned_tasks_total`, `planned_tasks_done`, `planned_tasks_pending`, `planned_minutes_today`, `next_exam`) ضمن حفظ سقف `<= 24` کوئری تست `test_phase3_widgets.py`.
- **فرانت‌اند:** `PlannerWorkspace.tsx` (`/app/planner`).

### `T10.4` — تخته سفید تعاملی و بازیابی cursor استریم
- **`InteractiveWhiteboard.tsx`:** تخته سفید HTML5 Canvas با `PointerEvents` (موس و لمسی)، ابزارهای قلم، ماژیک هایلایت، پاک‌کن، تغییر رنگ و ضخامت، پس‌زمینهٔ شطرنجی/خط‌دار/ساده، undo/پاک‌کردن و خروجی واقعی PNG `Blob` متصل به `POST /api/v1/tutor/ask-image` (`grade_number`, `book_id`, `major_code`, `mode="problem_solver"`).
- **`ImmersiveReader.tsx` (`/app/study/[bookId]`):** دکمهٔ باز/بستن split-screen تخته سفید و تزریق خودکار پاسخ حلّال تصویری به گفتگوی کتاب + خواندن و بازیابی/پاک‌سازی checkpoint ذخیره‌شده در `sessionStorage` از `lib/tutorStream.ts` (`readSavedTutorStream` / `clearSavedTutorStream`).

### `T10.5` — مرکز اعلان‌ها (Inbox + کانال تحویل مقید به ترجیحات)
- **دیتابیس:** جداول `notifications` و `notification_deliveries`.
- **سرویس (`services/notification_service.py`) و روتر (`api/notifications.py`):**
  - قابل دسترسی برای **هر ۳ نقش** (`require_authenticated_user`) با ایزوله‌سازی سخت `user_id == current_user.id`.
  - اتصال مستقیم به ۵ کلید واقعی `user.preferences["notifications"]` (`/app/account/settings/notifications`): `email_updates`، `usage_alerts`، `plan_expiry_reminders`، `exam_reminders`، `security_alerts`.
  - هنگام خاموش بودن یک دسته، ارسال **به‌طور کامل متوقف** می‌شود (`suppressed=True`، صفر ردیف خوانده‌نشده جدید) و هنگام خاموش بودن `email_updates` در یک دستهٔ فعال، کانال `in_app` با `sent` و کانال `email` با `skipped_preference` در `notification_deliveries` ثبت می‌شوند. (صرفاً کد تأیید دوطرفهٔ والد `bypass_preference=True` دارد.)
- **فرانت‌اند:** `NotificationBell.tsx` در هدر `AccountShell.tsx` و `/app/parent`، `NotificationsWorkspace.tsx` (`/app/notifications` شامل فرم تأیید دوطرفهٔ کد ۶ رقمی والد برای دانش‌آموزان و دکمهٔ تست ارسال) و افزودن `/app/notifications` به allowlist نقش `guardian` در `AppProvider.tsx`.

---

## ۳. شواهد راستی‌آزمایی و تست‌ها (اجرای مستقیم)

| گیت / آزمون | فرمان | نتیجه |
|---|---|---|
| نحو پایتون | `backend/.venv/bin/python -m compileall -q backend/app` | **PASS (exit 0)** |
| چرخهٔ کامل Alembic | `alembic upgrade head && alembic downgrade e3f4a5b6c7d8 && alembic upgrade head` | **PASS** |
| بررسی Drift فاز ۱۰ | `alembic check` (فیلتر جداول فاز ۱۰) | **`ZERO P10 DRIFT`** |
| مقایسهٔ OpenAPI | `comm` مقابل `/tmp/darsyar_routes_before_p10.txt` | **`369 → 414` (`+45 / -0`)** |
| گارد ادمین تمام مسیرها | `pytest -q -k test_every_admin_operation_carries_require_admin` | **`1 passed`** |
| تست‌های جدید فاز ۱۰ (BE) | `pytest -q tests/test_phase10_roles_hub.py` | **`5 passed`** (RBAC، IDOR کلاس، IDOR خانواده + کد ۶ رقمی + `ParentCreditLimitError`، برنامه‌ریز + `today_plan`، توقف اعلان هنگام خاموش بودن ترجیح) |
| کل suite بک‌اند | `backend/.venv/bin/pytest -q` | **`844 passed, 15 skipped, 0 failed` (`550.69s`)** |
| TypeScript | `rm -rf frontend/.next && npx tsc --noEmit` | **PASS (`0` خطا)** |
| ESLint سخت‌گیرانه | `npx eslint --max-warnings=0 .` | **PASS (`0` خطا، `0` هشدار)** |
| Vitest (فرانت‌اند) | اجرای کامل `npx vitest run` (`56/58`, `328/332`) + اجرای هدفمند پس از رفع ۲ تست (`ParentPortal`, `AdminExamsPanel`, `Phase10RolesHub` → `3/3`, `13/13`) | **موثر: `58/58` فایل، `332/332` تست PASS** |
| بیلد تولید Next.js | `npm run build` (Next.js 16.4.6 Turbopack) | **PASS (`50/50` static pages)** |

> **نکتهٔ محدودیت محیط محلی:** ۱۵ تست `skipped` در بک‌اند مربوط به سرویس‌های بیرونی غایب در sandbox (PostgreSQL، Redis، Docker، MinIO، ClamAV) هستند. ارسال SMS/ایمیل واقعی غیر-OTP نیز با آداپتور لاگ امن ثبت می‌شود و اتصال به صورتحساب واقعی پیامک در **فاز ۱۱ (SMS Wallet)** انجام خواهد شد.

---

## ۴. مسیرهای API افزوده‌شده (`+45` عملیات، `0` حذف)

- **معلم (`/api/v1/teacher/*` — ۱۱ عملیات):** `GET /me`, `GET/POST /classrooms`, `PATCH /classrooms/{id}`, `GET /classrooms/{id}/members`, `DELETE /classrooms/{id}/members/{student_id}`, `GET/POST /classrooms/{id}/assignments`, `GET /assignments/{id}/submissions`, `POST /submissions/{id}/grade`, `GET /classrooms/{id}/report`
- **کلاس‌های دانش‌آموز (`/api/v1/classes/*` — ۴ عملیات):** `POST /join`, `GET ""`, `GET /{id}/assignments`, `POST /assignments/{id}/submit`
- **نظارت ادمین (`/api/v1/admin/classrooms/*` — ۶ عملیات):** `GET /overview`, `GET ""`, `PATCH /{id}`, `GET /parent-links`, `POST /parent-links/{id}/revoke`, `POST /notifications/broadcast`
- **والد و تأیید دانش‌آموز (`/api/v1/parent/*` — ۷ عملیات جدید + ارتقای `GET /me`):** `POST /links`, `DELETE /links/{id}`, `GET /children/{id}/report`, `PATCH /children/{id}/limits`, `GET /children/{id}/alerts`, `GET /student/links`, `POST /student/links/{id}/respond`
- **برنامه‌ریز مطالعه (`/api/v1/planner/*` — ۱۱ عملیات):** `GET/POST /plans`, `POST /plans/generate`, `DELETE /plans/{id}`, `POST /plans/{id}/tasks`, `PATCH/DELETE /tasks/{id}`, `GET/POST /exam-targets`, `DELETE /exam-targets/{id}`, `GET /today`
- **مرکز اعلان‌ها (`/api/v1/notifications/*` — ۶ عملیات):** `GET ""`, `GET /unread-count`, `POST /{id}/read`, `POST /read-all`, `DELETE /{id}`, `POST /test-dispatch`
