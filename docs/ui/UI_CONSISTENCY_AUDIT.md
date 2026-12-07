# ممیزی ناهماهنگی‌های بصری — `docs/ui/UI_CONSISTENCY_AUDIT.md`

**تاریخ:** ۲۰۲۶/۱۲/۰۷ · **پیش‌نیاز:** `docs/audit/NEW_FULL_PROJECT_AUDIT.md` · **وضعیت:** فهرست ناهماهنگی‌ها + راه‌حل هرکدام؛ ردیابی اصلاحات در `BUG_FIX_REPORT.md`.

> **به‌روزرسانی وضعیت (پس از فاز B–D):** موارد §۱ (چهار خانوادهٔ توکن)، §۱.۲ (سلکتورهای مشترک)، §۱.۳ (تعریف دوباره)، §۲ (رنگ‌های hardcode — ۷۷ مورد) **اصلاح شدند** (جزئیات و باقی‌مانده‌های آگاهانه در `docs/audit/BUG_FIX_REPORT.md` + `docs/audit/FINAL_QA_REPORT.md`). سند زیر مرجع تاریخیِ یافته‌هاست.

---

## ۱. ریشهٔ ساختاری: چهار لایهٔ CSS با چهار زبان توکن

| فایل | خطوط | خانوادهٔ توکن | قلمرو | نقش واقعی |
|---|---|---|---|---|
| `app/globals.css` | ۴۶۵۹ | `--ink/--canvas/--card/--line/--teal…` + hardcodeهای px | سراسری | پایهٔ میراث + کلاس‌های عمومی |
| `app/interface-redesign.css` | ۲۵۰ | `--ui-space-*/--ui-radius-*/--ui-surface*/--ui-shadow` | `.account-page-shell,.admin-shell,.fc-root,.pc-root,[data-testid=learning-analytics]` | «بازطراحی ثانویه» |
| `app/student-redesign.css` | ۱۰۸۵ | `--student-gutter/--student-content/--student-radius/--student-shadow` | `.app-shell` | «بازطراحی دانش‌آموز» |
| `app/darsyar-theme.css` | ۳۴۲ | `--radius-card/--radius-control/--shadow` + `data-visual-style` | سراسری/تم | «تم Mint مشترک» |

**نتیجه:** یک مفهوم (مثلاً radius کنترل) چهار تعریف رقیب دارد؛ ظاهر هر بخش به این وابسته است که **کدام فایل دیرتر import شده و کدام سلکتور خاص‌تر است** — نه به طراحی واحد.

### ۱.۱ تعارض‌های عددی مستند (نمونه‌های اثبات‌پذیر)
| مفهوم | مقادیر متناقض | مکان |
|---|---|---|
| ارتفاع کنترل/ورودی | `44px` (`--ui-control-height`) · `40px` (`--ui-control-height-sm`, `.form-field input`) · `38px` (`.primary-button`) · `42px` (`.icon-button`) · `32px` (`.send-button`) · `30px` (`.tool-button`) | هر ۴ فایل |
| radius کنترل | `12px` (`--radius-control` در darsyar-theme) · `10px` (fallback در interface-redesign) · `8px` hardcode (`.form-field input`, `.tool-button`) · `9px`/`12px`/`14px` hardcode (student-redesign) | هر ۴ فایل |
| سایه | `--shadow` (`0 16px 42px rgba(31,66,57,.075)`) · `--ui-shadow` (`0 14px 34px rgba(27,57,53,.07)`) · `--student-shadow` (`0 18px 55px rgba(27,77,68,.08)`) | ۳ فایل |
| گاتر/فاصله | `--student-gutter: clamp(18px,3vw,48px)` · `--ui-space-1..6` (4..24px) · فواصل hardcode در globals | ۳ فایل |

### ۱.۲ سلکتورهای تعریفشده در چند فایل (cascade-order-dependent)
`.app-shell` ×۳ · `.admin-shell` ×۳ · `.account-page-shell` ×۳ · `.pc-root` ×۲ · `.fc-root` ×۲ · `.exam-topbar`/`.exam-page` ×۲ · `.admin-topbar` ×۲ · `.admin-login-shell`/`.admin-login-card` ×۲ · `.admin-education-page`/`.admin-education-card` ×۲ · `.account-topbar` ×۲

### ۱.۳ تعریف دوبارهٔ کلاس‌ها **درون خود globals.css**
| کلاس | تعریف ۱ | تعریف ۲ | تعارض |
|---|---|---|---|
| `.primary-button/.outline-button` | L729–732 | L1099–1101 | تکرار + افزودن `text-decoration` در دومی |
| `.admin-card` | L788: `padding:20px; box-shadow:var(--shadow)` | L2485: `padding:14px; بدون سایه; border-radius: fallback 12px` | **padding/sایه متناقض** — رندر نهایی = ادغام تصادفی دو طراحی |

---

## ۲. سبک‌های Inline و رنگ‌های Hardcode در TSX (نقض تم/دارک‌مود)

> **باگ `UX-DARK-01` (High):** رنگ inline مثل `style={{ color: "#1f2937" }}` از متغیرهای تم (`--ink` که runtime عوض می‌شود) پیروی نمی‌کند؛ در Dark Mode متن تیره روی پس‌زمینهٔ تیره **نامرئی** می‌شود.

| فایل | `style={{}}` | hex hardcode | rgba hardcode |
|---|---|---|---|
| `ParentSchoolWorkspace.tsx` | **۱۲۷** | ۳۰ | ۱۲ |
| `AdminExamsPanel.tsx` | **۱۰۵** | ۵ | — |
| `TeacherWorkspace.tsx` | ۸۲ | — | ۲۳ |
| `AdminParentSchoolPanel.tsx` | ۷۶ | **۳۴** | — |
| `AdminClassroomsPanel.tsx` | ۶۹ | — | ۱۰ |
| `app/app/parent/page.tsx` | ۶۴ | — | ۱۰ |
| `PlannerWorkspace.tsx` | ۴۴ | — | ۱۴ |
| `ExamsWorkspace.tsx` | ۴۳ | ۵ | ۱۱ |
| `PublicLandingPage.tsx` | ۳۵ | ۳۵ | — (لندینگ عمومی با تم ثابت — شدت کمتر) |
| `AdminAppearancePanel.tsx` | — | ۷ | — (پیش‌نمایش رنگ — مجاز) |
| `lib/preferences.ts` | — | ۸۵ | — (منبع پالت — **معتبر و مجاز**) |

### ۲.۱ عدم پوشش وضعیت‌های مشترک UI
کلاس‌های `empty-state` فقط ۳ مصرف، `skeleton` ۳، `spinner` ۱، `loading-state` ۱ — بقیهٔ صفحات وضعیت‌های خودشان را ad-hoc می‌سازند (فاقد یکنواختی و برخی فاقد RTL/دسترس‌پذیری).

---

## ۳. ناهماهنگی‌های ناحیه‌ای

| ناحیه | مشاهدات |
|---|---|
| **پوستهٔ دانش‌آموز** (`.app-shell`) | دو بازطراحی روی هم (`student-redesign.css` + `darsyar-theme.css` هر دو `.app-shell .new-chat-button` و `.suggestion-grid button` را استایل می‌دهند)؛ عرض محتوا `--student-content: 980px` در برابر `--ui-space`‌های پنل ادمین |
| **پنل ادمین** (`.admin-shell`) | ۲۶ تب با پنل‌های مستقل؛ `.admin-card` دو تعریفی (§۱.۳) + فرم‌های `font-size: 11px` (خیلی ریز) در برابر تایپوگرافی جدید |
| **والدین/معلم** | بیشترین inline-style (جدول §۲) — تقریباً خارج از هر دو سیستم طراحی |
| **لندینگ عمومی** | رنگ‌های hardcode مخصوص خود (قابل قبول‌تر — تم ثابت عمومی) |
| **جدول‌ها/مودال‌ها** | نسخه‌های متعدد جدول (`.data-table` در globals + جدول‌های Tailwindی + جدول‌های inline-style) |

---

## ۴. طرح «یک منبع معتبر» (Design System) — تصمیم معماری

> مطابق قید کاربر: **ادغام فایل‌ها صرفاً برای کم‌کردن تعداد ممنوع**؛ معماری لایه‌ای حفظ می‌شود.

| لایه | فایل | نقش |
|---|---|---|
| ۰. توکن‌ها | `app/tokens.css` **(جدید)** | **تنها منبع معتبر**: پالت معنایی (سازگار با قرارداد runtime `--ink/--card/...` از `preferences.ts`)، مقیاس تایپوگرافی (Vazirmatn)، مقیاس فاصله، radius، shadow، اندازهٔ کنترل‌ها (حداقل لمسی 44px)، بریک‌پوینت‌ها |
| ۱. پایه | `globals.css` (کاهش‌یافته) | ریست، لایوت، کلاس‌های عمومی — **بدون تعریف دوباره**؛ همه از توکن‌ها |
| ۲. ناحیه‌ای | `interface-redesign.css` / `student-redesign.css` / `darsyar-theme.css` | حفظ scope؛ متغیرهای محلی (`--ui-*`/`--student-*`) به **نگاشت alias** روی توکن‌های مرکزی تبدیل می‌شوند |
| ۳. کامپوننت | `components/ui/*` **(جدید)** | Button/Card/Field/Table/Modal/Badge/StatCard/EmptyState/ErrorState/Loading — با کلاس‌های مبتنی بر توکن؛ جایگزین تدریجی inline-styleها |

**سازگاری:** توکن‌های جدید مقادیر امروزِ `darsyar-theme` (`--radius-card: 18px`, `--radius-control: 12px`) را مرجع می‌گیرند تا تغییر بصری کنترل‌شده باشد؛ متغیرهای runtime `preferences.ts` دست‌نخورده‌اند (پالت کاربری همچنان حاکم).
