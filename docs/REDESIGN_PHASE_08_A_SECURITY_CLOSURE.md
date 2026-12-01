# گزارش Phase 08-A — بستن آزمون‌های امنیتی و اثبات زیرساخت واقعی (Darsyar)

**تاریخ اجرا:** 2026-11-24 · **شاخه:** `main` · **HEAD:** `7db4f35` (بدون commit/push؛ همه‌چیز در Working Tree)
**ماهیت این زیرفاز:** صرفاً «اجرا و اثبات روی زیرساخت واقعی» + مستندسازی ریسک‌ها؛ **هیچ کد app تغییر نکرد** — تنها دو اسکریپت QA جدید و همین گزارش اضافه شد.

---

## 1. Git Audit و بازیابی درخت پروژه

- `git status --short --branch` → `## main` · `git log -1` → `7db4f35 Baseline: iran-tutor phase04B snapshot` · `git diff --cached` → خالی · 92 مسیر dirty (تغییرات uncommitted فازهای 00–09).
- **رخداد زیرساختی مهم:** بین دو پیام، sandbox بازیابی شد و درخت پروژه (`/home/z/my-project/iran-tutor-phase08/`) به‌طور کامل پاک شد؛ درخت **از آرشیو تحویلی فاز 09** (`download/iran-tutor-phase09-complete.tar.gz`، شامل .git و کل Working Tree) یک‌به‌یک بازسازی شد و صحت آن تأیید گردید (HEAD، فایل‌های فاز 08 شامل `security_audit.py`، `test_phase08_postgres_concurrency.py`، تغییرات `rate_limiter.py` — همه موجود).
- پشتیبان وضعیت بازیابی‌شده قبل از شروع کار این فاز: `scripts/phase08a_pre_backup_tree.tar.gz`.
- هیچ reset/clean/checkout مخرب و stash استفاده نشد.

## 2. وضعیت PostgreSQL و Redis واقعی

| سرویس | وضعیت در sandbox | نسخه | نحوهٔ فراهم‌سازی |
|---|---|---|---|
| PostgreSQL | ✅ واقعی و در حال اجرا | **PostgreSQL 16** | باندل باینری واقعی از پکیج `pgserver` (همان الگوی QA فاز 07)، datadir ایزوله `scripts/phase08a/pgdata`، دیتابیس QA مستقل؛ URI در `/tmp/phase08a_pg_uri.txt` (بدون credential؛ اتصال socket محلی). دیتابیس Production لمس نشد. |
| Redis | ✅ واقعی و در حال اجرا | **Redis 7.2.5** | docker/sudo در sandbox موجود نبود؛ باینری رسمی از سورس رسمی `download.redis.io` (redis-7.2.5) build شد — هم‌خانوادهٔ نسخهٔ production (`redis:7-alpine` در docker-compose.yml). redislite باندل‌شده 6.2 بود و `EXPIRE ... NX` (الزام کد rate-limiter، مجاز از Redis 7) را پشتیبانی نمی‌کرد. |
| Docker | ❌ موجود نیست | — | محدودیت مستند شد؛ جایگزینی با باینری واقعی بالا. |

مقدارها و پالیسی‌های rate limit بدون تغییر ماند (otp_phone 5/3600 · login_phone 8/900 · login_ip 20/900 · otp_request_ip 20/3600 · admin_login/admin_reauth طبق کد).

## 3. نتایج Multi-worker Redis (دو فرایند واقعی Backend + Redis واقعی)

اسکریپت قابل تکرار: `backend/scripts/phase08a_redis_multiworker.py` — دو فرایند واقعی `uvicorn app.main:app` (پورت‌های 8011/8012 + worker سوم برای شاخهٔ cooldown در 8013)، دیتابیس SQLite مشترک، Redis واقعی؛ خروجی JSON: `backend/storage/phase08a_redis_results.json`.

| # | سناریو | نتیجه مشاهده‌شده | حکم |
|---|---|---|---|
| 1 | دو worker مستقل روی Redis مشترک | هر دو healthy | PASS |
| 2 | ورود ناموفق از worker اول، اعمال محدودیت در worker دوم | 9 تلاش روی A: `[401×8, 429]` و تلاش بعدی روی B: **429** (شمارندهٔ مشترک) | PASS |
| 3 | OTP از دو worker با شمارش مشترک (5/3600) | `[200×5 (متناوب روی A/B), 429]` | PASS |
| 4 | TTL و انقضای Window (پنجرهٔ واقعی 2s روی Redis واقعی) | مجاز→مسدود، `TTL=2` → پس از انقضا مجاز | PASS |
| 5 | قطع Redis هنگام درخواست OTP | **503** (fail-closed) | PASS |
| 6 | Endpoint حساس حین قطع Redis | login → **503** | PASS |
| 7 | بازگشت Redis → بازیابی خودکار worker موجود | اولین درخواست پس از بازگشت → 200 (اتصال pool خودکار؛ «حداکثر» داخل مرز cooldown) | PASS |
| 8a | worker جدید راه‌اندازی‌شده در حین قطعی | 503 (fail-closed) | PASS |
| 8b | اجرای واقعی شاخهٔ cooldown (30s) | حین cooldown → 503؛ پس از ~31s → 200 خودکار | PASS |
| 9 | عدم Reset سهمیه با Restart یک worker | پس از restart، تلاش نهم روی همان worker → 429 (با counters فرایندی می‌شد 401) | PASS |
| 10 | عدم کلید بدون TTL | 2 کلید rl در Redis؛ صفر کلید با TTL<0 | PASS |

**نتیجه: 11/11 PASS.** نکتهٔ معنایی ثبت‌شده: معنای «limit=8» در پیاده‌سازی INCR این است که ۸ درخواستِ اول مجاز و نهمین 429 می‌شود (standard fixed-window-with-TTL) — رفتار production-consistent و مشترک بین workerها.

## 4. نتایج Last Super Admin Concurrency روی PostgreSQL واقعی

- تست رسمی: `backend/tests/test_phase08_postgres_concurrency.py` با `PHASE8_PG_URL` روی PostgreSQL واقعی 16 → **2/2 PASSED** (دو تنزل هم‌زمان دو مدیر متفاوت با دو connection مستقل → هرگز صفر super admin نمی‌ماند؛ تنزل تنها مدیر → 409).
- Probe دقیق (`backend/scripts/phase08a_pg_probe.py`) — خروجی واقعی:
  - `outcomes: [{admin1: demoted, sqlstate: '00000'}, {admin2: refused, http_status: 409, sqlstate: None}]` — ترتیب interleave طبیعی تراکنش‌ها؛ ردّ 409 قبل از خطای DB رخ می‌دهد (guard) پس rollback تمیز و بدون SQLSTATE خطاست.
  - `remaining_active_super_admins: 1` — **هیچ ترتیبی تعداد مدیران را صفر نمی‌کند.**
  - `advisory_lock_key_defined: True` — قفل تراکنشی `pg_advisory_xact_lock(hashtext('darsyar:last_super_admin'))`.
- پوشش قفل advisory در **تمام مسیرهای جهش نقش** (از کد): تغییر نقش `admin_user_service.py:520`، غیرفعال‌سازی `:563`، حذف `:640` — هر سه از `_ensure_not_last_super_admin` (:988) با قفل advisory (:1001) می‌گذرند. (در SQLite همین guard بدون قفل، با شرط شمارش، اجرا می‌شود.)

## 5. بررسی Fail-Closed و Recovery

- پالیسی (از کد، بدون تغییر): callerهای حساس `fail_closed=True` (OTP، login، admin_login، phone-change) → در قطع Redis **503 + Retry-After**؛ AI-quota عمداً `fail_closed=False` (fallback فرایندی مجاز)؛ escape hatch جهانی `RATE_LIMIT_FAILURE_MODE=fail_open`.
- اثبات اجرایی: بخش 3 سناریوهای 5، 6، 8a (fail-closed) و 7، 8b، 9 (بازیابی خودکار؛ دو مسیر: stale-client فوری و cooldown واقعی 30s).
- ~~**ریسک ثبت‌شده:** `admin_reauth` فاقد `fail_closed=True`~~ → **در Phase 08-A1 رفع شد** (یک پارامتر به همان فراخوانی اضافه شد؛ اثبات با تست واحد 8/8 و Integration واقعی 6/6 — بخش «Phase 08-A1» در انتهای گزارش).
- **الزام نسخه:** کد `EXPIRE ... NX` نیازمند **Redis ≥ 7** است؛ docker-compose با `redis:7-alpine` سازگار است؛ redislite 6.2 مناسب QA این فاز نبود (مستند شد).

## 6. Legacy Admin Authentication Inventory

مسیر احراز در `app/api/admin.py` فقط یک فایل است: `_is_admin_authenticated` (:146) با ۴ مسیر پذیرش:
1. هدر `X-Admin-Token` (HMAC session توکن‌امضا)، 2. `Authorization: Bearer` همان توکن، 3. **هدرهای مشترک legacy `x-admin-username` + `x-admin-password`** (مقایسهٔ constant-time با settings)، 4. کوکی `iran_tutor_admin` (httponly).
مسیر جایگزین RBAC: `_resolve_rbac_admin` (:172) — session کاربر دارای نقش admin/super_admin (فاز 08).

| مورد | یافته |
|---|---|
| Endpointهای پذیرندهٔ هدرهای مشترک | **همهٔ مسیرهای `/api/v1/admin/*`** که از `require_admin` (:188) می‌گذرند — هیچ endpoint جداگانه‌ای فقط legacy نیست؛ مقایسه در یک نقطهٔ متمرکز است |
| Consumerهای frontend با هدرهای مشترک | **صفر** — frontend هرگز username/password مشترک را ارسال نمی‌کند (grep صفر)؛ پنل با `/admin/auth/login` توکن می‌گیرد |
| Consumerهای frontend توکن ادمین | `AdminGate.tsx` — توکن در `sessionStorage` (`iran_tutor_admin_token`) و ارسال با هدر `X-Admin-Token`؛ روی 401 پاک می‌شود |
| تست‌های وابسته به هدرهای مشترک | ۱۱ فایل: test_admin_api، test_phase1_governance، test_bugfix_hardening، test_phase10_auto_publish، test_phase5_deep_learning، test_phase4_memory_rag_streaming، test_phase3_flashcards، test_phase6_rich_study، test_phase8_flashcard_study، test_phase9_podcast، test_phase2_capabilities_kb |
| رفتار Logout | `POST /admin/auth/logout` (:984) فقط کوکی را حذف می‌کند؛ توکن HMAC امضا‌شده تا انقضا (`admin_session_ttl_seconds`) **معتبر می‌ماند** |
| نقاط بدون Revocation سمت سرور | توکن ادمین HMAC (مورد 1/2/4) کاملاً stateless است — هیچ blacklist/session-store وجود ندارد؛ تنها ابطال = انقضای طبیعی یا چرخش `_admin_signing_key` |
| مسیرهای جایگزین Session/RBAC | `_resolve_rbac_admin` + سشن‌های کاربری role-based (فاز 08) — زیرساخت مرحلهٔ A از Sunset از قبل وجود دارد |

## 7. Token Storage Audit (frontend)

| بخش | ذخیره‌گاه | ارسال | Cookie-only پشتیبانی؟ |
|---|---|---|---|
| دانش‌آموز (`AppProvider.tsx`) | `sessionStorage` → `iran_tutor_user_token` | `Authorization: Bearer` + `X-User-Token` | **بله** — `authFetch` با `credentials: same-origin`، کوکی سشن سراسری + **CSRF double-submit** (`/auth/csrf`، هدر `X-CSRF-Token`، retry خودکار روی 403 `csrf_failed`) |
| ادمین (`AdminGate.tsx`) | `sessionStorage` → `iran_tutor_admin_token` | هدر `X-Admin-Token` | **بله سمت سرور** (مسیر کوکی در `_is_admin_authenticated`)؛ اما کوکی در iframe پیش‌نمایش cross-site بلاک می‌شود — دلیل وجود fallback توکنی (کامنت AdminGate:34) |
| کوکی‌ها | — | — | ادمین: `httponly, secure(https), SameSite=None(https)/Lax(http)`؛ کاربر: الگوی مشابه در `auth_service.session_cookie_kwargs`؛ CSRF: `iran_tutor_csrf` |

- **مهاجرت به Cookie-only بدون شکستن Preview؟** خیر به‌صورت کامل — در iframeهای cross-site کوکی `SameSite=None` فقط روی HTTPS ارسال می‌شود و در بسیاری از embed-contextها بلاک می‌شود؛ الگوی فعلی (کوکی + fallback هدر توکن) عمداً هر دو را پوشش می‌دهد. حذف توکن‌ها بدون یک مهاجرت آزموده‌شده (همان‌طور که در دستور آمده) انجام نشد.
- هر دو توکن در `sessionStorage` هستند (پاک‌شدن با بستن تب؛ به‌اشتراک‌گذاری بین تب‌ها نیست) — ریسک XSS همچنان برای هر دو وجود دارد؛ CSP و نرمال‌سازی ورودی‌ها در فازهای قبلی کار شده‌اند؛ تصمیم نهایی الگوی ذخیره به مالک موکول شد (بخش 8).

## 8. تصمیم‌های نیازمند مالک (تصمیم گرفته‌نشده)

**۱) MFA Super Admin و Recovery Policy**
- گزینه‌ها: (a) TOTP استاندارد + ۱۰ کد بازیابی تک‌مصرف ذخیره‌شده با Argon2id در ستون جدید (نیازمند migration)؛ (b) WebAuthn/passkey (امن‌ترین، پیچیدگی مرورگر/موبایل)؛ (c) بدون MFA با سیاست رمز قوی‌تر + re-auth.
- پیامدها: بدون Recovery Policy تأییدشده، قفل‌شدن ادمین‌ها ریسک عملیاتی است (دستور صریح فاز: MFA بدون Recovery پیاده نشود)؛ اجرای هرکدام نیازمند migration + UI + تست است.
- وابستگی‌ها: مسیر re-auth فعلی (`admin_user_service.py:1032`) و RBAC سشن‌ها باید MFA-aware شوند؛ تست‌های admin به‌روزرسانی لازم دارند.

**۲) مجوز اجرای Sunset Plan احراز هویت Legacy**
- مرحلهٔ A (افزودن AdminSession قابل ابطال، حفظ سازگاری): زیرساخت نیمه‌آماده است (RBAC سشن‌ها موجود)؛ نیازمند جدول admin_sessions + blacklist کوچک و اتصال `verify_admin_session_token` به آن — تأثیر تست‌ها: ۱۱ فایل باید به‌تدریج به توکن/session مهاجرت کنند (هدر مشترک در تست‌ها فقط برای سازگاری می‌ماند).
- مرحلهٔ B (محدودکردن هدرهای مشترک به مسیر login): پس از صفرشدن consumerهای واقعی (اکنون صفر است!) می‌توان هدر مشترک را فقط در `/admin/auth/login` پذیرفت — کم‌ریسک‌ترین گام؛ تست‌های ۱۱ گانه باید به login→token تبدیل شوند.
- مرحلهٔ C (Session-based RBAC کامل و حذف احراز مشترک): حذف `settings.admin_username/admin_password` و هدرهای legacy؛ بالاترین امنیت، بیشترین تغییر تست/دپلوی (.env همهٔ محیط‌ها).
- پیامد انجام‌ندادن: رمز مشترک ایستا در settings باقی می‌ماند (ریسک افشای رمز = دسترسی کامل ادمین بدون ردپای کاربر)؛ logout/revocation همچنان بی‌اثر برای آن مسیر.
- **توصیهٔ فنی (تصمیم با مالک):** اجرای A سپس B در یک نسخهٔ بعدی؛ C پس از مهاجرت کامل consumerها.

**۳) الزام Re-authentication برای `PUT /admin/users/{id}`**
- وضعیت فعلی: re-auth برای اکشن‌های تخریبی/ privileged وجود دارد (`admin_user_service.py:1032`، `reauth_ttl_seconds=300`، per-request elevation)؛ پوشش دقیق endpointها باید توسط مالک تعیین شود (فهرست مسیرهای تغییر نقش/حذف/غیرفعال‌سازی در :520/:563/:640 قابل گسترش به PUT کاربر است).
- گزینه‌ها: (a) اجباری‌سازی re-auth روی همهٔ PUTهای کاربر (اصطکاک بیشتر، امنیت بیشتر)؛ (b) فقط روی تغییر نقش/حذف (وضع موجود، توصیه‌شده)؛ (c) بدون re-auth.
- وابستگی فنی: اگر MFA (مورد 1) تأیید شود، re-auth باید «رمز + کد دوم» را بپذیرد.

## 9. Regression Tests

| مجموعه | فرمان | نتیجه |
|---|---|---|
| Backend کامل | `pytest -q` | **569 passed, 11 skipped, 0 failed** — exit 0 (3m39s) |
| Backend با دلیل skipها | `pytest -q -rs` | تفکیک کامل 11 skip در ادامه؛ پس از نصب وابستگی تستِ `fakeredis` → **570 passed, 10 skipped** (معادل فاز 09) |
| Backend فایل hardening پس از fakeredis | `pytest tests/test_phase08_security_hardening.py` | **16/16 passed** |

**تفکیک 11 skip:** 6× phase07-PG و 2× phase08-PG concurrency و 1× phase4-PG-smoke و 1× podcast-quota-gate-PG (همگی «set PHASE*_PG_URL») + 1× فایل hardening به‌دلیل نبود `fakeredis` در venv بازسازی‌شده (وابستگی تست‌محور که در requirements.txt نیست — پس از نصب، همان فایل 16/16 شد). **هیچ تستی حذف یا ضعیف نشد؛** چهار skip PG پس از ست‌کردن متغیر در همین فاز به‌صورت هدفمند اجرا شدند (concurrency 2/2).
| Frontend تست | `npx vitest run` | **169 passed (169)** — exit 0 |
| Frontend تایپ | `npx tsc --noEmit` | 0 خطا — exit 0 |
| Frontend لینت | `npx eslint .` | 0 خطا — exit 0 |
| Frontend build | `npm run build` | exit 0 (production) |
| PostgreSQL واقعی | `pytest tests/test_phase08_postgres_concurrency.py` با `PHASE8_PG_URL` | **2/2 passed** |
| Redis واقعی multi-worker | `scripts/phase08a_redis_multiworker.py` | **11/11 scenarios passed** |

**تفاوت با اجرای فاز 09 (570/10):** مجموع کل تست‌ها یکسان (580)؛ تفاوت فقط از venv بازسازی‌شده بعد از رخداد sandbox بود (نبود `fakeredis`) که نصب و رفع شد — نه test تازه‌ای اضافه و نه testی حذف شده است.

## 10. موارد PARTIAL

1. ~~`admin_reauth` بدون `fail_closed=True`~~ — **در Phase 08-A1 رفع و اثبات شد.**
2. عدم revocation سمت سرور برای توکن HMAC ادمین (بخش 6) — Sunset مرحلهٔ A راه‌حل است.
3. تست واقعی روی PostgreSQL **با workerهای چندگانه و connection-pool production** انجام شد ولی نه روی deployment واقعی (docker-compose) — شکل deployment نهایی با مالک است.
4. الگوی ذخیرهٔ توکن در sessionStorage در برابر XSS مستقیماً تست نفوذ نشد؛ فقط معماری و پرچم‌های کوکی مستند شد.

## 11. Rollback محدود به همین زیرفاز

فاز 08-A هیچ کد app را تغییر نداد. بازگشت = حذف فقط این فایل‌ها (دستور مستند؛ اجرا نشد):
```bash
rm backend/scripts/phase08a_redis_multiworker.py backend/scripts/phase08a_pg_probe.py \
   backend/storage/phase08a_redis_results.json docs/REDESIGN_PHASE_08_A_SECURITY_CLOSURE.md
# توقف زیرساخت QA: touch /tmp/phase08a_pg_stop && redis-cli -p 6390 shutdown nosave
```
پشتیبان‌ها: `scripts/phase08a_pre_backup_tree.tar.gz` + `download/iran-tutor-phase09-complete.tar.gz` (منبع بازیابی).

**Rollback مخصوص Phase 08-A1** (جراحی، بدون برگرداندن کل فایل):
```bash
# حذف فقط پارامتر اضافه‌شده در admin_user_service.py (خط fail_closed=True در require_reauth)
# + حذف فایل‌های جدید این زیرفاز:
rm backend/tests/test_phase08a1_admin_reauth.py    backend/scripts/phase08a1_reauth_real_redis.py    backend/storage/phase08a1_reauth_results.json
# پشتیبان وضعیت قبل از 08-A1: scripts/phase08a1_pre_backup.patch (diff کامل) و phase08a1_pre_backup_tree.tar.gz
```

---

# Phase 08-A1 — Admin Re-authentication Fail-Closed Closure

**تاریخ:** 2026-11-24 · **Scope:** فقط `backend/app/services/admin_user_service.py` (یک پارامتر) + تست جدید + اسکریپت Integration + همین گزارش

## نقص اولیه

گزارش Phase 08-A (بخش 5/10) یافته بود که مسیر حساس `admin_reauth` در `require_reauth` (`admin_user_service.py:1032`) فراخوانی `check_rate_limit` را بدون `fail_closed=True` صدا می‌زد؛ در قطع Redis، این گیتِ تخریبی/privileged به‌جای 503 به شمارندهٔ per-process سقوط می‌کرد (هر worker بودجهٔ مستقل → دورزدن محدودیت در deployment چندworkerه). تأیید پیش از تغییر: audit کد واقعی (limit=20، window=900s، فراخوانی بدون fail_closed، سقوط به `_check_local`).

## تغییر دقیق انجام‌شده

فقط یک پارامتر به فراخوانی موجود اضافه شد (بدون تغییر اعداد، window، الگوریتم، TTL، fail-open مربوط به AI Quota یا سیاست global):

```python
decision = await check_rate_limit(
    identity=f"admin_reauth:{client_ip(request)}",
    bucket="admin_reauth",
    limit=SENSITIVE_ACTION_LIMIT,
    window_seconds=SENSITIVE_ACTION_WINDOW_SECONDS,
    fail_closed=True,  # sensitive admin gate: refuse (503) ... (Phase 08-A1)
)
```

**فایل‌های تغییرکرده/جدید:**
- `backend/app/services/admin_user_service.py` — فقط `fail_closed=True` در `require_reauth` (تغییر کد)
- `backend/tests/test_phase08a1_admin_reauth.py` — جدید (8 سناریو)
- `backend/scripts/phase08a1_reauth_real_redis.py` — جدید (Integration با Redis واقعی)
- `backend/storage/phase08a1_reauth_results.json` — خروجی Integration
- `docs/REDESIGN_PHASE_08_A_SECURITY_CLOSURE.md` — همین به‌روزرسانی

## تست Regression اختصاصی (`test_phase08a1_admin_reauth.py`)

اثبات دو-مرحله‌ای: **قبل از اصلاح → 6 failed / 2 passed** (شکاف واقعاً توسط تست ثبت شد: قطع Redis به 401/429 per-process می‌رسید نه 503)؛ **بعد از اصلاح → 8/8 passed، exit 0**:

| سناریو | نتیجه |
|---|---|
| Redis سالم + Re-auth معتبر | رفتار فعلی حفظ (بدون exception) |
| Redis سالم + رمز نادرست | 401 و بودجهٔ واقعی در Redis با TTL>0 (کلید مشترک) |
| عبور از سقف (21 > limit=20) | 429 + Retry-After |
| Redis قطع (پورت واقعاً بسته — بدون mock) | **503 + Retry-After: 5** از شاخهٔ واقعی fail-closed |
| Redis قطع + 50 درخواست هم‌زمان | همه 503؛ هیچ درخواستی به credential check یا پنجرهٔ محلی نرسید (`_local_windows` خالی) |
| Redis قطع، >limit درخواست | صفر مسیر per-process escape |
| Redis بازیابی‌شده پس از cooldown | 401 (گذشتن از گیت) سپس موفقیت؛ کلید با TTL در Redis واقعی |
| AI Quota در قطع Redis | fail-open قبلی حفظ شد (fallback محلی، بدون 503) |
| سایر call-siteها | قرارداد Phase 08 دست‌نخورده + `inspect.getsource` پین‌کردن fail_closed در کد |

## نتیجه Redis واقعی (`phase08a1_reauth_real_redis.py`) — 6/6 PASS، exit 0

Redis واقعی 7.2.5 + یک فرایند واقعی uvicorn (SQLite QA)؛ مکانیزم re-auth واقعی HTTP با هدر `X-Reauth-Password` روی endpointهای حساسِ همیشه-reauth (ایجاد کاربر / تغییر رمز کاربر):
1. worker سالم روی Redis واقعی ✓ · 2. ایجاد کاربر پشت گیت reauth → **201** ✓ · 3. رمز re-auth نادرست در حالت سالم → **401** ✓ · 4. **توقف Redis حین کار → 503 + `Retry-After: 5`** ✓ · 5. راه‌اندازی مجدد Redis → همان worker خودکار بازیابی → **200** ✓ · 6. کلید بودجه دارای TTL؛ صفر کلید بدون TTL ✓ (خروجی: `backend/storage/phase08a1_reauth_results.json`).

## هم‌خوانی سایر مسیرها (بعد از تغییر — audit نهایی کد)

| Endpoint | fail_closed | وضعیت |
|---|---|---|
| OTP Request (IP) — auth.py | true | بدون تغییر |
| OTP Verify (IP + phone) — auth.py | true (از helperهای مشترک) | بدون تغییر |
| Password Login (IP + phone) — auth_service.py | true | بدون تغییر |
| Admin Login — admin.py | true | بدون تغییر |
| Phone Change — account.py | true | بدون تغییر |
| **Admin Re-auth — admin_user_service.py** | **true (اصلاح 08-A1)** | **تنها تغییر این زیرفاز** |
| AI Quota — quota_service.py | false (fail-open، عمداً) | بدون تغییر |

هیچ endpoint دیگری تغییر نکرد؛ هیچ عدد/پنجره/TTL دیگری دست نخورد؛ no migration، no schema change.

## Regression نهایی Phase 08-A1 (اعداد واقعی اجرا)

| مجموعه | نتیجه | Exit Code |
|---|---|---|
| Backend کامل `pytest -q` | **578 passed, 10 skipped, 0 failed** (2m55s) — 570 قبلی + 8 تست جدید 08-A1 | 0 |
| Backend اختصاصی `test_phase08a1_admin_reauth.py` | **8/8 passed** | 0 |
| Integration Redis واقعی `phase08a1_reauth_real_redis.py` | **6/6 PASS** | 0 |
| Frontend `npx vitest run` | **169 passed (169)** — 20 فایل | 0 |
| Frontend `npx tsc --noEmit` | 0 خطا | 0 |
| Frontend `npx eslint .` | 0 خطا | 0 |
| Frontend `npm run build` | موفق | 0 |

10 skip باقی‌مانده همان متغیر-محورهای PG فاز قبل است (هیچ تستی حذف/ضعیف نشد؛ 8 تست 08-A1 جدید است).

## موارد همچنان نیازمند Owner Decision

1. **MFA Super Admin و Recovery Policy** — بدون تغییر در این زیرفاز (ممنوعیت صریح).
2. **Sunset Plan احراز هویت Legacy (A/B/C)** — بدون تغییر؛ توکن HMAC ادمین همچنان بدون revocation سمت سرور.
3. **دامنهٔ الزام re-auth** (مثلاً همهٔ PUTهای کاربر) — مسیرهای فعلی تغییر نقش/غیرفعال‌سازی/حذف/تغییر رمز/ایجاد پشت گیت هستند؛ گسترش به سایر PUTها تصمیم مالک است.
4. نکتهٔ نام‌گذاری ثبت‌شده (بدون تغییر): کلید Redis این مسیر دو-پیشوندی است (`iran-tutor:rl:admin_reauth:admin_reauth:<ip>`) چون identity در call-site موجود نام bucket را هم دارد — صرفاً زیبایی‌شناسی، رفتار شمارش صحیح است.

---

## 12. حکم نهایی

**Phase 08-A: PASS — SECURITY INTEGRATION VERIFIED** (با یادداشت‌های PARTIAL بخش 10)
**Phase 08-A1: PASS — ADMIN REAUTH FAIL-CLOSED VERIFIED**

- آزمون‌های واقعی PostgreSQL (concurrency + advisory lock + SQLSTATE/count) و Redis واقعی 7.2.5 (11 سناریوی multi-worker شامل fail-closed 503، دو مسیر بازیابی، ماندگاری بودجه بین restartها، و نبود کلید بدون TTL) و اکنون گیت `admin_reauth` (8/8 تست واحد با شاخهٔ واقعی fail-closed + 6/6 Integration HTTP روی Redis واقعی) همه با موفقیت اجرا شدند؛ هیچ مشکل امنیتی بازتولیدشده باقی نماند و regression کامل (Backend 578/10/0 + Frontend 169/0/0 + build) سبز است.
- این حکم به‌هیچ‌وجه «PASS کامل MFA» یا «PASS حذف Legacy Admin» نیست: سه تصمیم مالک (MFA+Recovery، Sunset Plan، دامنهٔ re-auth) و نبود revocation توکن HMAC همچنان باز است و فقط مستند شده است.
- بدون commit/push؛ Rollback محدود در بخش 11.
