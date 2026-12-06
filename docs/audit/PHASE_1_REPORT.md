# گزارش پایان فاز ۱ — بنیاد معماری، RBAC پویا، پایه نقش ولی و یکپارچگی دیتابیس (`PHASE_1_REPORT.md`)

**تاریخ تکمیل:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**شاخه:** `arena/40e89e32-test01` (پایه: `832ad240164b8676ba9d5529aefef2f7270fe0f8`)  
**محدوده:** تسک‌های `T1.1` تا `T1.5` از `docs/audit/PHASE_0_TO_3_EXECUTION_PLAN.md` (بدون commit/push، بدون دستکاری دیتابیس زنده Supabase، بدون دکمه/ویجت نمایشی).

---

## ۱. خلاصه تغییرات انجام‌شده به تفکیک تسک

| تسک | پنل / حوزه | فایل‌های جدید / تغییریافته | خلاصه تغییر واقعی | نتیجه تست و وضعیت |
|---|---|---|---|---|
| **`T1.1`** | مدیریت + بک‌اند + DB (RBAC پویا) | جدید: `backend/app/models/rbac.py` (65L)، `backend/alembic/versions/d5e6f7a8b9c0_phase1_dynamic_rbac.py` (57L)، `backend/app/services/rbac_matrix_service.py` (371L)، `backend/app/api/admin_roles.py` (69L)، `backend/tests/test_phase1_dynamic_rbac.py`، `frontend/components/AdminRbacMatrixSection.tsx` (355L)، `frontend/tests/AdminRbacMatrix.test.tsx`<br>ویرایش: `backend/app/models/__init__.py`، `backend/app/db/seed.py`، `backend/app/api/rbac_deps.py`، `backend/app/main.py`، `frontend/components/AdminRolesQuotasPanel.tsx` | ایجاد ۳ جدول نرمال `roles`، `permissions` و `role_permissions` با seed شش نقش (`student`, `guardian`, `teacher`, `moderator`, `admin`, `super_admin`) و ۱۶ مجوز و کش درون‌حافظه‌ای با TTL ۳۰ ثانیه (با fallback ایمن). افزودن ۲ endpoint جدید: `GET /api/v1/admin/roles/matrix` و `PUT /api/v1/admin/roles/{role_code}/permissions` (با ثبت لاگ ممیزی `admin_action_logs` و قفل محافظتی `super_admin`). پیاده‌سازی ماتریس واقعی و قابل‌ویرایش در `/admin/roles`. | BE: `test_phase1_dynamic_rbac.py` (**3 passed**)<br>FE: `AdminRbacMatrix.test.tsx` (**2 passed**)<br>**`VERIFIED`** |
| **`T1.2`** | کاربری (`/parent`) + مدیریت (رفع قفل `guardian`) | جدید: `backend/app/api/parent.py` (55L)، `backend/tests/test_phase1_guardian.py`، `frontend/app/parent/page.tsx` (344L)، `frontend/tests/ParentPortal.test.tsx`<br>ویرایش: `backend/app/api/dependencies.py`، `backend/app/api/account.py`، `backend/app/api/auth.py`، `backend/app/services/permissions.py`، `backend/app/api/admin_users.py`، `backend/app/main.py`، `frontend/components/AppProvider.tsx`، `frontend/components/AdminRolesQuotasPanel.tsx`، `frontend/tests/AdminRolesQuotasPanel.test.tsx` | تعریف `KNOWN_USER_ROLES`، `require_authenticated_user` و `require_guardian`. افزودن ۲ endpoint جدید: `GET /api/v1/parent/me` (مخصوص `guardian`/پرسنل مجاز) و `GET /api/v1/account/me`. باز کردن مسیرهای خودخدمتی حساب در `account.py` (`/profile*`, `/preferences*`, `/sessions*`) و `auth.py` (`/password/change`, `PUT /me`) برای `guardian` در حالی که مسیرهای اختصاصی دانش‌آموز، `/account/storage*`، `/account/search` و `/admin/*` همچنان `403` برمی‌گردانند. افزودن `"guardian"` به `ASSIGNABLE_ROLES` با برچسب فارسی «ولی» در پنل مدیریت، ساخت صفحه واقعی `/parent` (بدون هیچ ویجت نمایشی یا جدول `parent_student_links` پیش از موعد) و هدایت خودکار نقش `guardian` پس از ورود در `AppProvider.tsx`. | BE: `test_phase1_guardian.py` + مرتبط (**passed در suite کامل**)<br>FE: `ParentPortal.test.tsx` (**3 passed**) + `AdminRolesQuotasPanel.test.tsx` (**1 passed**)<br>**`VERIFIED`** |
| **`T1.3`** | بک‌اند (ماژولارسازی `admin.py`) | ویرایش: `backend/app/api/admin.py` (**4,260L ← 405L**، کاهش **۹۰٫۵٪**)، `backend/tests/test_user_auth_admin.py`<br>جدید (۸ روتر دامنه‌ای با گارد مستقیم `Depends(_admin.require_admin)`): `admin_curriculum_import.py` (699L)، `admin_books.py` (723L)، `admin_book_ops.py` (304L)، `admin_billing.py` (481L)، `admin_overview.py` (444L)، `admin_security.py` (529L)، `admin_providers.py` (691L)، `admin_feedback.py` (166L) | شکستن `admin.py` تک‌پارچه به ۸ زیرماژول دامنه‌ای (همه زیر **۷۲۵ خط**، بسیار پایین‌تر از سقف ۹۰۰ خط). حفظ ارجاعات late-bound (`_admin.<sym>`) برای سازگاری ۱۰۰٪ با `monkeypatch`های تست‌ها و صادرات `require_admin`/helperها. **۰ تغییر در مسیرهای OpenAPI** (`299` عملیات دقیقاً برابر snapshot پیش از `T1.3`). | OpenAPI diff: **+0 / -0**<br>کل `pytest`: **773 passed**<br>**`VERIFIED`** |
| **`T1.4`** | فرانت‌اند (ماژولارسازی Admin و Student) | ویرایش: `frontend/app/admin/page.tsx` (**3,555L ← 728L**، کاهش **۷۹٫۵٪**)، `frontend/components/StudentApp.tsx` (**3,336L ← 547L**، کاهش **۸۳٫۶٪**)، `frontend/tests/Phase09AUi.test.tsx`، `frontend/tests/selectedBookChat.test.ts`<br>جدید (۹ فایل در `frontend/components/admin/`): `adminTypes.ts` (213L)، `AdminLoginScreen.tsx` (118L)، `AdminPlansTab.tsx` (366L)، `AdminUsersUsageTab.tsx` (772L)، `useAdminBooksState.ts` (936L)، `AdminBookUploadCard.tsx` (250L)، `AdminBookStatusCard.tsx` (358L)، `AdminBookReviewSection.tsx` (360L)، `AdminBooksWorkspace.tsx` (43L)<br>جدید (۱۳ فایل در `frontend/components/student/`): `studentHelpers.ts` (42L)، `useStudentChatTurns.ts` (558L)، `useStudentFeedbackAudio.ts` (199L)، `useStudentHandoffs.ts` (184L)، `useStudentVoiceRecorder.ts` (161L)، `useStudentWorkspaceData.ts` (876L)، `StudentComposer.tsx` (417L)، `StudentCurriculumStrip.tsx` (203L)، `StudentMessageList.tsx` (428L)، `StudentModals.tsx` (466L)، `StudentSidebar.tsx` (209L)، `StudentTopbar.tsx` (290L)، `StudentWelcomeState.tsx` (103L) | تفکیک کامل دو فایل تک‌پارچه بزرگ فرانت‌اند به کامپوننت‌های خوانا و هوک‌های سفارشی، با حفظ ۱۰۰٪ قراردادهای URL (`?tab=`) و رفتارهای موجود. دو تست ایستای `readFileSync` (`Phase09AUi.test.tsx` و `selectedBookChat.test.ts`) به ماژول‌های جدید متصل شدند (در `selectedBookChat.test.ts` هر چهار ماژول مرتبط یکجا بررسی می‌شوند). علاوه بر این، تمام ۵ خطای `react-hooks/set-state-in-effect` و ۱۳ هشدار `react-hooks/exhaustive-deps` در کل فرانت‌اند رفع شدند تا `eslint .` با **۰ خطا و ۰ هشدار** بدون override عبور کند. | `eslint .`: **0 err / 0 warn**<br>`tsc --noEmit`: **0 err**<br>`vitest`: **46/46 files (290/290 tests)**<br>`next build`: **42/42 routes**<br>**`VERIFIED`** |
| **`T1.5`** | دیتابیس + بک‌اند (اسکریپت یتیم‌یاب و FKهای ایمن) | جدید: `backend/scripts/check_orphan_refs.py` (191L)، `backend/alembic/versions/e6f7a8b9c0d1_phase1_soft_ref_fks.py` (124L)، `backend/tests/test_phase1_soft_ref_fks.py`<br>ویرایش: `backend/app/models/{auth,chat,exam,governance}.py` | ساخت ابزار CLI/قابل‌ایمپورت `check_orphan_refs.py` (`--database-url`, `--fix-nullable`, `--json`، کد خروج `0` پاک / `2` دارای یتیم) برای ممیزی ۶ ارجاع نرم. افزودن ۴ کلید خارجی نام‌گذاری‌شده با **`ON DELETE SET NULL`** (بدون حذف تاریخچه هنگام حذف کاربر/پلن) و ایندکس `ix_users_plan_id`:<br>• `users.plan_id → plans.id` (`fk_users_plan_id_plans`) + backfill خودکار از `plans.code`<br>• `chat_sessions.user_id → users.id` (`fk_chat_sessions_user_id_users`)<br>• `exam_sessions.user_id → users.id` (`fk_exam_sessions_user_id_users`)<br>• `ai_audit_logs.user_id → users.id` (`fk_ai_audit_logs_user_id_users`)<br>**نکته فنی شفاف:** روی `users.plan_code` عمداً FK گذاشته نشد زیرا مقدار مجازی پیش‌فرض `"trial"` (هدیه ثبت‌نام) ردیف متناظر در جدول `plans` ندارد؛ و `learning_events.user_id` به‌عنوان دفترکل `NOT NULL` append-only فقط توسط `check_orphan_refs.py` گزارش می‌شود. | `test_phase1_soft_ref_fks.py`: **3 passed**<br>تست‌های زنجیره up/down/up و تک‌سرشاخه Alembic: **passed**<br>**`VERIFIED`** |

---

## ۲. نتایج اجرای کامل تست‌ها و بررسی‌های کیفیت (اجراشده در ۲۰۲۶-۱۲-۰۶)

| بررسی | دستور اجراشده | نتیجه دقیق | وضعیت |
|---|---|---|---|
| **`py_compile` / `compileall` بک‌اند** | `.venv/bin/python -m compileall -q app scripts alembic/versions` | **exit 0 (0 خطا)** | **`VERIFIED`** |
| **بررسی OpenAPI (تعداد و diff)** | `app.openapi()["paths"]` | **`299` عملیات** (`+4 / -0` نسبت به پیش از فاز ۱ [`295`]؛ **`+0 / -0`** نسبت به پیش از `T1.3` [`299`]) | **`VERIFIED`** |
| **تک‌سرشاخه بودن Alembic** | `alembic heads` | **`e6f7a8b9c0d1 (head)`** (`37` مایگریشن کل، +۲ نسبت به فاز ۰) | **`VERIFIED`** |
| **تست کامل بک‌اند (`pytest`)** | `.venv/bin/pytest -q --tb=short` | **`773 passed, 15 skipped, 0 failed`** (`348.92s` — `+7` تست جدید نسبت به فاز ۰ [`766`]) | **`VERIFIED`** *(SQLite/unit)* · ۱۵ تست خارجی **`SKIPPED/BLOCKED`** |
| **لینت کامل فرانت‌اند (`eslint`)** | `npm run lint` (`eslint .`) | **exit 0 — `0 errors, 0 warnings`** (بدون هیچ override قانونی) | **`VERIFIED`** |
| **بررسی تایپ فرانت‌اند (`tsc`)** | `npx tsc --noEmit` | **exit 0 — `0 errors`** | **`VERIFIED`** |
| **تست کامل فرانت‌اند (`vitest`)** | `npm test` (`vitest run`) | **`46/46` فایل · `290/290` تست passed, `0 failed`** (`69.31s` — `+2` فایل / `+5` تست نسبت به فاز ۰ [`44/285`]) | **`VERIFIED`** |
| **بیلد تولیدی فرانت‌اند** | `npm run build` (`next build` Turbopack) | **exit 0 — `42/42` صفحه استاتیک/مسیر (شامل `/parent`)** | **`VERIFIED`** |

### ۴ مسیر جدید اضافه‌شده به OpenAPI (صرفاً افزایشی، بدون حذف یا شکست قرارداد)
1. `GET /api/v1/admin/roles/matrix` (`T1.1`)
2. `PUT /api/v1/admin/roles/{role_code}/permissions` (`T1.1`)
3. `GET /api/v1/parent/me` (`T1.2`)
4. `GET /api/v1/account/me` (`T1.2`)

### ۱۵ تست `SKIPPED/BLOCKED` بک‌اند (بدون تغییر نسبت به فاز ۰)
این ۱۵ تست به‌دلیل نبود daemonهای `postgresql` و `redis-server` در sandbox و نبود بسته gitignored فیزیک ۳ به‌صورت شرطی رد (`skip`) شدند (`test_local_bge_and_staging.py`, `test_phase07_postgres_concurrency.py`, `test_phase08_postgres_concurrency.py`, `test_phase4_postgres_smoke.py`, `test_podcast_quota_gate.py`, `test_phase08a1_admin_reauth.py`). هیچ تستی fail یا غیرفعال نشده است.

---

## ۳. کاهش اندازه فایل‌های تک‌پارچه (Monoliths)

| فایل ریشه | قبل از فاز ۱ | بعد از فاز ۱ | درصد کاهش | تعداد ماژول استخراج‌شده |
|---|---:|---:|---:|---:|
| `backend/app/api/admin.py` | `4,260` خط | **`405` خط** | **-۹۰٫۵٪** | ۸ زیرماژول (`166` تا `723` خط) |
| `frontend/app/admin/page.tsx` | `3,555` خط | **`728` خط** | **-۷۹٫۵٪** | ۹ فایل در `components/admin/` |
| `frontend/components/StudentApp.tsx` | `3,336` خط | **`547` خط** | **-۸۳٫۶٪** | ۱۳ فایل در `components/student/` |

---

## ۴. شناسه‌های ممیزی بسته‌شده یا ارتقایافته در فاز ۱

- **`SEC-02` ← RESOLVED (فاز ۱ — `T1.2`):** قفل مطلق `403` نقش `guardian` برداشته شد؛ مسیرهای خودخدمتی حساب، `GET /api/v1/parent/me` و صفحه اختصاصی `/parent` فعال و تست شدند و مسیرهای اختصاصی دانش‌آموز/ادمین همچنان `403` باقی ماندند.
- **`ARC-01` ← PARTIALLY RESOLVED (فاز ۱ — `T1.3` و `T1.4`):** هر سه monolith هدف (`admin.py`، `admin/page.tsx`، `StudentApp.tsx`) به زیر ۷۳۰ خط کاهش یافتند. *(فایل‌های `FlashcardsWorkspace.tsx` [`2,165L`]، `useAdminBooksState.ts` [`936L`] و `useStudentWorkspaceData.ts` [`876L`] در صورت نیاز در فازهای بعدی قابل ریزکردن بیشتر هستند.)*
- **`DB-01` ← RESOLVED FOR NULLABLE SOFT REFS (فاز ۱ — `T1.5`):** ۴ FK نام‌گذاری‌شده با `ON DELETE SET NULL` و ایندکس `ix_users_plan_id` اضافه شدند و `check_orphan_refs.py` برای ممیزی ۶ ارجاع (شامل `users.plan_code` و `learning_events.user_id` append-only) آماده شد. *(جدول `quiz_validation_logs.user_id` در `phase5.py` در صورت نیاز در فاز AI Governance بررسی خواهد شد.)*

---

## ۵. نکات و تصمیم‌های باز پیش از ورود به فاز ۲ (`T2.1`–`T2.3`)

1. **مسیر پنل کاربری (`T2.1`):** آیا پنل کاربری به `/app/*` منتقل شود و صفحه `/` به لندینگ عمومی اختصاص یابد، یا پنل کاربری فعلاً در `/` بماند؟ *(تعیین‌کننده مستقیم برای شروع `T2.1`!)*
2. **انتشار کتب درسی:** انتشار خودکار پس از پردازش (`auto-publish`) حفظ شود یا گیت تأیید انسانی (QA) فعال گردد؟
3. **انتخاب رشته پایه‌های ۱۰ تا ۱۲:** خودخدمتی دانش‌آموز بماند یا نیازمند تأیید ادمین/ولی باشد؟
4. **پاک‌سازی مخزن:** آیا `frontend/pnpm-lock.yaml` (تکراری کنار `package-lock.json`) و پوشه untracked `google_drive/` حفظ شوند یا حذف گردند؟
5. **یادداشت محیطی فاز ۲:** `T2.2` (آداپتور `S3/MinIO`) و `T2.3` (اسکنر `ClamAV` + ایزوله‌سازی رمزگشایی PDF) در sandbox بدون daemonهای MinIO/ClamAV با تست‌های واحد/mock و fallback امن پیاده‌سازی و مستند خواهند شد.
