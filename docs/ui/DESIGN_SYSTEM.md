# سیستم طراحی درسیار — `docs/ui/DESIGN_SYSTEM.md`

**تاریخ:** ۲۰۲۶/۱۲/۰۷ · **وضعیت:** پیاده‌سازی‌شده (فاز C/D) · **منبع اجرایی کد:** `frontend/app/tokens.css` + `frontend/app/ds-components.css` + `frontend/components/ui/`

> **قاعدهٔ یک:** هیچ مقدار بصری (رنگ/فاصله/شعاع/سایه/اندازه) در هیچ کامپوننتی hardcode نمی‌شود. همه چیز از توکن‌های این سند می‌آید.

---

## ۱. معماری لایه‌ای CSS (ترتیب بارگذاری در `app/layout.tsx`)

| # | فایل | نقش | مجاز به تعریف توکن؟ |
|---|---|---|---|
| ۰ | `app/tokens.css` | **تنها منبع معتبر مقادیر** (پالت قرارداد + توکن‌های معنایی + مقیاس‌ها + حالت‌های visual-style) | ✅ فقط اینجا |
| ۱ | `app/globals.css` | ریست + لایوت + کلاس‌های عمومی میراث (همه مصرف‌کنندهٔ توکن) | ❌ |
| ۲ | `app/ds-components.css` | کلاس‌های کامپوننت‌های مشترک `ds-*` | ❌ |
| ۳ | `app/interface-redesign.css` | پوسته‌های ناحیه‌ای (`--ui-*` = **alias** روی توکن‌ها) | ❌ (فقط alias/ساختار محلی) |
| ۴ | `app/student-redesign.css` | پوستهٔ دانش‌آموز (`--student-*` = alias) | ❌ |
| ۵ | `app/darsyar-theme.css` | استایل‌های تم Mint | ❌ |

**نگهبان‌های رگرسیون:** `frontend/tests/DesignSystem.test.tsx` (۱۶ تست) — تعریف دوبارهٔ کلاس‌ها، تعریف توکن خارج از tokens.css، و ترتیب importها را قفل می‌کند.

## ۲. پالت رنگ

### ۲.۱ پالت قرارداد (Contract — نام‌ها را تغییر ندهید)
این ۲۷ متغیر توسط `lib/preferences.ts` در runtime (با پالت کاربری + کنتراست‌سنج + تم روشن/تاریک) روی `:root` بازنویسی می‌شوند؛ مقادیر زیر فقط پیش‌فرض‌اند:

| توکن | مقدار پیش‌فرض | نقش |
|---|---|---|
| `--ink` | `#202b35` | متن اصلی |
| `--ink-secondary` | `#43514b` | متن ثانویه |
| `--muted` | `#76828b` | متن کم‌رنگ |
| `--canvas` | `#f8f6f1` | پس‌زمینهٔ صفحه |
| `--card` / `--elevated` / `--surface-muted` | `#ffffff` / `#fbfcfb` / `#eff5f3` | سطوح |
| `--line` / `--line-strong` | `#e7eceb` / `#d3deda` | حاشیه |
| `--teal` / `--teal-dark` / `--teal-soft` / `--mint` | `#0f766e` / `#0b5d57` / `#e6f2f0` / `#ccece3` | لهجه |
| `--accent-ink` | `#ffffff` | متن روی لهجه |
| `--success` / `--warning` / `--danger` | `#15803d` / `#b45309` / `#b91c1c` | وضعیت‌ها |
| `--coral` / `--gold` / `--indigo` / `--amber` | — | رنگ‌های کمکی |
| `--ui-font-family` / `--ui-font-size` / `--code-font-size` | Vazirmatn / 14px / 13px | فونت |

### ۲.۲ توکن‌های معنایی (Semantic — در کامپوننت‌ها از این‌ها استفاده کنید)
`--color-text` · `--color-text-secondary` · `--color-text-muted` · `--color-canvas` · `--color-surface` · `--color-surface-elevated` · `--color-surface-muted` · `--color-border` · `--color-border-strong` · `--color-accent` · `--color-accent-strong` · `--color-accent-soft` · `--color-on-accent` · `--color-success` · `--color-warning` · `--color-danger` · `--color-info`

> **دارک‌مود خودکار است:** چون semanticها از قرارداد مشتق می‌شوند و runtime قرارداد را در تم تاریک بازنویسی می‌کند، هر مقدار `var(--color-*)` به‌طور خودکار با تم می‌چرخد. **هرگز hex در `style={{}}` ننویسید** (باگ `UX-DARK-01`).

## ۳. تایپوگرافی (Vazirmatn — وزن‌های بارگذاری‌شده: 400/500/700)

| توکن | اندازه | کاربرد |
|---|---|---|
| `--text-2xs` | 10.5px | ریزترین caption |
| `--text-xs` | 12px | caption/توضیح |
| `--text-sm` | 13px | label/متن ثانویه |
| `--text-base` | 14px | متن اصلی · دکمه · جدول |
| `--text-md` | 15px | **ورودی فرم** (ضد auto-zoom موبایل) |
| `--text-lg` | 17px | عنوان کارت |
| `--text-xl` | 20px | عنوان بخش |
| `--text-2xl` | 24px | عنوان صفحه |
| `--text-3xl` | 30px | عدد آماری |

`--leading-tight: 1.45` (عناوین) · `--leading-normal: 1.8` (متن فارسی) · `--leading-relaxed: 2`

## ۴. فاصله‌گذاری (پایهٔ 4px)
`--space-1: 4px` … `--space-2: 8px` · `--space-3: 12px` · `--space-4: 16px` · `--space-5: 20px` (padding کارت) · `--space-6: 24px` · `--space-8: 32px` · `--space-10: 40px` · `--space-12: 48px` · `--space-16: 64px`

## ۵. گوشه، سایه، کنترل، حرکت

| گروه | توکن‌ها |
|---|---|
| Radius | `--radius-sm: 6px` · `--radius-md: 10px` · `--radius-lg: 14px` · `--radius-xl: 20px` · `--radius-control` (کنترل‌ها؛ 12px استاندارد / 6px compact) · `--radius-card` (کارت؛ 18px استاندارد / 9px compact) · `--radius-pill: 999px` |
| Shadow | `--shadow-sm` (hairline) · `--shadow-soft` (کارت) · `--shadow`/`--shadow-md` (پنل) · `--shadow-lg` (مودال) |
| کنترل | `--control-h-sm: 36px` · `--control-h: 44px` (**حداقل هدف لمسی**) · `--control-h-lg: 52px` · `--touch-min: 44px` |
| حرکت | `--dur-fast: .12s` · `--dur-base: .18s` · `--dur-slow: .28s` · `--ease-standard` + `data-reduce-motion` (احترام به prefers-reduced-motion) |
| لایه‌ها | `--z-sticky: 20` · `--z-topbar: 30` · `--z-dropdown: 40` · `--z-modal: 50` · `--z-toast: 60` |

**حالت‌های «ظاهر»:** `data-visual-style` = `standard` (radius 18/12) | `modern` (18/12) | `compact` (9/6) — انتخاب‌شدنی توسط ادمین (`AdminAppearancePanel`)؛ مرجع تعریف در tokens.css.

## ۶. کامپوننت‌های مشترک (`components/ui/`)

| Primitive | کلاس پایه | ویژگی‌ها |
|---|---|---|
| `Button` / `ButtonLink` | `primary-button`/`outline-button`/`quiet-button`/`danger-button` + `ds-btn*` | `variant`, `size` (md/sm), `block`, `loading` (disabled + aria-busy) |
| `Card` | `ds-card` | عنوان/زیرعنوان/action |
| `StatCard` | `ds-stat-card` | label/value/hint — اعداد tabular |
| `PageHeader` | `ds-page-header` | عنوان صفحه + توضیح + action |
| `Field` | `form-field` + `ds-field-error` | label + control + خطای کنار فیلد |
| `Table` | `ds-table` | ستون‌های typed، hover، loading/empty |
| `Modal` | `ds-modal-backdrop`/`ds-modal` | role=dialog + aria-modal + Escape + بستن با کلیک بیرون |
| `Badge` | `ds-badge` + tone | neutral/success/warning/danger/info |
| `EmptyState`/`ErrorState`/`LoadingState`/`Skeleton`/`Spinner` | `ds-empty`/`ds-error`/`ds-loading`/`ds-skeleton`/`ds-spinner` | role=alert/status + Retry |

کلاس‌های میراث (`primary-button`, `account-card`, `admin-card`, `form-field`…) **حفظ شده‌اند** و اکنون خودشان از توکن‌ها تغذیه می‌شوند — بنابراین صفحات مهاجرت‌نشده نیز ظاهر یکپارچه دارند؛ primitiveها برای کد جدید/مهاجرت تدریجی‌اند.

## ۷. بریک‌پوینت‌های استاندارد
`390` (xs) · `640` (sm) · `760` (**md — بریک‌پوینت غالب موبایل**) · `1020` (lg) · `1280` (xl). مقادیر میراث `720/960/1100` در استایل‌های قدیمی باقی‌اند؛ کد جدید از ستون md=760 استفاده کند.

## ۸. قواعد (غیرقابل مذاکره)
1. هیچ hex/rgba در TSX (جز کانواس نقاشی، پیش‌نمایش انتخابگر رنگ، و fallback داخل `var(..., #hex)`).
2. هیچ `!important` جدید (فقط کاهش حرکت/دسترس‌پذیری forced-colors مجاز).
3. RTL با خواص منطقی (`padding-inline-start`, `border-inline-start`, `text-align: start`)؛ محتوای LTR (کد/URL/فرمول) در `dir="ltr"`.
4. هر کنترل تعاملی ≥ 44px هدف لمسی.
5. هر صفحه باید هر ۹ وضعیت UI را داشته باشد: Loading/Skeleton/Empty/Error/Success/Disabled/No-Permission/Offline/Retry (کلاس‌های `ds-*`).
6. هر تغییر ظاهری باید تست رگرسیون داشته باشد (`DesignSystem.test.tsx` یا تست صفحه).
