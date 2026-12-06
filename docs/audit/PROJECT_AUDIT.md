# ممیزی کلی پروژه درسیار (`PROJECT_AUDIT.md`)

**تاریخ ممیزی:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**مخزن:** `mahakas/test01` (`/home/user/test01`)  
**شاخه فعال:** `arena/40e89e32-test01` (منشعب از `main` در کمیت `832ad240164b8676ba9d5529aefef2f7270fe0f8` — کلون کم‌عمق / shallow)  
**وضعیت این مرحله:** ممیزی صرفاً خواندنی (Read-Only Audit)؛ هیچ فایل کُد اصلی تغییر داده نشده، هیچ مایگریشنی ساخته یا اجرا نشده و هیچ وابستگی جدیدی نصب نشده است.  
**اسناد مرجع بررسی‌شده:** ۶ فایل دریافت‌شده از پوشه `projeckt` در Google Drive (متناظر با `projeckt.zip` در Filebin):
- `google_drive/darsyar_research_blueprint_v1.zip` ← استخراج‌شده در `/tmp/blueprint_extracted/Darsyar_Master_Blueprint_FA.md` (۳۳۷ خط، ۲۸٬۶۶۹ بایت — نسخه `v1.0`)
- `google_drive/chat.md` (۱٬۳۲۹ خط، ۶۱٬۶۴۴ بایت — گفتگوی معماری، پژوهش متن‌باز، دستورالعمل ممیزی ۹گانه، پرامپت فاز ۲ و چک‌لیست ۸گانه)
- `google_drive/New Text Document.txt` (۸۵۹ خط، ۴۲٬۷۹۳ بایت — بررسی تفاضلی با پایتون تأیید کرد **۰ خط غیرخالیِ منحصربه‌فرد** نسبت به `chat.md` دارد؛ زیرمجموعه تکراری با CRLF)
- `google_drive/dashboard.png` (۲۸۰٬۴۵۲ بایت — مرجع بصری داشبورد دانش‌آموز: چیدمان ۳ستونه شبیه Mindjoy)
- `google_drive/teacher-ai.png` (۱۰۴٬۴۸۰ بایت — مرجع بصری صفحه معلم AI: نمای دوتکه شبیه Math with Mila)
- `google_drive/panel-admin.png` (۱۴۱٬۴۵۶ بایت — مرجع بصری پنل ادمین: داشبورد ERP شبیه EduNova AI)

---

## ۱. خلاصه اجرایی و ابعاد واقعی مخزن

**درسیار** یک پلتفرم معلم خصوصی هوش مصنوعی برای نظام آموزشی ایران است که از یک بک‌اند **FastAPI (Python async)** و یک فرانت‌اند **Next.js App Router (TypeScript / React 19 / Tailwind CSS v4)** تشکیل شده است. مخزن کنونی بسیار فراتر از یک نمونه اولیه (MVP) است و در ۱۰ فاز پیشین توسعه یافته، اما در مقایسه با **سند مرجع جامع (`Darsyar_Master_Blueprint_FA.md` v1.0)** در چند محور راهبردی (پنل معلم، پنل والد و مدرسه والدین، دفترکل مالی AI Credit، کیف‌پول پیامک، رجیستری داینامیک ۱۱ ویجت داشبورد، Answer Verification چندمرحله‌ای، الگوریتم‌های FSRS/BKT و کاتالوگ کامل کتاب‌های فنی‌وحرفه‌ای/کاردانش) شکاف جدی دارد.

| شاخص | مقدار دقیق در مخزن | مسیر / توضیح |
|---|---|---|
| کل حجم کد و مستندات | ~۱۳۱٬۰۰۰+ خط (LOC) | بدون `node_modules` و `.venv` |
| فایل‌های اپلیکیشن بک‌اند | ۱۳۴ فایل `.py` (۴۴٬۶۹۸ LOC) | `backend/app/` |
| روترهای HTTP بک‌اند | ۲۴ ماژول روتر + ۲ فایل dependency | `backend/app/api/` |
| کل Endpointهای HTTP | **۲۹۶** (۲۹۴ در روترها + ۲ در `main.py`) | پیشوند اصلی `/api/v1/...` |
| سرویس‌های بک‌اند | ۷۰ ماژول سرویس | `backend/app/services/` |
| مدل‌ها و جداول ORM | ۱۴ فایل مدل / **۷۰ جدول** | `backend/app/models/` |
| مایگریشن‌های Alembic | **۳۵ فایل** (تک‌سرشاخه: `c4d5e6f7a8b9`) | `backend/alembic/versions/` |
| اسکریپت‌ها و Workerهای بک‌اند | ۲۱ فایل `.py` (۳٬۸۱۹ LOC) | `backend/scripts/` |
| تست‌های بک‌اند | ۶۸ فایل `test_*.py` (**۷۳۹** `def test_*`، ۲۷٬۵۷۲ LOC) | `backend/tests/` |
| صفحات فرانت‌اند | **۴۱** `page.tsx` + **۲** `layout.tsx` (۸٬۳۰۱ LOC) | `frontend/app/` |
| کامپوننت‌های فرانت‌اند | ۷۰ فایل `.ts/.tsx` (۲۷٬۰۵۲ LOC) | `frontend/components/` |
| کتابخانه‌های کمکی فرانت‌اند | ۲۷ فایل `.ts/.tsx` (۴٬۱۵۱ LOC) | `frontend/lib/` |
| استایل‌های CSS | ۴ فایل (۶٬۰۲۲ LOC، **۶۳** قاعده `@media`) | `frontend/app/*.css` |
| الگوهای مسیر API در فرانت‌اند | ۲۴۲ الگوی یکتای `/api/v1/...` | `frontend/{app,components,lib}/` |
| تست‌های فرانت‌اند | ۳۹ فایل `*.test.ts*` (**۲۶۸** `it`/`test`، ۶٬۶۸۴ LOC) | `frontend/tests/` |
| مستندات پیشین | ۶۶ فایل `.md` (۹٬۰۱۵ LOC) | `docs/` (پیش از ایجاد `docs/audit/`) |

---

## ۲. ساختار پوشه‌ها و فایل‌های کلیدی ریشه

```text
/home/user/test01/
├── .github/workflows/ci.yml        # پایپ‌لاین CI (Backend PG16+pgvector + Frontend lint/test/build)
├── .kilocode/rules/architecture.md # قواعد معماری قدیمی (منسوخ — نیاز به به‌روزرسانی دارد)
├── .env.example                    # نمونه متغیرهای محیطی ریشه (دارای ناسازگاری EMBEDDING_DIMENSION=1536)
├── Dockerfile                      # تصویر واحد ساخت/اجرا
├── docker-compose.yml              # اجرای محلی: postgres:16-alpine (بدون pgvector!) + qdrant + redis + app
├── docker-compose.lab.yml          # چیدمان آزمایشگاهی
├── render-start.sh                 # اسکریپت راه‌اندازی روی Render
├── README.md                       # مستند انگلیسی/اصلی مخزن
├── راهنمای-کامل-راه‌اندازی.md        # راهنمای فارسی راه‌اندازی
├── scripts/                        # اسکریپت‌های کمکی ریشه
├── backend/
│   ├── app/
│   │   ├── main.py                 # نقطه ورود FastAPI، میدل‌ویرها، ثبت ۲۴ روتر، /health
│   │   ├── api/                    # ۲۴ روتر + dependencies.py + rbac_deps.py
│   │   ├── core/                   # ۱۱ ماژول (config, crypto, csrf, passwords, production_guard, runtime_config, ...)
│   │   ├── db/                     # ۷ ماژول (session, seed, catalog_seed, catalog_data*, ...)
│   │   ├── models/                 # ۱۴ فایل SQLAlchemy 2 async (۷۰ جدول)
│   │   └── services/               # ۷۰ سرویس دامنه و AI
│   ├── alembic/                    # ۳۵ مایگریشن + env.py
│   ├── scripts/                    # ۲۱ اسکریپت از جمله ingestion_worker.py و podcast_worker.py
│   ├── tests/                      # ۷۰ فایل (۶۸ فایل تست، ۷۳۹ تابع تست)
│   ├── requirements.txt / .lock    # وابستگی‌های اجرا (بدون .venv در sandbox)
│   └── requirements-dev.in / .lock # وابستگی‌های توسعه/تست
├── frontend/
│   ├── app/                        # ۴۱ صفحه (۲۱ کاربری + ۲۰ ادمین) + ۲ layout + ۴ فایل CSS
│   ├── components/                 # ۷۰ کامپوننت (شامل ۲۷ Admin*.tsx و ۱۹ فضای کاری دانش‌آموز)
│   ├── lib/                        # ۲۷ ماژول API client، auth، tutorStream، adminCatalog و...
│   ├── tests/                      # ۴۰ فایل (۳۹ فایل تست Vitest، ۲۶۸ تست)
│   ├── package.json                # Next ^16.4.6, React ^19.3.1, Tailwind ^4.3.5, TS ^5.9.3
│   ├── package-lock.json           # قفل npm (هم‌زمان با pnpm-lock.yaml — وجود دو lockfile!)
│   ├── pnpm-lock.yaml              # قفل pnpm
│   ├── next.config.ts              # تنظیمات Next.js و rewrite/proxy به بک‌اند
│   ├── vitest.config.ts / eslint.config.mjs / tsconfig.json
├── docs/                           # ۶۶ فایل مستند فازهای پیشین و ADRها
│   └── audit/                      # ۱۰ فایل ممیزی ایجادشده در این مرحله
└── google_drive/                   # [Untracked] ۶ فایل مرجع دانلودشده از Google Drive
```

---

## ۳. فناوری‌ها و نحوه اجرای پروژه

### بک‌اند (`backend/`)
- **پلتفرم:** Python 3.12 (در CI؛ در sandbox کنونی Python `3.11.2`)، FastAPI async، Uvicorn، SQLAlchemy 2 async، Alembic، Pydantic v2.
- **دیتابیس و کش:** PostgreSQL 16 (با پشتیبانی اختیاری `pgvector` برای ذخیره بردارها در PG/Supabase) و fallback به SQLite (`aiosqlite`) برای تست/توسعه محلی؛ Redis برای Rate Limiting و بازیابی جریان SSE (`chat_stream.py`).
- **جستجوی برداری:** Qdrant (`VECTOR_BACKEND=qdrant`) یا pgvector (`VECTOR_BACKEND=pgvector`)؛ پیش‌فرض امبدینگ محلی `BAAI/bge-m3` با بعد **1024**.
- **پردازش PDF و رسانه:** PyMuPDF (`pymupdf`) برای رندر ۲۰۰ DPI + Vision LLM؛ `ffmpeg` برای سرهم‌کردن بخش‌های صوتی پادکست.
- **اجرای استاندارد:**
  - API: `uvicorn app.main:app --host 0.0.0.0 --port 8000`
  - مایگریشن: `alembic upgrade head`
  - Worker پردازش کتاب: `python -m scripts.ingestion_worker` (`backend/scripts/ingestion_worker.py`)
  - Worker تولید پادکست: `python -m scripts.podcast_worker` (`backend/scripts/podcast_worker.py`)

### فرانت‌اند (`frontend/`)
- **پلتفرم:** Next.js `^16.4.6` (App Router)، React `^19.3.1`، TypeScript `^5.9.3`، Tailwind CSS `^4.3.5`، Lucide icons، Vitest برای تست واحد، ESLint برای لینت.
- **اجرای استاندارد:** `npm ci && npm run dev` (یا `npm run build && npm run start`).
- **نکته پیکربندی:** وجود هم‌زمان `package-lock.json` و `pnpm-lock.yaml` ریسک انحراف نسخه (lockfile drift) ایجاد می‌کند و باید به یک package manager استاندارد (ترجیحاً `npm` مطابق CI) یکدست شود.

---

## ۴. وضعیت Git، تاریخچه کمیت‌ها و تغییرات ذخیره‌نشده

- **شاخه فعلی:** `arena/40e89e32-test01`
- **کمیت پایه (`HEAD`):** `832ad240164b8676ba9d5529aefef2f7270fe0f8` (PR #15 در تاریخ `2026-12-03` — قابلیت `living book`).
- **فایل‌های tracked تغییریافته قبل از ممیزی:** هیچ (مخزن در شروع کاملاً تمیز بود؛ هیچ تغییر ذخیره‌نشده‌ای از کاربر وجود نداشت).
- **فایل‌های untracked ایجادشده طی این ممیزی:**
  1. `google_drive/` — ۶ فایل مرجع دانلودشده از Google Drive با تأیید صریح کاربر.
  2. `docs/audit/` — ۱۰ فایل گزارش ممیزی درخواستی دستور #۷.
  3. `__pycache__/*.pyc` (در `backend/app/`) — خروجی `py_compile` (در `.gitignore` قرار دارد و ردیابی نمی‌شود).
- **PRهای اخیر بررسی‌شده روی GitHub:** PR #11 تا PR #15 (مرج‌شده روی `main`)؛ بدون Issue یا Release باز.

---

## ۵. نتایج تست‌ها و بررسی‌های سلامت (دستور #۴)

### الف) بررسی‌های اجراشده به‌صورت محلی در این محیط
| بررسی | دستور / روش | نتیجه | جزئیات |
|---|---|---|---|
| سلامت نحوی کل کد بک‌اند | `python3 -m py_compile` روی تمام ۱۳۴ فایل `backend/app/**/*.py` | **VERIFIED (PASS)** | **۰ خطا** در هر ۱۳۴ فایل |
| پارس AST روترها، مدل‌ها و مایگریشن‌ها | اسکریپت پایتون خواندنی | **VERIFIED (PASS)** | ۲۹۶ endpoint، ۷۰ جدول ORM، ۳۵ مایگریشن، تک‌سرشاخه `c4d5e6f7a8b9` |
| بهداشت کد (TODO/FIXME/HACK) | اسکن regex کل `backend/app` و `frontend/{app,components,lib}` | **VERIFIED (PASS)** | **۰** مورد واقعی `TODO`/`FIXME`/`HACK` (تنها ۱ متن UI خوش‌خیم «به‌زودی» در `FlashcardsWorkspace.tsx:1524`) |
| نبود `localhost` سخت‌کد در فرانت‌اند | اسکن کل کد کلاینت فرانت‌اند | **VERIFIED (PASS)** | **۰** فراخوانی شبکه به `localhost`/`127.0.0.1` (تنها یک `placeholder` در `AdminIntegrationsPanel.tsx:952`) |

### ب) بررسی‌های مسدودشده در محیط محلی (`BLOCKED`)
به دلیل محدودیت محیط sandbox و دستور صریح کاربر مبنی بر **عدم نصب وابستگی بدون اطلاع و تأیید قبلی**:
- **`pytest` (بک‌اند):** `BLOCKED` — `backend/.venv` وجود ندارد و تنها `pip`/`setuptools`/`wheel` روی Python `3.11.2` نصب است (`No module named pytest`).
- **`vitest` / `eslint` / `next build` (فرانت‌اند):** `BLOCKED` — `frontend/node_modules` وجود ندارد (`npx --no-install vitest` متوقف می‌شود؛ Node `v22.22.3` / npm `10.9.8` نصب است و `pnpm` موجود نیست).
- **تست زنده API، Database، Auth، RBAC، RAG، AI Providers، صفحات کاربری و ادمین:** `BLOCKED` — سرویس‌های `postgres`، `redis-server`، `docker`، `sqlite3` و `ffmpeg` در sandbox نصب نیستند و سرور محلی بدون وابستگی‌ها بالا نمی‌آید.
- **نیازمندی برای اجرای محلی (نیازمند تأیید کاربر):** نصب `pip install -r backend/requirements-dev.lock`، `npm ci --prefix frontend` و در دسترس بودن PostgreSQL+pgvector (یا SQLite برای تست واحد) و Redis.

### پ) وضعیت آخرین اجرای CI روی GitHub Actions (کمیت `832ad24`)
> **توضیح شفافیت:** دریافت فایل zip لاگ خام از `results-receiver.actions.githubusercontent.com` به دلیل محدودیت egress محیط (`EOF`) ممکن نشد؛ وضعیت دقیق Jobها و Stepها از طریق `gh api repos/mahakas/test01/actions/runs/47182000224/jobs` دریافت شد.

- **شماره اجرا:** `47182000224` — نتیجه کلی: **`success`**
  1. **`Backend tests and migrations`** (۷ دقیقه و ۱۳ ثانیه) — همه گام‌ها `success` (شامل PG16+pgvector تازه، `alembic upgrade head`، `alembic check` و `pytest`).
  2. **`Frontend lint and build`** (۱ دقیقه و ۲۷ ثانیه) — همه گام‌ها `success` (شامل ESLint، تست‌های واحد Vitest و `next build`).
- **یادداشت تاریخی مستندات مخزن:** `docs/RELEASE_READINESS.md` (نسخه M7 روی کمیت پیشین `c2d3e4f5a6b7`) ۷۰۸ تست بک‌اند و ۱۸۹ تست فرانت‌اند را روی SQLite گزارش کرده بود؛ اکنون تعداد تست‌های شمارش‌شده در کد به **۷۳۹ تست بک‌اند** و **۲۶۸ تست فرانت‌اند** افزایش یافته است.

---

## ۶. تناقض‌های کلیدی بین سند مرجع (`Blueprint`) و مخزن فعلی

مطابق دستور #۱، هیچ‌کدام از دو طرف خودسرانه حذف نشده و همه تفاوت‌ها جهت تصمیم‌گیری محصولی گزارش می‌شوند:

| موضوع | سند مرجع (`Darsyar_Master_Blueprint_FA.md`) | مخزن فعلی (`mahakas/test01`) | نوع تفاوت / ریسک |
|---|---|---|---|
| **مسیر پنل کاربری** | زیر `/app/...` (جدا از سایت/لندینگ) | در ریشه `/` (`/`, `/flashcards`, `/mastery`, ...) بدون لندینگ جداگانه | معماری مسیرها (Routing) |
| **سیاست انتشار کتاب پس از اینجست** | QA و **تأیید انسانی اجباری** برای فرمول/جدول/نمودار/تصویر پیش از ورود به RAG رسمی (فاز ۵) | **Auto-publish** (`status=ready`) به‌محض داشتن صفحات `done`؛ فقط صفحات `needs_review`/`failed` از RAG حذف می‌شوند | تضاد سیاستی مهم (نیاز به تصمیم مالک محصول) |
| **انتخاب رشته متوسطه دوم (۱۰–۱۲)** | در برخی سناریوها مدیریت/تأیید و ثبت رسمی سابقه در کنار ساختار | **کاملاً خودخدمتی (Self-Service)** در `academic_profile_service.py` بدون تأیید ادمین | تفاوت سیاستی |
| **نام و ساختار بسته‌های اشتراک** | ۴ بسته: `Gift`, `Basic`, `Professional`, `Premium` | ۳ بسته: `normal`, `pro`, `vip` (+ دوره `trial` ۷روزه با ۱۵٬۰۰۰ توکن) | تفاوت تجاری و نام‌گذاری |
| **مدل مصرف AI** | دفترکل **AI Credit** جدا از هزینه واقعی Provider به دلار/تومان | کسر مستقیم از عدد قابل‌تغییر `users.tokens_remaining` + قیمت‌گذاری ثابت `$2.50/$10.00` در `ai_gateway.py:55` | شکاف مالی حیاتی |
| **الگوریتم تکرار فاصله‌دار** | **FSRS** | **SM-2** (`backend/app/services/sm2.py`) | تفاوت الگوریتمی |
| **الگوریتم تخمین تسلط (Mastery)** | **BKT** (Bayesian Knowledge Tracing) | میانگین وزن‌دار قاعده‌محور: آزمون `0.5` + فلش‌کارت `0.3` + حل `0.2` (`mastery_service.py`) | تفاوت الگوریتمی |
| **قابلیت‌های اضافی در مخزن** | در سند مرجع به‌طور دقیق ذکر نشده یا کمرنگ‌تر است | `living_book` (کتاب زنده)، `web_visualize` (نمودار SVG/Mermaid امن)، `deep_solve`، `podcast` با ۴ فرمت و خروجی `ffmpeg` | **مزیت مخزن فعلی — باید حفظ شود!** |
| **زیرساخت برداری محلی vs CI** | یکپارچه‌سازی pgvector / Qdrant | `docker-compose.yml` از `postgres:16-alpine` (بدون pgvector) + Qdrant استفاده می‌کند، ولی CI از `pgvector/pgvector:pg16` (بدون Qdrant) | انحراف محیط (Env Drift) |
| **بعد Embedding در `.env.example`** | هم‌راستا با مدل انتخابی | `.env.example` مقدار `EMBEDDING_DIMENSION=1536` دارد اما `config.py` روی `local_bge_m3` با **۱۰۲۴** قفل است | خطای مستندات/پیکربندی |
| **سند `REDESIGN_STATUS_MATRIX.md`** | مرجع وضعیت بازطراحی | مورخ `2026-11-23` ادعا می‌کند `grounding_guard` هرگز بلاک نمی‌کند، در حالی که کد فاز ۰۹ (`tutor_service.py:553-565`) دارای `validate_answer_citations_strict` با رد قطعی (`STRICT_REFUSAL_DETAIL`) است | مستند داخلی کهنه |
| **سند `.kilocode/rules/architecture.md`** | قواعد معماری مخزن | منسوخ و عقب‌تر از ساختار ۷۰جدولی و ۲۴روتری فعلی | مستند داخلی کهنه |
