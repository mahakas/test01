# گزارش تکمیل فاز ۱۲ — مدرسه والدین (Parent School: `T12.1`–`T12.3`)

- **تاریخ:** 2026-12-06
- **شاخه:** `arena/40e89e32-test01` (پایهٔ فاز ۱۱: `8d67276`)
- **وضعیت:** **`VERIFIED` — آمادهٔ کامیت و پوش**
- **بسته‌شدن شکاف نقشه راه:** ردیف **۳۶** در `docs/audit/GAP_ANALYSIS.md` (`NOT IMPLEMENTED` → `VERIFIED (فاز ۱۲ — T12.1–T12.3)`).

---

## ۱. خلاصهٔ اجرایی

در فاز ۱۲، سامانهٔ کامل **مدرسه والدین (Parent School)** درسیار شامل لایهٔ داده، سیستم مدیریت محتوای ادمین (CMS)، تجربهٔ یادگیری اختصاصی والدین و دستیار **مشاور هوشمند والدین (`parent_advisor`)** مجهز به **سپر ایمنی روانشناختی و تربیتی** بدون هیچ تغییر شکننده در APIهای قبلی (`+18/-0`) پیاده‌سازی و به‌طور کامل راستی‌آزمایی شد.

| شاخص کلیدی | پیش از فاز ۱۲ (`8d67276`) | پس از فاز ۱۲ | تغییر |
|---|---:|---:|---:|
| OpenAPI Operations | 427 | **445** | **+18 / -0** |
| جداول ORM | 108 | **111** | **+3** |
| مایگریشن‌های Alembic | 48 (`f8a9b0c1d2e3`) | **49 (`f9a0b1c2d3e4`)** | **+1** (تک‌شاخه، برگشت‌پذیر) |
| فایل‌های `backend/app/**/*.py` | 189 | **193** | **+4** |
| ماژول‌های `app/services/` (شامل `__init__`) | 94 (93 ماژول) | **95 (94 ماژول)** | **+1** |
| ماژول‌های `app/api/` (شامل `__init__`) | 48 (47 ماژول) | **50 (49 ماژول)** | **+2** |
| صفحات Next.js (`page.tsx`) | 50 | **52** | **+2** (`/app/parent/school`, `/admin/parent-school`) |
| تب‌های سایدبار ادمین | 25 | **26** | **+1** (`"parent_school"`) |
| تست‌های Backend (`pytest -q`) | 849 passed / 15 skipped | **853 passed / 15 skipped / 0 failed** | **+4 تست یکپارچه** |
| تست‌های Frontend (`vitest run`) | 59 فایل / 336 تست | **60 فایل / 340 تست** | **+1 فایل / +4 تست** |

---

## ۲. پیاده‌سازی به تفکیک تسک‌ها

### `T12.1` — مدل‌های داده و مایگریشن برگشت‌پذیر
- **`backend/app/models/parent_school.py`** (ثبت‌شده در `app/models/__init__.py`):
  - `parent_school_courses`: شناسهٔ یکتای `slug`، عنوان/زیرعنوان/توضیحات فارسی، `cover_image_url`، دسته‌بندی (`exam_anxiety`, `study_habits`, `parenting`, `motivation`, `digital_wellbeing`, `communication`)، گروه سنی (`all`, `elementary`, `middle_school`, `high_school`, `konkoor`)، بازهٔ پایه (`min_grade`..`max_grade`)، مدت تقریبی، سطح دشواری، محدودیت‌های `allowed_plans_json` و `allowed_roles_json`، وضعیت (`draft`/`published`/`archived`)، `is_featured`، `author_name`، متن سلب‌مسئولیت ایمنی و `published_at`.
  - `parent_school_lessons`: وابسته به دوره (`ON DELETE CASCADE`)، نوع محتوا (`article`, `video`, `audio`, `file`, `checklist`, `quiz`, `mixed`)، `body_md`، `media_url` / `media_kind`، `attachment_url` / `attachment_title_fa`، ساختار JSON چک‌لیست و آزمونک (`checklist_json`, `quiz_json`)، `duration_minutes`، `sort_order`، پرچم پیش‌نمایش رایگان `is_preview` و `is_published`.
  - `parent_school_progress`: پیگیری پیشرفت واقعی هر والد با قید یکتای **`(user_id, lesson_id)`** (`status`، آیتم‌های تیک‌خورده، پاسخ‌های آزمونک، `quiz_score_pct`، `quiz_attempts`، `time_spent_seconds`، `reflection_note` خصوصی، `completed_at`).
- **`backend/alembic/versions/f9a0b1c2d3e4_phase12_parent_school.py`**: مایگریشن idempotent روی `f8a9b0c1d2e3` همراه با `server_default` استاندارد برای تمام فیلدهای `Boolean` و تست کامل چرخهٔ `upgrade head → downgrade f8a9b0c1d2e3 → upgrade head`.

### `T12.2` — سیستم مدیریت محتوای ادمین (CMS) + آزمایشگاه ایمنی
- **`backend/app/api/admin_parent_school.py`** (۱۱ مسیر زیر `/api/v1/admin/parent-school/*` با `Depends(_admin.require_admin)` و ثبت ممیزی `log_admin_action`):
  - `GET /overview` — آمار لحظه‌ای دوره‌ها، درس‌ها، والدین فعال، درس‌های تکمیل‌شده، میانگین آزمونک و نشست‌های مشاور.
  - `GET /courses`، `POST /courses`، `GET /courses/{course_id}`، `PATCH /courses/{course_id}`، `DELETE /courses/{course_id}` (حذف صریح درس‌ها و رکوردهای پیشرفت جهت تضمین سازگاری با SQLite بدون `PRAGMA foreign_keys`).
  - `POST /courses/{course_id}/lessons`، `PATCH /lessons/{lesson_id}`، `DELETE /lessons/{lesson_id}`.
  - `POST /seed-samples` — درج idempotent دو دورهٔ نمونهٔ فارسی (`exam-calm-support` آزاد با ۳ درس و `independent-study-habits` ویژهٔ `professional`/`premium` با ۲ درس شامل پیش‌نمایش رایگان).
  - `POST /advisor/safety-test` — آزمایشگاه تست مستقیم سپر ایمنی مشاور والدین.
- اعتبارسنجی امنیتی ورودی‌ها: رد نشانی‌های ناامن (`javascript:`, `data:`, `//`)، کنترل بازهٔ پایه (`min_grade <= max_grade`)، یکتایی `slug` (`409`)، اعتبارسنجی `correct_index` در آزمونک‌ها و نمایش کلید پاسخ **فقط** در endpoint ادمین.
- رابط کاربری ادمین:
  - **`frontend/components/AdminParentSchoolPanel.tsx`**
  - مسیر اختصاصی **`/admin/parent-school`** (`frontend/app/admin/parent-school/page.tsx` با پوشش `AdminGate`)
  - تب **۲۶ام** سایدبار ادمین **`"parent_school"`** (`/admin?tab=parent_school`) همگام‌سازی‌شده ۱:۱ در `AdminSideNav.tsx`، `adminTabMetadata.ts` و `app/admin/page.tsx`.

### `T12.3` — تجربهٔ یادگیری والدین + مشاور هوشمند (`Parent Advisor`) با سپر ایمنی
- **`backend/app/api/parent_school.py`** (۷ مسیر زیر `/api/v1/parent/school/*` با گارد `require_guardian` — نقش‌های `student` و `teacher` پاسخ `403` و کاربر ناشناس `401` دریافت می‌کنند):
  - `GET /courses` (با auto-seed اختیاری روی کاتالوگ خالی، فیلتر موضوع/گروه سنی/پایه/جستجو، برچسب پیشنهادی هوشمند بر اساس `User.grade_level` فرزندان متصل در `parent_student_links` و ارزیابی دسترسی پلن با پشتیبانی از نگاشت پلن‌های قدیمی فاز ۱۱ از طریق `plan_matches_allowed_list` بدون تغییر `user.plan_code`).
  - `GET /courses/{course_id}` و `GET /lessons/{lesson_id}` (حذف سخت `correct_index` و `explanation_fa` از آزمونک‌ها؛ باز بودن درس `is_preview=true` حتی در دوره‌های قفل‌شده و `403` روی درس‌های غیرپیش‌نمایش).
  - `PUT /lessons/{lesson_id}/progress` (ذخیرهٔ چک‌لیست فیلترشده روی شناسه‌های معتبر، زمان مطالعه، یادداشت خصوصی و محاسبهٔ درصد پیشرفت دوره).
  - `POST /lessons/{lesson_id}/quiz` (تصحیح سمت سرور، بازخورد آموزشی به ازای هر سؤال، حد نصاب قبولی ۶۰٪ و تکمیل خودکار درس در صورت قبولی).
  - `GET /progress/summary` (آمار واقعی دوره‌ها و درس‌های تکمیل‌شده، مجموع دقیقه مطالعه و میانگین آزمونک).
  - `POST /advisor/ask` — اتصال به ایجنت `parent_advisor` (فاز ۴، با حفظ قید `len(SEED_AGENTS) == 8`):
    - **`crisis_referral` (بحرانی):** تشخیص نشانه‌های خودکشی/خودآزاری/کودک‌آزاری (فارسی و انگلیسی)، **bypass فوری LLM** و ارائهٔ شماره‌های رسمی ایران (**۱۲۳** اورژانس اجتماعی، **۱۴۸۰** صدای مشاور بهزیستی، **۱۱۵** اورژانس پزشکی، **۱۱۰** پلیس).
    - **`clinical_disclaimer`:** منع تشخیص بالینی (ADHD، افسردگی، اوتیسم و...) و منع تجویز/تغییر دارو + پیشنهاد تماس با **۱۴۸۰**.
    - **`positive_discipline_reframe`:** رد قاطع تنبیه بدنی، تحقیر و تهدید و بازچهارچوب به تربیت حمایتی.
    - **`privacy_preserved`:** خودداری از افشای متن کلمه‌به‌کلمهٔ چت خصوصی دانش‌آموز (فقط آمار تجمیعی ۷ روزه از `parent_service.get_child_weekly_report`).
    - **ایزوله‌سازی IDOR:** ارسال `student_id` نامرتبط برای والد پاسخ **`404`** می‌دهد.
    - **ممیزی کامل:** ثبت هر پرسش در `agent_execution_traces` با `agent_key="parent_advisor"` و `trigger_source="parent_school"`.
    - در محیط تولید با کلید/آدرس واقعی LLM، از `ai_gateway.complete_text_via_gateway` عبور می‌کند و در حالت demo/آفلاین پاسخ ساختارمند فارسی (`guided_advisor`) برمی‌گرداند.
- رابط کاربری والدین:
  - **`frontend/components/ParentSchoolWorkspace.tsx`** و مسیر **`/app/parent/school`** (طراحی RTL واکنش‌گرا بدون `dangerouslySetInnerHTML`، بنر ثابت سلب‌مسئولیت روانشناختی، نوار KPI، فیلترها، نمایشگر سرفصل و درس، لینک ارتقای پلن به `/app/account/upgrade`، چک‌لیست و آزمونک تعاملی، یادداشت خصوصی و پنل مشاور هوشمند با دکمه‌های تماس `tel:123` / `tel:1480`).
  - افزودن دکمهٔ مستقیم «مدرسه والدین و مشاور» در هدر **`/app/parent`** بدون تغییر پوشش `AccountShell` (حفظ کامل سازگاری `ParentPortal.test.tsx`).

---

## ۳. نتایج واقعی راستی‌آزمایی و تست‌ها

| دروازه بررسی | دستور اجراشده | نتیجه |
|---|---|---|
| Python Compile | `python -m compileall -q app alembic/versions/f9a0b1c2d3e4_phase12_parent_school.py` | **PASS** (0 خطا) |
| چرخهٔ Alembic | `alembic upgrade head && alembic downgrade f8a9b0c1d2e3 && alembic upgrade head` | **PASS** (`f9a0b1c2d3e4 (head)`) |
| OpenAPI Diff | مقایسه مرتب‌شده با baseline فاز ۱۱ (`427` عملیات) | **PASS** (`445` عملیات، **`+18 / -0`**) |
| گارد ادمین سراسری | `pytest -q -k test_every_admin_operation_carries_require_admin` | **PASS** (`1 passed`) |
| تست‌های اختصاصی فاز ۱۲ (BE) | `pytest -q tests/test_phase12_parent_school.py` | **PASS** (`4 passed in 7.44s`) |
| کل مجموعه تست Backend | `pytest -q` | **PASS** (`853 passed, 15 skipped, 0 failed` در `605.27s`) |
| TypeScript (`tsc`) | `rm -rf .next && npx tsc --noEmit` (+ اجرای مجدد پس از اصلاح لینک `/app/account/upgrade`) | **PASS** (0 خطا) |
| ESLint | `npx eslint --max-warnings=0 .` (+ بررسی مجدد `ParentSchoolWorkspace.tsx`) | **PASS** (0 خطا، 0 هشدار) |
| کل مجموعه تست Frontend | `npx vitest run` (+ اجرای مجدد `Phase12ParentSchool.test.tsx`: `4/4`) | **PASS** (`60/60` فایل، **`340/340` تست** در `83.91s`) |
| Production Build (Next.js) | `npm run build` | **PASS** (**`52/52`** صفحه استاتیک/داینامیک) |

### ایرادات واقعی کشف و برطرف‌شده در حین ساخت
1. تطبیق دقیق ستون‌ها و امضای توابع موجود (`User.grade_level`، `ParentStudentLink.guardian_id`/`student_id`، `parent_service.get_child_weekly_report`، `ai_gateway.complete_text_via_gateway` و ستون‌های `AgentExecutionTrace`).
2. افزودن حذف آبشاری صریح (`ParentSchoolProgress` و `ParentSchoolLesson`) در endpointهای `DELETE` ادمین برای جلوگیری از رکورد یتیم روی SQLite بدون `PRAGMA foreign_keys`.
3. جایگزینی `Date.now()` با `useRef` شمارنده در `ParentSchoolWorkspace.tsx` برای رعایت قانون `react-hooks/purity` در React 19 ESLint.
4. اصلاح لینک ارتقای بسته در درس قفل‌شده به مسیر واقعی `/app/account/upgrade` و تبدیل چیدمان سرفصل/متن درس به `flex-wrap` واکنش‌گرا برای صفحه‌نمایش‌های موبایل.

---

## ۴. فهرست فایل‌های ایجاد/ویرایش‌شده در فاز ۱۲

**جدید (۱۲ فایل):**
- `backend/app/models/parent_school.py`
- `backend/alembic/versions/f9a0b1c2d3e4_phase12_parent_school.py`
- `backend/app/services/parent_school_service.py`
- `backend/app/api/parent_school.py`
- `backend/app/api/admin_parent_school.py`
- `backend/tests/test_phase12_parent_school.py`
- `frontend/components/ParentSchoolWorkspace.tsx`
- `frontend/app/app/parent/school/page.tsx`
- `frontend/components/AdminParentSchoolPanel.tsx`
- `frontend/app/admin/parent-school/page.tsx`
- `frontend/tests/Phase12ParentSchool.test.tsx`
- `docs/audit/PHASE_12_REPORT.md`

**ویرایش‌شده (۱۰ فایل):**
- `backend/app/models/__init__.py`
- `backend/app/main.py`
- `frontend/app/app/parent/page.tsx`
- `frontend/components/AdminSideNav.tsx`
- `frontend/components/adminTabMetadata.ts`
- `frontend/app/admin/page.tsx`
- `frontend/tests/AdminExamsPanel.test.tsx`
- `frontend/tests/Phase11SmsWalletPlans.test.tsx`
- `docs/audit/GAP_ANALYSIS.md`
- `.kilocode/rules/architecture.md`

---

## ۵. گام بعدی نقشه راه
- **فاز ۱۳:** تکمیل کاتالوگ آموزشی ایران ۱۴۰۵–۱۴۰۶ (کدهای ملی رسمی، راستی‌آزمایی رشته‌های فنی و کاردانش، seed کتب تخصصی مهارتی و نمایش `official_url` در UI).
- **فاز ۱۴:** فیلترهای داشبورد نمای کلی ERP ادمین، تست‌های بار، سخت‌سازی OWASP و آمادگی انتشار نهایی.
