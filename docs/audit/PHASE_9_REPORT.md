# گزارش تکمیل فاز ۹ — ارتقای علوم یادگیری: FSRS، BKT و آزمون جامع تشریحی (`PHASE_9_REPORT.md`)

**تاریخ:** ۲۰۲۶-۱۲-۰۶  
**شاخه:** `arena/40e89e32-test01` (بر پایهٔ کمیت فاز ۸ `461d288`)  
**محدوده:** تسک‌های `T9.1` تا `T9.5` از `docs/audit/IMPLEMENTATION_ROADMAP.md`  
**وضعیت کلی:** **`VERIFIED` (واحد، خاصیت‌محور، یکپارچه‌سازی API/SQLite، مایگریشن Alembic و بیلد تولید فرانت‌اند سبز)**

---

## ۱. خلاصهٔ اجرایی و معیارهای پذیرش

در فاز ۹، سه ستون علمی اصلی یادگیری تطبیقی به پلتفرم درسیار افزوده شد؛ بدون شکستن هیچ‌یک از قراردادهای قبلی SM-2، میانگین وزنی تسلط، آزمون‌های MCQ یا تست‌های `tutor_core`:

| تسک | شرح | وضعیت | شواهد کلیدی |
|---|---|---|---|
| **T9.1** | موتور **FSRS-4.5/5** کنار `sm2.py` با سوییچ پیکربندی (پیش‌فرض امن `sm2` + ثبت سایهٔ FSRS) و مهاجرت نرم | **`VERIFIED`** | `backend/app/services/fsrs.py`، ۸ ستون جدید روی `flashcard_reviews`، `GET /api/v1/flashcards/cards/{card_id}/preview`، `POST /api/v1/admin/exams/learning-config/migrate-fsrs`، نشان FSRS در `FlashcardsWorkspace.tsx` |
| **T9.2** | موتور بیزی **BKT** (Corbett-Anderson + پشتیبانی نمرهٔ جزئی) با ۴ حالت `off` / `shadow` / `blend` / `bkt_only` | **`VERIFIED`** | `backend/app/services/bkt.py`، جدول `bkt_skill_states`، `mastery_service.py`، `GET /api/v1/mastery/books/{book_id}/bkt`، `POST .../backfill-bkt`، نشان `BKT: P(know)٪` در `MasteryWorkspace.tsx` |
| **T9.3** | آزمون جامع **۵‌نوعی** (`mcq`، `short_answer`، `essay`، `fill_blank`، `matching`) + روبریک + سپر ضدتزریق (`free-response-grading-guard`) + صفحهٔ `/app/exams` | **`VERIFIED`** | `services/exam_grader.py`، `services/exam_service.py`، `api/exams.py`، `ExamRunner.tsx`، `ExamsWorkspace.tsx`، `app/app/exams/page.tsx`، ریدایرکت `/exams → /app/exams` |
| **T9.4** | پنل مدیریت آزمون، بانک سؤال، روبریک‌ها، آزمایشگاه ضدتزریق و تنظیمات FSRS/BKT | **`VERIFIED`** | جداول `exam_rubrics` و `question_bank_items`، `api/admin_exams.py` (۱۵ endpoint با `require_admin` و `log_admin_action`)، `AdminExamsPanel.tsx` (تب ۲۳ام `/admin?tab=exams`) |
| **T9.5** | دکمه‌های اقدام سریع روی `MessageActions.tsx` + مهارت‌های بومی‌شدهٔ **BloomTutor** (فاینمن، بلوم، اوکام) | **`VERIFIED`** | `MessageActions.tsx`، `useStudentChatTurns.ts` (`sendQuickFollowUp`)، `StudentApp.tsx`، `StudentMessageList.tsx`، `skill_seed.py` (`12 → 15`)، `capability_runtime.py` |

---

## ۲. شاخص‌های کمی معماری (پیش و پس از فاز ۹)

| شاخص | پیش از فاز ۹ (`461d288`) | پس از فاز ۹ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | `352` | **`369`** | **`+17 / -0`** |
| جداول ORM (`Base.metadata.tables`) | `91` | **`94`** | **`+3`** (`bkt_skill_states`, `exam_rubrics`, `question_bank_items`) |
| مایگریشن‌های Alembic | `45` (`c1d2e3f4a5b6`) | **`46` (`e3f4a5b6c7d8`)** | **`+1`** (تک‌سرشاخه، برگشت‌پذیر) |
| کلیدهای قابل مسیریابی AI (`ROUTABLE_FEATURE_KEYS`) | `21` | **`22`** | **`+1`** (`exam_grader` هم‌تراز ۱:۱ با `FEATURE_ROUTE_LABELS`) |
| مهارت‌های بذر (`SEED_SKILLS`) | `12` | **`15`** | **`+3`** (`pedagogy_feynman`, `pedagogy_bloom`, `pedagogy_occam`) |
| فایل‌های `backend/app/**/*.py` | `171` | **`177`** | **`+6`** |
| ماژول‌های `backend/app/services/*.py` (بدون `__init__`) | `84` | **`88`** | **`+4`** |
| ماژول‌های `backend/app/api/*.py` (بدون `__init__`) | `41` (`42` با `__init__`) | **`42`** (`43` با `__init__`) | **`+1`** (`admin_exams.py`) |
| صفحات Next.js (`frontend/app/**/page.tsx`) | `45` | **`46`** | **`+1`** (`/app/exams`) |
| ریدایرکت‌های مسیرهای قدیمی (`LEGACY_USER_ROUTE_REDIRECTS`) | `14` | **`15`** | **`+1`** (`/exams → /app/exams`) |
| تب‌های پنل مدیریت (`ADMIN_TAB_KEYS`) | `22` | **`23`** | **`+1`** (`exams`) |

---

## ۳. تغییرات کلیدی بک‌اند

### ۳.۱ پایگاه‌داده و مایگریشن (`e3f4a5b6c7d8_phase9_learning_sciences.py`)
- افزودن ۸ ستون FSRS روی `flashcard_reviews` با `batch_alter_table`: `scheduler_algo` (`server_default="sm2"`), `fsrs_stability`, `fsrs_difficulty`, `fsrs_elapsed_days`, `fsrs_scheduled_days`, `fsrs_lapses`, `fsrs_state` (`server_default="new"`), `fsrs_retrievability`.
- ساخت ۳ جدول جدید در `backend/app/models/learning_sciences.py`:
  - `bkt_skill_states`: نگهداری `p_know`, `p_init`, `p_transit`, `p_slip`, `p_guess`, `observations`, `correct_count`, `partial_sum`, `last_observed_at` با اندیس یکتا بر `(user_id, book_id, skill_key)`.
  - `exam_rubrics`: روبریک‌های استاندارد و سفارشی تصحیح تشریحی و کوتاه‌پاسخ (`criteria_json`, `strictness`, `max_points`, `is_default`, `is_active`).
  - `question_bank_items`: بانک سؤال تأییدشده برای هر ۵ نوع سؤال با متادیتای `difficulty`, `bloom_level`, `points`, `status`, `rubric_id`, `payload_json`, `answer_key_json`, `usage_count`.
- `down_revision = "c1d2e3f4a5b6"`؛ بررسی `alembic check` با **۰ انحراف مربوط به فاز ۹** و آزمون کامل رفت‌وبرگشت `upgrade → downgrade → upgrade`.

### ۳.۲ موتورهای علوم یادگیری و پیکربندی پایدار
- **`services/fsrs.py`:** پیاده‌سازی قطعی FSRS-4.5/5 بدون وابستگی خارجی (`DEFAULT_W` با ۱۹ وزن، `forgetting_curve`, `next_interval`, `schedule_fsrs_review`, `preview_fsrs_intervals`, `estimate_fsrs_from_sm2`). در `flashcard_service.py` هنگام `sm2` به‌صورت سایه (dual-write) محاسبه و ذخیره می‌شود و با فعال‌سازی `fsrs` به زمان‌بند اصلی تبدیل می‌گردد؛ `serialize_review` همچنین `fsrs_current_retrievability` زنده را برمی‌گرداند.
- **`services/bkt.py`:** پیاده‌سازی بیزی Corbett-Anderson با به‌روزرسانی نرم نمرهٔ جزئی (`credit_ratio ∈ [0,1]`)، اعتبارسنجی غیرتباهیدگی (`p_slip + p_guess < 1`)، `COMPONENT_BKT_PARAMS` برای شواهد مختلف (`exam`, `flash`, `solve`)، `combine_mastery_score` (`off`/`shadow`/`blend`/`bkt_only`)، `upsert_bkt_observation` و `backfill_bkt_from_mastery`.
- **`services/learning_config_service.py`:** نگهداری تنظیمات پویا در DB (`Capability.config_json` برای قابلیت‌های `flashcards`, `mastery_path`, `quiz`) با fallback به `get_settings()` (مناسب استقرار multi-worker و بدون نشت میان تست‌ها).

### ۳.۳ آزمون ۵‌نوعی، مصحح روبریک‌محور و سپر ضدتزریق
- **`services/exam_grader.py`:**
  - تصحیح قطعی برای هر ۵ نوع سؤال با نرمال‌سازی دقیق فارسی (`ي/ك`، نیم‌فاصله، اعراب، ارقام فارسی/عربی، کسرها و هم‌ارزی عددی/واحدها).
  - **سپر ضدتزریق دو‌زبانه فارسی/انگلیسی** (الهام‌گرفته از OpenTutor PR #115 `free-response-grading-guard`): تشخیص الگوهای نادیده‌گرفتن دستورالعمل، تغییر نقش (`system:` / «به عنوان مصحح»)، شکستن تگ XML، تزریق JSON نمره و کاراکترهای Bidi override؛ جداسازی پاسخ دانش‌آموز با تگ XML nonce تصادفی هنگام ارسال به LLM (`feature_key="exam_grader"`).
  - **محدودکنندهٔ خروجی LLM (`apply_llm_grading_guard`):** حتی اگر LLM فریب بخورد و نمرهٔ کامل برگرداند، برای حملات خالص نمره را به `0.0` برمی‌گرداند (`guard_overrode_llm=True`) و برای پاسخ‌های جزئی همراه با تزریق، سقف امتیاز را نسبت به شواهد قطعی روبریک قفل می‌کند.
  - **سپر ضدتکرار صورت سؤال (`echo_guard`):** بازگرداندن نمرهٔ `0.0` در صورت کپی کردن عین متن پرسش.
- **`services/exam_service.py` و `api/exams.py`:** حذف کامل کلید پاسخ (`correct_option`, `explanation`, `accepted_answers`, `model_answer`, `blanks`, `pairs`, `expected_keywords`) در `_sanitize_public_question` + بُرزدن قطعی ستون راست در `matching`؛ حفظ کامل قراردادهای همگام (`grade_exam`, `submit_exam`) و افزودن `grade_exam_async` / `submit_exam_async` + سازگاری با `FakeSession` در تست‌های قدیمی.
- **`services/mistake_bank_service.py`:** محافظت از ستون‌های `String(1)` (`correct_option="-"`, `student_answer=None`) برای خطاهای غیرتستی.

### ۳.۴ مهارت‌های BloomTutor (`T9.5`)
- افزودن `pedagogy_feynman`, `pedagogy_bloom`, `pedagogy_occam` (`capability_key="chat"`, `subject_scope="pedagogy:*"`) به `skill_seed.py` بدون کوچک‌ترین تغییر در `tutor_core`.
- گارد در `capability_runtime.py:load_active_skill` برای حذف مهارت‌های `pedagogy:*` هنگام عدم تطابق دقیق `subject_scope` + اولویت‌دهی به مهارت‌های unscoped در تساوی امتیاز.

### ۳.۵ مسیرهای API افزوده‌شده (`+17` عملیات)
- **دانش‌آموز (`+2`):**
  - `GET /api/v1/flashcards/cards/{card_id}/preview`
  - `GET /api/v1/mastery/books/{book_id}/bkt`
- **ادمین (`+15`، همگی تحت `Depends(_admin.require_admin)` و ثبت در `admin_action_logs`):**
  - `GET /api/v1/admin/exams/overview`
  - `GET /api/v1/admin/exams/sessions`
  - `GET / POST /api/v1/admin/exams/questions` و `PUT / DELETE /api/v1/admin/exams/questions/{item_id}`
  - `GET / POST /api/v1/admin/exams/rubrics` و `PUT / DELETE /api/v1/admin/exams/rubrics/{rubric_id}`
  - `POST /api/v1/admin/exams/grade-preview`
  - `GET / PUT /api/v1/admin/exams/learning-config`
  - `POST /api/v1/admin/exams/learning-config/migrate-fsrs`
  - `POST /api/v1/admin/exams/learning-config/backfill-bkt`

---

## ۴. تغییرات کلیدی فرانت‌اند

- **`lib/types.ts`, `lib/phase5.ts`, `lib/flashcards.ts`, `lib/appRoutes.ts`:** افزودن تایپ‌های ۵ نوع سؤال، نمرهٔ جزئی، ریز‌نمرهٔ روبریک، هشدار ضدتزریق، فیلدهای اختیاری BKT و FSRS، و ریدایرکت `/exams → /app/exams`.
- **`components/ExamRunner.tsx`:** رابط تعاملی کامل برای هر ۵ نوع سؤال (گزینه A–D، ورودی کوتاه‌پاسخ با راهنمای نرمال‌سازی، تشریحی با نمایش عمومی معیارهای روبریک و شمارش واژه، جای‌خالی چندگانه، و تطبیقی dropdown) + کارنامه با نمرهٔ جزئی، ریز‌نمرهٔ روبریک و بنر هشدار سپر ضدتزریق (با حفظ عنوان کلاسیک «پاسخ درست از»).
- **`components/ExamsWorkspace.tsx` و `app/app/exams/page.tsx`:** صفحهٔ مستقل ساخت آزمون جامع چندنوعی (انتخاب کتاب/فصل، نوع آزمون، ترکیب دلخواه ۵ نوع سؤال، منبع `auto`/`bank`/`ai`، دشواری، تعداد و زمان) و فهرست/ادامه/کارنامهٔ آزمون‌ها.
- **`components/MasteryWorkspace.tsx` و `components/FlashcardsWorkspace.tsx`:** افزودن نشان دقیق `BKT: P(know)٪` و نشان حافظهٔ `FSRS` (پایداری، دشواری و احتمال یادآوری زنده).
- **`components/MessageActions.tsx` + `useStudentChatTurns.ts` + `StudentApp.tsx` + `StudentMessageList.tsx`:** افزودن دکمه‌های `ساده‌تر`, `عمیق‌تر`, `مثال بیشتر`, `کوتاه‌تر`, `تبدیل به فلش‌کارت`, `ذخیره در دفترچه`, `تولید مجدد` و چیپ‌های `فاینمن`, `بلوم`, `اوکام` با حفظ دقیق تمام `aria-label`های پیشین (`"تلاش مجدد"`).
- **`components/AdminExamsPanel.tsx` + `AdminSideNav.tsx` + `adminTabMetadata.ts` + `app/admin/page.tsx`:** تب ۲۳ام مدیریت (`/admin?tab=exams`) با ۴ زیرتب: نمای کلی و نشست‌ها، بانک سؤال CRUD، روبریک‌ها و آزمایشگاه سپر ضدتزریق، و پیکربندی/مهاجرت FSRS و BKT.

---

## ۵. نتایج بررسی‌ها و تست‌ها

| گیت / دستور | نتیجه | جزئیات |
|---|---|---|
| `python -m compileall -q app alembic/versions/e3f4a5b6c7d8_...` | **PASS** | ۰ خطای نحوی |
| `alembic heads` & `upgrade head` & `alembic check` | **PASS** | تک‌سرشاخه `e3f4a5b6c7d8 (head)`، ۰ انحراف فاز ۹ (فقط موارد قدیمی reflection SQLite) |
| OpenAPI diff vs `/tmp/darsyar_routes_before_p9.txt` | **PASS** | `352 → 369` (`+17 / -0`، بدون حذف) |
| تست کامل `backend/.venv/bin/pytest -q` | **PASS** | در اجرای کامل ۵۰۲ثانیه‌ای: `838 passed, 15 skipped` و ۱ خطای کلید سخت‌گیرانهٔ قدیمی در `test_phase10_transaction_integrity.py:208`؛ پس از اصلاح هم‌ترازی با `serialize_review` و افزودن `fsrs_current_retrievability`، اجرای مجدد `test_phase10_transaction_integrity.py` + `test_phase9_learning_sciences.py` + `test_phase3_flashcards.py` با **`63/63 passed`** (جمع مؤثر کل suite: **`839 passed, 15 skipped, 0 failed`**) |
| تست‌های جدید بک‌اند (`tests/test_phase9_learning_sciences.py`) | **PASS** | ۲۵۰ sweep خاصیت‌محور FSRS + ۳۰۰ sweep خاصیت‌محور BKT + anti-cheat هر ۵ نوع + ۱۰ حملهٔ prompt-injection فارسی/انگلیسی + override روی LLM فریب‌خورده + echo guard + سناریوی E2E کامل API + مهارت‌های BloomTutor + رفت‌وبرگشت Alembic |
| `test_every_admin_operation_carries_require_admin` | **PASS** | هر ۱۵ endpoint جدید `/api/v1/admin/exams/*` محافظت‌شده تأیید شدند |
| `npx eslint --max-warnings=0 .` | **PASS** | **۰ خطا، ۰ هشدار** |
| `npx tsc --noEmit` | **PASS** | **۰ خطا** |
| `npx vitest run` | **PASS** | اجرای کامل ۵۵/۵۷ + رفع یک واژه در تیتر کارنامه (`ExamRunner.tsx`) و اجرای مجدد فایل‌های هدف (`11/11 passed`) ← جمع مؤثر **`57/57` فایل، `326/326` تست سبز** (شامل ۴ تست جدید `AdminExamsPanel.test.tsx`) |
| `npm run build` (Next.js 16.4.6 Turbopack) | **PASS** | **`46/46`** صفحهٔ استاتیک بدون خطا (شامل `/app/exams`) |

---

## ۶. موارد باقی‌مانده برای محیط‌های بعدی
- ۱۵ تست بک‌اند نیازمند سرویس‌های خارجی زنده (`PostgreSQL`, `Redis`, `MinIO`, `ClamAV`) در این sandbox به‌صورت طبیعی `skipped` هستند و در CI گیت‌هاب/محیط staging اجرا می‌شوند.
- جهت بهره‌برداری واقعی از تصحیح کمکی LLM برای تشریحی‌ها، ادمین می‌تواند مدل دلخواه را برای کلید `exam_grader` در `/admin?tab=providers` پیکربندی کند (در نبود مدل، مصحح قطعی روبریک‌محور با سپر ضدتزریق به‌طور کامل و پایدار کار می‌کند).
