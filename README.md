# معلم خصوصی هوش مصنوعی ایران (Iran AI Tutor)

سکوی معلم خصوصی فارسی مبتنی بر کتاب‌های درسی رسمی ایران. هدف محصول، پاسخ‌گویی مستند به کتاب، فصل و شمارهٔ صفحهٔ چاپی است؛ اگر منبع قابل‌اتکا در کتاب‌های بارگذاری‌شده پیدا نشود، سیستم باید از حدس‌زدن خودداری کند.

پروژه مرحله‌ای ساخته می‌شود. بک‌اند RAG، APIهای متن/تصویر/صوت، آزمون زمان‌دار، پنل توسعهٔ ادمین و رابط وب دانش‌آموز نسخهٔ اولیه دارند؛ **این پروژه هنوز محصول کامل تولیدی نیست.** ورودی‌های تصویری/صوتی، آزمون، گفت‌وگو، حل تمرین و طراحی سؤال در حالت نمایشی قابل‌تست‌اند؛ modeهای آموزشی هنوز با مدل واقعی ارزیابی نشده‌اند. احراز هویت (OTP و رمز عبور)، پلن/سهمیه و ماتریس نقش‌های ادمین پیاده‌سازی شده‌اند؛ ارزیابی با ارائه‌دهندهٔ SMS و مدل واقعی و آماده‌سازی کامل تولیدی باقی مانده است. آزمون کیفیت مدل‌ها و transcription واقعی باید با ارائه‌دهندهٔ پیکربندی‌شده جداگانه انجام شود.

> APIهای ادمین با نشست کاربر و نقش `admin`/`super_admin` محافظت می‌شوند. ورود با رمز مشترک و headerهای legacy فقط برای توسعهٔ محلی است، به‌طور پیش‌فرض خاموش است و در production همیشه غیرفعال می‌شود؛ نشست‌های معتبر RBAC در production باقی می‌مانند. `SMS_PROVIDER=demo` و `PAYMENT_PROVIDER=demo` نیز فقط برای local/demo هستند و startup و درخواست‌های production آن‌ها را رد می‌کنند.

## ساختار اصلی

| مسیر | توضیح |
|---|---|
| `.kilocode/rules/architecture.md` | قواعد معماری، فازها و رفتار معلم |
| `docker-compose.yml` | PostgreSQL، Qdrant و Redis |
| `.env.example` | تنظیمات نمونهٔ Docker؛ فایل واقعی `.env` را نسازید/کامیت نکنید |
| `backend/` | FastAPI، پردازش PDF، مدل‌های داده و آزمون‌ها |
| `backend/storage/` | PDFهای آپلودشده، تصاویر و خروجی پردازش؛ در Git ثبت نمی‌شود |
| `frontend/` | Next.js RTL، کلاس دانش‌آموز، پرسش چندرسانه‌ای، آزمون و پنل توسعهٔ ادمین |

## قفل وابستگی‌های بک‌اند

قفل‌ها برای Python 3.12 تولید شده‌اند و نسخهٔ دقیق و hash همهٔ بسته‌ها را ثبت می‌کنند. `requirements.txt` ورودی محدودیت‌های زمان اجراست؛ `requirements.lock` قفل قابل نصب برای runtime است. `requirements-dev.in` همان وابستگی‌های runtime را می‌گیرد و ابزارهای آزمون را اضافه می‌کند؛ `requirements-dev.lock` محیط کامل توسعه/آزمون را قفل می‌کند.

برای سرور یا اجرای برنامه، قفل runtime را نصب کن:

```bash
python -m pip install --require-hashes -r requirements.lock
```

برای توسعه و اجرای pytest، به‌جای قفل runtime از قفل dev استفاده کن؛ این قفل وابستگی‌های runtime را هم دارد:

```bash
python -m pip install --require-hashes -r requirements-dev.lock
```

برای بازتولید قفل‌ها، از پوشهٔ `backend/` و Python 3.12 استفاده کن؛ فایل‌های lock را همراه تغییر محدودیت‌های ورودی بازبینی و ثبت کن:

```bash
uv pip compile --python-version 3.12 --generate-hashes --output-file requirements.lock requirements.txt
uv pip compile --python-version 3.12 --generate-hashes --output-file requirements-dev.lock requirements-dev.in
```

## راه‌اندازی برای تست و عیب‌یابی

برای تست رابط و مسیرهای API بدون کلید سرویس‌دهنده، ابتدا **حالت نمایشی آفلاین** را اجرا کنید. این حالت SQLite و دادهٔ مصنوعی دارد؛ هیچ API بیرونی را صدا نمی‌زند و پاسخ‌هایش برای آموزش واقعی/ارزیابی مدل مناسب نیستند. کتاب نمونه با برچسب «کتاب آزمایشی» به‌صورت خودکار ساخته می‌شود.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.lock
cp .env.demo.example .env
python3 app/core/demo_setup.py .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

در پنجرهٔ ترمینال دوم:

```bash
cd frontend
npm install
npm run dev
```

سپس `http://localhost:3000` را باز کنید؛ پایهٔ دوازدهم، رشتهٔ ریاضی‌فیزیک و کتاب «فیزیک ۳ — کتاب آزمایشی» را انتخاب کنید. `/docs` مستندات API و `/admin` ابزار آزمایشی بارگذاری/بازبینی‌اند. فایل پایگاه‌داده و داده‌های نمونه محلی و نادیده‌گرفته‌شده توسط Git هستند. در حالت نمایشی، آپلود PDF مسیر پردازش را می‌آزماید اما OCR واقعی نمی‌کند و صفحه را نیازمند بازبینی علامت می‌زند.

**این حالت فقط برای توسعهٔ محلی است.** متن‌ها، پاسخ‌های صوت/تصویر و سؤال‌های آزمون از fixture قطعی می‌آیند؛ این حالت، کیفیت مدل واقعی را نمی‌سنجد. برای آزمون مدل/پردازش واقعی و آماده‌سازی سرویس، ادامهٔ همین راهنما را اجرا کنید.

### اجرای زندهٔ حالت نمایشی (فقط محلی / loopback)

برای بالا آوردن هم‌زمان بک‌اند و رابط وب با یک دستور روی همین رایانه، از اسکریپت زیر استفاده کنید:

```bash
./scripts/run-live-demo.sh
# در صورت نیاز به پورت دیگر:
# FRONTEND_PORT=8080 BACKEND_PORT=9000 ./scripts/run-live-demo.sh
```

اسکریپت به‌صورت idempotent عمل می‌کند: اگر `backend/.env` نباشد آن را از `.env.demo.example` می‌سازد، سپس یک `SECRET_KEY` یکتا را در همان فایل محلی و نادیده‌گرفته‌شده ایجاد می‌کند و placeholderهای شناخته‌شدهٔ رمز قدیمی را پاک می‌کند. اگر `.venv` یا `node_modules` وجود نداشته باشد، آن‌ها را نصب می‌کند؛ با `Ctrl+C` هر دو فرآیند بسته می‌شوند.

نکته‌های اجرا:

- هر دو سرور به‌طور پیش‌فرض فقط روی `127.0.0.1` گوش می‌دهند (`BACKEND_HOST` و `FRONTEND_HOST`). تغییر host می‌تواند برنامه را از بیرون قابل‌دسترسی کند؛ این دادهٔ نمایشی/مصنوعی را روی اینترنت عمومی منتشر نکنید.
- مرورگر درخواست‌های `/api/*` را به فرانت‌اند می‌فرستد و Next.js آن‌ها را به `BACKEND_ORIGIN` (پیش‌فرض `http://127.0.0.1:8000`) پروکسی می‌کند. `/docs` نیز فقط در آدرس محلی `http://127.0.0.1:8000/docs` در دسترس است.
- **اجرای پشت پورت forward‌شده (GitHub Codespaces، VS Code Remote، تونل SSH):** صفحه از نشانی عمومی مثل `https://NAME-3000.app.github.dev` باز می‌شود، پس `Origin` مرورگر با `Host` بک‌اند یکی نیست و ذخیره‌های نشستِ کوکی‌محور (مثل «ذخیره» در پایه و رشتهٔ تحصیلی، پس از یک بار reload صفحه) با خطای «منبع درخواست معتبر نیست» رد می‌شوند. راه‌حل: `CSRF_ALLOWED_ORIGINS` را روی همان origin تنظیم کنید — یا اسکریپت را با `PUBLIC_ORIGIN=https://NAME-3000.app.github.dev ./scripts/run-live-demo.sh` اجرا کنید که همین کار را می‌کند و HMR فرانت‌اند را هم برای آن host باز می‌کند. مقدار را در `backend/.env` می‌توانید هم بگذارید؛ بعد از تغییر، بک‌اند را دوباره اجرا کنید.
- `ADMIN_PASSWORD` در نمونهٔ تنظیمات وجود ندارد؛ در نتیجه ورود مشترک مدیر خاموش است. در صورت نیاز، فقط برای توسعهٔ محلی یک مقدار قوی و یکتا در `backend/.env` تنظیم کنید. در production این مسیر حتی با رمز تنظیم‌شده هم غیرفعال است.
- **ورود به پنل `/admin` در دمو/لوکال:** دمو هیچ حساب مدیریتی از پیش ساخته‌شده ندارد و ورود با رمز مشترک هم خاموش است؛ پنل فقط با نشست کاربریِ دارای نقش `admin` یا `super_admin` باز می‌شود. اولین حساب مدیریتی را با اسکریپت پشتیبانی‌شده بسازید:
  ```bash
  cd backend
  .venv/bin/python scripts/create_admin.py --phone 09350000001          # رمز قوی خودکار، یک‌بار چاپ می‌شود
  .venv/bin/python scripts/create_admin.py --phone 09392406947 --role admin --reset-password  # ارتقای حساب موجود
  ```
  اسکریپت idempotent است (حساب موجود را ارتقا می‌دهد و رمزش را فقط با `--reset-password` عوض می‌کند)، فقط هش Argon2id را ذخیره می‌کند، رمز ضعیف را رد می‌کند و در `APP_ENV=production` بدون `--allow-production` اجرا نمی‌شود. سپس از دکمهٔ «ورود با رمز عبور» در صفحهٔ اصلی با همان شماره و رمز وارد شوید و `/admin` را باز کنید — همین نشست، پنل را باز می‌کند. نقش‌ها: `moderator` (فقط خواندن)، `admin` (مدیریت کاربران تا هم‌ردهٔ خودش)، `super_admin` (کامل؛ تنها نقشی که می‌تواند مدیر بسازد).
- نشست‌های HMAC قدیمیِ محلی در جدول `legacy_admin_sessions` ثبت می‌شوند؛ logout همان token را از سمت سرور باطل می‌کند. مدیر احراز‌شده می‌تواند با `POST /api/v1/admin/auth/revoke-legacy-sessions` تمام نشست‌های HMAC فعال را لغو کند؛ نشست‌های RBAC در جدول جداگانهٔ `user_sessions` باقی می‌مانند.
- برای اجرای دستی روی یک نصب موجود، پس از کپی‌کردن نمونهٔ env دستور `python3 app/core/demo_setup.py .env` را از پوشهٔ `backend/` اجرا کنید. سپس دانش‌آموز می‌تواند از شمارهٔ آزمایشی و کد OTP نمایشی استفاده کند.
- `SMS_PROVIDER=demo` و `PAYMENT_PROVIDER=demo` فقط برای local/demo هستند و در production رد می‌شوند. نشست مدیریتی RBAC در production همچنان فعال است.

## راه‌اندازی سرویس واقعی در Ubuntu / WSL2

پیش‌نیازها: Docker Desktop با WSL integration، Python 3.12 و اطلاعات سرویس‌های سازگار با APIهای موردنیاز.

### ۱. زیرساخت

از ریشهٔ مخزن:

```bash
cp .env.example .env
# در صورت نیاز POSTGRES_PASSWORD را در .env عوض کنید.
docker compose up -d
docker compose ps
```

سرویس‌ها باید وضعیت `healthy` داشته باشند. پورت‌های دیتابیس فقط روی loopback منتشر شده‌اند:

| سرویس | پورت |
|---|---:|
| PostgreSQL | 5432 |
| Qdrant HTTP / gRPC | 6333 / 6334 |
| Redis | 6379 |

### ۲. بک‌اند

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.lock
cp .env.example .env
```

در `backend/.env` مقدارهای `LLM_BASE_URL`، `LLM_API_KEY`، نام مدل‌های `VISION_MODEL_*` و `TUTOR_MODEL` را با اطلاعات سرویس خودتان پر کنید. برای RAG، سرویس انتخابی باید API embedding هم ارائه کند؛ در صورت متفاوت بودن ارائه‌دهنده، `EMBEDDING_BASE_URL` و `EMBEDDING_API_KEY` را جداگانه تنظیم کنید. `EMBEDDING_DIMENSION` باید با بُعد بردار مدل embedding یکی باشد. مقدار `DATABASE_URL` نمونه با تنظیمات پیش‌فرض ریشه هماهنگ است؛ اگر رمز PostgreSQL را عوض کردید، همین‌جا هم آن را عوض کنید.

سپس مهاجرت و API را اجرا کنید:

```bash
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

مستندات API محلی: <http://127.0.0.1:8000/docs>

APIهای انتخاب محتوای درسی برای رابط کاربری:

```text
GET /api/v1/curriculum/grades
GET /api/v1/curriculum/majors
GET /api/v1/curriculum/books?grade_number=12&major_code=math_physics
```

### ۳. آزمون‌ها

آزمون‌های واحد به `.env`، کلید API یا دیتابیس واقعی نیاز ندارند:

```bash
cd backend
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.lock
pytest -q
```

اسکریپت `scripts/test_ingest.py` ابزار مقایسهٔ مدل‌هاست، نه مجموعهٔ تست pytest؛ برای جلوگیری از اجرای تصادفی آن، pytest فقط مسیر `tests/` را جمع‌آوری می‌کند.

## پردازش کتاب — فاز ۱

برای پایه‌های ۱۰ تا ۱۲، کد رشته الزامی است. PDF را در مسیر دلخواه نگه دارید؛ فایل PDF و خروجی‌های پردازش وارد Git نمی‌شوند.

```bash
cd backend
source .venv/bin/activate
python scripts/ingest_book.py \
  --pdf /path/to/physics12.pdf \
  --grade 12 --major math_physics --title "فیزیک ۳" \
  --start 5 --end 9
```

گزینه‌های مهم:

| گزینه | کاربرد |
|---|---|
| `--dry-run` | فقط برنامهٔ کار را نشان می‌دهد؛ هیچ رندر، فراخوانی مدل یا نوشتنی ندارد |
| `--force` | صفحات انتخاب‌شده را دوباره پردازش می‌کند |
| `--only-failed` | فقط صفحات ناموفق را دوباره تلاش می‌کند |
| `--overwrite-human` | اجازهٔ بازنویسی صفحات اصلاح‌شده توسط انسان را می‌دهد |

خروجی‌ها در `backend/storage/books/<book_id>/` قرار می‌گیرند: JSON/Markdown، تصاویر صفحات و پیش‌نمایش. برای صفحه‌های نامطمئن، خروجی نیازمند بازبینی است و نباید بدون بررسی انسانی به‌عنوان استخراج قطعی تلقی شود.

پیش‌نمایش API پس از پردازش:

```text
GET /api/v1/admin/books/{book_id}/preview?status=all&page_from=2&page_to=5
```

اصلاح دستی صفحه:

```text
PUT /api/v1/admin/books/{book_id}/pages/{pdf_page_index}
{"markdown_content":"...", "printed_page_number":3}
```

### مقایسهٔ دو مدل بینایی

این دستور فقط خروجی مقایسه و HTML پیش‌نمایش می‌سازد و در پایگاه‌داده چیزی ثبت نمی‌کند:

```bash
python scripts/test_ingest.py \
  --pdf /path/to/physics12.pdf --start 2 --end 5 --model both
```

خروجی در `backend/storage/books/<book_id>/compare.html` ساخته می‌شود. این کار API مصرف می‌کند و ممکن است هزینه داشته باشد.

## RAG و پرسش از کتاب — فاز ۲ (نسخهٔ اولیه)

پس از اینکه پردازش کتاب را تمام کردید و صفحه‌های قابل‌اعتماد را در پایگاه‌داده دارید، صفحه‌های دارای وضعیت `done` را در Qdrant ایندکس کنید. صفحه‌های `needs_review` تا زمان بازبینی و تأیید انسانی وارد جست‌وجو نمی‌شوند:

```bash
cd backend
source .venv/bin/activate
python scripts/index_book.py --book-id 1 --batch-size 32
```

این دستور برای embedding API و Qdrant در حال اجرا نیاز به دسترسی دارد و هزینهٔ embedding ممکن است داشته باشد. برای جست‌وجو، API فقط پایه، رشته و کتاب انتخاب‌شده را می‌پذیرد و فیلتر را در سمت سرور اعمال می‌کند:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/tutor/ask \
  -H 'Content-Type: application/json' \
  -d '{"query":"شیب نمودار مکان-زمان چه مفهومی دارد؟","grade_number":12,"major_code":"math_physics","book_id":1}'
```

در درخواست متنی، فیلد اختیاری `mode` یکی از `tutor`، `problem_solver` یا `question_designer` است؛ انتخاب همین حالت در APIهای تصویر و صوت هم با فیلد multipart `mode` انجام می‌شود. پاسخ شامل متن و فهرست منابع بازیابی‌شده است. PostgreSQL و Qdrant به‌صورت ترکیبی جست‌وجو می‌کنند؛ اگر مسیر برداری در دسترس نباشد، نتیجهٔ متنی PostgreSQL می‌تواند استفاده شود. اگر هیچ منبعی پیدا نشود، مدل زبانی فراخوانی نمی‌شود و پاسخ حدس‌زده نخواهد شد.

## پرسش تصویری و صوتی — فاز ۳ (API اولیه)

هر دو endpoint از پایه/رشته/کتاب انتخاب‌شده استفاده می‌کنند و سؤال را فقط با همان کتاب به RAG می‌فرستند. فایل رسانه‌ای برای این درخواست پردازش می‌شود و در این endpointها ذخیرهٔ دائمی نمی‌شود.

- تصویر: `POST /api/v1/tutor/ask-image` با `multipart/form-data` شامل `image`, `grade_number`, `book_id`, `major_code` (در پایه‌های ۱ تا ۹ خالی) و اختیاری `top_k`. فرمت JPEG/PNG/WebP و سقف ۱۰ MiB.
- صدا: `POST /api/v1/tutor/ask-audio` با همین فیلدها و `audio`؛ سقف ۲۵ MiB. باید `SPEECH_TO_TEXT_MODEL` تنظیم شود. اگر سرویس صوتی با LLM اصلی فرق دارد، `AUDIO_BASE_URL` و `AUDIO_API_KEY` را هم تنظیم کنید. بسیاری از endpointهای سازگار با OpenAI قابلیت transcription ندارند؛ پشتیبانی واقعی سرویس انتخابی را جداگانه بررسی کنید.

### API آزمون زمان‌دار

```text
POST /api/v1/exams
GET  /api/v1/exams/{exam_id}
POST /api/v1/exams/{exam_id}/submit
```

ساخت آزمون به `grade_number`, `major_code`, `book_id`, `question_count`, `time_limit_minutes`, `exam_type` و اختیاری `chapter_title` نیاز دارد. پاسخ آغاز آزمون **کلید و توضیح جواب‌ها را افشا نمی‌کند**؛ تصحیح سمت سرور انجام می‌شود و کارنامه پس از ثبت پاسخ‌ها برمی‌گردد. نوع `konkoor` نمرهٔ درصدی با جریمهٔ یک‌سوم پاسخ غلط می‌دهد؛ نوع `final` فعلاً آزمون چهارگزینه‌ای با نمره از ۲۰ است. تصحیح پاسخ تشریحی هنوز پیاده‌سازی نشده است.

## رابط وب دانش‌آموز و پنل توسعه

رابط Next.js در پوشهٔ `frontend/` اجرا می‌شود و درخواست‌های `/api/*` را از سمت سرور به بک‌اند می‌فرستد:

```bash
cd frontend
npm install
# در صورت نیاز: BACKEND_ORIGIN=http://127.0.0.1:8000
npm run dev
```

صفحهٔ اصلی شامل انتخاب پایه/رشته/کتاب، پرسش متنی، بارگذاری تصویر، ضبط صدا و آزمون زمان‌دار با گزینه‌های کلیکی و کارنامه است. `/admin` پنل توسعه‌ای برای بارگذاری و پردازش PDF و مشاهدهٔ وضعیت/پیش‌نمایش است. مسیر `BACKEND_ORIGIN` باید به نشانی backend که از خود فرآیند Next.js قابل‌دسترسی است اشاره کند؛ در محیط‌های preview یا استقرار آن را مطابق شبکهٔ همان محیط تنظیم کنید.

**هشدار امنیتی:** پیش از هر استقرار واقعی، `APP_ENV=production`، گذرواژه‌ها و کلیدهای قوی، HTTPS، Redis و محدودیت میزبان/CSRF را تنظیم کنید. production با `DEMO_MODE=true`، `SMS_PROVIDER=demo` یا `PAYMENT_PROVIDER=demo` بالا نمی‌آید؛ ورود دانش‌آموز به SMS واقعی و خرید پلن به درگاه واقعی نیاز دارد. APIهای ادمین در production فقط نشست کاربر دارای نقش `admin` یا `super_admin` را می‌پذیرند؛ مسیر رمز مشترک و headerهای legacy فقط در local/development برای سازگاری باقی مانده‌اند. خروجی‌ها و مدل‌های demo برای ارزیابی پاسخ واقعی کتاب مناسب نیستند.

برای استقرار پشت پراکسی عمومی، `CSRF_ALLOWED_ORIGINS` را به فهرست جداشده با کاما از originهای دقیق مرورگر، مانند `https://school.example` (و در صورت استفاده `https://www.school.example`)، تنظیم کنید. scheme، hostname و port باید مطابق URL عمومی باشند؛ مقدار پیش‌فرض خالی است و مسیر مستقیم را با `Host` همان درخواست می‌سنجد. CSRF عمداً به `X-Forwarded-Host` اعتماد نمی‌کند، چون تضمین حذف/بازنویسی نسخهٔ ارسالی کاربر از سمت تمام لایه‌های پراکسی وجود ندارد؛ `TRUSTED_PROXY_HOPS` برای منطق client-IP است و این اعتماد را به CSRF تعمیم نمی‌دهد. `CSRF_ENFORCEMENT=strict` بررسی Origin را با double-submit token برای درخواست‌های تغییردهندهٔ نشست‌محورِ دارای `Origin`/`Referer` ترکیب می‌کند؛ این تنظیم به‌تنهایی تضمین نمی‌کند که همهٔ عملیات همهٔ صفحات محصول از این مسیر استفاده کنند. میان‌افزار درخواست‌های دارای `Authorization: Bearer`، `X-Admin-Token` یا `X-User-Token` را معاف می‌کند، از جمله UI ادمین که `AdminGate` آن را با این هدرها می‌فرستد. همچنین بعضی عملیات UI با `fetch` خام انجام می‌شوند؛ برای نمونه `frontend/components/AdminCatalogManager.tsx` در POST/PATCH/DELETE و عملیات‌های POST هدر `X-CSRF-Token` را اضافه نمی‌کند و از کلاینت مشترک `frontend/lib/apiClient.ts` استفاده نمی‌کند. بنابراین این مسیرها از تضمین double-submit در strict بهره‌مند نیستند؛ برای پوشش یکپارچه باید همهٔ مسیرهای نشست‌محور به کلاینت مشترک/ارسال token منتقل و معافیت‌های header-auth جداگانه بازبینی شوند.
