# ممیزی جامع فنی پروژهٔ درسیار — `NEW_FULL_PROJECT_AUDIT.md`

**تاریخ:** ۲۰۲۶/۱۲/۰۷ · **دامنه:** کل مخزن (`backend/`, `frontend/`, `docs/`, `.github/workflows/`) · **روش:** بازرسی ایستای کد + راستی‌آزمایی پویا (تست‌های موجود + سرور زندهٔ پیش‌نمایش) · **وضعیت:** فاز A (بدون تغییر مخرب) — اصلاحات در `BUG_FIX_REPORT.md` پیگیری می‌شود.

> قیدهای حاکم: بازنویسی از صفر ممنوع · حذف قابلیت ممنوع · دادهٔ ساختگی/Mock ممنوع · تغییر API بدون دلیل ممنوع · تغییر DB فقط با Migration امن · تست‌ها حفظ می‌شوند.

---

## ۱. ساختار و معماری

### ۱.۱ نقشهٔ کلان
| بخش | وضعیت | توضیح |
|---|---|---|
| `backend/app/api/` | ✅ سالم | ۴۵۴ عملیات OpenAPI، همه با `require_*` guard (گارد خودکار `test_every_admin_operation_carries_require_admin`) |
| `backend/app/services/` | ✅ سالم، چند فایل بزرگ | ۹۹ ماژول؛ بزرگ‌ترین: `catalog_verification_service.py` (۱۹۲۹L)، `flashcard_service.py` (۱۶۰۳L)، `widget_service.py` (۱۵۲۷L) |
| `backend/app/models/` | ✅ سالم | ۱۱۱ جدول، ۵۱ migration، head `0a1b2c3d4e5f`؛ رفت‌وبرگشت Alembic تأییدشده |
| `backend/tests/` | ✅ سبز | ۸۹ فایل / **۸۸۱ passed, 17 skipped, 0 failed** (اجرای واقعی ۱۴۰۵/۱۲/۰۶) |
| `frontend/app/` (۵۳ صفحه) | ⚠️ ناهماهنگی بصری | مسیرها/ریدایرکت‌ها سالم؛ ساختار Layout چندپاره (§۲) |
| `frontend/components/` (۹۱ کامپوننت) | ⚠️ | بدون پوشهٔ مشترک `ui/`؛ هر کامپوننت دکمه/کارت/جدول خودش را می‌سازد (§۳) |
| `frontend/lib/` | ✅ | `apiClient` متمرکز + `preferences.ts` (سیستم تم/پالت با کنتراست‌سنج) |
| `frontend/tests/` | ✅ سبز | ۶۲ فایل / **۳۴۹ passed** |
| `docs/` + `.github/workflows/` | ✅ | گزارش‌های فاز ۰–۱۴، Runbook، CI + `ops-backup-drill.yml` |

### ۱.۲ فایل‌های بیش‌ازحد بزرگ/پیچیده (با شدت)
| شناسه | فایل | خطوط | شدت | توضیح |
|---|---|---|---|---|
| STR-01 | `frontend/app/globals.css` | ۴۶۵۹ | **High** | انباشت چند نسل استایل؛ **تعریف دوبارهٔ کلاس‌ها درون خود فایل** (§۲.۲) |
| STR-02 | `frontend/components/FlashcardsWorkspace.tsx` | ۲۱۹۲ | Medium | (قبلاً در GAP_ANALYSIS `ARC-01` ثبت شده؛ تفکیک‌پذیر) |
| STR-03 | `frontend/components/ParentSchoolWorkspace.tsx` | ۱۵۷۰ | Medium | ۱۲۷ بار `style={{}}` inline — بزرگ‌ترین منبع ناهماهنگی |
| STR-04 | پنل‌های ادمین ۸۰۰–۱۴۰۰L (`AdminIntegrationsPanel` ۱۳۷۵، `AdminUsersPanel` ۱۳۷۲، `AdminProvidersPanel` ۱۳۷۲، `useAdminBooksState` ۱۳۵۶، `AdminRagControlPanel` ۱۳۲۵…) | — | Medium | الگوی تکراری CRUD؛ کاندید استخراج جدول/فرم مشترک |
| STR-05 | `backend/app/services/catalog_verification_service.py` | ۱۹۲۹ | Low | منسجم و تحت تست؛ صرفاً بزرگ |

### ۱.۳ کد تکراری
| شناسه | مکان | شرح |
|---|---|---|
| DUP-01 | `globals.css` L729-732 و L1099-1101 | `.primary-button`/`.outline-button` **دو بار** تعریف شده‌اند (بار دوم فقط `text-decoration` اضافه می‌کند) |
| DUP-02 | `globals.css` L788 و L2485 | `.admin-card` **دو بار با قواعد متناقض**: بار اول `padding:20px + box-shadow:var(--shadow)`، بار دوم `padding:14px + بدون سایه + radius fallback متفاوت` → ظاهر متفاوت کارت‌های ادمین بر اساس ترتیب cascade |
| DUP-03 | ۴ فایل CSS | سلکتورهای مشترک: `.app-shell` ×۳، `.admin-shell` ×۳، `.account-page-shell` ×۳، `.admin-topbar` ×۲، `.admin-login-card` ×۲، `.fc-root`/`.pc-root` ×۲ … (جدول کامل در `UI_CONSISTENCY_AUDIT.md`) |
| DUP-04 | ۴ فایل CSS | **۴ خانوادهٔ توکن موازی** برای یک مفهوم: `--radius-card` ×۴ تعریف، `--radius-control` ×۴، `--shadow` ×۲، `--student-*` ×۲ |
| DUP-05 | پنل‌های ادمین | الگوی fetch+جدول+مودال در هر پنل جداگانه نوشته شده (۴۴ فایل با `fetch(` خام خارج از `apiClient` — §۴.۴) |

### ۱.۴ توابع/کامپوننت‌های بدون استفاده
- بررسی heuristics (exports بدون import متقابل) نشان‌دهندهٔ موارد مشکوک جدی نبود؛ مهاجرت‌های قبلی (`AdminPhase1Panels`/`AdminPhase5Panel`…) همگی مصرف‌کننده دارند. **بدون حذف** (قید ۵/۱۵) — فهرست نهایی در صورت نیاز با ابزار `knip` در CI جداگانه.

### ۱.۵ وابستگی‌های غیرضروری
- FE: `package.json` مینیمال است؛ `katex`/`@fontsource/vazirmatn`/`mermaid` همگی مصرف واقعی دارند. `locust` عمداً خارج از lock است. **بدون وابستگی مشکوک جدی.**
- BE: `requirements-dev.in` نسبت به lock محدودتر است (نصب محلی با `requirements-dev.in + sympy` — ثبت‌شده)؛ افزودنی جدید لازم نیست.

### ۱.۶–۱.۱۴ (خلاصهٔ نتایج)
| بررسی | نتیجه | شناسه |
|---|---|---|
| ارتباط کامپوننت‌ها | ⚠️ کامپوننت مشترک UI وجود ندارد؛ هر صفحه مستقل استایل می‌دهد | `UI-01` |
| مدیریت State | ✅ متمرکز (`AppProvider`/`useAdminBooksState`/`useStudentWorkspaceData`)؛ الگوی `cancelled` در useEffect ها رعایت شده (lint سخت‌گیرانهٔ React 19) | — |
| درخواست‌های API تکراری | ⚠️ ۴۴ فایل با `fetch(` خام؛ برخی صفحات هم `apiClient` و هم fetch مستقیم دارند → مدیریت خطای ناهماهنگ | `API-04` |
| مدیریت خطا | ⚠️ state خطا ad-hoc در هر کامپوننت؛ کلاس مشترک `error-state` فقط ۳ بار مصرف | `UI-08` |
| مدیریت نشست | ✅ توکن نشست httpOnly-cookie + `onUnauthorized` سراسری در پنل ادمین؛ `AdminGate` کپی قدیمی localStorage را پاک می‌کند | — |
| ناسازگاری FE/BE قراردادها | ✅ `apiClient` با قراردادهای پاسخ سازگار؛ تست‌های یکپارچه سبز | — |
| هم‌زمانی | ⚠️ الگوی ارسال دوباره: اکثر فرم‌ها disabled-when-submitting دارند؛ چند فرم قدیمی نیاز به بازبینی دارند (فهرست در `BUG_FIX_REPORT.md`) | `UX-02` |
| امنیت/dسترسی | ✅ (گزارش `SECURITY_AUDIT.md` فاز ۱۴: صفر Critical/High باز؛ CSRF/IDOR/XSS/SSRF پوشش‌دار) | — |
| DB/Migration | ✅ ۵۱ migration رفت‌وبرگشت‌شده؛ ایندکس‌های پرفورمنس موجود | — |
| عملکرد/منابع | ✅ p95=42ms در تست بار (فاز ۱۴)؛ N+1 در widget/overview قبلاً رفع شده | — |

---

## ۲. معماری CSS — ریشهٔ ناهماهنگی UI (های‌لایت)

**۴ فایل CSS هم‌زمان در `app/layout.tsx` بار می‌شوند** (`globals.css` ۴۶۵۹L ← `interface-redesign.css` ۲۵۰L ← `student-redesign.css` ۱۰۸۵L ← `darsyar-theme.css` ۳۴۲L) با:

1. **۴ نام‌گذاری توکن موازی** برای یک مفهوم (radius/shadow/spacing) — مثال: `.form-field input` در globals `border-radius: 8px` hardcode می‌کند در حالی که `--radius-control` در darsyar-theme `12px` است.
2. **تعریف دوبارهٔ کلاس‌های یکسان درون globals.css** (DUP-01/02) — ظاهر `.admin-card` به ترتیب cascade وابسته است نه به طراحی.
3. **سبک‌های inline در TSX** (`style={{}}`: ParentSchoolWorkspace ۱۲۷، AdminExamsPanel ۱۰۵، TeacherWorkspace ۸۲…) + **رنگ‌های hex hardcode** (`AdminParentSchoolPanel` ۳۴، `ParentSchoolWorkspace` ۳۰) → در **Dark Mode متن/پس‌زمینه نامرئی یا ناهماهنگ می‌شود** (باگ واقعی اثبات‌پذیر — `BUG_FIX_REPORT.md` باگ `UX-DARK-01`).
4. رانت سیستم تم موجود **حفظ می‌شود**: `lib/preferences.ts` در runtime متغیرهای `--ink/--canvas/--card/...` را روی root می‌نویسد (با پالت کاربری + کنتراست‌سنج + `data-theme`/`data-visual-style`/`data-reduce-motion`). هر توکن جدید باید **روی همین قرارداد** بنشیند، نه در برابرش.

---

## ۳. API و Backend (تطبیق با مصرف‌کنندگان FE)

| بررسی | نتیجه |
|---|---|
| اتصال درخواست‌های FE به endpointهای صحیح | ✅ (تست‌های یکپارچه + قرارداد `apiClient`؛ ۴۵۴ مسیر OpenAPI بدون مصرف‌کنندهٔ شناخته‌شدهٔ شکسته) |
| ساختار پاسخ vs انتظار کامپوننت | ✅ (افزودنی‌های P14 با کلیدهای additive حفظ سازگاری کردند) |
| مدیریت 401/403/404/409/422/500 | ⚠️ در `apiClient` یکپارچه؛ اما ۴۴ فایل fetch خام دارند → بررسی/اصلاح یکنواختی (Phase B/D) |
| ثبت/ویرایش/حذف واقعی در DB | ✅ (تست‌های یکپارچهٔ CRUD همهٔ ماژول‌ها) |
| حفظ پس از Refresh | ✅ (نشست cookie؛ داده از API خوانده می‌شود؛ localStorage فقط cache ترجیحات/ادامهٔ پادکست) |
| جلوگیری از ثبت دوباره | ✅ اکثریت (idempotency در ledger/مالی اجباری؛ فرم‌ها disabled-when-submitting) |
| کنترل دسترسی Backend | ✅ (گارد RBAC سراسری + تست مسیر-به-مسیر) |
| افشای اطلاعات حساس | ✅ (`SECURITY_AUDIT.md` — بدون یافتهٔ باز) |
| تراکنش/Idempotency مالی و AI Credit | ✅ (دفترکل فقط‌افزودنی + `idempotency_key` یکتا + تطبیق مانده — P7/P11) |

## ۴. موجودی قابلیت‌ها (راستی‌آزمایی صادقانه)

وضعیت‌ها: ✅ = پیاده‌سازی + اتصال واقعی + تست · ⚠️ = کامل با محدودیت مستند · 📝 = افشا شده.

| قابلیت | Backend/API | دادهٔ واقعی | تست | UI قابل دسترس | وضعیت |
|---|---|---|---|---|---|
| ثبت‌نام/ورود (پیامکی OTP) | ✅ | ✅ | ✅ `test_user_auth_admin` | ✅ `/` → `/app` | ✅ |
| پروفایل تحصیلی / انتخاب پایه و رشته | ✅ | ✅ | ✅ | ✅ `AcademicProfilePicker` | ✅ |
| داشبورد دانش‌آموز (۱۱ ویجت) | ✅ | ✅ | ✅ | ✅ | ✅ |
| گفت‌وگو با معلم AI + تاریخچه | ✅ | ✅ (fallback دمو بدون کلید LLM) | ✅ | ✅ | ✅ |
| کتاب‌های درسی / RAG / PDF | ✅ | ✅ | ✅ | ✅ | ✅ |
| فلش‌کارت (SM2/FSRS) | ✅ | ✅ | ✅ | ✅ | ✅ |
| آزمون / حل عمیق / راستی‌آزمایی پاسخ | ✅ | ✅ | ✅ | ✅ | ✅ |
| بانک اشتباهات / نقشهٔ تسلط / دفترچهٔ یادگیری | ✅ | ✅ | ✅ | ✅ | ✅ |
| کتاب زنده / پادکست / TTS | ✅ | ✅ | ✅ | ✅ | ✅ |
| تحلیل یادگیری / برنامه‌ریزی | ✅ | ✅ | ✅ | ✅ | ✅ |
| پنل معلم / والدین / مدرسهٔ والدین | ✅ | ✅ | ✅ | ✅ | ✅ |
| مدیریت کاربران / نقش‌ها / اشتراک‌ها | ✅ | ✅ | ✅ | ✅ `/admin` (۲۶ تب) | ✅ |
| AI Credit / کیف پول پیامک | ✅ | ✅ | ✅ | ✅ | ✅ |
| مدل‌های AI / ایجنت‌ها / مهارت‌ها / KB / RAG Control | ✅ | ✅ | ✅ | ✅ | ✅ |
| کاتالوگ آموزشی ۱۴۰۵–۱۴۰۶ + راستی‌آزمایی | ✅ | ✅ (URL رسمی، بدون کد ساختگی) | ✅ | ✅ | ✅ |
| گزارش‌های مدیریتی/مالی ERP | ✅ | ✅ | ✅ | ✅ | ✅ |
| تست بصری/Playwright | — | — | — | — | 📝 محدودیت محیط (§۵) |

## ۵. محدودیت‌های راستی‌آزمایی (صادقانه)

1. **تست بصری مرورگری (Playwright):** در این سندباکس باینری مرورگر قابل دانلود نیست (allowlist شبکه محدود به github/npm/pypi). تلاش در Phase F ثبت و **نتیجه صادقانه گزارش می‌شود**؛ تست کامپوننت جایگزین آن محسوب نمی‌شود.
2. **اسکرین‌شات قبل/بعد:** منوط به ۱؛ در صورت نبود مرورگر، توصیف دقیق تغییرات + کد diff ارائه می‌شود.
3. تست‌های کامل BE (≈۶۵۰s) و FE در Phase F اجرا و در `FINAL_QA_REPORT.md` با اعداد واقعی ثبت می‌شوند.

## ۶. طرح اصلاحات (نمای کلی — جزئیات در `BUG_FIX_REPORT.md`)

| فاز | تمرکز | شناسه‌های اصلی |
|---|---|---|
| **B** | باگ‌های بحرانی | `UX-DARK-01` (رنگ‌های inline در dark)، `UI-02` (تعریف دوبارهٔ `.admin-card`/`.primary-button`)، یکنواختی 401 در fetchهای خام |
| **C** | Design System | توکن‌های مرکزی (`app/tokens.css`) + نگاشت سازگار + کامپوننت‌های `components/ui/` |
| **D** | یکپارچه‌سازی UI | لایه‌بندی CSS (حذف تداخل)، مهاجرت بدترین متخلفین inline-style، همسان‌سازی کارت/جدول/فرم/مودال |
| **E** | Responsive/A11y | بریک‌پوینت‌های یکپارچه، touch-target 44px، focus/RTL |
| **F** | تست | pytest/vitest/tsc/eslint/build + تلاش E2E |
| **G** | مستندات | `DESIGN_SYSTEM.md`, `UI_CONSISTENCY_AUDIT.md`, `FINAL_QA_REPORT.md` |
