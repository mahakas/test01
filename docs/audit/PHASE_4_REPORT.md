# گزارش اجرای فاز ۴ — ارتقای AI Gateway (Circuit Breaker + روتینگ پادکست) و Agent Studio (`PHASE_4_REPORT.md`)

- **تاریخ:** ۲۰۲۶-۱۲-۰۶
- **شاخه:** `arena/40e89e32-test01` (PR #16 → `main`)
- **وضعیت کل فاز ۴ (`T4.1`–`T4.4`):** **`VERIFIED`** (واحد/یکپارچه SQLite، ۰ وابستگی جدید، ۰ تغییر روی دیتابیس زندهٔ Supabase)

---

## ۱. دامنه و تسک‌های انجام‌شده

| شناسه | شرح تسک | وضعیت | فایل‌های کلیدی |
|---|---|---|---|
| **`T4.1`** | **Circuit Breaker در AI Gateway** (`closed` / `open` / `half_open` روی Redis با fallback خودکار حافظهٔ فرآیند، آستانه خطا، cooldown، failover سریع `< 200ms` در هر دو مسیر تکمیل و streaming، و API مشاهده/بازنشانی دستی با ممیزی) | **`VERIFIED`** | `backend/app/services/circuit_breaker.py`، `backend/app/services/ai_gateway.py`، `backend/app/core/config.py`، `.env.example`، `backend/app/api/admin_providers.py` |
| **`T4.2`** | **تکمیل روتینگ پادکست و قابلیت‌ها** — افزودن `audio_podcast_script` و `audio_podcast_tts` به `ROUTABLE_FEATURE_KEYS` و کل ۱۹ کلید قابل مسیریابی با برچسب فارسی به `GET /api/v1/admin/routes` + نمایش Circuit Breaker و دکمهٔ «بازنشانی مدار» در `AdminProvidersPanel.tsx` | **`VERIFIED`** | `backend/app/services/ai_provider_service.py`، `backend/app/api/admin_providers.py`، `frontend/components/AdminProvidersPanel.tsx` |
| **`T4.3`** | **مدل‌ها، مایگریشن و Runtime برای Agent Studio (۸ ایجنت Blueprint)** — ایجاد جداول `agent_definitions`، `agent_tool_bindings` و `agent_execution_traces` (مایگریشن رفت‌وبرگشتی `c0d1e2f3a4b5`)، کاتالوگ ۱۲ ابزار واقعی سامانه، seed idempotent برای ۸ ایجنت هسته، مسیریاب `supervisor_router`، گاردهای سخت نقش/ابزار/`max_calls_per_turn`/`max_steps`/`max_tokens_budget`، Sandbox (`dry_run` و `live` از طریق `ai_gateway`) و API نقش‌محور سمت کاربر | **`VERIFIED`** | `backend/app/models/agents.py`، `backend/app/models/__init__.py`، `backend/alembic/versions/c0d1e2f3a4b5_phase4_agent_studio.py`، `backend/app/services/agent_runtime.py`، `backend/app/api/admin_agents.py`، `backend/app/main.py` |
| **`T4.4`** | **رابط Agent Studio در پنل مدیریت (`/admin?tab=agents`)** — انتخاب و مدیریت ۸ ایجنت هسته + ساخت/حذف دو‌مرحله‌ای ایجنت سفارشی، ویرایش پرامپت و افزایش خودکار نسخه، مدیریت اتصال ابزارها، اجرای Sandbox (`dry_run` / `live`) و نمایش زندهٔ تاریخچهٔ Trace با فیلتر وضعیت | **`VERIFIED`** | `frontend/components/AdminAgentStudioPanel.tsx`، `frontend/components/AdminSideNav.tsx`، `frontend/components/adminTabMetadata.ts`، `frontend/app/admin/page.tsx` |

---

## ۲. هشت ایجنت پایهٔ Blueprint (seed idempotent)

1. **`supervisor_router`** — سرپرست و مسیریاب هوشمند (`intent_router`، `max_steps=3`، `max_tokens_budget=1200`)
2. **`socratic_tutor`** — معلم سقراطی (`chat` ← مهارت `tutor_core`، `max_steps=5`، `max_tokens_budget=4096`)
3. **`problem_solver`** — حل‌کنندهٔ گام‌به‌گام (`deep_solve` ← مهارت `deep_solve_core`، `max_steps=6`، `max_tokens_budget=6144`)
4. **`verifier`** — راستی‌آزمای پاسخ و استناد (`quiz_validator` ← مهارت `quiz_validator`، `max_steps=3`، `max_tokens_budget=3072`)
5. **`exam_designer`** — طراح آزمون استاندارد (`quiz` ← مهارت `quiz_generator`، `max_steps=5`، `max_tokens_budget=5120`)
6. **`mastery_coach`** — مربی تسلط و حافظه (`memory` ← مهارت `flashcard_generator`، `max_steps=4`، `max_tokens_budget=3584`)
7. **`study_planner`** — برنامه‌ریز درسی هوشمند (`chat` ← مهارت `living_book_core`، `max_steps=4`، `max_tokens_budget=3584`)
8. **`parent_advisor`** — مشاور والدین (`chat`، نقش‌های `guardian`/ادمین، `max_steps=3`، `max_tokens_budget=2560`، بدون دسترسی به متن خام چت فرزند)

*(ایجنت‌های پایه با `is_system=True` در برابر حذف محافظت شده‌اند (`409 Conflict`) و از طریق UI قابل ویرایش یا غیرفعال‌سازی هستند.)*

---

## ۳. تغییرات OpenAPI (+۱۰ عملیات جدید، ۰ عملیات حذف‌شده: `311` → `321`)

- **مدار محافظ AI Gateway (`require_admin`):**
  - `GET /api/v1/admin/providers/circuit-breakers`
  - `POST /api/v1/admin/providers/{provider_id}/circuit-breaker/reset` *(ثبت در `admin_action_logs`)*
  - *(به‌علاوه فیلد `circuit_breakers` در پاسخ `GET /api/v1/admin/providers` بدون ارسال درخواست اضافه در UI)*
- **Agent Studio (`require_admin`):**
  - `GET /api/v1/admin/agents`
  - `POST /api/v1/admin/agents`
  - `GET /api/v1/admin/agents/traces`
  - `GET /api/v1/admin/agents/{agent_key}`
  - `PUT /api/v1/admin/agents/{agent_key}`
  - `DELETE /api/v1/admin/agents/{agent_key}`
  - `POST /api/v1/admin/agents/{agent_key}/sandbox`
- **سمت کاربر (`require_authenticated_user` — بدون افشای `system_prompt`):**
  - `GET /api/v1/agents/available`

---

## ۴. تنظیمات محیطی جدید (`.env.example` / `Settings`)

- `AI_CIRCUIT_BREAKER_ENABLED=true`
- `AI_CIRCUIT_BREAKER_FAILURE_THRESHOLD=3`
- `AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS=60`
- `AI_CIRCUIT_BREAKER_HALF_OPEN_MAX_CALLS=1`

*(در صورت در دسترس بودن `REDIS_URL`، وضعیت مدار میان تمام replicaهای API/worker زیر کلید `darsyar:cb:provider:{id}` با TTL مشترک می‌شود؛ در غیر این صورت به‌طور شفاف روی حافظهٔ فرآیند کار می‌کند.)*

---

## ۵. نتایج راستی‌آزمایی واقعی

| بررسی | دستور | نتیجه |
|---|---|---|
| **Syntax & imports** | `.venv/bin/python -m compileall -q app scripts alembic/versions` | **`exit 0`** |
| **Schema & Alembic** | `alembic heads` · `Base.metadata.tables` | **`c0d1e2f3a4b5 (head)`** · **`41` مایگریشن** · **`80` جدول ORM** (`up → down → up` سبز) |
| **OpenAPI contract** | `diff /tmp/darsyar_routes_before_p4.txt /tmp/darsyar_routes_after_p4.txt` | **`311 → 321` (`+10 / -0`)** |
| **Admin security invariant** | `pytest -k test_every_admin_operation_carries_require_admin` | **`1 passed, 810 deselected`** |
| **تست اختصاصی فاز ۴ (BE)** | `pytest tests/test_phase4_ai_gateway_agents.py` | **`5 passed, 1 warning, 0 failed`** (`8.49s`) |
| **کل Backend suite** | `.venv/bin/pytest -q --tb=short` | **`796 passed, 15 skipped, 9 warnings, 0 failed`** (`381.72s`) |
| **Frontend lint** | `npm run lint` (`eslint .`) | **`0 errors, 0 warnings`** |
| **Frontend TypeScript** | `npx tsc --noEmit` | **`0 errors`** |
| **Frontend tests** | `vitest run` (`51` فایل + بازاجرای `tests/AdminAgentStudioPanel.test.tsx`) | **`52/52` فایل · `306/306` تست passed · `0 failed`** *(شامل `AdminProvidersPanel` `4/4` و `AdminAgentStudioPanel` `2/2`)* |
| **Frontend production build** | `npm run build` (`next build`) | **`Compiled successfully` · `43/43` صفحه** |

---

## ۶. موارد مستثنی / گام بعدی
- تست اتصال زنده به **Redis** در سندباکس ممکن نبود (`redis-server` نصب نیست؛ fallback حافظهٔ فرآیند و کل ماشین حالت `closed → open → half_open → closed` با ساعت کنترل‌شده تست شد).
- **گام بعدی نقشهٔ راه (`IMPLEMENTATION_ROADMAP.md`):** **فاز ۵ — خط لولهٔ پیشرفتهٔ اینجست چندرسانه‌ای** (`T5.1` ایزوله‌سازی پروسه PDF با محدودیت RAM/CPU/Timeout، `T5.2` پشتیبانی `.docx`/`.pptx`/`.xlsx`/ZIP/URL با محافظ zip-bomb و SSRF، و `T5.3` استخراج ساخت‌یافته `extracted_formulas`/`extracted_tables`/`extracted_charts` + `bbox`؛ توجه: `T5.4` صف QA انسانی همین حالا با مایگریشن `b9c0d1e2f3a4` کامل و `VERIFIED` شده است!).
