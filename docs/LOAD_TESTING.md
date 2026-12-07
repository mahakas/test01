# راهنمای تست بار (Load Testing) — فاز ۱۴ · `T14.2`

سناریوهای Locust برای سه جریان هدف نقشهٔ راه — **SSE هم‌زمان**، **بازیابی RAG** و **صف اینجست/پادکست** — به‌علاوهٔ جریان پایهٔ «APIهای عادی» که مبنای معیار پذیرش **`p95 < 300ms`** است، در [`backend/loadtests/locustfile.py`](../backend/loadtests/locustfile.py) پیاده‌سازی شده‌اند.

## اجرای سریع

```bash
cd backend
pip install locust          # فقط ابزار توسعه؛ عمداً در lock وابستگی‌ها نیست

# سرور هدف را با دیتابیس و حساب‌های بار آماده بالا بیاورید (به بخش «آماده‌سازی» نگاه کنید)
export LOADTEST_PHONE_POOL_PREFIX="09120000"   # استخر ۲۰ حساب (یک حساب per virtual user)
export LOADTEST_PASSWORD="LoadTestPass1"
export LOADTEST_ADMIN_PASSWORD="AdminPassForLoad1"

locust -f loadtests/locustfile.py --host http://127.0.0.1:8090 \
    --headless -u 20 -r 5 -t 60s --csv /tmp/darsyar_load --only-summary
```

- تگ‌های سناریو: `--tags baseline` / `--tags sse` / `--tags rag` / `--tags queue` برای اجرای بخش‌های جدا.
- `sse_time_to_first_byte` یک شاخص سفارشی (SSE) است: زمان از شروع درخواست تا اولین بایت رویداد.

## آماده‌سازی محیط هدف (بدون دادهٔ ساختگی — از seed واقعی خود محصول)

1. ساخت اسکیما و seed پایه + کاتالوگ ۱۴۰۵–۱۴۰۶ (`seed_database` + `seed_education_catalog_1405_1406`).
2. ساخت ۲۰ حساب دانش‌آموز با `tokens_remaining=1_000_000` و `plan_expires_at` آینده + یک کتاب `ready`/`approved` (پایهٔ ۶) با دو صفحهٔ `done`.
3. اجرای uvicorn با `ADMIN_PASSWORD`، `DEMO_MODE=true` و `LOGIN_IP_LIMIT/LOGIN_PHONE_LIMIT` متناسب با بار.

> **درس عملیاتی مهم:** با یک حساب مشترک برای همهٔ کاربران مجازی، محافظ‌های per-phone (ورود) و per-user (سهمیهٔ AI) عمداً `429` برمی‌گردانند — این **رفتار درست سیستم** است نه باگ؛ برای اندازه‌گیری throughput از یک حساب به‌ازای هر کاربر مجازی استفاده کنید. در اجرای آزمایشی این مجموعه، این پدیده مستقیماً مشاهده و ثبت شد.

## نتایج واقعی اجرا (Sandbox — ۲۰۲۶/۱۲/۰۶)

محیط: سندباکس تک‌هسته‌ای مجازی، SQLite (فایلی)، بدون LLM واقعی (fallback دمو)، uvicorn تک‌فرآیند — **این اعداد کف تخمین‌اند؛ در PostgreSQL چند-فرآیندی بهتر می‌شوند.**

### اجرای مرجع (۲۰ کاربر، نرخ spawn=5، ۶۰ ثانیه، ۲۰ حساب مستقل)

**۲٬۶۳۷ درخواست · ۴۴٫۰۶ RPS · نرخ خطا ۰٫۵۳٪ (۱۴ مورد: rate-limit پلاک مشترک admin login در لحظهٔ spawn — همان درس بالا)**

| Endpoint | # req | p50 (ms) | p95 (ms) | p99 (ms) | وضعیت |
|---|---|---|---|---|---|
| `GET /health` | 324 | 3 | 10 | 290 | ✅ |
| `GET /api/v1/admin/overview` | 53 | 31 | **140** | 450 | ✅ <300ms |
| `GET /api/v1/curriculum/catalog-textbooks` | 324 | 7 | 27 | 61 | ✅ |
| `GET /api/v1/curriculum/catalog-textbooks?grade_number=6` (RAG) | 287 | 7 | 27 | 200 | ✅ |
| `GET /api/v1/mistakes` (RAG) | 287 | 10 | 37 | 58 | ✅ |
| `GET /api/v1/notebooks` (RAG) | 287 | 8 | 24 | 34 | ✅ |
| `POST /api/v1/tutor/ask` (RAG) | 91 | 15 | 59 | 330 | ✅ |
| `POST /api/v1/tutor/stream` (SSE start) | 187 | 13 | 42 | 110 | ✅ |
| `GET /api/v1/tutor/stream/{id}` (SSE) | 186 | 7 | 18 | 36 | ✅ |
| `SSE time-to-first-byte` | 186 | 22 | 120 | 250 | ✅ |
| `POST /api/v1/podcasts` (enqueue) | 97 | 20 | 64 | 110 | ✅ |
| `GET /api/v1/podcasts/{id}/status` (queue) | 288 | 11 | 26 | 350 | ✅ |
| **Aggregated** | **2637** | **10** | **42** | **350** | ✅ |

> **معیار پذیرش «p95 پاسخ APIهای عادی < ۳۰۰ms»: محقق شد** (بزرگ‌ترین p95 مربوط به `admin/overview` با 140ms). دُم‌های p99.9 (تا 680ms) ناشی از قفل نوشتن SQLite و هزینهٔ argon2 در login هستند و در PostgreSQL چند-فرآیندی رخ نمی‌دهند.

### اجرای مقایسه‌ای شماره ۲ (حساب مشترک — نمایش رفتار محافظ‌ها)

۲٬۱۱۸ درخواست · 35.4 RPS · 26.8٪ «خطا» که **همگی `429` طراحی‌شده** (محدودیت نرخ per-phone ورود + سقف درخواست per-user موتور AI) و `401`های ناشی از login ناموفق همراهشان بود؛ هیچ خطای ۵xx ثبت نشد.

### اجرای مقایسه‌ای شماره ۱ (پیش از اصلاح سناریوها)

۲٬۱۷۲ درخواست · 36.3 RPS · 64٪ خطا — ناشی از قرارداد نادرست بدنه/پارامتر در نسخهٔ اول سناریوها (`grade_number` اجباری، prefix پادکست `/api/v1/podcasts`، نیاز `chapter_numbers`)؛ پس از تطبیق با OpenAPI رفع شد.

## آستانه‌های پیشنهادی برای CI/محیط staging

| شاخص | آستانه |
|---|---|
| p95 APIهای عادی (baseline) | < 300ms |
| p95 شروع SSE / TTFB | < 500ms |
| نرخ خطای ۵xx در بار پایدار | < ۱٪ |
| نرخ `429` | فقط الگوی حفاظت سهمیه؛ بیش از ۱۰٪ → بازبینی ظرفیت |
| صف پادکست (enqueue→status) | p95 وضعیت < 300ms |

## جایگزین k6

سناریوها ساده و HTTP-محورند؛ پورت مستقیم به k6 نیز ممکن است اما معیارهای SSE سفارشی (`sse_time_to_first_byte`) در k6 نیازمند `handleSummary` است. معیار پروژه با Locust پوشش داده شده است.
