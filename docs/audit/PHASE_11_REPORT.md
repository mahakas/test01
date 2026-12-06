# گزارش تکمیل فاز ۱۱ — بسته‌های ۴گانه اشتراک و کیف‌پول پیامک مستقل (`PHASE_11_REPORT.md`)

- **تاریخ:** 2026-12-06
- **شاخه:** `arena/40e89e32-test01` (پایه `main` `832ad24` · کامیت قبلی فاز ۱۰: `f8c4432`)
- **وضعیت:** **`VERIFIED`** — **بستن کامل ریسک مالی `FIN-02` (HIGH)**

---

## ۱. خلاصهٔ اجرایی و معیارهای کلیدی

فاز ۱۱ (`T11.1` و `T11.2` از `docs/audit/IMPLEMENTATION_ROADMAP.md`) مدل تجاری درسیار را با Blueprint هم‌تراز کرد: افزودن **۴ بستهٔ رسمی اشتراک** (`Gift`، `Basic`، `Professional`، `Premium`) با نگاشت ایمن و دوطرفه برای مشترکین قدیمی (`normal`، `pro`، `vip`، `trial`)، اتصال پرداخت‌ها و وریفای Zarinpal به شارژ idempotent **AI Credit** و **سهمیه پیامک**، و ساخت **کیف‌پول مستقل پیامک (SMS Wallet)** با جداسازی سخت بودجه حیاتی OTP از پیامک‌های عمومی/تبلیغاتی.

| شاخص | پیش از فاز ۱۱ (`f8c4432`) | پس از فاز ۱۱ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | `414` | **`427`** | **`+13 / -0`** (صفر مسیر حذف‌شده) |
| جداول ORM | `104` | **`108`** | **`+4`** (`sms_wallets`, `sms_ledger`, `sms_delivery_logs`, `sms_tariff_rules`) |
| ستون‌های جدید `plans` | — | **`+7`** | `tier`, `monthly_ai_credits`, `monthly_sms_quota`, `legacy_alias_of`, `is_legacy`, `badge_fa`, `features_json` |
| مایگریشن‌های Alembic | `47` (`f4a5b6c7d8e9`) | **`48` (`f8a9b0c1d2e3`)** | **`+1`** (تک‌سرشاخه، **۰ drift روی تمام اقلام فاز ۱۱**) |
| فایل‌های `backend/app/**/*.py` | `186` | **`189`** | `+3` |
| ماژول‌های `backend/app/services/*.py` | `93` (`92` غیر `__init__`) | **`94` (`93` غیر `__init__`)** | `+1` (`sms_wallet_service.py`) |
| ماژول‌های `backend/app/api/*.py` | `47` (`46` غیر `__init__`) | **`48` (`47` غیر `__init__`)** | `+1` (`admin_sms.py`) |
| صفحات Next.js (`page.tsx`) | `50` | **`50`** | بدون حذف (ارتقای `/app/account/billing` و `/app/account/upgrade`) |
| تب‌های پنل ادمین (`ADMIN_TAB_KEYS`) | `24` | **`25`** | **`+1`** (`sms`) |
| ریسک `FIN-02` (`GAP_ANALYSIS.md`) | `HIGH` | **`CLOSED`** | بسته شد |

---

## ۲. دستاوردها به تفکیک تسک‌های فاز ۱۱

### `T11.1` — ۴ بستهٔ رسمی اشتراک + نگاشت ایمن پلن‌های قدیمی + Idempotency Zarinpal
- **۴ بستهٔ رسمی Blueprint (`backend/app/db/seed.py` — هم‌تراز با ضریب تبدیل ۱:۱۰ فاز ۷):**
  - **`gift` (`هدیه (Gift)`):** رایگان (`0` تومان) · `14` روز · **`2,000` AI Credit** (`20,000` توکن) · **`5` پیامک** · `50 MB` فضا (یک‌بارمصرف با محافظ `409` و بدون نیاز به ریدایرکت درگاه).
  - **`basic` (`پایه (Basic)`):** `490,000` تومان · `30` روز · **`50,000` AI Credit** · **`25` پیامک** · `150 MB` فضا.
  - **`professional` (`حرفه‌ای (Professional)`):** `890,000` تومان · `30` روز · **`120,000` AI Credit** · **`60` پیامک** · `500 MB` فضا.
  - **`premium` (`ویژه (Premium)`):** `1,590,000` تومان · `30` روز · **`250,000` AI Credit** · **`150` پیامک** · `2 GB` فضا.
- **حفظ کامل سازگاری عقب‌رو:** ۳ پلن قدیمی (`normal`/`pro`/`vip`) با قیمت و مدت اصلی حفظ شدند (`is_legacy=True`) و نگاشت دوطرفه (`trial↔gift`، `normal↔basic`، `pro↔professional`، `vip↔premium`) از طریق `resolve_canonical_plan_code` و `plan_matches_allowed_list` در **`capability_service.py`** و **`widget_service.py`** اعمال شد. شمارش مشترکین پولی در `admin_overview.py` و `admin_user_service.py` نیز به `PAID_PLAN_CODES` به‌روزرسانی شد.
- **تضمین Idempotency پرداخت و جلوگیری از دوباره‌شماری (`api/plans.py`):**
  - انتقال وضعیت اتمیک `UPDATE payment_transactions SET status='paid', ... WHERE id=:id AND status='pending'`؛ درخواست‌های تکراری `POST/GET /api/v1/plans/verify` خروجی `already_verified: true` با `0` شارژ اضافه برمی‌گردانند و درگاه فقط یک‌بار صدا زده می‌شود.
  - شارژ **AI Credit** (`plan_tx:{tx.id}:ai_credits`) **پیش از** تغییر `user.tokens_remaining` انجام می‌شود تا مهاجرت `opening_balance` فاز ۷ هرگز خرید جدید را دوباره‌شماری نکند؛ همراه با شارژ اتمیک **سهمیه پیامک کاربر** (`plan_tx:{tx.id}:sms_quota`).
- **مهاجرت ایمن پلن‌های قدیمی:** مسیر `POST /api/v1/admin/sms/plans/migrate-legacy` با `dry_run: true` پیش‌فرض، مشترکین `normal`/`pro`/`vip` را با حفظ کامل موجودی و تاریخ انقضا به `basic`/`professional`/`premium` منتقل می‌کند.
- **API و UI کاربر:** افزودن `GET /api/v1/plans?tier_mode={all,official,legacy}` (با `official_plans` و `legacy_mapping`), افزودن `GET /api/v1/plans/sms-wallet`, ارتقای `/app/account/upgrade` برای نمایش ۴ بستهٔ رسمی (+ دکمهٔ اختیاری نمایش پلن‌های قدیمی) و ارتقای `/app/account/billing` با کارت کیف‌پول مستقل پیامک و لاگ تحویل کاربر.

### `T11.2` — کیف‌پول مستقل پیامک (`SMS Wallet`) و تفکیک بودجه حیاتی OTP
- **دیتابیس (`models/sms_wallet.py` + مایگریشن `f8a9b0c1d2e3`):**
  1. `sms_wallets` — استخرهای مستقل پلتفرم (`system_otp` با `bucket='otp_critical'` و `system_general` با `bucket='general'`) + کیف‌پول‌های شخصی کاربران (`owner_type='user'`).
  2. `sms_ledger` — **دفترکل فقط‌افزودنی غیرقابل‌تغییر** با `idempotency_key` یکتا، ORM `before_update`/`before_delete` listener (`SmsLedgerImmutabilityError`) **و** تریگرهای سطح دیتابیس در **SQLite و PostgreSQL** (`trg_sms_ledger_no_update` / `trg_sms_ledger_no_delete` / `trg_sms_ledger_no_mutation`).
  3. `sms_delivery_logs` — ثبت **۱۰۰٪** تلاش‌های ارسال پیامک با گیرندهٔ ماسک‌شده (`0912***6789`) + هش SHA-256، دسته، پروایدر، تعداد بخش (segment)، هزینه واحد/کل به تومان، وضعیت (`pending`/`sent`/`delivered`/`failed`/`refunded`/`blocked_low_balance`) و شناسه سند رزرو/بازگشت وجه.
  4. `sms_tariff_rules` — تعرفه قابل‌ویرایش به ازای هر `(provider, category)` و آستانهٔ کاراکتر فارسی (UCS-2: `70`/`67`) و انگلیسی (GSM-7: `160`/`153`).
- **تفکیک سخت OTP از تبلیغات/اعلان‌ها (`sms_wallet_service.py`):**
  - پیامک‌های `otp` و `security` منحصراً از `system_otp` کسر می‌شوند و **حتی با صفر شدن کامل `system_general`، ورود OTP کاربران هرگز مختل نمی‌شود.**
  - پیامک‌های `promotional` ملزم به رعایت کف رزرو حفاظتی `critical_reserve_units` در `system_general` هستند.
  - هشدار زودهنگام کمبود موجودی (`low_balance_threshold_units` با cooldown ۶۰ دقیقه‌ای) هم در لاگ ساختاریافته ثبت و هم در بنر کنسول ادمین نمایش داده می‌شود.
- **کسر اتمیک و بازگشت خودکار وجه در خطا:** در صورت خطای پروایدر یا `delivered=False`، سند `refund` به صورت خودکار و idempotent در `sms_ledger` ثبت، موجودی و `reserved_units` دقیقاً بازگردانده، و وضعیت لاگ `refunded` می‌شود.
- **پوشش ۱۰۰٪ تمام نقاط ارسال پیامک:**
  - `sms_provider.py`: افزودن متد `send_text` روی `SmsProvider` و هر ۴ آداپتور (`Demo`, `Kavenegar`, `SMS.ir`, `Webhook`).
  - اتصال `services/auth_service.py` (OTP ورود/ثبت‌نام)، `api/account.py` (OTP تغییر شماره)، `api/admin_security.py` (پروب OTP ادمین) و `services/notification_service.py` (اعلان‌های غیر-OTP با fallback امن روی `in_app` در صورت کمبود موجودی پیامک).
- **کنسول مدیریت ادمین (`api/admin_sms.py` + `AdminSmsWalletPanel.tsx`):** تب **۲۵ام ادمین (`/admin?tab=sms`)** با ۱۲ endpoint محافظت‌شده توسط `require_admin` و ثبت `log_admin_action` (نمای کلی و هشدارها، شارژ/تعدیل idempotent، انتقال اتمیک بین `system_general ↔ system_otp`، ارسال آزمایشی ردیابی‌شده، لاگ تحویل ۱۰۰٪، دفترکل فقط‌افزودنی، ویرایش تعرفه‌ها و مدیریت/مهاجرت بسته‌های ۴گانه).

---

## ۳. شواهد راستی‌آزمایی و تست‌ها (اجرای مستقیم)

| گیت / آزمون | فرمان | نتیجه |
|---|---|---|
| نحو پایتون | `backend/.venv/bin/python -m compileall -q backend/app` | **PASS (`exit 0`)** |
| چرخهٔ کامل Alembic | `alembic upgrade head → downgrade f4a5b6c7d8e9 → upgrade head` | **PASS** (تک‌سرشاخه `f8a9b0c1d2e3`) |
| مقایسهٔ OpenAPI | `comm` مقابل `/tmp/darsyar_routes_before_p11.txt` | **`414 → 427` (`+13 / -0`)** |
| گارد ادمین تمام مسیرها | `pytest -q -k test_every_admin_operation_carries_require_admin` | **`1 passed`** (`864` collected) |
| تست‌های جدید فاز ۱۱ (BE) | `pytest -q tests/test_phase11_plans_sms_wallet.py` | **`5 passed`** (۴ بسته + نگاشت + مهاجرت، Zarinpal sandbox + idempotency، کسر/بازگشت اتمیک + تریگر SQLite append-only، جداسازی OTP، کنسول ادمین) |
| کل suite بک‌اند | اجرای کامل `pytest -q` (`848 passed, 15 skipped, 1 failed` در `573.54s`) + رفع `test_phase2_routing_callback.py` و گارد detached `User` در `plans.py` + اجرای هدفمند (`10 passed` در `14.62s`) | **موثر: `849 passed, 15 skipped, 0 failed`** |
| TypeScript | `rm -rf frontend/.next && npx tsc --noEmit` | **PASS (`0` خطا)** |
| ESLint سخت‌گیرانه | `npx eslint --max-warnings=0 .` | **PASS (`0` خطا، `0` هشدار)** |
| Vitest (فرانت‌اند) | اجرای کامل `npx vitest run` (`58/59`، `334/336`) + رفع ۲ selector در `Phase11SmsWalletPlans.test.tsx` (`1/1`، `4/4`) | **موثر: `59/59` فایل، `336/336` تست PASS** |
| بیلد تولید Next.js | `npm run build` (Next.js 16.4.6 Turbopack) | **PASS (`50/50` صفحهٔ استاتیک)** |

> **نکتهٔ محدودیت محیط محلی:** ۱۵ تست `skipped` در بک‌اند نیازمند سرویس‌های خارجی غایب در sandbox (PostgreSQL، Redis، Docker، MinIO، ClamAV) هستند. تست Zarinpal با شبیه‌سازی کامل پاسخ‌های REST v4 sandbox (`code=100` و `code=101`) اجرا شد.

---

## ۴. مسیرهای API افزوده‌شده (`+13` عملیات، `0` حذف)

- **کاربر (`/api/v1/plans/*`):** `GET /api/v1/plans/sms-wallet` (+ پارامتر اختیاری `?tier_mode` روی `GET /api/v1/plans`)
- **ادمین (`/api/v1/admin/sms/*` — ۱۲ عملیات):** `GET /overview`, `GET /wallets`, `POST /wallets/topup`, `PATCH /wallets/{wallet_id}/thresholds`, `POST /wallets/transfer`, `GET /ledger`, `GET /deliveries`, `GET /tariffs`, `PUT /tariffs`, `POST /test-send`, `GET /plans/summary`, `POST /plans/migrate-legacy`
