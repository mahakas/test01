# ممیزی امنیتی و تست نفوذ — فاز ۱۴ · `T14.3` (OWASP ASVS / LLM Top 10)

تاریخ: ۲۰۲۶/۱۲/۰۶ · دامنه: کل API (`/api/v1/*`)، مسیر `/metrics`، گارد URL-ingest، گاردهای خروجی مدل، گزارش‌های داشبورد ادمین.  
شواهد اجرایی: `backend/tests/test_phase14_security_audit.py` (همهٔ پروب‌ها به‌صورت تست خودکار سبز) + پوشش قبلی در `test_phase08_security_hardening.py`، `test_phase2_clamav_scanner.py`، `test_security_scope_hardening.py`.

## جدول نگاشت ASVS / OWASP LLM

| سطح حمله | مکانیزم دفاعی (کد) | پوشش تست | نتیجه |
|---|---|---|---|
| **A01 — IDOR (عمودی)** | `require_admin` / `require_student` / `require_guardian` روی همهٔ routerها + گارد سراسری `test_every_admin_operation_carries_require_admin` | `test_vertical_idor_admin_routes_reject_student_tokens` + گارد ۴۵۲ مسیر | ✅ بدون دسترسی غیرمجاز |
| **A01 — IDOR (افقی)** | مالکیت منابع کاربر: `_owned_stream_meta` (مالک stream)، کوئری‌های scoped به `user_id` در account/flashcards/exams/parent | `test_horizontal_idor_stream_meta_is_owner_scoped` | ✅ 404 برای مالک غیر |
| **A03 — XSS (ذخیره‌ای/منعکس‌شونده)** | React (escaped by default)، JSON-only APIها؛ `html.escape` روی **تمام** مقادیر پویای گزارش چاپی (`build_print_html`) | `test_report_export_escapes_html_in_filter_echo` | ✅ خروجی escape شد؛ payload اجرا نمی‌شود |
| **A01/A04 — CSRF** | `app/core/csrf.py`: بررسی Origin/Referer (حالت `on`) + double-submit token (حالت `strict`) + معافیت header-auth/native + `SameSite` cookie | `test_csrf_origin_check_rejects_cross_site_cookie_mutations`, `test_csrf_strict_double_submit_token` | ✅ درخواست cross-site با cookie → `403 csrf_failed` |
| **A10 — SSRF** | `url_ingest_guard.py`: allowlist طرح/پورت، رد credentials، رد hostnameهای داخلی، بررسی literal IP + DNS resolution و بازبینی هر hop ریدایرکت | `test_ssrf_guard_blocks_schemes_credentials_and_internal_targets`, `test_ssrf_guard_blocks_dns_rebinding_and_allows_public` | ✅ (شامل رفع یافتهٔ زیر) |
| **LLM01 — Prompt Injection** | خروجی: `grounding_guard` (ارجاع‌ها باید صفحات واقعی کتاب باشند + رد پاسخ strict) · ورودی: `prompt_injection_guard` (۱۱ الگوی EN/FA، flag غیر-Blocking در `risk_flags` پاسخ tutor) | `test_prompt_injection_corpus_flagged_and_benign_clean`, `test_tutor_ask_reports_injection_risk_flags` | ✅ flag دقیق؛ پاسخ قفل نمی‌شود (سیاست آگاهانه) |
| **A04 — Rate Limit / Anti-automation** | `rate_limiter.py` (Redis sliding-window + fail-closed برای auth)، سقف‌های OTP/ورود per-IP و per-phone، سهمیهٔ AI per-user (`quota_service`) | `test_auth_rate_limit_refuses_otp_flood` + مشاهدهٔ زندهٔ `429`های طراحی‌شده در تست بار | ✅ |
| **A05 — Security Headers** | middleware سراسری: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `COOP` | `test_security_headers_present_on_every_response` | ✅ روی همهٔ پاسخ‌ها |
| **A08 — آپلود فایل** | `upload_guard` (ClamAV اختیاری strict)، ایزوله‌سازی PDF با `RLIMIT`/`env -i`، محافظ XXE/zip-bomb/traversal (SEC-04 فاز ۲+۵) | تست‌های موجود `test_phase2_clamav_scanner` + `test_phase08_security_hardening` | ✅ (وضعیت پابرجا) |
| **A02 — Cryptography / Auth** | argon2id، چرخش توکن نشست، `AUTH_SECRET` قوی اجباری در production (`production_guard`) | تست‌های `test_user_auth_admin` | ✅ |

## یافته‌های این ممیزی

| # | یافته | شدت | وضعیت |
|---|---|---|---|
| F-1 | **بلعیده‌شدن خطای `UnsafeUrlError` در چک literal-IP گارد SSRF** — چون `UnsafeUrlError` از `ValueError` ارث می‌برد، `raise` داخل بلوک `try/except ValueError` بلعیده می‌شد و IPهای literal خصوصی (مثل `127.0.0.1`) به‌جای مسدودی، به مرحلهٔ DNS سقوط می‌کردند (در عمل با resolver پیش‌فرض باز هم مسدود می‌شدند، اما با resolver سفارشی/بدون DNS قابل دور زدن بود). | **High (latent)** | ✅ **رفع شد** (بازسازی بلوک `try/except/else`) + تست پین‌شده |
| F-2 | نبود گارد ورودی تزریق پرامپت (فقط خروجی محافظت می‌شد). | Medium | ✅ `prompt_injection_guard.py` + نمایش `risk_flags` در پاسخ `/tutor/ask` |
| F-3 | نبود token-gate برای `/metrics` در deployment عمومی (آینده). | Medium | ✅ `METRICS_TOKEN` + 404 در production بدون توکن (`production_guard` هشدار می‌دهد) |
| F-4 | HTML چاپی گزارش‌ها (خروجی PDF) ورودی فیلترها را بدون escape دربرمی‌گرفت (در نسخهٔ اولیهٔ پیاده‌سازی). | Medium | ✅ `html.escape` سراسری + تست XSS |
| F-5 | تزریق فرمول CSV (سلول‌های `=...`) — مقادیر از DB کنترل‌شده (ادمین) می‌آیند؛ خطر باقی‌مانده پایین است. | Low | 📝 مستند شد؛ در صورت ورود دادهٔ کاربر-محور به گزارش‌ها، prefix `'` اضافه شود |
| F-6 | Playwright E2E (۳ نقش + ادمین، دسکتاپ/موبایل) در این سندباکس اجرا نشد (باینری مرورگر در دسترس نیست). | — | 📝 اسپک‌ها/CI در انتظار محیط مروردار؛ پوشش component/integration جایگزین اجرا شد |

## باقی‌مانده‌های آگاهانه (Residual)

1. **پیچیدگی Prompt Injection:** هیچ فیلتر ورودی کامل نیست (obfuscation/چندزبانه)؛ خط دوم دفاع = grounding سخت‌گیرانهٔ خروجی + سقف سهمیه + ممیزی `ai_audit_logs` است. flag ورودی صرفاً دید عملیاتی می‌دهد.
2. **CSV formula injection** (F-5) — دادهٔ فعلی admin-controlled.
3. **E2E مرورگری** (F-6) — معیار پذیرش نهایی پس از اجرای Playwright در CI مروردار تکمیل می‌شود؛ تا آن زمان «۱۰۰٪ تست‌های واحد/یکپارچه سبز» برقرار است و این سند مرز پوشش را شفاف می‌کند.

## فرایند تکرار ممیزی

```bash
cd backend
.venv/bin/pytest tests/test_phase14_security_audit.py tests/test_phase08_security_hardening.py \
    tests/test_security_scope_hardening.py tests/test_phase2_clamav_scanner.py -q
```
