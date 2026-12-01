# گزارش Phase 08 — سخت‌سازی امنیت احراز هویت، نشست‌ها و دسترسی (Darsyar)

**تاریخ اجرا:** 2026-11-24 · **شاخه:** `main` · **HEAD قبل از فاز:** `7db4f35` (Baseline: iran-tutor phase04B snapshot)
**ماهیت تغییرات:** تمام کارهای فاز 05 تا 07 به‌صورت Working Tree بدون commit موجود بودند و تغییرات این فاز نیز فقط روی همان Working Tree اعمال شده است. **هیچ Commit / Push / Merge / Deploy انجام نشده است** (مطابق محدودیت‌های فاز).

> یادداشت جانشینی: پیش از رسیدن دستورالعمل Phase 08، یک وظیفهٔ جداگانه برای رفع باگ در مخزن `iran-tutor-02` آغاز شده بود که تنها تا مرحلهٔ clone و بازرسی پایه پیش رفته بود (بدون هیچ commit یا تغییر). با صدور دستورالعمل «فقط Phase 08 اجرا شود»، آن وظیفه رها شد و در این گزارش به‌عنوان رأس گزارش ذکر می‌گردد.

---

## 1. خلاصه اجرایی

Phase 08 با هدف «تکمیل امن معماری احراز هویت موجود، نه بازنویسی آن» اجرا شد. پس از یک Audit کامل (بخش 3 و 4)، هشت بهبود امنیتی P0/P1 پیاده، در قالب 18 تست جدید پوشش داده و با اجرای کامل backend (557 passed) و frontend (169 passed + tsc + eslint + build) و QA مرورگر روی Production Build تأیید شد:

| # | بهبود | نوع | فایل‌های اصلی |
|---|---|---|---|
| F1 | Rate Limiter توزیع‌شده با سیاست **Fail-Closed** در قطعی Redis + بازیابی خودکار پس از cooldown | P0 | `app/services/rate_limiter.py`, `app/core/config.py` |
| F2 | جعل `Host`/`X-Forwarded-Host` در بررسی Origin بسته شد؛ `ALLOWED_HOSTS` پویا | P0 | `app/core/csrf.py`, `app/main.py` |
| F3 | **ردپای امنیتی** رویدادهای auth (ورود، OTP، خروج، reauth ناموفق) بدون هیچ Secret | P0 | `app/services/security_audit.py` (جدید) + 5 نقطه اتصال |
| F4 | سهمیهٔ نرخ برای تغییر شمارهٔ موبایل + ابطال نشست‌های دیگر پس از تغییر هویت | P1 | `app/api/account.py` |
| F5 | سهمیهٔ per-IP برای verify-OTP مسیرهای register/recover (قبلاً فقط per-phone) | P1 | `app/api/auth.py` |
| F6 | گارد Production: `AUTH_SECRET` ضعیف، `CSRF_ENFORCEMENT=off`، نبود `REDIS_URL`، `ALLOWED_HOSTS` wildcard، خاموشی rate limit | P0 | `app/core/production_guard.py` |
| F7 | قفل Advisory تراکنشی PostgreSQL برای حفاظت «آخرین Super Admin» در هم‌زمانی | P1 | `app/services/admin_user_service.py` |
| F8 | عدم افشای `demo_code` در Production حتی با تغییر runtime مقدار `demo_mode` | P1 | `app/api/auth.py`, `app/api/account.py` |
| F9 | Audit ردیف‌دار برای PUT قدیمی `/admin/users/{id}` + ابطال نشست هنگام غیرفعال‌سازی | P1 | `app/api/admin.py` |
| F10 | فرانت: retry خودکار پس از `csrf_failed`، همگام‌سازی خروج بین tabها با BroadcastChannel | P1 | `frontend/lib/apiClient.ts`, `frontend/components/AppProvider.tsx` |

**حکم نهایی: PARTIAL — CORE SECURITY HARDENED, MFA OR POLICY DECISION PENDING** (بخش 26).

دو تصمیم مالک (Owner Decision) مانده است: (1) سیاست Recovery برای MFA/TOTP Super Admin — پیاده‌سازی MFA طبق دستورالعمل متوقف شد؛ (2) برنامهٔ Sunset احراز هویت Legacy مدیر (بخش 6). همچنین به دلیل نبود docker/PostgreSQL/Redis واقعی در sandbox، دو دستهٔ تست Integration با mark skip همراه می‌شوند (بخش 18) و به‌جای Redis واقعی از fakeredis (پیاده‌سازی کامل پروتکل) استفاده شد.

## 2. Git Audit

- `git branch`: فقط `main`. `git log`: HEAD روی `7db4f35` است و فازهای 05–07 به‌صورت تغییرات commit‌نشده حضور دارند (این وضعیت پیش از شروع Phase 08 نیز همین بود).
- وضعیت پس از فاز: **46 فایل modified + 27 فایل untracked** (بخش عمده از فازهای قبلی). تغییرات این فاز در بخش 21 فهرست شده است.
- هیچ فرمان مخرب (`git reset --hard`، `git clean -fd`، `git checkout -- .`) اجرا نشد؛ هیچ تغییر کاربر stash/overwrite نشد.
- مصنوعات QA (`backend/.venv`, `frontend/.next`, `backend/storage/qa08.sqlite3*`) همگی از پیش gitignored هستند و commit نمی‌شوند (`git check-ignore` تأیید شد). هیچ `.env`، secret یا `node_modules` به Working tree اضافه نشد.

## 3. Threat Model خلاصه

| تهدید | سطح | وضعیت قبل | وضعیت بعد |
|---|---|---|---|
| دور زدن Rate Limit با restart/چند-process در قطعی Redis | بالا | fallback sticky per-process | Fail-Closed برای endpointهای حساس + بازیابی 30s |
| جعل Host/Origin برای عبور از CSRF | بالا | `X-Forwarded-Host` بدون اعتبارسنجی | gating با `TRUSTED_PROXY_HOPS` + allowlist Host |
| Brute-force روی verify-OTP register/recover از IPهای متعدد | متوسط | فقط per-phone | per-IP (30/900) + per-phone |
| فقدان ردپای امنیتی ورود/OTP/خروج | متوسط | فقط لاگ متنی | ردیف AdminActionLog بدون secret |
| Race حذف آخرین Super Admin | متوسط | check-then-act | قفل advisory تراکنشی PG |
| افشای OTP در حالت demo پس از تغییر runtime | متوسط | فقط چک startup | چک زمان پاسخ با `app_env` |
| CSRF stale token در مرورگر | کم | خطای بن‌بست | refresh + retry یک‌باره |
| خروج همگام بین tabها | کم | storage-event (نمی‌تواند cross-tab باشد) | BroadcastChannel |

فرض‌های مدل: فرانت همیشه same-origin (پروکسی Next)؛ کلاینت‌های native با هدر توکن می‌آیند و CSRF-able نیستند؛ حملات cross-site فقط از مسیر مرورگر با Origin/Referer واقعی می‌آیند.

## 4. Authentication Flow Inventory

مقادیر پس از بازرسی واقعی کد (نه فرض). RL = Rate Limit (مقدار/پنجره)، C = CSRF.

| Flow | Endpoint | Auth ورودی | Session | CSRF | RL |
|---|---|---|---|---|---|
| OTP Request | POST `/api/v1/auth/request-otp` + `/register/request-otp` + `/password/recover/request-otp` | — (عمومی) | — | Exempt (بدون نشست) | per-IP 20/3600 + per-phone 5/3600 |
| OTP Verify (login) | POST `/api/v1/auth/verify-otp` | — | ایجاد `UserSession` + کوکی HttpOnly | Exempt | per-IP 30/900 + per-phone 10/900 + قفل سطر OTP |
| OTP Verify (register/recover) | POST `/register/verify-otp`, `/password/recover/verify-otp` | — | handshake token امضاشده (900s) | Exempt | per-IP 30/900 (**جدید F5**) + per-phone 10/900 |
| Registration Complete | POST `/api/v1/auth/register/complete` | handshake token | ایجاد نشست | Exempt | غیرمستقیم (درب OTP) |
| Password Login | POST `/api/v1/auth/login` | — | ایجاد + **rotate** نشست قبلی | Exempt | IP 20/900 + phone 8/900 |
| Password Change | POST `/api/v1/auth/password/change` | نشست فعال | ابطال همه + نشست جدید | C: strict/on | RL عمومی |
| Password Recovery | POST `/api/v1/auth/password/recover/complete` | handshake | ابطال همه + نشست جدید | Exempt | غیرمستقیم |
| Logout | POST `/api/v1/auth/logout` | توکن/کوکی | ابطال سطر نشست | Exempt | RL عمومی |
| Admin Login | POST `/api/v1/admin/auth/login` | — | توکن HMAC stateless + کوکی HttpOnly | Exempt | IP 10/900 (**Fail-Closed جدید**) |
| Admin Logout | POST `/api/v1/admin/auth/logout` | — | حذف کوکی (توکن تا انقضا معتبر — بخش 6) | Exempt | — |
| Sensitive Admin Actions | `/api/v1/admin/users/*` (role/password/delete/activation) | `require_admin` + **reauth** (`X-Reauth-Password`) | ابطال هدفمند نشست‌های هدف | C: strict/on | `admin_reauth` 20/900 |
| MFA/TOTP | — | **وجود ندارد** | — | — | — (بخش 9) |

## 5. Token Storage و Cookie Security

**یافته‌های Audit (اثبات‌شده با کد و QA زنده):**
- کوکی نشست کاربر `iran_tutor_user`: `HttpOnly=True`, `SameSite=lax` (HTTP)/`none`+`Secure` (HTTPS), `Path=/`, عمر 30 روز — QA زنده: `document.cookie` فقط `iran_tutor_csrf` را نشان می‌دهد، یعنی توکن نشست از JS قابل خواندن نیست.
- کوکی مدیر `iran_tutor_admin`: HttpOnly مشابه، عمر 12 ساعت.
- توکن‌ها علاوه بر کوکی در `sessionStorage` (`iran_tutor_user_token`, `iran_tutor_admin_token`) نگه داشته و به‌صورت `Authorization: Bearer` + `X-User-Token`/`X-Admin-Token` ارسال می‌شوند (~90 نقطهٔ ارسال هدر؛ مسیر legacy header-auth که 11+ فایل تست به آن وابسته‌اند).
- **هیچ توکنی در URL، iframe، Service Worker یا `?token=` وجود ندارد** (جستجوی کامل فرانت؛ همهٔ رسانه‌ها با fetch+blob).
- EventSource استفاده نمی‌شود؛ SSE با `fetch` و هدرهای auth انجام می‌شود.

**تصمیم این فاز:** حذف توکن از `sessionStorage` به دلیل وابستگی مستند (پنل مدیر داخل iframe پیش‌نمایش cross-site؛ AdminGate.tsx:29-35) و دامنهٔ ~90 نقطهٔ مصرف، در این فاز انجام نشد؛ زیرساخت backward-compatible (کوکی-only کار می‌کند، `apiRequest` مبتنی بر کوکی، retry CSRF) فراهم و **برنامهٔ مهاجرت سه‌مرحله‌ای** در بخش 6/23 ثبت شد. این موضوع به‌عنوان PARTIAL باقی‌ماندهٔ فاز مستند است.

## 6. Legacy Admin Authentication — Inventory و Sunset Plan (بدون حذف)

**Inventory (کد + تست):**
1. توکن HMAC stateless (`iran-tutor-admin-v3`) — بدون ردیف سرور، **قابل ابطال نیست**؛ logout فقط کوکی را پاک می‌کند (admin.py).
2. هدرهای `X-Admin-Username`/`X-Admin-Password` (اعتبار مشترک plaintext) روی همهٔ درخواست‌های مدیر پذیرفته می‌شوند — و **استاندارد واقعی 11+ فایل تست** است (`ADMIN_HEADERS` در test_admin_api، test_phase1_governance، test_phase2، test_phase3، test_phase4، test_phase5، test_phase6_rich_study، test_phase8_flashcard_study، test_phase9_podcast، test_phase10_auto_publish، test_bugfix_hardening).
3. رمز مشترک پیش‌فرض `admin/123` در config + هشدار weak در startup + رد در production guard.
4. RBAC جایگزین (نشست کاربری + نقش‌ها) کامل است؛ اکتر legacy فقط تا زمانی که صفر Super Admin فعال وجود دارد `super_admin` می‌شود وگرنه به `admin` محدود است.
5. Reauth برای عملیات حساس: اکتر legacy رمز `ADMIN_PASSWORD` را دوباره اثبات می‌کند.

**چرا حذف نشد:** دستور صریح فاز + وابستگی گستردهٔ تست‌ها و مصرف‌کنندگان legacy.

**Sunset Plan پیشنهادی (تغییر مستقل بعدی، با تأیید مالک):**
- مرحله ۱ (سازگار): ایجاد `AdminSession` سمت سرور برای توکن مدیر (قابل ابطال، rotate هنگام logout) — بدون تغییر کلاینت.
- مرحله ۲: محدودکردن هدرهای `X-Admin-Username/Password` فقط به endpoint login و مهاجرت تست‌ها به `X-Admin-Token`.
- مرحله ۳: مهاجرت پنل مدیر به نشست کاربری RBAC + حذف رمز مشترک؛ تبدیل اکتر legacy به حالت read-only bootstrap.

## 7. CSRF Hardening

- **حالت‌ها:** `on` (چک Origin/Referer)، `strict` (+double-submit برای درخواست‌های مرورگری)، `off` (فقط ابزار). در QA زنده روی `strict` اجرا شد.
- **F2 — وصلهٔ جعل Host:** قبل از فاز، `_request_host` به `X-Forwarded-Host` بدون شرط اعتماد می‌کرد و Origin با Hostِ «تزریق‌پذیر» مقایسه می‌شد؛ مهاجم با `Host: evil.com` + `Origin: evil.com` می‌توانست عبور کند. اکنون: هدرهای forwarded فقط با `TRUSTED_PROXY_HOPS > 0` معتبرند و `ALLOWED_HOSTS` (middleware پویا) Host را pin می‌کند؛ production guard اجازهٔ wildcard نمی‌دهد.
- **Fallback مرجع:** Referer فقط وقتی Origin غایب است و با همان قاعدهٔ Host اعتبارسنجی می‌شود؛ درخواست بدون Origin (کلاینت native) از double-submit مستثناست چون مرورگری نیست.
- **Exclusions مستند:** مسیرهای ساخت نشست (login/OTP/logout) و هدر-auth (`X-User-Token`/`Bearer`/`X-Admin-Token` که مرورگر خودکار نمی‌فرستد).
- **فرانت:** `apiRequest` و `authFetch` هر دو اکنون روی 403 با `code=csrf_failed` توکن را نوسازی و یک‌بار retry می‌کنند (بدون حلقه؛ `dedupe` روی retry خاموش تا deadlock نشود).
- **تست‌های الزامی:** همه در `test_phase08_security_hardening.py` (missing/invalid token، origin/referer نادرست، XFH spoof، hop معتبر، Host جعلی → 400، GET بدون مانع، logout exempt، mutation حساس) + تست‌های قبلی test_user_auth_admin (2 تست CSRF) حفظ شده‌اند.

## 8. Redis Distributed Rate Limiting (P0)

- موتور: sliding/fixed window با `INCR` + `EXPIRE NX` در یک pipeline تراکنشی — **اتمیک**؛ کلیدها `iran-tutor:rl:{bucket}:{identity}` با TTL صحیح و بدون رشد بی‌حد (کلید per-identity منقضی می‌شود).
- **F1a — قطعی Redis:** قبل از فاز، خطای Redis به بی‌صدا fallback per-process می‌رسید و پرچم `_redis_unavailable` sticky بود (بازیابی نمی‌شد). اکنون: endpointهای حساس احراز هویت با `fail_closed=True` در قطعی Redis **HTTP 503** می‌دهند (نه سهمیهٔ per-process که در چند-worker به‌اندازهٔ تعداد worker ضرب می‌شود)؛ سهمیهٔ AI quota عمداً `fail_open` باقی مانده؛ `RATE_LIMIT_FAILURE_MODE=fail_open` hatch عملیاتی مستند برای بازگشت به رفتار قدیمی است.
- **F1b — بازیابی:** پرچم sticky با cooldown زمان‌محور (30s) جایگزین شد؛ پس از بازگشت Redis همان مسیر خودکار وصل می‌شود (تست `test_limiter_recovers_after_cooldown`).
- **جداسازی هویت:** OTP بر پایهٔ IP + شمارهٔ نرمال‌شده، login بر IP/phone، admin بر IP، quota بر user_id. `client_ip` فقط با `TRUSTED_PROXY_HOPS>0` به `X-Forwarded-For` اعتماد می‌کند (ضد spoof خروج از سهمیه).
- **مقادیر تغییر نکردند** (نرخ‌های حدسی جدید ممنوع بود): تنها جریان تغییر شماره — که هیچ سهمیه‌ای نداشت — با همان مقیاس‌های موجود OTP محدود شد (IP 10/3600، phone 5/3600، verify 30/900 و 10/900) و در گزارش مستند است.
- **پوشش تست:** افزایش شمارنده، انقضای پنجره (شبیه‌سازی monotonic)، اشتراک شمارنده بین دو worker (FakeRedis مشترک)، **معناشناسی واقعی پروتکل Redis با fakeredis** (pipeline/TTL/Retry-After)، OTP flood و brute force (تست‌های قبلی phase1/user_auth)، قطعی + fail-open + بازیابی. رفتار دو worker با دو uvicorn مستقل نیازمند Redis واقعی است (بخش 18).

## 9. MFA/TOTP برای Super Admin — متوقف تا تصمیم مالک

بررسی واقعی: **هیچ پیاده‌سازی MFA/TOTP وجود ندارد** (grep کل repo). طبق §7 دستورالعمل، در نبود سیاست Recovery تاییدشده (چه اتفاقی اگر آخرین Super Admin دستگاهش را از دست بدهد؟ چه کسی و چگونه بازیابی می‌کند؟)، پیاده‌سازی MFA انجام نشد تا خطر قفل‌شدن دائمی آخرین Super Admin ایجاد نشود. **تصمیم‌های موردنیاز مالک:** (1) تعداد Super Adminهای همزمان و الزام MFA برای ورود یا فقط عملیات حساس؛ (2) تعداد و نحوهٔ صدور Backup Codes (hash-at-rest, one-time)؛ (3) مسیر Recovery کنترل‌شده (second super admin؟ کد بازیابی offline؟)؛ (4) storage رمزنگاری‌شدهٔ seed TOTP (زیرساخت Fernet SECRET_KEY موجود قابل استفاده است). پس از تأیید، enrollment/verify/rate-limit/replay/audit/session-rotation مطابق چک‌لیست §7 قابل پیاده‌سازی است.

## 10. Re-authentication برای عملیات حساس

مکانیزم موجود `require_reauth` (428 + هدر `X-Reauth-Required: 1` + `X-Reauth-Password`؛ grant per-request؛ rate limit 20/900) روی عملیات پرخطر admin_users اعمال است: ایجاد کاربر admin+، تغییر نقش به رتبهٔ مدیر، reset رمز، حذف کاربر. در این فاز: شکست reauth **audit** شد (`admin.reauth_failed`). `PUT` قدیمی `/admin/users/{user_id}` (تغییر فعال‌سازی/اعتبار) که بدون audit بود، اکنون audit دارد و غیرفعال‌سازی از همان مسیر نشست‌های هدف را ابطال می‌کند؛ افزودن reauth به این endpoint قدیمی به‌دلیل شکستن contract 11+ فایل تست به فاز sunset (بخش 6) موکول شد (بخش 23، تصمیم مالک). لیست §8 دستورالعمل در بخش 25 به‌صورت چک‌لیست QA دستی ثبت شده است.

## 11. Session Rotation و Revocation

وضعیت قبل (سالم بود و حفظ شد): rotate در password login؛ ابطال کامل در change/recover/password-reset/role-change/deactivation/delete؛ ابطال نشست مشخص در logout/revoke-others؛ انقضای مطلق در DB (شبه‌سازی نشست منقضی با last_seen انجام نمی‌شود). **افزوده‌های فاز:** تغییر شمارهٔ موبایل (تغییر هویت حساب) اکنون دیگران را ابطال می‌کند (F4)؛ ردیف audit برای login/logout/recover/password_change اضافه شد (F3)؛ درخواست هم‌زمان با revocation به‌خاطر چک ردیف سرور در هر درخواست fail-closed است (تست‌های test_security_scope_hardening). Multi-tab: خروج/انقضا اکنون با BroadcastChannel به tabهای دیگر broadcast می‌شود و در tab مقصد بدون refresh کامل، state پاک و modal ورود باز می‌شود (QA زنده §19).

## 12. Last Super Admin Protection

گارد 409 موجود (`_ensure_not_last_super_admin` روی role-change/deactivate/delete) حفظ شد و **F7** قفل `pg_advisory_xact_lock(hashtext('darsyar:last_super_admin'))` را پیش از شمارش اضافه کرد تا دو demotion هم‌زمانِ دو Super Admin متفاوت نتواند به صفر برسد (قفل سطرِ جدا برای هر اکتر این race را نمی‌بست). پیام خطا فارسی و بدون افشای اطلاعات حساس است. روی SQLite (تست‌ها) قفل بی‌اثر است؛ تست هم‌زمانی واقعی به PostgreSQL موکول شد (`test_phase08_postgres_concurrency.py`، بخش 18).

## 13. Production Startup Security Guard

`enforce_production_settings` (در startup، با RuntimeError) اکنون این‌ها را نیز رد می‌کند: `AUTH_SECRET` ضعیف/placeholder (چون signing آن را بر SECRET_KEY ترجیح می‌دهد)، `CSRF_ENFORCEMENT=off`، `RATE_LIMIT_ENABLED=false`، نبود `REDIS_URL`، و `ALLOWED_HOSTS` wildcard/خالی — در کنار چک‌های قبلی (demo_mode، dev_seed، رمز مدیر، طول SECRET_KEY). توسعه/تست بی‌تغییر و قابل اجرا می‌مانند (گارد فقط در APP_ENV=production فعال است؛ یک تست قبلی `test_production_accepts_strong_secrets` با سیاست جدید به‌روز شد — پیام تغییر، نه تضعیف؛ جزئیات در بخش 20).

## 14. Audit و Security Logging

سرویس جدید `security_audit.log_security_event` روی جدول موجود `AdminActionLog` می‌نویسد (توسط `GET /api/v1/admin/users/audit` خوانده می‌شود). رویدادها: `auth.otp_request`, `auth.otp_login`, `auth.otp_login_failed`, `auth.otp_verify_failed`, `auth.login`, `auth.login_failed`, `auth.register`, `auth.password_change`, `auth.password_recover`, `auth.logout`, `account.phone_change`, `admin.login`, `admin.login_failed`, `admin.logout`, `admin.reauth_failed` + رویدادهای قبلی admin (`user.*`, `session.*`). Payload فقط شامل event/result/ip/user_agent/phone_masked/detail کد-امن است. **ممنوعیت‌ها رعایت می‌شود:** هیچ رمز/OTP/توکن/کوکی/seed در payload؛ تلفن با `***` + 4 رقم آخر ماسک می‌شود؛ `DemoSmsProvider` کد را لاگ نمی‌کند؛ نوشتن audit best-effort است (خطای audit جریان auth را 500 نمی‌کند) و تست `test_auth_events_are_audited_without_secrets` این را sweep می‌کند.

## 15. Migrationها

- `alembic heads` → تک‌head: `d9e0f1a2b3c4` (durable KB ingestion jobs از فاز 07). هیچ migration جدیدی برای این فاز لازم بود — همهٔ تغییرات در مدل‌های موجود جا شدند (Audit فقط ردیف جدول موجود می‌نویسد؛ هیچ ستون/جدول جدیدی اضافه نشد).
- اجرای `alembic upgrade head` روی SQLite QA مستقل با خطای `ALTER of constraints` متوقف شد (محدودیت شناخته‌شدهٔ زنجیره روی SQLite؛ زنجیره برای PostgreSQL نوشته شده). به‌جای آن schema QA از `Base.metadata.create_all` ساخته شد. **اجرای زنجیره روی PostgreSQL QA خارج از sandbox باقی ماند** (بخش 18) — روی QA واقعی باید `upgrade head` و سپس `downgrade -1`/`upgrade head` آزمایش شود.
- اثر روی نشست‌های قبلی: صفر (هیچ تغییر schema).

## 16. Backend Tests

| مجموعه | فرمان | نتیجه | Exit |
|---|---|---|---|
| کل suite | `cd backend && .venv/bin/pytest -q` | **557 passed, 10 skipped, 0 failed** (≈4m15s) | 0 |
| Phase 08 جدید | `pytest tests/test_phase08_security_hardening.py -q` | 16 passed | 0 |
| PG concurrency (نیازمند PHASE8_PG_URL) | `pytest tests/test_phase08_postgres_concurrency.py -q` | 2 skipped (دلیل: نبود PostgreSQL در sandbox) | 0 |

10 skipped شامل: 2 تست PG این فاز + skipهای محیطی قبلی (qdrant/pg وابسته). **هیچ تست اجرا‌نشده‌ای PASS اعلام نشده است.** یک تست قبلی (بخش 13/20) برای انطباق با سیاست جدید به‌روز شد.

## 17. Frontend Tests

| فرمان (cwd=frontend) | نتیجه | Exit |
|---|---|---|
| `npx vitest run` | **20 فایل / 169 passed** (40.7s) | 0 |
| `npx tsc --noEmit` | بدون خطا | 0 |
| `npx eslint .` | بدون خطا | 0 |
| `npm run build` | موفق (production, turbopack) | 0 |

## 18. PostgreSQL و Redis Tests

- **docker در sandbox موجود نیست** (`docker: command not found`)؛ redis-server/redis-cli نیز نصب نیستند.
- Redis: تست‌های واحد با FakeRedis دست‌ساز + **fakeredis** (پیاده‌سازی کامل پروتکل INCR/EXPIRE NX/TTL) سبز شدند؛ «دو backend worker مستقل با Redis واقعی» و «PostgreSQL concurrency + upgrade/downgrade» به اجرای محیطی موکول شدند. فرمان‌های آماده:
  - `PHASE8_PG_URL=postgresql+asyncpg://... pytest tests/test_phase08_postgres_concurrency.py`
  - `PHASE7_PG_URL=... pytest tests/test_phase07_postgres_concurrency.py` (بدون تغییر، حفظ شد)
  - دو uvicorn با `REDIS_URL` مشترک → اثبات اشتراک سهمیه بین processها (کد و تست اشتراک با fakeredis پوشش داده؛ اثبات deploy فقط اجرایی است).
- **Playwright Browser QA:** با agent-browser (Chrome واقعی) روی Production Build + backend واقعی اجرا شد (بخش 19)؛ Playwright CLI خود پروژه وجود ندارد و معادل مرورگری همین اجراست.

## 19. Browser QA (Production Build + Backend واقعی، CSRF=strict، DEMO_MODE=true)

| # | سناریو | نتیجه |
|---|---|---|
| 1 | ورود کاربر با OTP (request → verify → password → login) | PASS |
| 2 | 429 زنده: resend در cooldown با پیام فارسی | PASS |
| 3 | کوکی نشست HttpOnly (`document.cookie` فقط csrf را نشان داد) + کوکی CSRF خوانا | PASS |
| 4 | بررسی Storage: توکن در sessionStorage (مسیر مستند legacy) — فهرست در بخش 5 | PASS (+یافته مستند) |
| 5 | CSRF strict: mutation با توکن جعلی → 403 «نشانهٔ امنیتی CSRF موجود نیست» | PASS |
| 6 | Mutation با توکن معتبر → 200 | PASS |
| 7 | دانش‌آموز → `GET /api/v1/admin/users` با توکن خودش → 403 | PASS |
| 8 | ورود مدیر با رمز قوی QA → پنل بالا آمد | PASS |
| 9 | خروج از حساب: توکن پاک + modal نشست | PASS |
| 10 | همگام‌سازی cross-tab: `darsyar:auth-sync` بین دو tab پیام را رساند (`{"type":"logged-out"}`) | PASS |
| 11 | audit DB: ردیف‌های `admin.login`/`auth.register`/`auth.otp_request` با تلفن ماسک‌شده و بدون secret | PASS |
| 12 | Console/Page errors | بدون خطا |
| 13 | بررسی Network: هیچ توکنی در URL/iframe/SW | PASS |
| 14-16 | Rate limit مشترک بین دو worker، Revocation توسط مدیر از UI، Re-auth حساس در UI | پوشش backend در تست‌ها؛ UI/manual باقی (بخش 25) |

داده‌های QA فقط روی SQLite مستقل QA (`backend/storage/qa08.sqlite3`) با حساب‌های تست ساخته شد؛ هیچ دادهٔ واقعی تغییر نکرد. سرورها پس از QA خاموش شدند.

## 20. Regression Results

- تغییرات این فاز روی Workerها، API client، SSE، Upload، Quota، Deep Solve، Exams، Mistakes، Mastery، Flashcards، Podcast و Playback نداشته است — اثبات: کل suite (557) و کل vitest (169) سبز؛ build موفق.
- **یک تست قبلی به‌روز شد:** `test_phase7_followup.py::test_production_accepts_strong_secrets` و helper `_cfg` آن — قبل از فاز با سیاست قدیمی (production بدون REDIS_URL/ALLOWED_HOSTS قابل‌قبول) پاس می‌شد؛ Phase 08 این پیکربندی را آگاهانه رد می‌کند (الزام §11/§13 دستورالعمل). تست با baseline سازگار جدید (redis_url + allowed_hosts) حفظ شد؛ هیچ assert weaker نشد و هیچ تستی حذف/کور نشد.
- فایل‌های حساس مصرفی rate limiter (quota_service) عمداً fail_open ماندند تا رفتار AI/quota بدون Redis تغییر نکند.

## 21. فایل‌های تغییرکرده (فقط این فاز)

Backend: `app/core/config.py`, `app/core/csrf.py`, `app/core/production_guard.py`, `app/main.py`, `app/services/rate_limiter.py`, `app/services/security_audit.py` (جدید), `app/services/auth_service.py`, `app/services/admin_user_service.py`, `app/api/auth.py`, `app/api/account.py`, `app/api/admin.py`, `tests/test_phase08_security_hardening.py` (جدید، 16 تست), `tests/test_phase08_postgres_concurrency.py` (جدید، 2 تست skip بدون PG), `tests/test_phase7_followup.py` (به‌روزرسانی سیاست گارد).
Frontend: `lib/apiClient.ts`, `components/AppProvider.tsx`.
مستندات: `docs/REDESIGN_PHASE_08_REPORT.md` (همین فایل).

## 22. ریسک‌ها و موارد PARTIAL

1. **Fail-Closed 503:** در deployment چند-worker، قطعی Redis اکنون ورود/OTP را (به‌طور عمدی) قطع می‌کند تا دور زدن سهمیه ممکن نشود؛ عملیات باید Redis را مانیتور کند یا صریحاً `RATE_LIMIT_FAILURE_MODE=fail_open` را انتخاب کند (مستند در config).
2. **ALLOWED_HOSTS اجباری در production:** استقرارهای موجود باید مالک دامنه را تنظیم کنند وگرنه گارد startup رد می‌کند (پیام واضح دارد).
3. توکن‌های مدیر همچنان stateless و تا انقضا معتبرند (بخش 6 — مرحله ۱ sunset).
4. اثبات هم‌زمانی PG و دو-worker Redis در sandbox اجرا نشد (mark skip + فرمان آماده).
5. `reauth_ttl_seconds` تعریف‌شده ولی استفاده‌نشده باقی است (grant per-request عمدی است؛ در صورت نیاز به پنجرهٔ ارتقاء موقت، تصمیم مالک لازم است).

## 23. تصمیم‌های نیازمند مالک

1. **سیاست Recovery برای MFA Super Admin** (پیش‌نیاز پیاده‌سازی §9) — بله/خیر ورود دو-عاملی، ساختار backup codes، مسیر بازیابی.
2. **تأیید Sunset Plan احراز legacy مدیر** (بخش 6) و زمان‌بندی مرحله ۱–۳.
3. **افزودن reauth به PUT قدیمی `/admin/users/{id}`** (امن‌تر، ولی contract تست‌های legacy را تغییر می‌دهد).
4. **انتخاب سیاست قطعی Redis** per-deployment (پیش‌فرض امن: fail_closed).
5. **مهاجرت نهایی حذف توکن از sessionStorage** پس از اصلاح پنل iframe/مدیر (برنامه در بخش 5/6).

## 24. Rollback دقیق (بدون commit؛ بازگردانی از zip مرجع)

مرجع بازگشت: `/home/z/my-project/upload/iran-tutor-phase07-complete.zip` (snapshot ورودی فاز). بازگشت کامل:
```bash
rm -rf iran-tutor-phase08 && mkdir iran-tutor-phase08 && cd iran-tutor-phase08
unzip -q ../upload/iran-tutor-phase07-complete.zip
```
بازگشت انتخابی (بدون commit بودن تغییرات، با `git checkout` هدفمند روی مسیرهای فاز 08):
```bash
git checkout -- backend/app/core/config.py backend/app/core/csrf.py backend/app/core/production_guard.py \
  backend/app/main.py backend/app/services/rate_limiter.py backend/app/services/auth_service.py \
  backend/app/services/admin_user_service.py backend/app/api/auth.py backend/app/api/account.py \
  backend/app/api/admin.py backend/tests/test_phase7_followup.py frontend/lib/apiClient.ts frontend/components/AppProvider.tsx
rm -f backend/app/services/security_audit.py backend/tests/test_phase08_security_hardening.py \
  backend/tests/test_phase08_postgres_concurrency.py docs/REDESIGN_PHASE_08_REPORT.md
```
(نکته: این فرمان‌ها به‌عنوان «دستورالعمل بازگشت» مستندند و در این فاز اجرا نشده‌اند؛ هیچ reset/clean مخربی لازم نیست.)

## 25. چک‌لیست Manual Security QA (برای استقرار)

- [ ] `APP_ENV=production` با SECRET/AUTH_SECRET ≥32، ADMIN_PASSWORD قوی، REDIS_URL، ALLOWED_HOSTS → startup سبز
- [ ] `APP_ENV=production` با هر یک از موارد بالا ناقص → پیام RuntimeError واضح، بدون افشای مقدار secret
- [ ] ورود OTP/Password روی HTTPS: کوکی `Secure`+`HttpOnly`+`SameSite=None`؛ inspect → هیچ توکن در URL/console
- [ ] Mutation با Origin خارجی → 403 `csrf_failed`؛ Referer جعلی با hops=0 → 403
- [ ] قطع Redis → ورود/OTP → 503 با Retry-After؛ بازگشت Redis → بازیابی خودکار ≤30s
- [ ] دو worker پشت لودبالانسر: سهمیه مشترک (ورود با رمز اشتباه از دو worker → یک 429 مشترک)
- [ ] تغییر نقش آخرین Super Admin → 409؛ دو demotion هم‌زمان → هیچ‌گاه صفر Super Admin (تست PG)
- [ ] خروج در tab A → tab B بدون refresh پیام انقضا/modal می‌گیرد (BroadcastChannel)
- [ ] خروج/Password change توسط مدیر → نشست‌های هدف ابطال و در audit دیده می‌شود
- [ ] لاگ‌ها: grep برای OTP/رمز/توکن در خروجی backend → هیچ match
- [ ] Re-auth روی ایجاد مدیر/تغییر نقش/حذف: بدون هدر → 428؛ با رمز نادرست → 401 + ردیف `admin.reauth_failed`

## 26. حکم نهایی

**PARTIAL — CORE SECURITY HARDENED, MFA OR POLICY DECISION PENDING**

هستهٔ امنیت اصلاح و اثبات شد: Rate limit توزیع‌شده با سیاست قطعی صریح و بازیابی، بستن جعل Host/Origin در CSRF، ردپای امنیتی کامل و secret-free، حفاظت هم‌زمانی آخرین Super Admin، گارد production گسترده، سخت‌سازی جریان‌های OTP/phone-change، و همگام‌سازی چند-tab — همه با تست (557 backend / 169 frontend / 18 تست جدید) و QA مرورگر روی build تولیدی. باقی‌مانده: پیاده‌سازی MFA/TOTP (منتظر سیاست Recovery مالک)، اجرای Integrationهای PostgreSQL/Redis واقعی (نیازمند docker/PG/Redis خارج از sandbox)، و مرحله‌بندی حذف احراز legacy مدیر — هیچ‌کدام ریسک حل‌نشدهٔ بحرانی برای ورود کاربران یا عملیات مدیریتی فعلی نیستند و همه به‌صورت تصمیم/فرمان مستند آمادهٔ اجرا هستند.
