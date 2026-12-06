# ممیزی کامل پنل کاربری (`USER_PANEL_AUDIT.md`)

این سند تمام بخش‌های **پنل کاربری** (دانش‌آموز، معلم، والد/ولی) و **۱۱ ویجت داشبورد سند مرجع (`Darsyar_Master_Blueprint_FA.md`)** را بر اساس **۹ معیار دقیق دستور #۳** ارزیابی می‌کند:
1. وجود صفحه · 2. فعال بودن مسیر · 3. وجود Backend · 4. وجود Database · 5. اعمال سطح دسترسی (RBAC) · 6. کار کردن واقعی دکمه‌ها · 7. نمایش داده واقعی · 8. کارکرد موبایل (بر پایه `@media`/Drawer در کد؛ رندر زنده اجرا نشده) · 9. وضعیت‌های `Loading / Empty / Error`.

> **نکته کلیدی مسیرها:** در سند مرجع، پنل کاربری زیر پیشوند `/app/...` (جدا از سایت/لندینگ) تعریف شده است، اما در مخزن فعلی کل پنل دانش‌آموز در ریشه **`/`** قرار دارد. همچنین **اجرای زنده/E2E محلی مسدود است (`BLOCKED`)**؛ بنابراین بخش‌های پیاده‌سازی‌شده و دارای CI سبز (`47182000224`) با عنوان دقیق **`IMPLEMENTED — NOT VERIFIED`** درج شده‌اند.

---

## ۱. ماتریس ۹معیاره قابلیت‌های پنل دانش‌آموز

| بخش / قابلیت | مسیر فعلی | ۱. صفحه | ۲. مسیر | ۳. BE | ۴. DB | ۵. RBAC | ۶. دکمه‌ها | ۷. داده واقعی | ۸. موبایل (CSS) | ۹. L/E/Err | وضعیت نهایی |
|---|---|---|---|---|---|---|---|---|---|---|---|
| خانه / داشبورد دانش‌آموز | `/` (`StudentHomeDashboard.tsx`) | بله | بله | بله | بله | `require_student` | بله | بله (۳ کارت ثابت) | بله (کدی) | بله | **PARTIAL** *(فقط ۳ کارت، نه ۱۱ ویجت)* |
| معلم خصوصی AI و چت | `/` و `/study/[bookId]` (`StudentApp.tsx`) | بله | بله | `tutor.py` (۲۰) | `chat_*` (۵) | `require_student` | ناقص *(کمبود دکمه‌های سریع سبک)* | بله (SSE قابل‌بازیافت) | بله (کدی) | بله | **PARTIAL** *(بدون تخته سفید و دکمه‌های سریع)* |
| کاتالوگ و انتخاب پایه/رشته | `AcademicProfileGate` + `/account/profile` | بله | بله | `academic_profile.py` | `student_academic_profiles` | `require_student` | بله | بله (خودخدمتی) | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| مطالعه متمرکز کتاب | `/study/[bookId]` | بله | بله | `curriculum.py` + `tutor.py` | `books`, `book_pages`, `source_figures` | باگ `409` برای `super_admin`/`moderator` | بله | بله | بله (کدی) | بله | **PARTIAL** *(باگ `dependencies.py:117`)* |
| فلش‌کارت و تکرار فاصله‌دار | `/flashcards` (`FlashcardsWorkspace.tsx`) | بله | بله | `flashcards.py` (۳۱) | `flashcard_*` (۵) | `require_student` | بله *(۱ برچسب «به‌زودی» L1524)* | بله (SM-2 + CSV/Anki) | بله (کدی) | بله | **PARTIAL** *(SM-2 به‌جای FSRS)* |
| حل عمیق مسائل | `/deep-solve` | بله | بله | `phase5.py` | `deep_solve_sessions` | `require_student` | بله | بله | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** *(بدون SymPy)* |
| بانک اشتباهات | `/mistakes` | بله | بله | `phase5.py` | `mistake_bank_items` | `require_student` | بله | بله | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| نقشه/مسیر تسلط | `/mastery` | بله | بله | `phase5.py` | `mastery_*` (۲) | `require_student` | بله | بله (قاعده‌محور) | بله (کدی) | بله | **PARTIAL** *(میانگین وزن‌دار به‌جای BKT)* |
| آزمون و ارزیابی | درون `StudentApp` (`ExamRunner`) | بله (مودال/نما) | فاقد صفحه مستقل `/exams` | `exams.py` (۴) | `exam_sessions` | `require_student` | بله (کلید مخفی قبل از ثبت) | بله (فقط MCQ A–D) | بله (کدی) | بله | **PARTIAL** *(فقط تستی؛ بدون تشریحی/بانک سؤال)* |
| دفترچه یادگیری بلوکی | `/notebook` | بله | بله | `phase6.py` | `notebooks`, `notebook_blocks` | `require_student` | بله (با handoff) | بله | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| کتاب زنده تعاملی *(مزیت repo)* | `/living-book` | بله | بله | `phase6.py` | `living_book_cache` | `require_student` | بله | بله | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| پادکست آموزشی و TTS | `/podcast` (`PodcastWorkspace.tsx`) | بله | بله | `podcast.py` (۱۵) + `tts` | `podcast_*` (۴) + `audio_cache` | `require_student` | بله (۴ فرمت) | بله *(وابسته به `ffmpeg`)* | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| پیشرفت و تحلیل یادگیری | `/progress` و `/analytics` | بله | بله | `learning_*.py` (۴) | `learning_events`, `learning_evidence` | `require_student` | بله | بله | بله (کدی) | بله | **IMPLEMENTED — NOT VERIFIED** |
| حساب کاربری، امنیت، سبد بازیافت و فایل‌ها | `/account/{profile,settings/privacy,settings/recycle-bin,settings/storage}` | بله | بله | `account.py` (۲۰) | `users`, `user_sessions`, `user_files` | session کاربر | بله | بله | بله (کدی) | بله | **VERIFIED (واحد/SQLite)** |
| اشتراک و پرداخت | `/account/upgrade` | بله | بله | `plans.py` (۵) | `plans`, `payment_transactions` | session کاربر | بله (Zarinpal/Demo) | بله (`normal`/`pro`/`vip`) | بله (کدی) | بله | **PARTIAL** *(بدون AI Credit ledger و ۴ پلن Blueprint)* |
| تنظیمات عمومی و ظاهر | `/account/settings/{general,appearance}` | بله | بله | `account.py` | `users.preferences` | session کاربر | بله | بله | بله (کدی) | بله | **VERIFIED (واحد/SQLite)** |
| تنظیمات اعلان‌ها | `/account/settings/notifications` | بله | بله | ذخیره JSON | `users.preferences` | session کاربر | ذخیره واقعی + بنر شفاف *(فاز ۰)* | **ترجیح ذخیره می‌شود؛ ارسال/Inbox در فاز بعد** | بله (کدی) | بله | **PARTIAL** |
| راهنما | `/account/help` | بله | بله | ندارد | ندارد | عمومی | ایستا | محتوای ایستا | بله (کدی) | — | **IMPLEMENTED — NOT VERIFIED** |
| برنامه‌ریز مطالعه (Study Plan) | ندارد | خیر | خیر | خیر | خیر | — | — | — | — | — | **NOT IMPLEMENTED** |
| تخته سفید تعاملی (Whiteboard) | ندارد | خیر | خیر | خیر | خیر | — | — | — | — | — | **NOT IMPLEMENTED** |
| مرکز اعلان‌ها (Notification Inbox) | ندارد | خیر | خیر | خیر | خیر | — | — | — | — | — | **NOT IMPLEMENTED** |
| صفحه مستقل لندینگ + انتقال به `/app` | ندارد | خیر | خیر | — | — | — | — | — | — | — | **NOT IMPLEMENTED** |

---

## ۲. ماتریس ۹معیاره پنل معلم و پنل والد/ولی

| بخش / نقش | ۱. صفحه | ۲. مسیر | ۳. BE | ۴. DB | ۵. RBAC | ۶. دکمه‌ها | ۷. داده | ۸. موبایل | ۹. L/E/Err | وضعیت |
|---|---|---|---|---|---|---|---|---|---|---|
| **پنل معلم — مدیریت کلاس‌ها** | خیر | خیر | خیر *(واژه `classroom` فقط برچسب UI چت است)* | خیر | نقش `teacher` وجود دارد ولی فضای کاری ندارد | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |
| **پنل معلم — تکالیف و تصحیح** | خیر | خیر | خیر | خیر | — | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |
| **پنل معلم — طراحی آزمون کلاسی و کارنامه** | خیر | خیر | خیر | خیر | — | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |
| **پنل والد/ولی — ورود و دسترسی پایه** | خیر | خیر | **مسدود (`403` در `dependencies.py:96`!)** | خیر | نقش `guardian` قفل کامل است | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED (باگ قفل نقش)** |
| **پنل والد — اتصال به فرزند و گزارش هفتگی** | خیر | خیر | خیر | خیر (`parent_student_links` ندارد) | — | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |
| **پنل والد — سقف مصرف / کیف‌پول** | خیر | خیر | خیر | خیر | — | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |
| **مدرسه والدین (Parent School)** | خیر | خیر | خیر | خیر | — | خیر | خیر | خیر | خیر | **NOT IMPLEMENTED** |

---

## ۳. ممیزی ۱۱ ویجت داشبورد دانش‌آموز (در برابر سند مرجع و `dashboard.png`)

در `Darsyar_Master_Blueprint_FA.md` داشبورد دانش‌آموز باید دارای **رجیستری سمت سرور** و **۱۱ ویجت ماژولار قابل‌پیکربندی** باشد. بررسی `frontend/components/StudentHomeDashboard.tsx` (۳۳۰ خط) نشان داد تنها **۳ کارت ثابت** وجود دارد: *(۱) ادامه مطالعه، (۲) برنامه/کارهای امروز، (۳) موارد ذخیره‌شده*.

| # | ویجت مورد انتظار سند مرجع | پوشش فعلی در `StudentHomeDashboard.tsx` | رجیستری سرور / چیدمان کاربر | وضعیت |
|---|---|---|---|---|
| 1 | خوش‌آمدگویی و هویت تحصیلی (پایه/رشته/سال) | نمایش مختصر در هدر `StudentApp` | خیر | **PARTIAL** |
| 2 | ادامه آخرین مطالعه / گفتگوی اخیر | کارت ثابت «ادامه» | خیر (سخت‌کد) | **PARTIAL** |
| 3 | برنامه و کارهای امروز (Today / Study Tasks) | کارت ثابت «امروز» (داده‌های مرور/ادامه، نه Study Plan کامل) | خیر | **PARTIAL** |
| 4 | کتاب‌های درسی پایه/رشته من | در نوار کناری/انتخاب‌گر (`StudentApp`)، نه ویجت کارتی مستقل داشبورد | خیر | **PARTIAL** |
| 5 | وضعیت تسلط و پیشرفت دروس (Mastery/Progress) | صفحه مستقل `/mastery` و `/progress` دارد، در داشبورد ویجت ندارد | خیر | **PARTIAL** |
| 6 | مرور فلش‌کارت‌های موعددار (Due Reviews) | در `/flashcards` هست؛ ویجت اختصاصی مستقل با شمارنده در داشبورد کامل نیست | خیر | **PARTIAL** |
| 7 | آزمون‌های اخیر و آمادگی امتحان | `ExamRunner` بدون ویجت داشبورد | خیر | **NOT IMPLEMENTED** |
| 8 | بانک اشتباهات پرتکرار | صفحه `/mistakes` هست، ویجت داشبورد ندارد | خیر | **NOT IMPLEMENTED** |
| 9 | موارد ذخیره‌شده / دفترچه یادگیری | کارت ثابت «ذخیره‌شده‌ها» | خیر | **PARTIAL** |
| 10 | موجودی AI Credit و وضعیت بسته اشتراک | در `/account/billing` و منوی حساب؛ ویجت دفترکل AI Credit نیست | خیر | **PARTIAL** |
| 11 | پیشنهاد هوشمند معلم AI / پادکست / دستاوردها و استریک | وجود ندارد (در `dashboard.png` بخش مرکزی/کناری شاخص است) | خیر | **NOT IMPLEMENTED** |

**زیرساخت Widget Registry:** جدول `widget_definitions` یا `user_dashboard_layouts` و API ذخیره چیدمان **اصلاً وجود ندارد** (`NOT IMPLEMENTED`).

---

## ۴. جزئیات مهم UX و باگ‌های پنل کاربری

1. **دکمه‌های اقدام سریع روی پیام معلم AI (`MessageActions.tsx`):** فقط «کپی پاسخ» و «ارائه بازخورد» پیاده شده است؛ دکمه‌های «ساده‌تر توضیح بده»، «عمیق‌تر»، «مثال بیشتر»، «کوتاه‌تر»، «تبدیل به فلش‌کارت»، «ذخیره در دفترچه» و «تولید مجدد» غایب یا پراکنده هستند.
2. **عدم بقای cursor جریان SSE پس از Refresh (`frontend/lib/tutorStream.ts`):** قابلیت `cursor` و `reconnect` در حافظه تب کار می‌کند اما در `sessionStorage`/`localStorage` ذخیره نمی‌شود.
3. **بازخورد پاسخ (`feedback.py`):** ۵ دلیل استاندارد (`wrong_answer`, `not_from_book`, `unclear`, `inappropriate`, `other`) در `/api/v1/feedback/answer` فعال است؛ اما endpoint جداگانه `/api/v1/feedback/flag` در فرانت‌اند مصرف نمی‌شود.
4. **مرجع بصری `teacher-ai.png`:** نمایش دوتکه واقعیِ (منبع PDF/تخته تعاملی در کنار چت گام‌به‌گام سقراطی) هنوز بدون تخته سفید و بدون هایلایت bbox صفحه است (استناد به شماره صفحه چاپی انجام می‌شود اما هایلایت ناحیه دقیق روی تصویر صفحه نداریم).
5. **متن «به‌زودی»:** تنها ۱ مورد در `FlashcardsWorkspace.tsx:1524`.
