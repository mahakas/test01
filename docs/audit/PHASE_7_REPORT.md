# گزارش تکمیل فاز ۷ — دفترکل AI Credit، قیمت‌گذاری واقعی مدل‌ها و گزارش سود/زیان

- **تاریخ:** 2026-12-06
- **شاخه:** `arena/40e89e32-test01` (پایه: کمیت فاز ۶ `ba409cf`)
- **وظایف پوشش‌داده‌شده:** `T7.1`, `T7.2`, `T7.3`, `T7.4` (مطابق `docs/audit/IMPLEMENTATION_ROADMAP.md`)
- **ریسک بسته‌شده:** **`FIN-01` (CRITICAL)** در `docs/audit/GAP_ANALYSIS.md`
- **وضعیت:** **کامل و راستی‌آزمایی‌شده** (آمادهٔ commit)

---

## ۱. خلاصهٔ تغییرات کلیدی

| وظیفه | خروجی پیاده‌سازی‌شده | فایل‌های اصلی |
|---|---|---|
| **T7.1 — مدل داده و دفترکل فقط‌افزودنی** | افزودن ۴ جدول جدید با `BigInteger` برای دقت ۱۰۰٪ حسابداری: `model_pricing_catalog`، `credit_conversion_rules`، `ai_credit_wallets` و **`ai_credit_ledger`** (دارای `idempotency_key` یکتا). محافظت **دولایه** ضد تغییر/حذف: SQLAlchemy `before_update`/`before_delete` listeners (`LedgerImmutabilityError`) + **DB Triggers در SQLite و PostgreSQL** برای رد هرگونه `UPDATE`/`DELETE` خام SQL. | `backend/app/models/credits.py`، `backend/app/models/__init__.py`، `backend/alembic/versions/b0c1d2e3f4a5_phase7_ai_credit_ledger.py` |
| **T7.2 — حذف قیمت سخت‌کد و رزرو/تسویه اتمیک** | حذف کامل **`_PRICE_PER_MTOK`** از `ai_gateway.py` (`0` ارجاع در کل `backend/app/`). محاسبهٔ هزینه واقعی هر فراخوانی (`tokens` + `audio_seconds` + `image_count`) از `model_pricing_catalog` با fallback به ردیف قابل‌ویرایش `default` در DB. پیاده‌سازی `reserve_credits` (race-safe با `SELECT ... FOR UPDATE` در PG و `UPDATE ... WHERE balance_credits >= :amt` اتمیک)، `settle_reservation` (بازگشت مازاد یا تسویه `settle_extra` بدون منفی‌شدن موجودی) و `refund_reservation` (بازگشت ۱۰۰٪ در خطای پروایدر). اتصال `execute_with_credit_reservation` به `complete_text_via_gateway`. | `backend/app/services/credit_ledger_service.py`، `backend/app/services/ai_gateway.py` |
| **T7.3 — مهاجرت موجودی‌های قدیمی** | تبدیل idempotent ستون `users.tokens_remaining` به سند `opening_balance` با کلید `legacy_opening:{user_id}` هم به صورت lazy در `get_or_create_wallet` و هم دسته‌ای از طریق `migrate_all_legacy_balances(dry_run=...)` و endpoint ادمین `POST /api/v1/admin/credits/migrate-legacy`. | `backend/app/services/credit_ledger_service.py`، `backend/app/api/credits.py` |
| **T7.4 — API و رابط کاربری ادمین + کاربر** | **۱۲ endpoint جدید** (`+12 / -0`): ۲ مسیر کاربری (`GET /api/v1/credits/wallet`, `/statement`) و ۱۰ مسیر ادمین (`require_admin` + `log_admin_action`). افزودن تب **۲۱ام** پنل ادمین (`/admin?tab=credits` — `AdminCreditsPanel.tsx` با ۴ زیرتب: P&L و مهاجرت، قیمت‌گذاری مدل‌ها و نرخ تبدیل، کیف‌پول و تعدیل دستی، دفترکل فقط‌افزودنی) و ۲ صفحهٔ جدید کاربری (`/app/account/billing` و `/app/account/usage` متصل در `AccountShell.tsx`). | `backend/app/api/credits.py`، `backend/app/main.py`، `frontend/components/AdminCreditsPanel.tsx`، `frontend/components/AdminSideNav.tsx`، `frontend/components/adminTabMetadata.ts`، `frontend/app/admin/page.tsx`، `frontend/components/AccountShell.tsx`، `frontend/app/app/account/billing/page.tsx`، `frontend/app/app/account/usage/page.tsx` |
| **اصلاح باگ جانبی کشف‌شده** | در `rag_reranker_service.py` (فاز ۶)، فراخوانی ناموجود `complete_via_gateway(..., temperature=0.0, max_tokens=400)` به `complete_text_via_gateway(...)` اصلاح شد. | `backend/app/services/rag_reranker_service.py` |

---

## ۲. قرارداد API اضافه شده (`333 → 345` عملیات OpenAPI، `+12 / -0`)

### مسیرهای کاربر (`require_authenticated_user`)
- `GET /api/v1/credits/wallet`
- `GET /api/v1/credits/statement`

### مسیرهای ادمین (`require_admin` + `log_admin_action`)
- `GET /api/v1/admin/credits/overview`
- `GET /api/v1/admin/credits/pricing`
- `PUT /api/v1/admin/credits/pricing/{model_key}`
- `DELETE /api/v1/admin/credits/pricing/{model_key}`
- `PUT /api/v1/admin/credits/rules/{rule_code}`
- `POST /api/v1/admin/credits/migrate-legacy`
- `GET /api/v1/admin/credits/wallets`
- `POST /api/v1/admin/credits/wallets/{user_id}/adjust`
- `GET /api/v1/admin/credits/ledger`
- `POST /api/v1/admin/credits/reconcile`

> هیچ مسیر موجودی حذف یا شکسته نشده است (`diff -u /tmp/darsyar_routes_before_p7.txt /tmp/darsyar_routes_after_p7.txt` ← دقیقاً `+12 / -0`).

---

## ۳. شاخص‌های معماری پیش و پس از فاز ۷

| شاخص | پس از فاز ۶ (`ba409cf`) | پس از فاز ۷ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | 333 | **345** | `+12 / -0` |
| جداول ORM | 85 | **89** | `+4` |
| مایگریشن‌های Alembic | 43 (`a9b0c1d2e3f4`) | **44 (`b0c1d2e3f4a5`)** | `+1` (تک‌سرشاخه) |
| فایل‌های `backend/app/**/*.py` | 164 | **167** | `+3` |
| فایل‌های `backend/app/services/*.py` | 82 | **83** | `+1` |
| فایل‌های `backend/app/api/*.py` | 40 | **41** | `+1` |
| صفحات `frontend/app/**/page.tsx` | 43 | **45** | `+2` |
| تب‌های سایدبار ادمین | 20 | **21** (`credits`) | `+1` |
| ارجاعات `_PRICE_PER_MTOK` در `backend/app/` | 1 | **0** | `-1` |

---

## ۴. راستی‌آزمایی و نتایج تست‌ها

### معیارهای پذیرش فاز ۷
- **`SUM(ai_credit_ledger.delta_credits) == ai_credit_wallets.balance_credits`:** در تمامی سناریوهای شارژ، کسر، رزرو، تسویه مازاد/کمبود، بازگشت وجه، مهاجرت و هم‌زمانی برقرار و توسط `reconcile_wallets()` و تست‌ها تأیید شد.
- **حذف کامل قیمت سخت‌کد در `ai_gateway.py`:** `grep -rn "_PRICE_PER_MTOK" backend/app/` خروجی خالی برگرداند؛ ردیف `default` و ۷ مدل پرکاربرد (`gpt-4o`, `gpt-4o-mini`, `claude-3-5-sonnet`, `gemini-2.0-flash`, `BAAI/bge-m3`, `whisper-1`, `tts-1`) در `model_pricing_catalog` قابل‌ویرایش توسط ادمین هستند.
- **تست ۱۰ درخواست موازی با موجودی محدود:** `30 × 10` در برابر موجودی `100` ← دقیقاً **۳ موفق**، **۷ رد با `InsufficientCreditsError`**، موجودی نهایی **۱۰**، تطبیق دقیق با `SUM(ledger)`.
- **تست بازگشت وجه هنگام خطای پروایدر:** رزرو کسر و با خطای پروایدر ۱۰۰٪ `refund` ثبت شد (`balance` به مقدار اولیه برگشت و `reserved == 0`).
- **تست رد `UPDATE`/`DELETE` روی دفترکل:** هم در لایهٔ ORM (`LedgerImmutabilityError`) و هم با **SQL خام روی SQLite** پس از اجرای مایگریشن `b0c1d2e3f4a5` تأیید شد.

### خروجی دقیق گیت‌های اجراشده
- `compileall` روی `app`, `tests`, `b0c1d2e3f4a5`: **PASS (exit 0)**
- `alembic heads`: **`b0c1d2e3f4a5 (head)`**
- `alembic upgrade head` + `alembic check` روی جداول فاز ۷: **`ZERO Phase 7 alembic check drift!`**
- `pytest -k test_every_admin_operation_carries_require_admin`: **`1 passed`**
- `pytest tests/test_phase7_ai_credit_ledger.py tests/test_phase1_governance.py -q`: **`34 passed, 1 warning in 23.68s`**
- **کل suite بک‌اند** (`backend/.venv/bin/pytest -q`): **`814 passed, 15 skipped, 12 warnings in 476.94s (0:07:56)`**
- `npx eslint . --max-warnings=0`: **PASS (`0 errors, 0 warnings`)**
- `npx tsc --noEmit`: **PASS (`0 errors`)**
- `npx vitest run`: **`55 passed (55)` test files | `318 passed (318)` tests** (`AdminCreditsPanel.test.tsx`: `4/4`)
- `npm run build` (Next.js `16.4.6` Turbopack): **PASS (`45/45` صفحات استاتیک تولید شدند، شامل `/app/account/billing` و `/app/account/usage`)**

---

## ۵. نکات و محدودیت‌های شناخته‌شده
- اجرای `complete_text_via_gateway` هنگام `ctx.charge_credits=True` با وجود `user_id` و `session` به صورت خودکار `reserve → settle/refund` را اعمال می‌کند؛ تماس‌های قدیمی با پیش‌فرض `charge_credits=False` بدون شکست رفتار قبلی کار می‌کنند و می‌توان در فازهای بعدی یا پس از مهاجرت کامل موجودی کاربران روی هر قابلیت فعالشان کرد.
- ۱۵ تست ردشده (`skipped`) در بک‌اند همان تست‌های وابسته به سرویس‌های خارجی (PostgreSQL/Redis/staging Physics 3) در محیط سندباکس بدون داکر هستند.
- کمیت فاز ۶ (`ba409cf`) و تغییرات فاز ۷ (در حال حاضر uncommitted) هر دو روی شاخهٔ محلی `arena/40e89e32-test01` قرار دارند و هنوز push نشده‌اند.
