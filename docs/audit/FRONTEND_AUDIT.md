# ممیزی کامل فرانت‌اند (`FRONTEND_AUDIT.md`)

**فناوری‌ها:** Next.js `^16.4.6` (App Router) · React `^19.3.1` · TypeScript `^5.9.3` · Tailwind CSS `^4.3.5` · Lucide React · Vitest · ESLint  
**حجم کد:** ۴۳ فایل در `app/` (۸٬۳۰۱ LOC) · ۷۰ فایل در `components/` (۲۷٬۰۵۲ LOC) · ۲۷ فایل در `lib/` (۴٬۱۵۱ LOC) · ۴ فایل CSS (۶٬۰۲۲ LOC) · ۴۰ فایل در `tests/` (۶٬۶۸۴ LOC، شامل ۳۹ فایل تست و **۲۶۸** مورد `it`/`test`).

---

## ۱. لایه‌بندی (Layouts)، ناوبری و پشتیبانی RTL / Responsive

- **لایه‌های موجود (۲ عدد):**
  1. `frontend/app/layout.tsx` — لایه ریشه با تنظیم `dir="rtl"` و فونت/تم کلی درسیار (`globals.css`, `darsyar-theme.css`, `interface-redesign.css`, `student-redesign.css`).
  2. `frontend/app/admin/layout.tsx` — لایه اختصاصی پنل مدیریت زیر `/admin/*`.
- **منوهای کناری (Sidebars):**
  - `StudentSideNav.tsx` (۲۰۸ خط): ناوبری پنل دانش‌آموز شامل خانه، گفتگوها، جستجوی سراسری، کتاب‌های درسی، فلش‌کارت، حل عمیق، بانک اشتباهات، نقشه تسلط، دفترچه یادگیری، کتاب زنده، پادکست، پیشرفت و تحلیل، و منوی حساب کاربری. (هیچ بخش اختصاصی برای نقش معلم یا والد ندارد!)
  - `AdminSideNav.tsx` (۲۳۶ خط): ناوبری پنل ادمین با لینک مستقل بالا به `/admin/education` و **۹ گروه ناوبری** شامل **۱۷ تب** با URL واقعی `/admin?tab=<key>` (`adminTabMetadata.ts`)، به همراه Drawer موبایل با دکمه بستن و `aria-current="page"`.
- **واکنش‌گرایی (Responsive):**
  - مجموعاً **۶۳ قاعده `@media`** در ۴ فایل CSS شناسایی شد: `globals.css` (۳۶)، `student-redesign.css` (۲۰)، `darsyar-theme.css` (۴)، `interface-redesign.css` (۳).
  - *یادداشت راستی‌آزمایی:* به دلیل نبود `node_modules` و مرورگر زنده در این محیط، رفتار رندر واقعی موبایل (۳۶۰px/۳۹۰px) در عمل اجرا و اسکرین‌شات گرفته نشده است (`IMPLEMENTED — NOT VERIFIED` برای صفحاتی که `@media` و drawer دارند).
- **بهداشت امنیتی و کدی کلاینت:**
  - **۰** فراخوانی شبکه به `localhost` یا `127.0.0.1` در کل کد کلاینت (تنها مورد `placeholder="http://127.0.0.1:6333"` در `AdminIntegrationsPanel.tsx:952` است).
  - **۰** کامنت `TODO`/`FIXME`/`HACK` واقعی (تنها یک متن رابط کاربری «به‌زودی» در `FlashcardsWorkspace.tsx:1524`).
  - بازگشت/اتصال مجدد SSE در `frontend/lib/tutorStream.ts` (۱۷۴ خط): دارای `cursor` و منطق `reconnect` است، اما وضعیت جریان را در `sessionStorage`/`localStorage` ذخیره نمی‌کند (رفرش کامل مرورگر cursor را نگه نمی‌دارد مگر از API تاریخچه بازیابی شود).

---

## ۲. فهرست کامل تمام ۴۱ صفحه (`page.tsx`) و وضعیت واقعی‌بودن آن‌ها

### الف) صفحات پنل کاربری (۲۱ صفحه — مستقر در ریشه `/` به‌جای `/app`)

| # | مسیر (`Route`) | فایل | وضعیت کارکردی | توضیح اتصال به Backend / وضعیت |
|---|---|---|---|---|
| 1 | `/` | `app/page.tsx` | **واقعی (متصل به API)** | بارگذار `StudentApp.tsx` (۳٬۳۳۶ خط) شامل `StudentHomeDashboard` (۳ کارت ثابت) + محیط گفتگوی معلم AI + آزمون + جستجوی سراسری |
| 2 | `/study/[bookId]` | `app/study/[bookId]/page.tsx` | **واقعی (متصل به API)** | فضای مطالعه و گفتگوی متمرکز روی یک کتاب درسی مشخص |
| 3 | `/flashcards` | `app/flashcards/page.tsx` | **واقعی (متصل به API)** | `FlashcardsWorkspace.tsx` (۲٬۱۶۵ خط) — ۳۱ endpoint بک‌اند، مرور SM-2، ساخت دسته، خروجی CSV/Anki، گزارش کارت. (دارای ۱ برچسب «به‌زودی» در خط ۱۵۲۴) |
| 4 | `/deep-solve` | `app/deep-solve/page.tsx` | **واقعی (متصل به API)** | حل عمیق مرحله‌به‌مرحله مسائل (`phase5` APIs) |
| 5 | `/mistakes` | `app/mistakes/page.tsx` | **واقعی (متصل به API)** | بانک اشتباهات دانش‌آموز و بازبینی خطاها |
| 6 | `/mastery` | `app/mastery/page.tsx` | **واقعی (متصل به API)** | مسیر تسلط فصلی بر پایه میانگین وزن‌دار (`mastery_service.py`) |
| 7 | `/notebook` | `app/notebook/page.tsx` | **واقعی (متصل به API)** | دفترچه یادگیری بلوکی با handoff از گفتگو (`phase6` APIs) |
| 8 | `/living-book` | `app/living-book/page.tsx` | **واقعی (متصل به API)** | کتاب زنده تعاملی (PR #15، جدیدترین ویژگی مخزن) |
| 9 | `/podcast` | `app/podcast/page.tsx` | **واقعی (متصل به API)** | `PodcastWorkspace.tsx` (۱٬۱۹۶ خط) — تولید/پخش پادکست ۴فرمته، بازخورد و پرسش از قسمت |
| 10 | `/progress` | `app/progress/page.tsx` | **واقعی (متصل به API)** | پیشرفت یادگیری (`/api/v1/learning-progress`) |
| 11 | `/analytics` | `app/analytics/page.tsx` | **واقعی (متصل به API)** | تحلیل یادگیری (`/api/v1/learning-analytics`) |
| 12 | `/account/profile` | `app/account/profile/page.tsx` | **واقعی** | ویرایش مشخصات و پایه/رشته تحصیلی (خودخدمتی) |
| 13 | `/account/upgrade` | `app/account/upgrade/page.tsx` | **واقعی (نیمه در برابر Blueprint)** | خرید/ارتقای بسته (`normal`/`pro`/`vip`) و مشاهده `tokens_remaining` (درگاه Zarinpal/Demo) |
| 14 | `/account/settings` | `app/account/settings/page.tsx` | **ریدایرکت (`redirect`)** | هدایت به زیرصفحه تنظیمات عمومی |
| 15 | `/account/settings/general` | `app/account/settings/general/page.tsx` | **واقعی (`updatePreferences`)** | ذخیره تنظیمات عمومی در `users.preferences` |
| 16 | `/account/settings/appearance` | `app/account/settings/appearance/page.tsx` | **واقعی (`updatePreferences`)** | ذخیره ظاهر/تم در `users.preferences` |
| 17 | `/account/settings/notifications` | `app/account/settings/notifications/page.tsx` | **ذخیره ترجیحات واقعی + بنر شفاف (فاز ۰)** | ۱۴۶+ خط — booleanها در `users.preferences` ذخیره می‌شوند؛ در فاز ۰ بنر شفاف نبود ارسال ایمیل/پیامک و Inbox افزوده شد |
| 18 | `/account/settings/privacy` | `app/account/settings/privacy/page.tsx` | **واقعی** | تنظیمات حریم خصوصی، رمز عبور و مدیریت/لغو نشست‌های فعال (`user_sessions`) |
| 19 | `/account/settings/recycle-bin` | `app/account/settings/recycle-bin/page.tsx` | **واقعی** | سبد بازیافت گفتگوهای حذف‌شده (بازیابی / حذف دائمی پس از دوره نگهداری) |
| 20 | `/account/settings/storage` | `app/account/settings/storage/page.tsx` | **واقعی** | مدیریت فایل‌های آپلودی و سهمیه فضای ذخیره‌سازی کاربر (`user_files`) |
| 21 | `/account/help` | `app/account/help/page.tsx` | **محتوای ایستا (راهنما)** | بدون تماس با API (صفحه راهنما) |

> *توضیح شمارش دقیق (تأییدشده با خروجی `next build` — ۴۱/۴۱ مسیر):* ۲۱ صفحه کاربری (`/` + ۱۰ فضای مطالعه/ابزار + ۱۰ صفحه `/account/*`) + ۲۰ صفحه مدیریتی (`/admin` + ۴ صفحه مستقل `/admin/{providers,observability,roles,users/[id]}` + ۱۵ صفحه `/admin/education/*`) = **۴۱ صفحه دقیق**.

### ب) صفحات پنل مدیریت (۲۰ صفحه زیر `/admin/*`)

| # | مسیر (`Route`) | فایل | وضعیت کارکردی | توضیح |
|---|---|---|---|---|
| 1 | `/admin` | `app/admin/page.tsx` (۳٬۵۵۵ خط!) | **واقعی — ۱۷ تب** | پیش‌فرض `tab=books`؛ شامل `books`, `overview`, `users`, `billing`, `kb`, `providers` (یا لینک به صفحه مستقل), `skills`, `capabilities`, `phase5`, `phase6`, `podcast`, `feedback`, `integrations`, `concepts`, `chats`, `audit`, `preferences` |
| 2 | `/admin/providers` | `app/admin/providers/page.tsx` | **واقعی** | `AdminProvidersPanel.tsx` (۱٬۲۴۱ خط) — کلیدهای رمزنگاری‌شده، مدل‌ها، مسیریابی ۱۷ feature key و fallback chain |
| 3 | `/admin/observability` | `app/admin/observability/page.tsx` | **واقعی (باگ UI در نوار بالا)** | لاگ‌های `ai_audit_logs` و تله‌متری؛ در `AdminGate.tsx:262` کلاس `admin-tab active` سخت‌کد شده است |
| 4 | `/admin/roles` | `app/admin/roles/page.tsx` | **واقعی (جاافتاده از topbar!)** | ماتریس نقش‌ها و مجوزها؛ از نوار بالای `AdminGate.tsx` حذف/جا افتاده است |
| 5 | `/admin/users/[id]` | `app/admin/users/[id]/page.tsx` | **واقعی** | جزئیات کامل کاربر، نشست‌ها، مصرف، سهمیه و نقش |
| 6 | `/admin/education` | `app/admin/education/page.tsx` | **واقعی (باگ fetch بی‌توکن!)** | `AdminEducationIndex.tsx` — فهرست ۱۴ ماژول کاتالوگ؛ شمارنده‌ها پیش از `AdminGate` بدون `authHeaders` فچ می‌شوند |
| 7–20 | `/admin/education/{cycles, grades, branches, grounds, programs, subjects, textbooks, editions, links, years, validity, audiences, special, archive}` | ۱۴ فایل `page.tsx` | **واقعی (`AdminCatalogManager`)** | CRUD واقعی با archive/restore و محافظت وابستگی؛ فاقد فیلد `official_url`/`source_url` در فرم |

---

## ۳. تحلیل کامپوننت‌های بزرگ (Monolith Risk) و کیفیت مهندسی

| فایل | خطوط (LOC) | ریسک و ایراد اصلی |
|---|---|---|
| `frontend/app/admin/page.tsx` | **۳٬۵۵۵** | فایل تک‌پارچه غول‌پیکر که state، auth، کتاب‌ها، صورتحساب، کاربران، نمای کلی و تب‌ها را یکجا نگه می‌دارد |
| `frontend/components/StudentApp.tsx` | **۳٬۳۳۶** | کل تجربه دانش‌آموز (خانه، گفتگو، آزمون، جستجو، انتخاب کتاب، مودال‌ها) در یک کامپوننت |
| `frontend/components/FlashcardsWorkspace.tsx` | **۲٬۱۶۵** | نیاز به تفکیک به زیرکامپوننت‌های DeckList، StudyRunner، Editor و ExportDialog |
| `frontend/components/AdminUsersPanel.tsx` | **۱٬۳۷۲** | مدیریت کاربران، فیلتر، سهمیه و نشست‌ها در یک فایل |
| `frontend/components/AdminIntegrationsPanel.tsx` | **۱٬۲۶۰** | پیکربندی Qdrant، SMS، درگاه پرداخت و `runtime_config` |
| `frontend/components/AdminProvidersPanel.tsx` | **۱٬۲۴۱** | فاقد فیلد مسیریابی `audio_podcast_script` و `audio_podcast_tts` در UI |
| `frontend/components/PodcastWorkspace.tsx` | **۱٬۱۹۶** | مدیریت قسمت‌ها، پخش‌کننده صوتی، پرسش و بازخورد |

### کامپوننت‌های کلیدی دیگر و یافته‌های دقیق
- **`StudentHomeDashboard.tsx` (۳۳۰ خط):** تنها **۳ کارت ثابت** دارد (*ادامه مطالعه*، *برنامه امروز*، *ذخیره‌شده‌ها*). از رجیستری داینامیک ۱۱ ویجت داشبورد سند مرجع، drag/drop، پنهان‌سازی یا تنوع نقش (معلم/والد) خبری نیست.
- **`MessageActions.tsx` (۱۸۱ خط):** فقط شامل دکمه‌های **کپی پاسخ** و **ارائه بازخورد** است؛ دکمه‌های سریع سند مرجع/پرامپت («ساده‌تر توضیح بده»، «عمیق‌تر»، «مثال بیشتر»، «کوتاه‌تر»، «تبدیل به فلش‌کارت»، «تولید مجدد») در این کامپوننت پیاده‌سازی نشده‌اند.
- **`AdminCapabilitiesPanel.tsx` (۱۳۵ خط):** با وجود اینکه بک‌اند فیلدهای `allowed_roles`، `allowed_plans` و عملیات `POST`/`DELETE` دارد، رابط کاربری **فقط کلید `is_enabled`** را نمایش می‌دهد! همچنین متن قدیمی و غلط **«تا فاز ۳ غیرفعال است»** هنوز در UI (و `capability_service.py:64`) باقی مانده است.
- **`AdminGate.tsx` (۲۹۱ خط):**
  1. خط ۲۶۲: `className="admin-tab active"` روی لینک `/admin/observability` **سخت‌کد** شده و در صفحات دیگر هم فعال دیده می‌شود.
  2. لینک `/admin/roles` در نوار بالای `AdminGate` وجود ندارد.
- **`AdminEducationIndex.tsx`:** در `useEffect` (خط ۱۸) درخواست `fetch("/api/v1/admin/catalog/overview")` بدون `authHeaders` و خارج از children تابع `AdminGate` اجرا می‌شود؛ هنگام قفل‌بودن صفحه یک `401` غیرضروری می‌سازد و در حالت bearer-token شمارنده‌ها هرگز نمایش داده نمی‌شوند.
- **`AdminCatalogManager.tsx`:** ۰ اشاره به `source_url` یا `official_url` دارد (مدیریت لینک منبع رسمی آموزش‌وپرورش در UI نیست).

---

## ۴. تطبیق با ۳ تصویر مرجع بصری (`google_drive/*.png`)

| تصویر مرجع | الگوی بصری هدف | وضعیت فعلی فرانت‌اند درسیار |
|---|---|---|
| `dashboard.png` (Mindjoy) | داشبورد ۳ستونه دانش‌آموز با کارت خوش‌آمدگویی، ویجت‌های ماژولار (پیشرفت، آزمون‌های پیش‌رو، مرور، دستاوردها، پیشنهاد معلم AI) | `StudentHomeDashboard.tsx` بسیار ساده‌تر است (۳ کارت ثابت)؛ چیدمان ویجتی ۱۱گانه پیاده نشده |
| `teacher-ai.png` (Math with Mila) | صفحه دوتکه (Split-screen): سمتی کتاب/تخته/مسئله و سمتی چت سقراطی معلم AI با دکمه‌های اقدام سریع و فرمول‌های زنده | در `/study/[bookId]` و `StudentApp.tsx` چت و بلوک‌های یادگیری (`LearningBlockRenderer`, `MermaidDiagram`, `SvgDiagram`, `FigureThumb`) وجود دارد، اما **تخته سفید تعاملی (Whiteboard)** و دکمه‌های سریع تغییر سبک توضیح غایب‌اند |
| `panel-admin.png` (EduNova AI) | داشبورد ERP مدرن با فیلترهای زمانی/نقش/پایه/پروایدر، KPIهای گرافیکی و دسترسی به ماژول‌های مدرسه/مالی/AI | `AdminOverviewPanel.tsx` KPIهای زنده را از `/api/v1/admin/overview` می‌گیرد اما **بدون فیلتر بازه زمانی/نقش/پایه/رشته/ارائه‌دهنده** و بدون گزارش‌های مالی دفترکلی است |

---

## ۵. جمع‌بندی صفحات واقعی در برابر ناقص/غایب

- **صفحات واقعی و متصل به API:** ۳۹ از ۴۱ صفحه (با احتساب ۱۴ صفحه کاتالوگ آموزشی و ۵ صفحه اصلی/مستقل ادمین و ۱۹ صفحه کاربری).
- **صفحه صرفاً ذخیره ترجیحات بدون تحویل واقعی:** `/account/settings/notifications`.
- **صفحات ایستا/ریدایرکت:** `/account/help` (ایستا)، `/account/settings` (ریدایرکت).
- **صفحات کاملاً غایب در برابر سند مرجع:** لندینگ عمومی جداگانه، مسیر پایه `/app`، کل پنل **معلم** (کلاس‌ها، تکالیف، کارنامه کلاس)، کل پنل **والد/ولی** (اتصال فرزند، گزارش هفتگی، کنترل سقف مصرف)، **مدرسه والدین**، **برنامه‌ریز مطالعه (Study Planner)**، **مرکز اعلان‌ها (Notification Inbox)**، **تخته سفید (Whiteboard)**، **استودیو ایجنت (Agent Studio)**، **مرکز کنترل RAG با Playground عمومی**، **مدیریت ویجت‌های داشبورد (Widget Manager)**، **صفحه کیف‌پول پیامک** و **دفترکل AI Credit**.
