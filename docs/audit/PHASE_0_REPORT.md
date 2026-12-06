# گزارش پایان فاز ۰ — تثبیت فوری و رفع باگ‌های ممیزی (`PHASE_0_REPORT.md`)

**تاریخ تکمیل:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**شاخه:** `arena/40e89e32-test01` (پایه: `832ad240164b8676ba9d5529aefef2f7270fe0f8`)  
**محدوده:** تسک‌های `T0.1` تا `T0.8` از `docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md` (بدون مایگریشن دیتابیس، بدون تغییر معماری، بدون حذف فایل‌های موجود، بدون commit/push).

---

## ۱. خلاصه تغییرات انجام‌شده به تفکیک تسک

| تسک | پنل / حوزه | فایل‌های تغییریافته / اضافه‌شده | خلاصه تغییر واقعی | نتیجه تست و وضعیت |
|---|---|---|---|---|
| **`T0.1`** | کاربری + مدیریت (RBAC) | `backend/app/api/dependencies.py`، `backend/tests/test_security_scope_hardening.py` | افزودن `moderator` و `super_admin` به معافیت پیش‌نمایش در `enforce_student_grade_level` (هماهنگ با `require_student`). نقش‌های `student`، `guardian` و خالی همچنان `409` fail-closed می‌گیرند. | `test_security_scope_hardening.py`: **15 passed** (`VERIFIED`) |
| **`T0.2`** | امنیت / پیکربندی | `backend/app/core/config.py`، `backend/app/db/dev_seed.py`، `backend/tests/test_phase08_security_hardening.py` | خالی‌کردن پیش‌فرض `dev_seed_phone` و `dev_seed_name` (حذف شماره واقعی‌نما `"09134303348"` از پیش‌فرض کد و docstring `dev_seed.py`). | `test_phase08_security_hardening.py` + `test_user_auth_admin.py`: **39 passed** (`VERIFIED`) |
| **`T0.3`** | پنل مدیریت | `frontend/components/AdminGate.tsx`، `frontend/tests/AdminGate.test.tsx` *(جدید)* | جایگزینی `active` سخت‌کد روی `/admin/observability` با تطبیق پویا via `usePathname()` و `aria-current="page"` + افزودن لینک‌های `/admin/education` و `/admin/roles` به نوار بالا. | `AdminGate.test.tsx` (7) + `adminNav.test.tsx` (8): **15 passed** (`VERIFIED`) |
| **`T0.4`** | پنل مدیریت | `frontend/components/AdminEducationIndex.tsx`، `frontend/tests/AdminEducationIndex.test.tsx` *(جدید)* | انتقال فراخوانی `/api/v1/admin/catalog/overview` به درون `AdminGate` با ارسال `authHeaders`، `credentials: "same-origin"`، `cache: "no-store"`، هندل `401`/`403`، وضعیت Loading/Error و دکمه بروزرسانی آمار (و پاک‌کردن هشدار `set-state-in-effect`). | `AdminEducationIndex.test.tsx`: **3 passed** (`VERIFIED`) |
| **`T0.5`** | پنل مدیریت + بک‌اند | `backend/app/services/capability_service.py`، `backend/app/api/capabilities.py`، `frontend/components/AdminCapabilitiesPanel.tsx`، `backend/tests/test_phase2_capabilities_kb.py`، `frontend/tests/AdminCapabilitiesPanel.test.tsx` *(جدید)* | هم‌ترازی `KNOWN_ROLES` با ۶ نقش واقعی (`super_admin`, `admin`, `moderator`, `teacher`, `student`, `guardian`)؛ حذف متن کهنه «فاز ۳» از کد بک‌اند و UI؛ افزودن لاگ ممیزی `AdminActionLog` برای `POST`/`DELETE`؛ افزودن ویرایش کامل `allowed_roles`/`allowed_plans`/عنوان/توضیح/مسیر، فرم ساخت قابلیت سفارشی (`POST`) و حذف دومرحله‌ای (`DELETE`) در UI. | BE: **39 passed** · FE: **3 passed** (`VERIFIED`) |
| **`T0.6`** | پنل مدیریت (امنیت) | `frontend/components/AdminIntegrationsPanel.tsx`، `frontend/tests/AdminIntegrationsLegacyRevoke.test.tsx` *(جدید)* | اتصال دکمه واقعی با تأیید دومرحله‌ای درون‌صفحه‌ای به `POST /api/v1/admin/auth/revoke-legacy-sessions` همراه با نمایش دقیق `revoked_count` و حفظ نشست‌های RBAC. | BE `test_legacy_admin_revocation.py`: **2 passed** · FE: **1 passed** (`VERIFIED`) |
| **`T0.7`** | پنل کاربری | `frontend/lib/tutorStream.ts`، `frontend/app/account/settings/notifications/page.tsx`، `frontend/tests/tutorStream.test.ts` *(جدید)* | ذخیره امن checkpoint جریان SSE (`streamId`, `cursor`, `text`, TTL ۱۰ دقیقه) در `sessionStorage` با ادامه بدون تکرار و پاک‌سازی خودکار روی `end`/`404`/`stop` + افزودن بنر شفاف دوزبانه در `/account/settings/notifications` درباره اینکه ترجیحات واقعی ذخیره می‌شوند اما ارسال خودکار ایمیل/پیامک و Inbox در فاز بعد فعال می‌شود. | `tutorStream.test.ts`: **3 passed** (`VERIFIED`) |
| **`T0.8`** | زیرساخت و مستندات | `.env.example`، `docker-compose.yml`، `docs/REDESIGN_STATUS_MATRIX.md`، `.kilocode/rules/architecture.md`، `docs/audit/{GAP_ANALYSIS,FRONTEND_AUDIT,USER_PANEL_AUDIT,PHASE_0_TO_3_EXECUTION_PLAN,PHASE_0_REPORT}.md` | اصلاح `EMBEDDING_DIMENSION=1024` + تنظیمات `local_bge_m3` در `.env.example`؛ ارتقای `postgres` به `pgvector/pgvector:pg16` در `docker-compose.yml` (هماهنگ با CI، با حفظ `qdrant` و `redis`)؛ به‌روزرسانی `grounding_guard` در `REDESIGN_STATUS_MATRIX.md` و بازنویسی `.kilocode/rules/architecture.md`؛ اصلاح فهرست دقیق ۱۰ مسیر `/account/*` بر اساس خروجی واقعی `next build`. | PyYAML validated + full suites below (`VERIFIED`) |

---

## ۲. نتایج اجرای کامل تست‌ها و بررسی‌های کیفیت (اجراشده در ۲۰۲۶-۱۲-۰۶)

| بررسی | دستور اجراشده | نتیجه دقیق | یادداشت شفافیت |
|---|---|---|---|
| **محیط بک‌اند** | `backend/.venv` (Python `3.11.2`) | نصب از `requirements-dev.in` | `requirements-dev.lock` دارای `numpy==2.5.5` نیازمند Python `>=3.12` (CI از `3.12` استفاده می‌کند). هیچ تغییری در فایل‌های وابستگی مخزن داده نشد. |
| **محیط فرانت‌اند** | `npm ci --prefix frontend` (Node `v22.22.3`) | نصب دقیق از `package-lock.json` | `vitest 4.1.12` (منطبق با CI). |
| **`py_compile` بک‌اند** | روی کل `backend/app/**/*.py` | **134/134 OK (0 errors)** | **`VERIFIED`** |
| **کل تست‌های بک‌اند** | `.venv/bin/pytest -q --tb=short` | **766 passed, 15 skipped, 0 failed** (`5m26s`) | ۱۵ تست `skipped` مربوط به سرویس‌های غایب در sandbox (دیتابیس PostgreSQL زنده `PHASE4/7/8/PODCAST_PG_URL`، Redis زنده `QA08A_REDIS_URL` و بسته محلی gitignored فیزیک ۳ در `test_local_bge_and_staging.py`). این ۱۵ مورد در sandbox **`SKIPPED`** هستند و تأیید نهایی PG/Redis منوط به اجرای CI است. |
| **ESLint فرانت‌اند** | `npm run lint -- --rule 'react-hooks/set-state-in-effect: warn'` | **0 errors, 0 warnings** | **`VERIFIED`** (پس از حذف هشدار `AdminEducationIndex.tsx`) |
| **TypeScript Check** | `npx tsc --noEmit` | **0 errors** | **`VERIFIED`** |
| **کل تست‌های واحد فرانت‌اند** | `npm test` (`vitest run`) | **44 files passed, 285 tests passed, 0 failed** | **`VERIFIED`** (+۵ فایل تست جدید / +۱۷ تست جدید نسبت به ۳۹ فایل و ۲۶۸ تست اولیه) |
| **ساخت تولید Next.js** | `npm run build` | **41/41 routes built, exit 0** | **`VERIFIED`** (رندر مرورگری زنده E2E/موبایل هنوز اجرا نشده) |
| **اعتبارسنجی `docker-compose.yml`** | `yaml.safe_load` (PyYAML) | **`services: [postgres, qdrant, redis]`** · **`pgvector/pgvector:pg16`** | **`VERIFIED`** (اجرای کانتینر Docker در sandbox بدون daemon غیرممکن است) |

---

## ۳. موارد بازِ منتقل‌شده به فازهای بعدی / نیازمند تأیید کاربر

1. **دو lockfile در فرانت‌اند (`package-lock.json` و `pnpm-lock.yaml`):** مطابق احتیاط در عدم حذف فایل‌های موجود، `pnpm-lock.yaml` حذف نشد. در صورت تأیید شما، برای جلوگیری از انحراف نسخه می‌توان `pnpm-lock.yaml` را حذف کرد (CI از `npm ci` و `package-lock.json` استفاده می‌کند).
2. **پوشه `google_drive/`:** ۶ فایل مرجع دانلودشده از Google Drive همچنان untracked در ریشه مخزن هستند؛ در صورت تمایل می‌توان پیش از commit آن‌ها را خارج یا در `.gitignore` مدیریت کرد.
3. **تصمیم‌های سیاستی پیش از فازهای ۱ تا ۵:**
   - مسیر پنل کاربری: ماندن در `/` یا انتقال به `/app/*` + لندینگ عمومی (مربوط به `T2.1`).
   - سیاست انتشار کتاب: `auto-publish` فعلی در برابر تأیید انسانی اجباری عناصر بصری/ریاضی (مربوط به فاز ۵).
   - انتخاب رشته متوسطه دوم (۱۰–۱۲): حفظ خودخدمتی (`self-service`) یا افزودن تأیید اختیاری.
4. **به‌روزرسانی وضعیت در `FRONTEND_AUDIT.md`:** بر اساس خروجی واقعی `next build`، فهرست ۱۰ مسیر واقعی `/account/*` اصلاح شد (`/account/help`, `/account/profile`, `/account/settings`, `/account/settings/{appearance,general,notifications,privacy,recycle-bin,storage}`, `/account/upgrade`).
