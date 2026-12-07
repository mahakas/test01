# گزارش تکمیل فاز ۸ — سامانه جامع Answer Verification (راستی‌آزمایی ۵لایه پاسخ)

- **تاریخ:** 2026-12-06
- **شاخه:** `arena/40e89e32-test01` (پایه: کمیت pushشدهٔ فاز ۷ `7a14a61`)
- **وظایف پوشش‌داده‌شده:** `T8.1`, `T8.2`, `T8.3` (مطابق `docs/audit/IMPLEMENTATION_ROADMAP.md`)
- **وضعیت:** **کامل و راستی‌آزمایی‌شده** (آمادهٔ commit)

---

## ۱. خلاصهٔ تغییرات کلیدی

| وظیفه | خروجی پیاده‌سازی‌شده | فایل‌های اصلی |
|---|---|---|
| **T8.1 — پایپ‌لاین ۵لایه ضدتوهم** | ۱) **استناد صفحهٔ چاپی** (`grounding_guard.validate_answer_citations_strict`) با حفظ دقیق `no_answer_reason="invalid_citation"`.<br>۲) **تطابق نقل‌قول در منبع (`quote-in-source`)** با نرمال‌سازی دقیق فارسی (`normalize_persian_text`: نیم‌فاصله/ZWNJ، `ي`/`ك`/`ة`/`أ`/`آ`، اعراب، ارقام فارسی/عربی) و امتیاز ترکیبی **`bigram_overlap` + `SequenceMatcher`** برای کشف تحریف معنا با جابه‌جایی واژگان کلیدی (مثل جابه‌جایی «جرم» و «نیرو»).<br>۳) **راستی‌آزمایی نمادین ریاضی و فیزیک** (`math_verifier.py`): **موتور اولیه `SymPy` (`1.14.0`) + موتور fallback تمام-پایتونی `safe_ast`**. هر دو موتور از `ast.parse(..., mode="eval")` با whitelist سخت‌گیرانه، سقف طول/عمق/توان (`abs(exp) <= 40`, رد `9**9**9`) و **تبدیل مستقیم AST به گره‌های SymPy (`_ast_to_sympy`) بدون حتی `parse_expr` یا `eval`/`exec`** و با **timeout سخت (`1.5s`)** اجرا می‌شوند. پوشش تساوی‌های عددی/LaTeX (`\frac`, `\sqrt`, `×`, ارقام فارسی)، زنجیره تساوی، اتحادهای جبری، حل معادلات (`=>` / `پس`) و واحدهای فیزیک.<br>۴) **Verifier مستقل**: گارد قطعی تناسب پایهٔ تحصیلی (مثلاً رد مفاهیم انتگرال/مشتق/ماتریس برای پایه‌های ابتدایی ۱–۶) + **Verifier LLM مستقل** اختیاری از طریق `complete_text_via_gateway(feature_key="answer_verifier")` (ثبت‌شده در **هر دو** `ROUTABLE_FEATURE_KEYS` و `FEATURE_ROUTE_LABELS` — `20 → 21`).<br>۵) **حلقهٔ اصلاح خودکار (۱ retry repair)** با عبور مجدد پاسخ اصلاح‌شده از لایه‌های ۱–۴؛ در غیر این صورت رد شفاف (`fail-closed`) یا `flagged` در حالت `advisory`. | `backend/app/services/math_verifier.py`، `backend/app/services/answer_verifier.py`، `backend/app/services/tutor_service.py`، `backend/app/services/ai_provider_service.py`، `backend/app/api/admin_providers.py` |
| **T8.2 — ذخیره‌سازی لاگ و اتصال به `answer_feedback`** | ۲ جدول جدید: `answer_verification_policies` (سید ۳ سیاست پایه: `default`, `subject:math`, `subject:physics`) و `answer_verification_logs` (شامل FK به `ai_audit_logs`, `answer_feedback`, `users`, `books`, نتیجه ۵ لایه در `layer_results_json` و وضعیت بررسی انسانی). اتصال خودکار در `backend/app/api/feedback.py`: ثبت رأی منفی دانش‌آموز (`down`) روی `audit_id`، `feedback_id` را به لاگ متصل و `review_status` را به `pending` ارتقا می‌دهد. | `backend/app/models/verification.py`، `backend/app/models/__init__.py`، `backend/alembic/versions/c1d2e3f4a5b6_phase8_answer_verification.py`، `backend/app/api/feedback.py` |
| **T8.3 — Answer Verification Center + نشان اطمینان چت** | **۷ endpoint ادمین جدید** (`+7 / -0`، همه با `require_admin` و `log_admin_action`). افزودن تب **۲۲ام** سایدبار ادمین (`/admin?tab=verification` — `AdminVerificationPanel.tsx` با ۴ زیرتب: نمودار روزانه pass/repair/refuse و تفکیک خطای لایه‌ها، صف بررسی انسانی و لاگ‌های متصل به بازخورد، CRUD سیاست‌های درس/پایه، آزمایشگاه تست زندهٔ ۵لایه). افزودن **نشان اطمینان/استناد (`VerificationBadge.tsx`)** روی پیام معلم در `StudentMessageList.tsx` (متصل به پاسخ sync و SSE `tutorStream.ts`). | `backend/app/api/admin_verification.py`، `backend/app/main.py`، `frontend/components/AdminVerificationPanel.tsx`، `frontend/components/student/VerificationBadge.tsx`، `frontend/components/student/StudentMessageList.tsx`، `frontend/components/student/useStudentChatTurns.ts`، `frontend/lib/types.ts`، `frontend/lib/tutorStream.ts`، `frontend/components/AdminSideNav.tsx`، `frontend/components/adminTabMetadata.ts`، `frontend/app/admin/page.tsx` |

---

## ۲. قرارداد API اضافه‌شده (`345 → 352` عملیات OpenAPI، `+7 / -0`)

تمامی مسیرها تحت `require_admin` و با ثبت `log_admin_action` روی عملیات نوشتاری:
- `GET /api/v1/admin/verification/overview`
- `GET /api/v1/admin/verification/policies`
- `PUT /api/v1/admin/verification/policies/{policy_key}`
- `DELETE /api/v1/admin/verification/policies/{policy_key}`
- `GET /api/v1/admin/verification/logs`
- `PATCH /api/v1/admin/verification/logs/{log_id}/review`
- `POST /api/v1/admin/verification/test`

> تغییر افزایشی روی پاسخ چت (`tutor_service.answer_from_textbook`): فیلد اختیاری `verification` (`{log_id, verdict, confidence_score, confidence_label, citation_ok, quote_ok, math_ok, llm_ok, math_claims_checked, quote_claims_checked, repaired, issues_count, badge_fa}`). هیچ مسیر قبلی حذف یا تغییر مخرب نیافت.

---

## ۳. شاخص‌های معماری پیش و پس از فاز ۸

| شاخص | پس از فاز ۷ (`7a14a61`) | پس از فاز ۸ | تغییر |
|---|---:|---:|---:|
| عملیات OpenAPI | 345 | **352** | `+7 / -0` |
| جداول ORM | 89 | **91** | `+2` |
| مایگریشن‌های Alembic | 44 (`b0c1d2e3f4a5`) | **45 (`c1d2e3f4a5b6`)** | `+1` (تک‌سرشاخه) |
| کلیدهای `ROUTABLE_FEATURE_KEYS` | 20 | **21** (`answer_verifier`) | `+1` |
| فایل‌های `backend/app/**/*.py` | 167 | **171** | `+4` |
| فایل‌های `backend/app/services/*.py` | 83 | **85** | `+2` |
| فایل‌های `backend/app/api/*.py` | 41 | **42** | `+1` |
| صفحات `frontend/app/**/page.tsx` | 45 | **45** | `0` |
| تب‌های سایدبار ادمین | 21 | **22** (`verification`) | `+1` |

---

## ۴. راستی‌آزمایی و نتایج تست طلایی

### معیار پذیرش فاز ۸ (شناسایی > ۹۵٪ خطاهای ساختگی)
در `backend/tests/test_phase8_answer_verification.py` یک مجموعهٔ تست طلایی شامل **۲۴ مورد خطای عمدی** (۱۴ خطای ریاضی/فیزیک شامل حساب، ارقام فارسی، زنجیره تساوی، کسر و جذر LaTeX، توان، اعداد منفی، اتحاد مربع، تجزیه، حل معادله، قانون دوم نیوتن و اهم؛ ۶ استناد صفحه جعلی؛ ۲ نقل‌قول تحریف‌شده شامل جابه‌جایی واژگان «جرم/نیرو»؛ ۲ مفهوم فراتر از پایه ابتدایی) + **۱۰ پاسخ معتبر** (شامل نقل‌قول با نیم‌فاصله/اعراب/`ي`/`ك` عربی و فرمول‌های فیزیک) اجرا شد:
- **موتور `sympy` (`1.14.0`):** **`24/24` (۱۰۰٪)** کشف خطا · **`0/10` (۰٪)** رد کاذب (false positive).
- **موتور `safe_ast` (fallback بدون نیاز به پکیج خارجی در CI):** **`24/24` (۱۰۰٪)** کشف خطا · **`0/10` (۰٪)** رد کاذب.
- **امنیت:** تمام ورودی‌های مخرب (`__import__('os').system(...)`، `lambda`، `open(...)`، `9**9**9`، `2**1000000`) با `security_rejected` رد شدند و تست منبع کد نبود `eval()`/`exec()` را تأیید کرد.

### خروجی دقیق گیت‌های اجراشده
- `compileall` روی `app`, `tests`, `c1d2e3f4a5b6`: **PASS (`exit 0`)**
- `alembic heads`: **`c1d2e3f4a5b6 (head)`**
- SQLite `alembic upgrade head` + `alembic check` روی جداول فاز ۸: **`ZERO Phase 8 alembic check drift!`**
- `pytest tests/test_phase8_answer_verification.py -q`: **`7 passed, 1 warning in 6.85s`**
- `test_every_admin_operation_carries_require_admin` و `test_podcast_routes_and_admin_circuit_breaker_endpoints`: **`2 passed`**
- **کل suite بک‌اند** (`backend/.venv/bin/pytest -q`): **`821 passed, 15 skipped, 13 warnings in 502.93s (0:08:22)`**
- `npx eslint . --max-warnings=0`: **PASS (`0 errors, 0 warnings`)**
- `npx tsc --noEmit`: **PASS (`0 errors`)**
- `npx vitest run`: **`56 passed (56)` فایل | `322 passed (322)` تست** (`AdminVerificationPanel.test.tsx`: `4/4`؛ تست‌های استاتیک `Phase09AUi.test.tsx` و `selectedBookChat.test.ts` بدون تغییر سبز)
- `npm run build` (Next.js `16.4.6` Turbopack): **PASS (`45/45` صفحه)**

---

## ۵. نکات و محدودیت‌های شناخته‌شده
- **سازگاری کامل با CI (`requirements-dev.lock` با `--require-hashes`):** در محیط محلی `.venv` کتابخانهٔ `sympy 1.14.0` نصب و تست شد؛ برای جلوگیری از شکست `pip install --require-hashes` روی lockfile پایتون 3.12 در CI، `requirements-dev.lock` دستی دستکاری نشد و موتور `safe_ast` به‌صورت خودکار همان دقت ۱۰۰٪ را روی مجموعه تست طلایی در نبود `sympy` تضمین می‌کند. (در صورت اجرای `pip-compile --generate-hashes` روی Python 3.12 می‌توان `sympy` را به lockfile تولید نیز اضافه کرد.)
- `enable_llm_verifier` در سیاست پایه `default` خاموش (`false`) است تا latency اضافی به تمام پیام‌های عادی چت تحمیل نشود؛ مدیر می‌تواند آن را به تفکیک درس/پایه در `/admin?tab=verification` روشن کند.
