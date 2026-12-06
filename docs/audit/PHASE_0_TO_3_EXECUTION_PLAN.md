# برنامه اجرایی نهایی‌شده: فاز ۰ تا فاز ۳ (`PHASE_0_TO_3_EXECUTION_PLAN.md`)

**تاریخ نهایی‌سازی:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**شاخه توسعه:** `arena/40e89e32-test01` (پایه: `832ad240164b8676ba9d5529aefef2f7270fe0f8`)  
**مبنا:** `Darsyar_Master_Blueprint_FA.md` (v1.0) + گزارش ممیزی واقعی در `docs/audit/*`  
**اصول حاکم:**
- حفظ ۱۰۰٪ قابلیت‌های سالم موجود (از جمله `living_book`، `web_visualize`، `deep_solve`، `podcast` و کاتالوگ ۱۴۰۵–۱۴۰۶).
- اجرای مرحله‌به‌مرحله: در هر گام فقط یک تسک کوچک، مستقل و قابل‌تست انجام و بلافاصله تست می‌شود.
- **پیشبرد هم‌زمان پنل کاربری و پنل مدیریت** در هر فاز.
- **هیچ دکمه، ویجت، منو یا تنظیم نمایشی/بی‌عملکرد تحویل داده نمی‌شود.**
- هیچ قابلیتی صرفاً پس از کدنویسی `VERIFIED` اعلام نمی‌شود؛ معیار، اجرای واقعی تست و عبور موفق آن است.

> **یادداشت محیط تست محلی:** محیط sandbox دارای Python `3.11.2` و Node `v22.22.3` است. برای اجرای واقعی تست‌ها، وابستگی‌های موجود مخزن (بدون افزودن پکیج جدید به فایل‌های tracked) در `backend/.venv` (از `requirements-dev.in`، چون `numpy==2.5.5` در `requirements-dev.lock` نیازمند Python `>=3.12` است) و `frontend/node_modules` (`npm ci` منطبق با `package-lock.json`، `vitest 4.1.12`) نصب می‌شوند. تست‌های نیازمند PostgreSQL/Redis زنده در محیط فاقد daemon صراحتاً `SKIPPED/BLOCKED` گزارش می‌شوند و هرگز `VERIFIED` ادعا نخواهند شد.

---

# فاز ۰ — تثبیت فوری، رفع باگ‌های ممیزی و هم‌ترازی محیط (بدون مایگریشن DB)

**هدف کلان فاز ۰:** بستن تمام باگ‌های قطعی و کم‌ریسکِ کشف‌شده در هر دو پنل مدیریت و کاربری، حذف اطلاعات واقعی‌نما/متون کهنه، و هم‌ترازی تنظیمات و مستندات بدون ایجاد هیچ مایگریشن دیتابیسی.

### `T0.1` — رفع باگ `409` پیش‌نمایش کتاب برای `super_admin` و `moderator` (پنل کاربری + مدیریت)
- **هدف:** رفع خطای `409 Conflict` هنگام پیش‌نمایش کتاب‌های دانش‌آموزی توسط `super_admin` و `moderator` که `grade_level` ندارند (هماهنگ با `require_student` در همین فایل).
- **فایل‌های درگیر:** `backend/app/api/dependencies.py`، `backend/tests/test_security_scope_hardening.py` (یا تست متناظر).
- **تغییرات Frontend:** ندارد.
- **تغییرات Backend:** در `enforce_student_grade_level` (`dependencies.py:117`)، مجموعه نقش‌های معاف از `grade_level` اجباری از `{"teacher", "admin"}` به `{"teacher", "moderator", "admin", "super_admin"}` (مطابق `permissions.STAFF_ROLES` و کامنت `require_student`) اصلاح می‌شود. نقش `student` همچنان fail-closed (`409`) و `guardian` بدون تغییر در این تسک باقی می‌ماند (رفع کامل `guardian` در `T1.2`).
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست واحد/API برای `super_admin`، `moderator`، `admin`، `teacher` بدون `grade_level` (عبور موفق) و `student` بدون `grade_level` (همچنان `409`) + رگرسیون تست‌های محدوده امنیتی.
- **وابستگی‌ها:** ندارد (مستقل و کم‌ریسک — اولین تسک اجرایی).
- **معیار پذیرش:** عبور ۱۰۰٪ تست‌های `enforce_student_grade_level` برای همه نقش‌ها بدون تضعیف قفل `student`.

### `T0.2` — حذف شماره تلفن واقعی‌نما سخت‌کد شده از پیکربندی پیش‌فرض (امنیت / PII)
- **هدف:** حذف مقدار پیش‌فرض `"09134303348"` از `Settings.dev_seed_phone` تا بدون تنظیم صریح در `.env` هیچ شماره واقعی‌نما در تنظیمات پیش‌فرض وجود نداشته باشد (هماهنگ با `dev_seed_password: str = ""` و کامنت `dev_seed.py`).
- **فایل‌های درگیر:** `backend/app/core/config.py`، `backend/app/db/dev_seed.py` (اصلاح راهنمای docstring به شماره آزمایشی مستندشده یا placeholder در صورت نیاز بدون تغییر رفتار)، `backend/tests/test_phase08_security_hardening.py`، `backend/tests/test_user_auth_admin.py`.
- **تغییرات Frontend:** ندارد.
- **تغییرات Backend:** تغییر `dev_seed_phone: str = ""` در `config.py:108` و افزودن بررسی صریح `missing_phone` (یا `invalid_phone` موجود) در `dev_seed.py` فقط در صورتی که رفتار تست‌ها حفظ شود.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** `pytest` روی `test_phase08_security_hardening.py` و `test_user_auth_admin.py` + تست جدید تأیید خالی‌بودن پیش‌فرض `Settings.dev_seed_phone`.
- **وابستگی‌ها:** ندارد.
- **معیار پذیرش:** `Settings().dev_seed_phone == ""`؛ تمام تست‌های `dev_seed` و auth سبز باشند.

### `T0.3` — اصلاح نوار ناوبری `AdminGate` (حالت `active` پویا + لینک `/admin/roles`) (پنل مدیریت)
- **هدف:** رفع سخت‌کد بودن `admin-tab active` روی `/admin/observability` و افزودن لینک جاافتاده `/admin/roles` و `/admin/education` (برای انسجام دسترسی) در نوار بالای صفحات مستقل مدیریت.
- **فایل‌های درگیر:** `frontend/components/AdminGate.tsx`، `frontend/tests/AdminGate.test.tsx` (جدید).
- **تغییرات Frontend:** استفاده از `usePathname()` از `next/navigation` برای تعیین کلاس `active` و `aria-current="page"` روی تب متناظر با مسیر فعلی، و افزودن `<Link href="/admin/roles">` با آیکون مناسب به `.admin-tabs`.
- **تغییرات Backend:** ندارد.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست Vitest جدید بررسی `active` و `aria-current="page"` در مسیرهای `/admin/providers`، `/admin/observability`، `/admin/roles` و `/admin/education`.
- **وابستگی‌ها:** ندارد.
- **معیار پذیرش:** در هر صفحه مستقل ادمین فقط تب همان مسیر `active` است و `/admin/roles` مستقیماً از نوار بالا قابل کلیک است.

### `T0.4` — رفع فراخوانی بدون احراز هویت در `AdminEducationIndex` (پنل مدیریت)
- **هدف:** جلوگیری از ارسال درخواست `fetch("/api/v1/admin/catalog/overview")` بدون `authHeaders` پیش از عبور کاربر از `AdminGate` (رفع `401` خاموش و نمایش صحیح شمارنده‌ها در حالت bearer-token).
- **فایل‌های درگیر:** `frontend/components/AdminEducationIndex.tsx`، `frontend/tests/AdminEducationIndex.test.tsx` (جدید).
- **تغییرات Frontend:** استخراج زیرکامپوننت داخلی که فقط داخل render-prop `AdminGate` (`{({ authHeaders, onUnauthorized }) => ...}`) رندر می‌شود و شمارنده‌ها را با `credentials: "same-origin"` و `headers: authHeaders` و `cache: "no-store"` و هندل `401`/`403` و وضعیت Loading/Error می‌گیرد.
- **تغییرات Backend:** ندارد.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست Vitest تأیید ارسال `authHeaders`، نبود fetch پیش از auth، و نمایش شمارنده/خطا.
- **وابستگی‌ها:** `T0.3` (هم‌مسیر با `AdminGate`).
- **معیار پذیرش:** تا قبل از احراز هویت ادمین هیچ درخواست `catalog/overview` ارسال نمی‌شود؛ پس از احراز هویت شمارنده‌ها با `authHeaders` نمایش داده می‌شوند.

### `T0.5` — تکمیل واقعی `AdminCapabilitiesPanel` و حذف متن کهنه فاز ۳ (پنل مدیریت + همگام‌سازی نقش‌ها)
- **هدف:** حذف متن غلط «تا فاز ۳ غیرفعال است» و هم‌ترازی UI با کل API واقعی `capabilities.py` (`is_enabled`، `allowed_roles`، `allowed_plans`، `POST` ساخت و `DELETE` حذف قابلیت‌های سفارشی) + هم‌ترازی `KNOWN_ROLES` با `permissions.MAINTAINABLE_ROLES`.
- **فایل‌های درگیر:** `backend/app/services/capability_service.py`، `backend/app/api/capabilities.py` (ثبت `AdminActionLog` برای create/delete نیز جهت یکدستی ممیزی)، `frontend/components/AdminCapabilitiesPanel.tsx`، `backend/tests/test_phase2_capabilities_kb.py`، `frontend/tests/AdminCapabilitiesPanel.test.tsx` (جدید).
- **تغییرات Frontend:** نمایش و ویرایش `allowed_roles` (چک‌باکس ۶ نقش واقعی)، `allowed_plans` (پلن‌های `normal`/`pro`/`vip`/`trial` + ورودی باز)، فرم ساخت قابلیت جدید (`POST`) و دکمه حذف با تأیید برای قابلیت‌های غیراصلی (`DELETE`)؛ حذف کامل پیام کهنه «تا فاز ۳ غیرفعال است».
- **تغییرات Backend:** اصلاح `KNOWN_ROLES` به `("super_admin", "admin", "moderator", "teacher", "student", "guardian")` و اصلاح توضیح `flashcards` در `SEED_CAPABILITIES` (حذف «در فاز ۳ فعال می‌شود.»). ثبت `AdminActionLog` در `POST`/`DELETE`.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست بک‌اند نقش‌های `super_admin`/`moderator` و CRUD + تست فرانت‌اند toggle، ویرایش `allowed_roles`/`allowed_plans`، create و delete.
- **وابستگی‌ها:** ندارد.
- **معیار پذیرش:** هیچ متن کهنه فاز ۳ باقی نماند؛ تمام عملیات `GET/POST/PUT/DELETE` از UI با تست سبز کار کنند.

### `T0.6` — اتصال دکمه واقعی لغو نشست‌های legacy ادمین به UI (پنل مدیریت — امنیت)
- **هدف:** اتصال endpoint آماده و بدون UI `POST /api/v1/admin/auth/revoke-legacy-sessions` به بخش سیاست نشست‌ها در `AdminIntegrationsPanel.tsx` با دیالوگ/تأیید صریح و نمایش تعداد نشست‌های لغوشده.
- **فایل‌های درگیر:** `frontend/components/AdminIntegrationsPanel.tsx`، `frontend/tests/AdminIntegrationsLegacyRevoke.test.tsx` (جدید).
- **تغییرات Frontend:** افزودن جعبه اقدام امنیتی «لغو همه نشست‌های رمز مشترک محلی» کنار فیلدهای TTL نشست (شامل تأیید دومرحله‌ای درون‌صفحه‌ای بدون `window.confirm` ناپایدار، وضعیت loading، نمایش `revoked_count` و فراخوانی `onUnauthorized` در صورت `401` یا منقضی شدن نشست فعلی رمز مشترک).
- **تغییرات Backend:** ندارد (`POST /api/v1/admin/auth/revoke-legacy-sessions` موجود و تست‌شده است).
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست Vitest جدید تأیید تأییدیه، ارسال `POST` با `authHeaders` و `credentials: "same-origin"`، و نمایش نتیجه/خطا + اجرای `backend/tests/test_legacy_admin_revocation.py`.
- **وابستگی‌ها:** ندارد.
- **معیار پذیرش:** دکمه واقعی، بدون حالت نمایشی، با تأییدیه صریح و بازخورد دقیق `revoked_count` کار کند.

### `T0.7` — بهبودهای واقعی پنل کاربری فاز ۰ (پایداری cursor جریان SSE + شفاف‌سازی وضعیت تحویل اعلان‌ها) (پنل کاربری)
- **هدف:** حفظ هم‌زمانی بهبود پنل کاربری با پنل مدیریت (قواعد #۸ و #۹):
  1. افزودن کمکی‌های ایمن ذخیره/بازیابی وضعیت جریان فعال (`stream_id` + `cursor` + `text`) در `sessionStorage` داخل `frontend/lib/tutorStream.ts` (با پاک‌سازی خودکار روی `done`/`stopped`/`error` و `stopTutorStream`).
  2. شفاف‌سازی صادقانه در `frontend/app/account/settings/notifications/page.tsx` مبنی بر اینکه ترجیحات واقعی ذخیره می‌شوند اما ارسال خودکار ایمیل/پیامک و صندوق اعلان‌ها در فازهای بعدی فعال می‌شود (تا هیچ سوئیچی گمراه‌کننده/نمایشی تلقی نشود).
- **فایل‌های درگیر:** `frontend/lib/tutorStream.ts`، `frontend/app/account/settings/notifications/page.tsx`، `frontend/tests/tutorStream.test.ts` (جدید).
- **تغییرات Frontend:** ذخیره checkpoint جریان SSE در `sessionStorage` با پشتیبانی بازگشت از `initialCursor`/`initialText` و توابع `readSavedTutorStream` / `clearSavedTutorStream` بدون شکستن امضای فعلی `consumeTutorStream`؛ افزودن بنر اطلاع‌رسانی دوزبانه (فارسی/انگلیسی) شفاف در صفحه تنظیمات اعلان‌ها.
- **تغییرات Backend:** ندارد.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست Vitest برای `tutorStream.ts` (ذخیره cursor، ادامه بدون تکرار chunk پس از قطع، پاک‌سازی پس از `end`/`stop` و ایمنی در نبود `sessionStorage`).
- **وابستگی‌ها:** ندارد.
- **معیار پذیرش:** امضای قبلی `consumeTutorStream` ۱۰۰٪ سازگار بماند؛ همه تست‌های SSE و فرانت‌اند سبز شوند.

### `T0.8` — هم‌ترازی تنظیمات محیطی و مستندات داخلی (DevOps & Docs)
- **هدف:** برطرف کردن تناقض‌های پیکربندی و اسناد کهنه شناسایی‌شده در ممیزی.
- **فایل‌های درگیر:** `.env.example`، `docker-compose.yml`، `docs/REDESIGN_STATUS_MATRIX.md`، `.kilocode/rules/architecture.md`، `docs/audit/GAP_ANALYSIS.md`، `docs/audit/PHASE_0_REPORT.md` (جدید).
- **تغییرات Frontend / Backend:** ندارد.
- **تغییرات زیرساخت/مستند:**
  - اصلاح `EMBEDDING_DIMENSION=1024` + افزودن `EMBEDDING_BACKEND=local_bge_m3` و `EMBEDDING_MODEL=BAAI/bge-m3` و `VECTOR_BACKEND=qdrant` در `.env.example` ریشه (هماهنگ با `backend/.env.example` و `config.py`).
  - ارتقای تصویر `postgres` در `docker-compose.yml` از `postgres:16-alpine` به `pgvector/pgvector:pg16` (هماهنگ با CI و پشتیبانی از هر دو حالت `pgvector` و `qdrant` بدون حذف Qdrant).
  - به‌روزرسانی یادداشت `grounding_guard` در `docs/REDESIGN_STATUS_MATRIX.md` (بازتاب `validate_answer_citations_strict` واقعی) و به‌روزرسانی `.kilocode/rules/architecture.md` (ذکر ساختار واقعی ۱۲ پایه، ۳ شاخه، ۷۰ جدول و ۲۴ روتر).
  - *توجه به lockfile:* چون دستور کاربر حذف فایل‌های موجود را حساس می‌داند، `pnpm-lock.yaml` بدون تأیید صریح حذف نمی‌شود و در گزارش فاز ۰ برای تصمیم‌گیری اعلام می‌گردد.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** اعتبارسنجی سینتکس YAML برای `docker-compose.yml` + اجرای کامل `pytest` (بک‌اند)، `npm run lint`، `npm test` و `npm run build` (فرانت‌اند).
- **معیار پذیرش:** گزارش کامل `docs/audit/PHASE_0_REPORT.md` با خروجی واقعی تست‌ها و تفکیک دقیق `VERIFIED` / `SKIPPED` / `FAILED`.

---

# فاز ۱ — RBAC پویا، رفع قفل نقش والد و ماژولارسازی فایل‌های تک‌پارچه

**هدف کلان فاز ۱:** آماده‌سازی هسته دسترسی برای سه نقش کاربری واقعی (دانش‌آموز، معلم، والد)، شکستن فایل‌های غول‌پیکر (`admin.py`, `admin/page.tsx`, `StudentApp.tsx`) به ماژول‌های امن و قابل نگهداری، و ترمیم Soft Referenceهای حیاتی دیتابیس.

### `T1.1` — تبدیل ماتریس نقش/مجوز به RBAC پویا در دیتابیس + ویرایش در `/admin/roles`
- **هدف:** قابل‌مدیریت کردن مجوزها توسط `super_admin` در دیتابیس با حفظ fallback امن و محافظت آخرین `super_admin`.
- **فایل‌های درگیر:** `backend/app/models/rbac.py` (جدید)، `backend/alembic/versions/*_dynamic_rbac.py`، `backend/app/services/permissions.py`، `backend/app/api/admin_users.py`، `frontend/components/AdminRolesQuotasPanel.tsx`.
- **تغییرات Frontend:** نمایش ماتریس چک‌باکس مجوزها به تفکیک نقش در `/admin/roles` (ویرایش فقط برای `super_admin` با reauth؛ سایر ادمین‌ها خواندنی) همراه با audit notice.
- **تغییرات Backend:** جداول + seed idempotent نقش‌های پایه (`student`, `guardian`, `teacher`, `moderator`, `admin`, `super_admin`)، کش کوتاه با invalidation فوری پس از ویرایش، ثبت `AdminActionLog` before/after، و API `PUT /api/v1/admin/roles/{role}/permissions`.
- **تغییرات دیتابیس:** ۳ جدول جدید (`roles`, `permissions`, `role_permissions`) با یک مایگریشن Alembic جدید (نیازمند تأیید روی PostgreSQL تازه + `alembic check`).
- **تست‌ها:** تست escalation، محافظت `super_admin`، reauth، عدم تغییرپذیری توسط `admin`/`moderator` و تست UI پنل `/admin/roles`.
- **وابستگی‌ها:** تکمیل فاز ۰ (`T0.1`, `T0.3`, `T0.5`).
- **معیار پذیرش:** تغییر یک مجوز در UI بلافاصله در بک‌اند اعمال و در `admin_action_logs` ثبت شود.

### `T1.2` — رفع قفل کامل نقش `guardian` و ایجاد شالوده پنل والد (پنل کاربری + مدیریت)
- **هدف:** حذف بن‌بست `403` برای حساب `guardian` با افزودن dependency اختصاصی `require_guardian`، API پایه `/api/v1/parent/me` (پروفایل و وضعیت اتصال فرزند)، صفحه `/parent` در فرانت‌اند و امکان ایجاد/مدیریت نقش `guardian` در `AdminUsersPanel`.
- **فایل‌های درگیر:** `backend/app/api/dependencies.py`، `backend/app/api/parent.py` (جدید)، `backend/app/main.py`، `frontend/app/parent/page.tsx` (جدید)، `frontend/components/AppProvider.tsx`، `frontend/components/AdminUsersPanel.tsx`.
- **تغییرات Frontend:** هدایت حساب `guardian` پس از ورود به `/parent` با نمای واقعی وضعیت حساب، دسترسی امن به `/account/*` و راهنمای اتصال فرزند (بدون دکمه نمایشی — اتصال کامل فرزند و گزارش هفتگی در فازهای بعدی یا زیرتسک متصل).
- **تغییرات Backend:** روتر `parent.py` با `require_guardian`، حفظ جداسازی کامل از endpointهای اختصاصی `student`.
- **تغییرات دیتابیس:** ندارد در این تسک پایه (جدول `parent_student_links` هم‌زمان با فعال‌سازی اتصال واقعی ایجاد می‌شود).
- **تست‌ها:** ورود `guardian` → `200` روی `/api/v1/parent/me` و `/api/v1/account/me`، همچنان `403` روی endpointهای انحصاری `student` و `/admin/*`.
- **وابستگی‌ها:** `T1.1`.
- **معیار پذیرش:** هیچ حساب `guardian` پس از ورود در صفحه خطای ۴۰۳ گیر نکند و هیچ داده دانش‌آموز دیگری نبیند.

### `T1.3` — تفکیک `backend/app/api/admin.py` (۴٬۲۶۰L) به زیرروترهای دامنه‌ای
- **هدف:** کاهش ریسک regression و سهولت ممیزی امنیتی بدون تغییر حتی یک مسیر HTTP یا قرارداد پاسخ.
- **فایل‌های درگیر:** `backend/app/api/admin.py` → زیرماژول‌های `backend/app/api/admin_{overview,books,billing,providers,security,feedback}.py`.
- **تغییرات Frontend:** ندارد.
- **تغییرات Backend:** استخراج مرحله‌ای روترها زیر `protected_router` با حفظ ۱۰۰٪ URLها، status codeها و exportهای تست‌شده (`require_admin` و helperها).
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** snapshot مقایسه فهرست کامل ۲۹۶ مسیر و متد HTTP قبل و بعد + اجرای کامل ۷۳۹+ تست `pytest`.
- **وابستگی‌ها:** فاز ۰.
- **معیار پذیرش:** اختلاف فهرست مسیرها = ۰؛ هیچ فایل زیرروتر بالای ۹۰۰ خط نباشد؛ ۱۰۰٪ تست‌ها سبز.

### `T1.4` — تفکیک `frontend/app/admin/page.tsx` (۳٬۵۵۵L) و `frontend/components/StudentApp.tsx` (۳٬۳۳۶L)
- **هدف:** خارج‌کردن stateها و تب‌های مستقل به hookها و کامپوننت‌های مجزا برای آماده‌سازی فاز ۲ (مسیر `/app`) و فاز ۳ (داشبورد ویجتی).
- **فایل‌های درگیر:** `frontend/app/admin/page.tsx` → `components/admin/*`، `frontend/components/StudentApp.tsx` → `components/student/*` و `hooks/*`.
- **تغییرات Frontend:** refactor ساختاری صرف با حفظ کامل contract URLها (`?tab=`) و propsهای تست‌شده.
- **تغییرات Backend / DB:** ندارد.
- **تست‌ها:** کل ۲۶۸+ تست Vitest + `npm run lint` + `npm run build`.
- **وابستگی‌ها:** `T0.3`–`T0.6`.
- **معیار پذیرش:** کاهش اندازه فایل‌های ریشه به زیر ~۶۰۰–۸۰۰ خط با عبور کامل lint/test/build.

### `T1.5` — ترمیم Soft Referenceها و یکپارچگی کلیدهای خارجی دیتابیس
- **هدف:** جلوگیری از رکوردهای یتیم روی `users.plan_code`، `chat_sessions.user_id` و `exam_sessions.user_id` (و بررسی `ai_audit_logs`/`learning_events` با سیاست `ON DELETE SET NULL` جهت حفظ تاریخچه ممیزی).
- **فایل‌های درگیر:** `backend/app/models/{auth,chat,exam}.py`، اسکریپت بررسی پیشینی `backend/scripts/check_orphan_refs.py` (جدید)، مایگریشن Alembic جدید.
- **تغییرات Frontend:** ندارد.
- **تغییرات Backend:** افزودن `ForeignKey` با `ondelete="SET NULL"` (یا `"RESTRICT"` برای `plans.code`) پس از پاک‌سازی/نگاشت امن داده‌های یتیم احتمالی.
- **تغییرات دیتابیس:** ۱ مایگریشن Alembic با `upgrade` و `downgrade` تست‌شده روی PostgreSQL و سازگار با SQLite.
- **تست‌ها:** تست حذف نرم/سخت کاربر، تست جلوگیری از `plan_code` نامعتبر، `alembic check` (در CI/PG).
- **وابستگی‌ها:** `T1.3`.
- **معیار پذیرش:** اسکریپت orphan check پاک، مایگریشن برگشت‌پذیر و تست‌های auth/chat/exam سبز.

---

# فاز ۲ — معماری دوپنلی (`/app` + لندینگ)، ذخیره‌سازی شی‌محور (`S3/MinIO`) و امنیت آپلود

**هدف کلان فاز ۲:** جداسازی رسمی سایت/لندینگ عمومی از پنل کاربری `/app/*` (در صورت تأیید سیاستی کاربر) و حذف وابستگی شکننده به دیسک محلی برای استقرار چندنودی.

### `T2.1` — جداسازی مسیر پنل کاربری به `/app/*` و ایجاد لندینگ عمومی در `/` *(نیازمند تأیید سیاستی)*
- **هدف:** تحقق دقیق معماری سند مرجع (لندینگ `/`، پنل کاربری `/app/*`، پنل مدیریت `/admin/*`) بدون شکستن لینک‌های قدیمی.
- **فایل‌های درگیر:** `frontend/app/page.tsx` (لندینگ عمومی)، `frontend/app/app/**` (صفحات کاربری)، `frontend/next.config.ts` (ریدایرکت‌های دائمی/موقت از مسیرهای قبلی)، `frontend/components/StudentSideNav.tsx`، تست‌های ناوبری.
- **تغییرات Frontend:** ایجاد لندینگ فارسی RTL واقعی متصل به `GET /api/v1/plans` (نمایش پلن‌های واقعی و دکمه‌های ورود/شروع به `/app`) + انتقال workspace به `/app/*` + حفظ redirect برای `/flashcards`, `/study/[bookId]`, `/mastery`, `/podcast`, `/notebook`, `/living-book`, `/deep-solve`, `/mistakes`, `/progress`, `/analytics`, `/account/*`.
- **تغییرات Backend:** به‌روزرسانی `callback_url` درگاه پرداخت در `plans.py` برای پشتیبانی از مسیر جدید `/app/account/upgrade`.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست ریدایرکت همه مسیرهای قبلی، تست `studentSidebarLinks.test.tsx`، `npm run build` و تست callback پرداخت.
- **وابستگی‌ها:** `T1.4` و تأیید تصمیم سیاستی مسیر `/app`.
- **معیار پذیرش:** دسترسی بدون خطا به `/`, `/app/*`, `/admin/*` و بازگشت صحیح از لینک‌های قدیمی.

### `T2.2` — لایه انتزاعی `StorageBackend` (`LocalStorage` + `S3Storage` سازگار با MinIO/Arvan/AWS)
- **هدف:** حذف وابستگی انحصاری به دیسک محلی `backend/storage/` برای PDF کتاب‌ها، `source_figures`، `user_files`، `audio_cache` و فایل‌های `podcast`.
- **فایل‌های درگیر:** `backend/app/services/storage_backend.py` (جدید)، `backend/app/core/config.py`، `backend/app/services/{ingestion_service,kb_ingestion_service,podcast_service,tts_service}.py`، `backend/app/api/{account,curriculum,kb,podcast}.py`، `frontend/components/AdminIntegrationsPanel.tsx` (نمایش وضعیت و تست سلامت storage در ادمین).
- **تغییرات Frontend:** کارت وضعیت ذخیره‌سازی (`local` vs `s3`) و دکمه تست اتصال در تب یکپارچه‌سازی‌های پنل مدیریت.
- **تغییرات Backend:** رابط async (`put_bytes`, `get_bytes`, `open_stream`, `delete`, `exists`, `health_check`) با دو پیاده‌سازی `LocalStorageBackend` (پیش‌فرض dev) و `S3StorageBackend` + endpoint تست `POST /api/v1/admin/settings/test-storage` + اسکریپت dry-run مهاجرت فایل‌ها.
- **تغییرات دیتابیس:** مایگریشن سبک افزودن ستون‌های اختیاری `storage_backend` / `storage_key` روی جداول فایلی با fallback به مسیر قبلی.
- **تست‌ها:** تست واحد روی هر دو backend (با mock S3)، تست backward-compatibility فایل‌های محلی موجود، و تست UI ادمین.
- **وابستگی‌ها:** فاز ۱ (در صورت افزودن `boto3`/`aioboto3` ابتدا تأیید وابستگی اخذ می‌شود یا از امضای SigV4 سبک روی `httpx` موجود استفاده می‌شود).
- **معیار پذیرش:** آپلود/خواندن/حذف فایل کاربر، شکل کتاب و صوت پادکست روی هر دو backend سبز باشد.

### `T2.3` — افزودن اسکن بدافزار اختیاری/تولیدی (`ClamAV`) به `upload_guard.py`
- **هدف:** تکمیل امنیت آپلود (در کنار بررسی magic bytes موجود) با پشتیبانی از daemon `clamd` و ثبت نتیجه در لاگ امنیتی + نمایش وضعیت در پنل ادمین.
- **فایل‌های درگیر:** `backend/app/services/upload_guard.py`، `backend/app/core/config.py`، `backend/app/core/production_guard.py`، `frontend/components/AdminIntegrationsPanel.tsx`.
- **تغییرات Frontend:** نمایش وضعیت اسکنر فایل در پنل مدیریت (خواندنی/قابل‌تنظیم با تست واقعی).
- **تغییرات Backend:** کلاینت سبک پروتکل `INSTREAM` از طریق TCP/Unix socket بدون وابستگی بیرونی جدید؛ حالت‌های `off` (dev)، `warn`، `strict` (پیشنهادی prod).
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست با رشته استاندارد `EICAR` (رد با `422`/`400`)، تست timeout/عدم دسترسی daemon در حالت `strict` (fail-closed) و `warn`.
- **وابستگی‌ها:** `T2.2`.
- **معیار پذیرش:** فایل آلوده پیش از ذخیره یا اینجست مسدود و در لاگ امنیتی ثبت شود.

---

# فاز ۳ — سیستم داشبورد ویجتی (۱۱ ویجت دانش‌آموز + Widget Manager ادمین)

**هدف کلان فاز ۳:** تبدیل `StudentHomeDashboard.tsx` (۳ کارت ثابت فعلی) به داشبورد ماژولار ۳ستونه منطبق با `dashboard.png` و سند مرجع با رجیستری سمت سرور و کنترل کامل در پنل مدیریت.

### `T3.1` — مدل داده، مایگریشن و API رجیستری ویجت‌ها (پنل مدیریت + کاربری)
- **هدف:** ایجاد منبع حقیقت واحد سمت سرور برای تعریف ویجت‌ها، چیدمان پیش‌فرض هر نقش و چیدمان شخصی‌سازی‌شده کاربر.
- **فایل‌های درگیر:** `backend/app/models/widgets.py` (جدید)، مایگریشن Alembic، `backend/app/services/widget_service.py` (جدید)، `backend/app/api/widgets.py` (جدید)، `backend/app/main.py`.
- **تغییرات Frontend:** ندارد (در `T3.2`–`T3.4`).
- **تغییرات Backend:**
  - Seed idempotent **۱۱ ویجت واقعی** (هرکدام متصل به داده واقعی موجود در DB؛ هیچ ویجت ساختگی/دکوری ثبت نمی‌شود).
  - کاربری: `GET /api/v1/dashboard/widgets` (تعریف‌های مجاز بر اساس نقش/پلن/قابلیت + چیدمان کاربر + داده تجمیعی سریع در یک فراخوانی)، `PUT /api/v1/dashboard/layout`، `POST /api/v1/dashboard/layout/reset`.
  - مدیریتی (`require_admin`): `GET /api/v1/admin/widgets`، `PUT /api/v1/admin/widgets/{key}` (فعال/غیرفعال، نقش‌های مجاز، پلن‌های مجاز، ترتیب/ستون پیش‌فرض، قفل‌بودن `is_pinned`) با ثبت در `admin_action_logs`.
- **تغییرات دیتابیس:** ۳ جدول جدید: `widget_definitions`، `role_default_widget_configs`، `user_dashboard_layouts`.
- **تست‌ها:** تست فیلتر نقش/پلن/capability، تست جلوگیری از ذخیره ویجت غیرمجاز توسط کاربر، تست `reset` و تست `AdminActionLog`.
- **وابستگی‌ها:** فاز ۱ (`T1.1`, `T1.4`).
- **معیار پذیرش:** بارگذاری کامل متادیتا و payload تجمیعی ۱۱ ویجت در ۱ درخواست سریع بدون N+1 query.

### `T3.2` — پیاده‌سازی دسته اول ویجت‌های دانش‌آموز (ویجت‌های ۱ تا ۶)
- **هدف:** ساخت ۶ ویجت هسته‌ای متصل به داده‌های واقعی: (۱) هویت تحصیلی (پایه/رشته/سال)، (۲) ادامه آخرین مطالعه/گفتگو، (۳) کارها و مرورهای امروز، (۴) کتاب‌های درسی پایه/رشته من، (۵) پیشرفت و تسلط دروس، (۶) فلش‌کارت‌های موعددار (`due`).
- **فایل‌های درگیر:** `frontend/components/widgets/{WidgetFrame,IdentityWidget,ContinueWidget,TodayWidget,MyBooksWidget,MasterySummaryWidget,DueFlashcardsWidget}.tsx` (جدید)، `frontend/components/StudentHomeDashboard.tsx`.
- **تغییرات Frontend:** چیدمان ۳ستونه واکنش‌گرا RTL مطابق `dashboard.png` (۱ستونه در موبایل) با حالت‌های کامل `Loading (skeleton) / Empty (CTA واقعی) / Error (دکمه تلاش مجدد)` برای هر ویجت.
- **تغییرات Backend:** aggregator واقعی روی `student_academic_profiles`, `chat_sessions`, `books`, `mastery_chapter_progress`, `flashcard_reviews`.
- **تغییرات دیتابیس:** ندارد (از `T3.1`).
- **تست‌ها:** تست Vitest برای هر ۶ ویجت (حالت دارای داده، خالی، خطا و لینک واقعی).
- **وابستگی‌ها:** `T3.1`.
- **معیار پذیرش:** هر ۶ ویجت فقط داده واقعی DB را نشان دهند و هر CTA به صفحه فعال واقعی هدایت شود.

### `T3.3` — پیاده‌سازی دسته دوم ویجت‌های دانش‌آموز (ویجت‌های ۷ تا ۱۱) + شخصی‌سازی چیدمان کاربر
- **هدف:** تکمیل ۵ ویجت باقی‌مانده با داده واقعی: (۷) آزمون‌های اخیر و آمادگی، (۸) بانک اشتباهات حل‌نشده، (۹) دفترچه و موارد ذخیره‌شده، (۱۰) وضعیت اشتراک و سهمیه/توکن باقی‌مانده *(آماده ارتقا به AI Credit در فاز ۷)*، (۱۱) پیشنهاد هوشمند و پادکست/فعالیت متوالی (استریک واقعی محاسبه‌شده از `learning_events`). + امکان جابه‌جایی/مخفی‌سازی ویجت‌های غیرقفل و بازنشانی پیش‌فرض.
- **فایل‌های درگیر:** `frontend/components/widgets/{RecentExamsWidget,MistakesWidget,SavedNotebookWidget,PlanQuotaWidget,SmartSuggestionsWidget}.tsx`، `frontend/components/StudentHomeDashboard.tsx`، `frontend/app/student-redesign.css`.
- **تغییرات Frontend:** کنترل‌های دسترس‌پذیر (بالا/پایین/مخفی/نمایش + بازنشانی با پشتیبانی کیبورد و موبایل) متصل به `PUT /api/v1/dashboard/layout`.
- **تغییرات Backend:** aggregator واقعی روی `exam_sessions`, `mistake_bank_items`, `notebooks`, `users`/`plans`, `podcast_episodes`, `learning_events`.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست Vitest برای هر ۵ ویجت + ذخیره/بازیابی چیدمان + احترام به `is_pinned` و `is_enabled`.
- **وابستگی‌ها:** `T3.2`.
- **معیار پذیرش:** تمام ۱۱ ویجت با داده واقعی رندر شوند؛ اگر قابلیتی (مثلاً `podcast` یا `flashcards`) در ادمین غیرفعال شود، ویجت متناظر خودکار پنهان شود.

### `T3.4` — ساخت `Widget Manager` در پنل مدیریت (پنل مدیریت)
- **هدف:** تکمیل سمت ادمین فاز ۳ به‌صورت هم‌زمان (قاعده #۸): مدیریت کامل تمام ۱۱ ویجت از تب جدید `/admin?tab=widgets`.
- **فایل‌های درگیر:** `frontend/components/AdminWidgetsPanel.tsx` (جدید)، `frontend/components/adminTabMetadata.ts`، `frontend/components/AdminSideNav.tsx`، `frontend/app/admin/page.tsx`، تست‌های `adminNav.test.tsx` و `AdminWidgetsPanel.test.tsx` (جدید).
- **تغییرات Frontend:** جدول/کارت مدیریت ویجت‌ها شامل کلید فعال/غیرفعال، قفل‌کردن (`is_pinned`)، ترتیب و ستون پیش‌فرض، محدودیت نقش (`allowed_roles`) و بسته (`allowed_plans`)، و دکمه پیش‌نمایش ساختار هر نقش.
- **تغییرات Backend:** مصرف APIهای `T3.1`.
- **تغییرات دیتابیس:** ندارد.
- **تست‌ها:** تست `adminNav.test.tsx`، تست `AdminWidgetsPanel.test.tsx` (تغییر وضعیت/ترتیب/نقش و خطاها) و تست یکپارچه انعکاس خاموش‌شدن ویجت در `GET /api/v1/dashboard/widgets`.
- **وابستگی‌ها:** `T3.1`–`T3.3`.
- **معیار پذیرش:** خاموش‌کردن یا تغییر ترتیب هر ویجت در `/admin?tab=widgets` بلافاصله در داشبورد دانش‌آموز اعمال و در `admin_action_logs` ثبت شود.

---

## نقشه پیگیری پیشرفت (زنده)

| فاز | تسک | عنوان کوتاه | پنل | وضعیت |
|---|---|---|---|---|
| ۰ | `T0.1` | رفع باگ `409` پیش‌نمایش `super_admin`/`moderator` | کاربر + مدیریت | **`VERIFIED`** (15 passed) |
| ۰ | `T0.2` | حذف شماره پیش‌فرض `09134303348` در `config.py` | امنیت / بک‌اند | **`VERIFIED`** (39 passed) |
| ۰ | `T0.3` | اصلاح `AdminGate` (`active` پویا + لینک `/admin/roles`) | مدیریت | **`VERIFIED`** (15 passed) |
| ۰ | `T0.4` | رفع `fetch` بی‌توکن در `AdminEducationIndex` | مدیریت | **`VERIFIED`** (3 passed, 0 lint warnings) |
| ۰ | `T0.5` | تکمیل `AdminCapabilitiesPanel` + `KNOWN_ROLES` + حذف متن فاز ۳ | مدیریت + بک‌اند | **`VERIFIED`** (BE 39 + FE 3 passed) |
| ۰ | `T0.6` | اتصال دکمه واقعی `revoke-legacy-sessions` به UI | مدیریت | **`VERIFIED`** (BE 2 + FE 1 passed) |
| ۰ | `T0.7` | پایداری SSE `cursor` + شفاف‌سازی صفحه تنظیمات اعلان‌ها | کاربر | **`VERIFIED`** (3 passed) |
| ۰ | `T0.8` | هم‌ترازی `.env.example`, `docker-compose.yml` و مستندات | زیرساخت / مستند | **`VERIFIED`** (BE 766/15 skip · FE 285 · build 41/41) |
| ۱ | `T1.1` | RBAC پویا (`roles`, `permissions`, `role_permissions` + ماتریس `/admin/roles`) | مدیریت + بک‌اند | **`VERIFIED`** (BE 3 + FE 2 passed) |
| ۱ | `T1.2` | رفع قفل `guardian` + `/api/v1/parent/me` + `/api/v1/account/me` + `/parent` | کاربر + مدیریت | **`VERIFIED`** (FE 4 + BE full suite passed) |
| ۱ | `T1.3` | شکستن `admin.py` (`4,260L` ← `405L` + ۸ زیرماژول) | بک‌اند / مدیریت | **`VERIFIED`** (OpenAPI diff `+0/-0` · 773 passed) |
| ۱ | `T1.4` | شکستن `admin/page.tsx` (`728L`) و `StudentApp.tsx` (`547L`) + رفع کامل lint | کاربر + مدیریت | **`VERIFIED`** (eslint 0/0 · tsc 0 · 290 tests · build 42/42) |
| ۱ | `T1.5` | اسکریپت `check_orphan_refs.py` + مایگریشن `e6f7a8b9c0d1` (۴ FK با `SET NULL`) | دیتابیس / بک‌اند | **`VERIFIED`** (BE 3 + migration chain passed) |
| ۲ | `T2.1` | لندینگ عمومی `/` (متصل به `GET /api/v1/plans`) + انتقال پنل کاربری به `/app/*` + ۱۴ ریدایرکت قدیمی + اصلاح `callback_url` پرداخت | کاربر + بک‌اند | **`VERIFIED`** (BE `callback_url` + 783 passed · FE 48/294 · build 43/43) |
| ۲ | `T2.2` | لایه انتزاعی `StorageBackend` (`Local` + `S3` SigV4 بدون وابستگی جدید) + مایگریشن `f7a8b9c0d1e2` + اسکریپت `migrate_storage_to_s3.py` + API و کارت ادمین | کاربر + مدیریت + زیرساخت | **`VERIFIED`** (BE mock-S3/migrator/alembic + FE card passed) |
| ۲ | `T2.3` | اسکنر `ClamAV` (`zPING`/`zINSTREAM` با سیاست‌های `off`/`warn`/`strict`) در ۶ مسیر آپلود + `production_warnings` + API و کارت تست زنده ادمین | امنیت + مدیریت + کاربر | **`VERIFIED`** (BE EICAR/timeout/admin + FE card passed) |
| ۳ | `T3.1` | رجیستری ویجت در دیتابیس (`widget_definitions`, `role_default_widget_configs`, `user_dashboard_layouts` — مایگریشن `a8b9c0d1e2f3`) + ۵ API (`dashboard/widgets`, `layout`, `layout/reset`, `admin/widgets`, `admin/widgets/{key}`) + تجمیع بدون N+1 | بک‌اند / دیتابیس | **`VERIFIED`** (5 passed, `<=24` SQL, OpenAPI `+5/-0` = 307) |
| ۳ | `T3.2` | ۶ ویجت هسته دانش‌آموز (`Identity`, `Continue`, `Today`, `MyBooks`, `MasterySummary`, `DueFlashcards`) + `WidgetFrame` + گرید ۳ ستونه RTL واکنش‌گرا | کاربر | **`VERIFIED`** (real DB data + honest empty/error states) |
| ۳ | `T3.3` | ۵ ویجت تکمیلی (`RecentExams`, `Mistakes`, `SavedNotebook`, `PlanQuota`, `SmartSuggestions` + استریک `learning_events` و پادکست) + شخصی‌سازی چیدمان (`is_pinned`، مخفی/بازگردانی، بازنشانی) + auto-hide با قابلیت‌ها | کاربر | **`VERIFIED`** (`DashboardWidgets` 4 + `StudentHomeDashboard` 8 passed) |
| ۳ | `T3.4` | `Widget Manager` در پنل مدیریت (`/admin?tab=widgets` — `AdminWidgetsPanel.tsx` + پیش‌نمایش نقش/پلن + ثبت ممیزی `admin_action_logs`) | مدیریت | **`VERIFIED`** (FE 50/300 · eslint 0/0 · tsc 0 · build 43/43 · BE 788/15 skip) |

| QA | `P2-QA` | گیت تأیید انسانی QA انتشار کتاب‌های درسی (حذف auto-publish، مایگریشن `b9c0d1e2f3a4`، `ingestion_review_decisions`، ۴ API ادمین، پرچم‌گذاری خودکار عناصر بصری/جدول/فرمول، صف QA و کنترل‌های `/admin?tab=books`) | کاربر (حفاظت RAG/کاتالوگ) + مدیریت | **`VERIFIED`** (BE 791/15 skip · OpenAPI `+4/-0` = 311 · FE 51/303 · eslint 0/0 · tsc 0 · build 43/43) |
| ۴ | `T4.1`–`T4.4` | ارتقای AI Gateway (Circuit Breaker + روتینگ `audio_podcast_script`/`tts` و کل ۱۹ کلید) + Agent Studio (۸ ایجنت Blueprint، ۳ جدول `c0d1e2f3a4b5`، ۱۲ ابزار، گاردهای گام/بودجه، Sandbox و Trace در `/admin?tab=agents`) | کاربر (`agents/available` + failover) + مدیریت | **`VERIFIED`** (`PHASE_4_REPORT.md` · BE 796/15 skip · OpenAPI `+10/-0` = 321 · FE 52/306 · eslint 0/0 · tsc 0 · build 43/43) |
| ۵ | `T5.1`–`T5.3` | پایپ‌لاین چندرسانه‌ای پیشرفته: ایزوله‌سازی subprocess رمزگشایی PDF (`pdf_decode_worker.py`/`pdf_isolated.py`) + پارسرهای `DOCX`/`PPTX`/`XLSX`/`ZIP` (ضد XXE/zip-bomb/traversal/symlink) + ورود امن از URL (ضد SSRF و redirect) + استخراج ساخت‌یافته فرمول/جدول/نمودار با `bbox_json` (۳ جدول `f5a6b7c8d9e0`) + UI آپلود/بازبینی/BBox overlay (`T5.4` در `P2-QA` انجام شده) | مدیریت + حفاظت QA کاربر | **`VERIFIED`** (`PHASE_5_REPORT.md` · BE 802/15 skip · OpenAPI `+4/-0` = 325 · FE 53/310 · eslint 0/0 · tsc 0 · build 43/43) |

> **تصمیمات سیاستی مصوب کاربر (۲۰۲۶-۱۲-۰۶):**
> 1. **مسیریابی:** لندینگ عمومی در `/` + پنل کاربری در `/app/*` (**اجرا شد در `T2.1`**).
> 2. **انتشار کتاب درسی:** **گیت تأیید انسانی (QA)** جایگزین auto-publish (**اجرا و `VERIFIED` شد — مایگریشن `b9c0d1e2f3a4`**).
> 3. **انتخاب رشته پایه‌های ۱۰ تا ۱۲:** **خوداظهاری / سلف‌سرویس دانش‌آموز** *(ثبت شد)*.
> 4. **پاک‌سازی مخزن:** حذف `frontend/pnpm-lock.yaml` و پوشه `google_drive/` (**انجام شد**).
