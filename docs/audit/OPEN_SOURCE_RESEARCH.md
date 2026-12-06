# پژوهش و ارزیابی ۵ مخزن متن‌باز آموزشی (`OPEN_SOURCE_RESEARCH.md`)

**تاریخ استعلام زنده از GitHub API:** ۲۰۲۶-۱۲-۰۶ (UTC)  
**قید الزامی:** این سند **صرفاً ارزیابی و پیشنهاد معماری** است؛ **هیچ خط کدی** از این مخازن در پروژه درسیار کپی یا وارد نشده است. تمام محتوای مخازن بیرونی به‌عنوان داده غیرقابل‌اعتماد بررسی شده و صرفاً متادیتا، لایسنس، ساختار و الگوها استخراج شده‌اند.

---

## ۱. جدول مقایسه کلان (داده زنده ۲۰۲۶-۱۲-۰۶)

| مخزن | ستاره / فورک | زبان اصلی | لایسنس مخزن | آخرین نسخه / تگ | آخرین Commit SHA (`main`) | تاریخ کمیت | سازگاری لایسنس با درسیار (تجاری) |
|---|---|---|---|---|---|---|---|
| **`HKUDS/DeepTutor`** | ۶۵٬۷۸۷ / ۷٬۹۱۷ | Python (`>=3.11,<3.15`) | **Apache-2.0** *(دارای `THIRD_PARTY_NOTICES.md`)* | `v1.7.5` | `a3bbcc70b34bd19d603fd1c702cc40c5936105a7` | `2026-12-03` | بالا *(با رعایت شرایط NOTICE/Apache-2.0)* |
| **`zijinz456/OpenTutor`** | ۲۰۰ / ۵۰ | Python (`>=3.11`) | **MIT** | ندارد (`0.1.0` beta) | `637a92f03b10034047fbabf6d6fa2a80486af2b5` | `2026-11-26` | **بسیار بالا** *(FastAPI+SQLAlchemy2+Alembic)* |
| **`lynote-ai/ai-tutor`** | ۲۰۶ / ۷ | Python | **MIT** *(تأییدشده در `LICENSE`)* | ندارد | `417f8e9e318f36b956efc1f23edb33de233cb5d1` | `2026-11-30` | **بسیار بالا** *(فقط ۱۰ فایل ساده FastAPI)* |
| **`Li-Evan/BloomTutor`** | ۳۴۹ / ۴۵ | Python (`>=3.11`) + Next.js | **MIT** *(دارای `THIRD_PARTY_NOTICES.md`)* | ندارد (`0.3.0`) | `f4b6601fa4e379cdce11ecdcb1ff35d396476d6e` | `2026-12-02` | بالا *(با پرهیز از `python-jose`)* |
| **`CAHLR/OATutor`** | ۲۹۱ / ۱۶۶ | JavaScript (React 16) | **MIT** *(کد؛ **محتوا مجزاست!**)* | `v2.0` | `66a4ed6d493ab374e39b75e28138802725642055` | `2026-12-02` | **متوسط** *(فقط الگوریتم ریاضی BKT)* |

---

## ۲. تحلیل عمیق هر مخزن

### ۱) `HKUDS/DeepTutor` — مرجع معماری چندایجنتی و Runtime
- **شناسه دقیق:** `v1.7.5` · `main@a3bbcc70b34bd19d603fd1c702cc40c5936105a7` · **Apache-2.0**.
- **معماری و ماژول‌های برجسته:**
  - `deeptutor/core/`: قراردادهای `capability_protocol.py`, `tool_protocol.py`, `trace.py`, `stream.py`, `turn_request.py`, `assessment.py`, `source_context.py`.
  - `deeptutor/runtime/`: `orchestrator.py`, `capability_routing.py`, `isolated_worker.py`, `memory_reclaim.py`, `providers/`.
  - `deeptutor/agents/`: `base_agent.py`, `loop/`, `vision_solver/`, `question/`, `notebook/`, `math_animator/`, `visualize/`.
  - `deeptutor/textbook_struct/` و `deeptutor/knowledge/` و `deeptutor/multi_user/`.
- **لایسنس و وابستگی‌ها:** Apache-2.0 (دارای بند اعطای حق ثبت اختراع و الزام حفظ فایل `NOTICE` و `THIRD_PARTY_NOTICES.md` شامل اقتباس MIT از `SuperJJ007/CSSwitch`). وابستگی‌های اختیاری سنگین (مانند FAISS و ابزارهای رندر ویدئو/Manim) دارد و پیش از افزودن هر بسته باید لایسنس زیرمجموعه‌اش بررسی شود.
- **ارزیابی امنیتی:**
  - دارای `.secrets.baseline` و `.importlinter` (انضباط مهندسی قوی).
  - **هشدار مهم:** ماژول‌های `codex_auth/`, `codebuddy_auth.py`, `github_copilot_auth.py` برای ورود OAuth شخصی ابزارهای کدنویسی طراحی شده‌اند — **به‌هیچ‌وجه نباید وارد پلتفرم SaaS چندکاربره درسیار شوند** (هم ریسک امنیتی و هم نقض ToS پروایدرها).
- **چه چیزی را از آن الگو بگیریم؟** قراردادهای `tool_protocol` / `trace` / `orchestrator` برای ارتقای `skills` به **Agent Studio**، ساختار `isolated_worker.py` برای جداسازی پردازش PDF (تکمیل `pdf_supervisor_prototype.py`)، و الگوی `textbook_struct` برای نمایه‌سازی سلسله‌مراتبی کتاب درسی. **کل فریم‌ورک را وارد نکنید** (بیش‌مهندسی و تداخل با ساختار آماده درسیار).

### ۲) `zijinz456/OpenTutor` — نزدیک‌ترین پشته فنی به درسیار (FSRS + Circuit Breaker + Learning Science)
- **شناسه دقیق:** `main@637a92f03b10034047fbabf6d6fa2a80486af2b5` · **MIT** · نسخه `0.1.0` (Public Beta).
- **چرا فوق‌العاده سازگار است؟** دقیقاً هم‌پشته با بک‌اند درسیار: **FastAPI + SQLAlchemy 2 async + Alembic + Pydantic v2 + Python `>=3.11`**.
- **ماژول‌های طلایی شناسایی‌شده:**
  - `apps/api/services/spaced_repetition/`: **`fsrs.py`**, `forgetting_forecast.py`, و تست‌های مبتنی بر ویژگی (`tests/test_fsrs.py`, `tests/test_fsrs_bkt_properties.py`, `tests/test_fsrs_grades.py`) + مایگریشن `20260302_0010_fsrs_fields_on_learning_progress.py`!
  - `apps/api/services/llm/`: **`circuit_breaker.py`**, `router.py`, `complexity.py`, `readiness.py`, `usage.py`, `errors.py` — دقیقاً همان **Circuit Breaker** که در `ai_gateway.py` درسیار غایب است!
  - `apps/api/services/learning_science/`: **`bkt_trainer.py`**, `knowledge_tracer.py`, `difficulty_selector.py`, `velocity_tracker.py`, `completion_forecaster.py`, `transfer_detector.py`.
  - `cognitive_load.py` و `loom_confusion.py` (تشخیص گیجی و بار شناختی) + `evaluation/` + آخرین PR (`#115: free-response-grading-guard` برای محافظت از تصحیح تشریحی!).
- **ارزیابی امنیتی:**
  - دارای `SECURITY.md`، `.gitleaks.toml` و `.secrets.baseline`.
  - **هشدار حیاتی از خود README:** صراحتاً **«local single-user public beta»** است و **احراز هویت به‌طور پیش‌فرض غیرفعال (`AUTH_ENABLED=false`)** است و چندکاربره/کلاسی خارج از اسکوپ آن است. بنابراین **هرگز لایه auth، کنترل دسترسی یا دیتابیس آن را کپی نکنید**؛ فقط الگوریتم‌های خالص (`fsrs`, `circuit_breaker`, `bkt_trainer`, `free-response-grading-guard`) را درون گاردهای RBAC و `ai_gateway` درسیار پیاده/بازنویسی کنید.

### ۳) `lynote-ai/ai-tutor` — بهترین مرجع برای راستی‌آزمایی نقل‌قول (Quote-in-Source) و پارس Office
- **شناسه دقیق:** `main@417f8e9e318f36b956efc1f23edb33de233cb5d1` · **MIT** (`Copyright (c) 2026 Lynote`).
- **معماری:** فوق‌العاده کوچک، خوانا و تمیز — کل بک‌اند فقط ۱۰ فایل در `server/app/` (`parse.py`, `pipeline.py`, `prompts.py`, `textutil.py`, `llm.py`, `db.py`, `main.py`).
- **وابستگی‌های پین‌شده و لایسنس آن‌ها:** `fastapi` (MIT), `httpx` (BSD-3), `pypdf` (BSD-3), `python-docx` (MIT), `python-pptx` (MIT), `openpyxl` (MIT), `beautifulsoup4` (MIT), `youtube-transcript-api` (MIT) — تماماً permissive و تجاری‌پذیر!
- **ارزیابی امنیتی:** کوچک و قابل ممیزی کامل در کمتر از یک ساعت؛ دارای `SECURITY.md`. برای ورودی فایل‌های Office باید همچنان از `upload_guard.py` (محدودیت zip-bomb، اندازه و magic byte) درسیار استفاده شود.
- **چه چیزی را از آن الگو بگیریم؟**
  1. شعار و الگوی **«فقط جمله‌ای را آموزش می‌دهد که بتواند نقل‌قول کند»** برای ساخت لایه تطابق نقل‌قول (با نرمال‌سازی نیم‌فاصله، ی/ک عربی-فارسی و اعراب!) در `grounding_guard.py` / `answer_verifier.py`.
  2. الگوی ساده `parse.py` برای افزودن پشتیبانی `.docx`، `.pptx` و `.xlsx` به `document_parser.py` درسیار.

### ۴) `Li-Evan/BloomTutor` — مرجع مهارت‌های آموزشی سقراطی (Bloom 2 Sigma)
- **شناسه دقیق:** `main@f4b6601fa4e379cdce11ecdcb1ff35d396476d6e` · **MIT** (`THIRD_PARTY_NOTICES.md` برای `shadcn/ui` MIT).
- **معماری:** FastAPI + SQLAlchemy 2 + Alembic + Next.js (`backend/` و `frontend/`).
- **بخش‌های برجسته:** پوشه `skills/` شامل ۷ الگوی پداگوژی ساخت‌یافته: `bloom-tutor`, `learn-feynman`, `learn-deep`, `learn-occam`, `learn-crossover`, `learn-graph`, `learn-prototype`.
- **لایسنس و هشدارهای وابستگی/امنیت:**
  - **هشدار امنیتی:** از **`python-jose`** استفاده می‌کند که نگهداری فعالی ندارد و سوابق آسیب‌پذیری (CVE) دارد — **مطلقاً وارد درسیار نشود** (درسیار از HMAC session امن خود استفاده می‌کند).
  - بسته‌های `mammoth` (BSD-2), `python-pptx` (MIT), `openpyxl` (MIT), `xlrd` (BSD), `markdownify` (MIT), `trafilatura==2.3.1` (Apache-2.0 از v1.8 به بعد؛ در صورت نیاز به URL ingestion بررسی دقیق زیربسته‌ها لازم است).
  - استفاده از `langfuse` (MIT SDK / سرور self-host) به‌عنوان الگوی مشاهده‌پذیری (درسیار `ai_audit_logs` داخلی دارد).
- **چه چیزی را از آن الگو بگیریم؟** صرفاً **پرامپت‌ها و ماشین حالت پداگوژی** (تکنیک فاینمن، تسلط بلوم، یادگیری تطبیقی) برای افزودن به جدول `skills` درسیار (بومی‌سازی‌شده به فارسی و منطبق با کتب آموزش‌وپرورش ایران).

### ۵) `CAHLR/OATutor` — مرجع کلاسیک و دانشگاهی BKT
- **شناسه دقیق:** `v2.0` · `main@66a4ed6d493ab374e39b75e28138802725642055` · **MIT** (کد؛ `Copyright (c) 2023 Zachary A. Pardos - CAHL research lab`).
- **معماری:** React قدیمی **`~16.14.0`** + Material UI v4 (`~4.12.3`) + Firebase (`~9.9.1`).
- **هشدارهای امنیتی و لایسنس:**
  1. فایل **`.env` مستقیماً در ریشه مخزن commit شده است** و شامل یک URL سخت‌کد AWS Lambda (`REACT_APP_AI_AGENT_URL=https://...lambda-url.us-west-1.on.aws/`) است — ضعف بهداشت امنیتی.
  2. پشته فرانت‌اند (`React 16` / `MUI 4` / `axios 1.4`) بسیار قدیمی است — **هرگز کپی نشود**.
  3. **جدایی لایسنس محتوا از کد:** ساب‌ماژول `content-sources/` دارای لایسنس‌های جداگانه محتوایی (مانند OpenStax / CC BY 4.0) است و برای برنامه درسی ایران کاربردی ندارد.
- **چه چیزی را از آن الگو بگیریم؟** صرفاً فرمول ریاضی استاندارد `src/models/BKT/BKT-brain.js` (~۱۰۰ خط، همراه `BKT-brain.test.js`) و ایده‌های `problem-select-heuristics/` برای بازنویسی تمیز به پایتون (یا ترکیب با `bkt_trainer.py` از OpenTutor) در `backend/app/services/bkt.py`.

---

## ۳. ماتریس نهایی تصمیم‌گیری (پذیرش الگو در برابر رد کامل)

| قابلیت هدف در درسیار | منبع پیشنهادی اول | منبع مکمل | نحوه استفاده پیشنهادی | آنچه باید رد شود |
|---|---|---|---|---|
| **FSRS (جایگزین/مکمل SM-2)** | `OpenTutor` (`fsrs.py` + property tests) | — | بازنویسی/تطبیق تمیز به سرویس درسیار + حفظ سازگاری با `flashcard_reviews` | Auth/DB تک‌کاربره OpenTutor |
| **Circuit Breaker برای AI Gateway** | `OpenTutor` (`llm/circuit_breaker.py`) | — | افزودن وضعیت `closed/open/half_open` روی Redis درون `ai_gateway.py` | جایگزینی کامل `ai_gateway.py` |
| **BKT (ارتقای `mastery_service`)** | `OpenTutor` (`bkt_trainer.py`) | `OATutor` (`BKT-brain.js`) | سرویس خالص پایتون با shadow-mode در کنار امتیاز وزن‌دار فعلی | کل فرانت‌اند React 16 و محتوای OATutor |
| **Quote-in-Source Verification** | `lynote-ai/ai-tutor` (`pipeline.py`, `textutil.py`) | — | الهام‌گیری + افزودن نرمال‌سازی فارسی (نیم‌فاصله، ی/ک، اعداد فارسی) | ذخیره SQLite ساده Lynote |
| **پارس Word / PPTX / Excel** | `lynote-ai/ai-tutor` (`parse.py`) | — | توسعه `document_parser.py` با `python-docx`/`python-pptx`/`openpyxl` + `upload_guard` | پارس بدون محدودیت zip-bomb |
| **گارد تصحیح تشریحی** | `OpenTutor` (الگوی PR #115) | `quiz_validator.py` درسیار | توسعه `exam_service.py` برای سؤالات تشریحی با روبریک | حذف `quiz_validator` فعلی |
| **Agent Orchestrator / Isolated PDF** | `DeepTutor` (`core/*_protocol`, `isolated_worker`) | — | تکمیل `pdf_supervisor_prototype.py` و ارتقای `skills` به Agent Studio | OAuthهای شخصی (`codex_auth`, `copilot`) |
| **مهارت‌های سقراطی و فاینمن** | `BloomTutor` (`skills/`) | — | ترجمه و بومی‌سازی به‌عنوان مهارت‌های جدید در جدول `skills` | `python-jose` و کل بک‌اند آن |
