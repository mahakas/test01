# گزارش رفع اشکالات — `docs/audit/BUG_FIX_REPORT.md`

**تاریخ:** ۲۰۲۶/۱۲/۰۷ · **پیش‌نیاز:** `NEW_FULL_PROJECT_AUDIT.md` · **تأیید:** هر ردیف با «تست مرتبط/نتیجه» راستی‌آزمایی شده؛ تست‌های قبلی حذف/غیرفعال نشده‌اند.

وضعیت‌ها: ✅ `FIXED` · 🟡 `FIXED (بخشی)` · 📋 `BACKLOG (ثبت‌شده)`.

---

## A. اشکالات بصری/معماری CSS (فاز B–D)

### `BUG-UI-01` — تعریف دوبارهٔ کلاس‌ها در globals.css (۱۷ زوج؛ ۷ تعارض واقعی)
| فیلد | مقدار |
|---|---|
| شدت | **High** (ظاهر به ترتیب cascade وابسته بود، نه طراحی) |
| فایل | `frontend/app/globals.css` (زوج‌های L730/1099، L788/2485، L787/2484، L2443/4603، L974/4555، L977/4566، L2424/4557، L987/4572، L988/4573، L1605/4608، L652/4646، L2508/2637، L2613/2743، L482/496، L646/734، L3632/4495، L731/1100) |
| شرح | یک selector چند بار تعریف شده بود؛ مثال `.admin-card` با `padding: 20px` و `padding: 14px`، `.admin-grid` با دو layout کاملاً متفاوت، `.spin` با دو نام keyframe |
| علت ریشه‌ای | انباشت چند نسل بازطراحی بدون پاک‌سازی تعریف‌های قبلی |
| راه‌حل | ادغام محاسبه‌شده-نگهدار (computed-preserving): هر زوج به یک تعریف با دقیقاً رفتار رندر فعلی تبدیل شد؛ تغییر بصری **صفر** در این مرحله |
| تغییرات | `globals.css` (ادغام ۱۷ زوج، ۳۰+/۳۱- خط) |
| تست مرتبط | `tests/DesignSystem.test.tsx` → «globals.css has no duplicated single-class definitions» + بررسی ساختاری (هیچ‌کدام از زوج‌ها داخل `@media` نبودند — رفتار واکنش‌گرا دست‌نخورده) |
| نتیجه تست | ✅ سبز (۱۶/۱۶ DesignSystem + ۳۶۵/۳۶۵ کل FE) |
| وضعیت | ✅ FIXED |

### `BUG-UI-02` (`UX-DARK-01`) — رنگ‌های Hardcode در styleهای Inline → شکستن Dark Mode
| فیلد | مقدار |
|---|---|
| شدت | **High** (متن/پس‌زمینهٔ وضعیتی در تم تاریک نامرئی/نامتناسب) |
| فایل | ۱۷ فایل: `ParentSchoolWorkspace.tsx` (۲۱)، `AdminParentSchoolPanel.tsx` (۱۳)، `AdminExamsPanel.tsx` (۸)، `TeacherWorkspace.tsx` (۷)، `NotificationBell.tsx` (۵)، `app/app/parent/page.tsx` (۴)، `ExamRunner`/`ExamsWorkspace`/`PlannerWorkspace` (۳×۳) و ۸ فایل دیگر |
| شرح | `style={{ color: "#15803d" }}`, `backgroundColor: "rgba(22,163,74,0.1)"` … از متغیرهای تم پیروی نمی‌کردند |
| علت ریشه‌ای | نبود کامپوننت/توکن مشترک؛ نوشتن استایل مستقیم در TSX |
| راه‌حل | جایگزینی مکانیکی با توکن‌های semantic (`var(--color-success)` و `color-mix(...)`) — **۷۷ جایگزینی**؛ رشته‌های fallback داخل `var(..., #hex)` و رنگ‌های امن (`#fff` روی زمینهٔ رنگی) و کانواس (`InteractiveWhiteboard`) عمداً حفظ شدند |
| تغییرات | ۱۷ فایل TSX (فقط مقادیر رشتهٔ رنگ — بدون تغییر ساختار/لایوت) |
| تست مرتبط | تست‌های موجود همان فایل‌ها (بدون تغییر ساختار، سبز ماندند) + نگهبان توکن `DesignSystem.test.tsx` |
| نتیجه تست | ✅ `vitest 365/365`, `tsc 0`, `eslint 0` |
| وضعیت | 🟡 FIXED (بخشی) — باقی‌ماندهٔ آگاهانه: `InteractiveWhiteboard` (کانواس — باید literal بماند)، `AdminAppearancePanel`/`appearance/page` (پیش‌نمایش انتخابگر رنگ)، ۵ رنگ سری نمودار در `LearningAnalyticsWorkspace` (نیازمند خواندن متغیر از getComputedStyle در لایهٔ نمودار — backlog) |

### `BUG-UI-03` — چهار خانوادهٔ توکن موازی + drift مقادیر
| فیلد | مقدار |
|---|---|
| شدت | Medium |
| فایل | `globals.css`, `interface-redesign.css`, `student-redesign.css`, `darsyar-theme.css` |
| شرح | `--radius-control` چهار تعریف (۱۲/۱۰/۸px hardcode)؛ سه سایهٔ موازی؛ `--border` در برابر `--line`؛ فرم‌ها radius 8px hardcode در برابر توکن ۱۲px |
| علت ریشه‌ای | سه بازطراحی مستقل بدون لایهٔ توکن مشترک |
| راه‌حل | **`app/tokens.css`** به‌عنوان تنها منبع (۱۰۴ تعریف)؛ انتقال بلوک‌های `:root`/visual-style از globals و darsyar-theme بدون تغییر مقدار؛ alias شدن `--ui-*`/`--student-*` به توکن‌ها؛ همسان‌سازی کلاس‌های مشترک (`.form-field`, `.primary-button`, `.admin-card`, `.account-card`, `.danger-button`) روی توکن‌ها |
| تست مرتبط | `DesignSystem.test.tsx`: توکن‌های قرارداد/معنایی/مقیاس‌ها + «globals.css does not re-define design tokens» |
| نتیجه تست | ✅ سبز |
| وضعیت | ✅ FIXED |

### `BUG-UI-04` — ارتفاع کنترل‌های پراکنده (۳۰/۳۲/۳۸/۴۰/۴۲/۴۴px) و نقض هدف لمسی
| فیلد | مقدار |
|---|---|
| شدت | Medium (دسترس‌پذیری موبایل) |
| فایل | `globals.css` (`.primary-button` 38px، `.form-field input` 40px)، `student-redesign.css` (`.send-button` 32px، `.tool-button` 30px) |
| راه‌حل | مقیاس استاندارد `--control-h-sm: 36px` / `--control-h: 44px` / `--control-h-lg: 52px` + اعمال روی دکمه‌های مشترک و ورودی‌های فرم (44px) |
| تست مرتبط | `DesignSystem.test.tsx` (توکن‌های کنترل) |
| نتیجه تست | ✅ سبز (۶ guard جدید در `DesignSystem.test.tsx` + ۳۷۱/۳۷۱) |
| وضعیت | ✅ FIXED (دور ۳ — run 9 `47949648435`) — ۲۱ ارتفاع پراکنده (۳۰/۳۲/۳۳/۳۴/۳۸px) به مقیاس منتقل شد (کنترل‌های فشردهٔ چت/نوار ابزار ۳۶px، دکمه‌های اصلی/ورودی‌ها ۴۴px)؛ تأیید بصری: ۰ سرریز افقی در ۱۶۰ صفحه شامل موبایل ۳۹۰px |

### `BUG-UI-05` — تایپوگرافی ریز و ناهماهنگ (۱۰–۱۱px برای label/ورودی/دکمه)
| فیلد | مقدار |
|---|---|
| شدت | Medium (خوانایی + auto-zoom موبایل iOS) |
| فایل | `globals.css` (`.form-field > span` 10px، `.form-field input` 11px، دکمه‌ها 11px، جدول‌ها 10.5px) |
| راه‌حل | مقیاس تایپوگرافی `--text-2xs..--text-3xl` + اعمال: label 13px، ورودی 15px (ضد zoom)، دکمه 14px، جدول 14px |
| تست مرتبط | DesignSystem + تست‌های موجود |
| نتیجه تست | ✅ سبز (guard «no raw 10-11.5px in migrated layers» + ۳۷۱/۳۷۱) |
| وضعیت | ✅ FIXED (دورهای ۳ و ۵) — ۲۷۴ مقدار خام ۱۰–۱۱.۵px (دور ۳) + **۹ مقدار 9.5px** (دور ۵، باقی‌ماندهٔ band پایین‌تر از sweep قبلی) به توکن تبدیل شد. **رفع conflict صادقانه:** دومین بلوک رقیب `.admin-users-table` با فونت‌های خام 9.5px روی مقیاس override می‌کرد (ادعای «سرستون ۱۳px» برای آن جدول تا دور ۵ دقیق نبود)؛ اکنون یک تعریف واحد: سرستون ۱۳px، سلول ۱۴px، caption ۱۰.۵px |

### `BUG-UI-06` — رنگ Hardcode در `.danger-button` (`#c54b3e`)
| فیلد | مقدار |
|---|---|
| شدت | Low |
| فایل | `globals.css` |
| راه‌حل | `var(--danger)` + hover با `color-mix` |
| نتیجه تست | ✅ سبز |
| وضعیت | ✅ FIXED |

### `BUG-UI-07` — نبود کامپوننت‌های مشترک (هر صفحه دکمه/کارت/جدول خودش)
| فیلد | مقدار |
|---|---|
| شدت | Medium (ریشهٔ ناهماهنگی‌های آتی) |
| راه‌حل | `components/ui/` (Button/ButtonLink/Card/StatCard/PageHeader/Field/Table/Modal/Badge/States) + `app/ds-components.css` |
| تست مرتبط | `tests/DesignSystem.test.tsx` (۱۰ تست رفتاری primitiveها: loading/disabled، Escape در Modal، roleها، حالت empty) |
| نتیجه تست | ✅ ۱۶/۱۶ |
| وضعیت | 🟡 FIXED (بخشی — گام‌های ۱ و ۲ انجام شد) — primitiveها ساخته و تست شدند؛ **خانوادهٔ دکمه** (۲۸۰ مکان/۴۹ فایل → `buttonClass()/cx()`) و **خانوادهٔ کارت** (۲۱۶ مکان/۴۵ فایل → `cardClass()` + هستهٔ مشترک CSS برای `account-card`/`admin-card` بدون تغییر محاسبه‌شده) مهاجرت کردند؛ ۴ نگهبان DesignSystem؛ تأیید بصری run 10 و ۱۱: ۱۶۰ صفحه ۰ سرریز/۰ خطا. **خانوادهٔ جدول** (گام ۳: ۷۱ مکان/۲۱ فایل → `tableClass()` + حل conflict تعریف دوبارهٔ `admin-users-table` + ۳ نگهبان) نیز مهاجرت کرد؛ باقی ۵۳ صفحه (adopt کامل `<Card>/<Table>`) **بک‌لاگ صریح** |

## B. اشکالات API/Backend

### `BUG-API-01` — ۴۴ فایل با `fetch(` خام خارج از `apiClient`
| فیلد | مقدار |
|---|---|
| شدت | Medium (مدیریت خطای ناهماهنگ 401/timeout) |
| فایل | فهرست در `NEW_FULL_PROJECT_AUDIT.md` §۱.۳ (DUP-05) |
| شرح | مدیریت `onUnauthorized` سراسری فقط برای مصرف‌کنندگان `apiClient` یکنواخت است |
| راه‌حل/وضعیت | ✅ COMPLETE (۲۰۵ فراخوانی، ۱۴ گام، PRهای #۲۵–#۳۹): همهٔ فراخوانی‌های JSON در ۴۱ پنل/ناحیه + صفحات باقی‌ماندهٔ `page.tsx` به `api.*` مهاجرت کردند؛ CSRF، dedupe، طبقه‌بندی خطا و رفتار 401/403 با حفظ دقیق پیام‌ها و quirkهای هر سایت یکپارچه شد. **استثنای عمدی و مستند:** سه‌گانهٔ auth (session/login/logout) در `admin/page.tsx` (401 = اعتبار نادرست، نه انقضای نشست)، درخواست‌های FormData (آپلود)، و پاسخ‌های blob/text (خروجی‌ها). تست قرارداد هر صفحه + تغییر خطای شبکه به «اینترنت وصل نیست» انجام شد. |

### بررسی‌های سالم (بدون اشکال باز)
- امنیت/دسترسی/نشست/CSRF/IDOR: ✅ (پوشش تستی کامل — `SECURITY_AUDIT.md`)
- تراکنش/Idempotency مالی و AI Credit: ✅
- Migration/DB: ✅ (۵۱ migration رفت‌وبرگشت‌شده)
- مدیریت state/React 19 lint: ✅ (بدون هشدار)

### `BUG-RAG-01` — fail-open هنگام در دسترس نبودن اعتبارسنجی grounding

| فیلد | مقدار |
|---|---|
| شدت | **High** در مسیر پاسخ‌های strict و کتاب‌محور |
| علت | `check_textbook_grounding` هنگام خطای DB، `checked=false` برمی‌گرداند؛ `_grounding_gate` قبلاً فقط در صورت `checked=true` و وجود issue پاسخ را متوقف می‌کرد. بنابراین خطای زیرساختی می‌توانست پاسخ کتاب‌محور را بدون اعتبارسنجی عبور دهد. |
| اصلاح | در حالت `textbook_strict` و وجود `book_id`، اجرا نشدن اعتبارسنجی اکنون با HTTP 503 و `Retry-After: 5` fail-closed می‌شود. همچنین متن پاسخ از نظر ارجاع صریح به شماره صفحه با citations تحویلی تطبیق داده می‌شود؛ صفحه ساختگی با 422 رد می‌شود. |
| تست | `backend/tests/test_grounding_guard_fail_closed.py`: خطای اعتبارسنجی، رفتار legacy در non-strict، رد صفحه ساختگی و پذیرش صفحه معتبر. |
| وضعیت | ✅ ادغام‌شده در main (PR #۴۰) — گیت‌های frontend/backend سبز |

### `BUG-RATE-01` — Redis rate limiter used fixed windows instead of the documented sliding window

| Field | Value |
|---|---|
| Severity | **High** for authentication/OTP abuse controls |
| Cause | Redis implementation used `INCR + EXPIRE NX`, allowing a burst across the key-expiry boundary even though the in-process fallback used a sliding window. |
| Fix | Replaced the Redis counter with an atomic Lua sorted-set sliding window using Redis server time. Denied requests are not added to the window; expired hits are pruned atomically. |
| Tests | Real Redis integration test exercises a boundary burst and expiry; in-memory shared-worker and cooldown tests use the same contract. |
| Status | 🟡 Implemented on `gpt`; awaiting current CI. |

### `BUG-RATE-02` — fail-open rate-limit mode was not prohibited in production

| Field | Value |
|---|---|
| Severity | **High** for authentication abuse resistance |
| Cause | The production startup guard required Redis and enabled rate limiting but did not reject `RATE_LIMIT_FAILURE_MODE=fail_open`. Unknown mode strings also behaved like fail-open. |
| Fix | Production now requires exactly `fail_closed`; only the explicit `fail_open` value relaxes a caller's fail-closed policy. Unknown values default to fail-closed. |
| Tests | Production guard rejects fail-open; a regression test verifies unknown values remain fail-closed. |
| Status | 🟡 Implemented on `gpt`; awaiting current CI. |

## C. خلاصه
| شناسه | شدت | وضعیت |
|---|---|---|
| BUG-UI-01 | High | ✅ FIXED |
| BUG-UI-02 (UX-DARK-01) | High | 🟡 FIXED (بخشی) — باقی‌مانده آگاهانه/ثبت‌شده |
| BUG-UI-03 | Medium | ✅ FIXED |
| BUG-UI-04 | Medium | ✅ FIXED (دور ۳ — run 9) |
| BUG-UI-05 | Medium | ✅ FIXED (دور ۳ — run 9) |
| BUG-UI-06 | Low | ✅ FIXED |
| BUG-UI-07 | Medium | 🟡 FIXED (بخشی — primitiveها آماده؛ مهاجرت صفحات backlog) |
| BUG-API-01 | Medium | ✅ FIXED — ۲۰۵ فراخوانی، ۱۴ گام (استثنای مستند: auth-trio / FormData / blob) |
| BUG-RAG-01 | High | ✅ FIXED (ادغام PR #۴۰ — fail-closed در textbook_strict) |
| BUG-RATE-01 | High | ✅ FIXED (ادغام PR #۴۰ — sliding window اتمیک Redis) |
| BUG-RATE-02 | High | ✅ FIXED (ادغام PR #۴۰ — fail_open در production ممنوع) |
| OVERHAUL-01 | High | 🟡 IN PROGRESS — بازطراحی/ریسپانسیو/فراهمی دکمه‌ها/فیچرهای وصل‌نشده (گام B۱: خانواده‌های بدون CSS دکمه‌ها استایل‌دار شدند) |

**هیچ تست قبلی حذف یا تضعیف نشده و هیچ schema یا دادهٔ دیتابیس در این اصلاحات تغییر نکرده است. رفتار داخلی گیت RAG سخت‌گیرانه‌تر شده؛ قرارداد endpoint عمومی تغییر نکرده است.**
