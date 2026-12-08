# برنامه اجرایی بازبینی و تکمیل شاخه gpt

**تاریخ شروع:** 2026-12-08  
**مخزن:** `mahakas/test01`  
**شاخه کاری:** `gpt`  
**شاخه مرجع و محافظت‌شده در این کار:** `main`  
**وضعیت:** در حال اجرا؛ این سند گزارش نهایی یا تأیید آمادگی Production نیست.

## 1. مجوز و محدوده

مالک پروژه اجازه داده است که در صورت نیاز معماری، امکانات، تجربه کاربری و ساختار فنی بازطراحی شوند. محدوده شامل ممیزی و اصلاح Backend، Frontend، دیتابیس و Migrationها، امنیت، APIها، RAG و سرویس‌های هوش مصنوعی، UI/UX، دسترس‌پذیری، عملکرد، CI/CD، عملیات، Backup/Restore و مستندات است.

## 2. قواعد محافظت از پروژه

1. تمام Commitها فقط روی شاخه `gpt` ثبت می‌شوند.
2. شاخه `main` تغییر داده نمی‌شود و هیچ Merge یا انتشار Production بدون تأیید جداگانه مالک انجام نمی‌شود.
3. هیچ داده واقعی یا دیتابیس Production برای تست استفاده نمی‌شود.
4. Migrationها باید افزایشی، قابل بازبینی و دارای مسیر rollback مناسب باشند؛ Migration مخرب یا حذف داده بدون برنامه مهاجرت ممنوع است.
5. هیچ Secret، کلید API، رمز عبور یا رشته اتصال حساس در Git، گزارش‌ها یا پیام‌های چت ثبت نمی‌شود.
6. پیامک در این مرحله فقط از Mock/Demo provider استفاده می‌کند؛ پیامک واقعی و هزینه واقعی نباید ایجاد شود.
7. تست‌های موجود حذف یا صرفاً برای سبز نشان دادن CI تضعیف نمی‌شوند.
8. هر اصلاح باید تست مرتبط داشته باشد و نتیجه CI با SHA دقیق Commit ثبت شود.
9. وضعیت «پیاده‌سازی شده» از «تست شده» و «آماده Production» جدا گزارش می‌شود.
10. Mockها فقط برای تست و Demo مجازند و نباید به‌جای اتصال واقعی در ارزیابی آمادگی Production معرفی شوند.

## 3. محیط‌های تست و اتصال سرویس‌ها

### GitHub Actions
- محیط اصلی تست خودکار: Ubuntu runner.
- PostgreSQL و Redis موقت برای تست‌های integration.
- تست‌های Migration، schema drift، Backend، Frontend lint, Vitest و Next build.
- مته Backup/Restore با PostgreSQL 16 و ابزارهای هم‌نسخه.
- تست مرورگری Playwright از طریق workflow بصری، در صورت فعال‌سازی.

### GitHub Codespaces
در اتصال فعلی ابزار مستقیمی برای بازکردن/کنترل یک Codespace تعاملی در دسترس نیست. تا زمان فراهم‌شدن چنین دسترسی‌ای، کارهای قابل اتکا از GitHub API و GitHub Actions انجام می‌شوند. اجرای تعاملی محلی/مرورگری فقط در صورت فراهم‌شدن Codespace توسط مالک یا محیط اجرایی دیگر انجام خواهد شد.

### Supabase
پس از آماده‌شدن تست‌های پایه، اتصال فقط به یک پروژه Supabase آزمایشی انجام می‌شود. از اتصال دیتابیس با کمترین سطح دسترسی لازم استفاده می‌شود. مقادیر حساس باید در GitHub Actions Secrets یا محیط امن مشابه قرار گیرند، نه در فایل‌های مخزن.

### OpenRouter
برای آزمون واقعی LLM، از OpenRouter با مدل‌های رایگان در دسترس استفاده می‌شود. مدل متنی و مدل بینایی جداگانه انتخاب و قابلیت‌های هر مدل (متن، تصویر، JSON mode و محدودیت‌ها) پیش از استفاده ثبت می‌شود. Embedding در صورت امکان با پروفایل محلی BGE-M3 باقی می‌ماند تا به پشتیبانی embedding در OpenRouter وابسته نشود.

### SMS
`SMS_PROVIDER=demo` فقط برای محیط محلی/آزمایشی باقی می‌ماند. آزمون باید تحویل کد OTP، محدودیت دفعات ارسال، انقضا، تلاش ناموفق و عدم افشای کد در Production را پوشش دهد.

## 4. اصلاحات انجام‌شده در شروع کار

| Commit | تغییر | وضعیت |
|---|---|---|
| `e816da9cf018e67bbec8c6e5cdd6d9db201c31a9` | فعال‌سازی CI برای Push به `gpt` و `workflow_dispatch` | ثبت شده |
| `448aa9cde468387fd36f030652c2702d41a2d956` | فعال‌سازی Backup/Restore drill برای `gpt` | ثبت شده |
| `98220c0e4ebde27dbbb0e4e486f8ea961250509a` | اصلاح شناسه خودکار جدول آزمایشی PostgreSQL | ثبت شده |
| `b4b0f0b9cfa34dbc44920a1da6e0ce65489cd87e` | ارسال فایل‌های storage در بکاپ S3 و جلوگیری از دنبال‌کردن symlink | ثبت شده |
| `05699cf1995a2eca405cf0cc0ccda02836378c43` | افزودن تست برای کامل‌بودن بکاپ راه دور | ثبت شده |
| `84364dd0d29151c80e902fdcb2c1bc2321c467b9` | تشخیص URLهای PostgreSQL نوع SQLAlchemy و نرمال‌سازی برای pg_dump/pg_restore | ثبت شده |
| `b2db40ff5f3fa862c6655815631459afb298d0ae` | پین‌کردن ابزارهای Backup drill روی PostgreSQL 16 | ثبت شده؛ CI در حال اجرا/تأیید |

## 5. یافته‌های اولیه تأییدشده

1. CI اولیه، Push مستقیم به `gpt` را پوشش نمی‌داد؛ triggerها اصلاح شدند.
2. تست PostgreSQL از `INTEGER PRIMARY KEY` بدون identity استفاده می‌کرد؛ تعریف ستون به identity اصلاح شد.
3. سرویس Backup فقط `postgresql://` و `postgres://` را تشخیص می‌داد و URL متداول `postgresql+asyncpg://` را اشتباهاً SQLite فرض می‌کرد؛ تشخیص و تبدیل URL برای ابزارهای libpq اصلاح شد.
4. ابزار apt روی runner نسخه جدیدتری از pg_dump/pg_restore از PostgreSQL 16 نصب می‌کرد و dump تولیدشده دستور ناسازگار `SET transaction_timeout` داشت؛ workflow به ابزارهای داخل image نسخه 16 پین شد.
5. تابع ارسال Backup به S3، manifest و dump دیتابیس را می‌فرستاد اما فایل‌های `storage/` را ارسال نمی‌کرد؛ ارسال فایل‌ها با حفظ مسیر نسبی اضافه شد و تست اختصاصی نوشته شد.

## 6. جریان‌های کاری باقی‌مانده

### A. تثبیت زیرساخت و CI
- سبزکردن Backup/Restore drill و suite اصلی روی آخرین SHA شاخه.
- رفع هر شکست واقعی، بدون حذف تست.
- بررسی Workflow بصری و فعال‌سازی اجرای کنترل‌شده آن.
- بررسی lockfileها و تکرارپذیری نصب.

### B. ممیزی Backend و دیتابیس
- قراردادهای API، خطاها، احراز هویت، RBAC، CSRF، rate limit و scope مالکیت.
- تراکنش‌ها، idempotency، دفترکل اعتبارها و کیف پول پیامک.
- Migration graph، schema drift، ایندکس‌ها و query performance.
- اتصال Supabase در محیط آزمایشی و تست Migration/pgvector.

### C. هوش مصنوعی و RAG
- پیکربندی OpenRouter و انتخاب مدل‌های رایگان متناسب با قابلیت‌ها.
- آزمون timeout، retry، circuit breaker، failover و ثبت هزینه/مصرف.
- کیفیت retrieval، grounding، ارجاع صفحه، کنترل منبع رسمی/مکمل و Answer Verification.
- بررسی مسیرهای تصویر، صوت، OCR، embedding و ingestion.

### D. Frontend و UI/UX
- یکپارچگی Layout، توکن‌ها، کامپوننت‌ها، رنگ و تایپوگرافی.
- تم روشن/تاریک، RTL/LTR، موبایل/تبلت/دسکتاپ و touch target.
- وضعیت‌های loading/empty/error/success/offline، دسترس‌پذیری و navigation.
- یکپارچه‌سازی API client و رفتار 401/403/422/500.
- تست Playwright واقعی و گزارش screenshot؛ تست Vitest به‌تنهایی جایگزین E2E نیست.

### E. عملیات و مستندات
- Backup/Restore کامل DB و فایل‌ها، S3، retention و restore drill.
- Logging، metrics، alerting، health checks و runbook.
- راهنمای نصب محلی، Docker، Supabase، OpenRouter، Demo SMS و Production.
- به‌روزرسانی ماتریس وضعیت و گزارش نهایی با محدودیت‌های صریح.

## 7. معیار پایان

کار فقط وقتی «کامل» گزارش می‌شود که:
- همه مسیرهای حیاتی دارای تست مناسب باشند؛
- Backend tests، Migration/schema checks، Frontend lint/tests/build و Backup/Restore drill روی آخرین Commit سبز باشند؛
- تست E2E مرورگری اجرا شده باشد یا محدودیت آن صریحاً باز بماند؛
- Supabase و OpenRouter در محیط آزمایشی واقعی آزموده شده باشند، یا عدم دسترسی به Secretها مانع اعلام شود؛
- هیچ داده واقعی Production دست‌کاری نشده باشد؛
- گزارش نهایی شامل SHAها، نتایج Pass/Fail/Skip، ریسک‌های باز، دستور اجرا و گام‌های انتشار باشد.

**وضعیت نهایی در زمان ایجاد سند:** هیچ ادعایی مبنی بر تکمیل پروژه یا آمادگی Production وجود ندارد.

## 8. وضعیت به‌روزشده — 2026-12-08

### تغییرات کد و امنیت

- تمام تغییرات این مرحله فقط روی شاخه `gpt` ثبت شده‌اند؛ `main` دست‌نخورده است.
- مهاجرت API در ۷ گام، در مجموع ۱۲۹ فراخوانی خام در ۲۱ پنل/ناحیه را به `apiClient` منتقل کرده است.
- فایل `frontend/components/admin/useAdminBooksState.ts` نیز با نسخهٔ مهاجرت‌یافتهٔ `main` همگام شد؛ SHA فایل در دو شاخه اکنون یکسان است.
- RAG: در مسیر strict کتاب‌محور، شکست/عدم دسترسی به اعتبارسنجی دیگر پاسخ را عبور نمی‌دهد؛ در دسترس نبودن بررسی با 503 متوقف می‌شود و شماره صفحهٔ صریح پاسخ با citationهای تحویلی تطبیق داده می‌شود.
- Rate limiting: پیاده‌سازی Redis از `INCR + EXPIRE` به Lua sorted-set sliding window اتمیک با زمان Redis تغییر کرد؛ درخواست ردشده وارد پنجره نمی‌شود.
- Production guard اکنون `RATE_LIMIT_FAILURE_MODE=fail_closed` را الزامی می‌کند؛ مقدار نامعتبر هم fail-open نمی‌شود.
- تست‌های رگرسیون برای RAG، مرز پنجرهٔ rate limit، fail-open در Production و mode نامعتبر اضافه شده‌اند.
- راهنمای OpenRouter و الزامات secrets در `docs/OPENROUTER_SETUP.md` ثبت شده‌اند. هیچ API Key واقعی هنوز به محیط داده نشده و درخواست واقعی OpenRouter اجرا نشده است.
- پیامک واقعی فعال نشده؛ حالت Demo/Mock مطابق تصمیم پروژه باقی مانده است.

### CI و QA

- آخرین CI: [run 48096945808](https://github.com/mahakas/test01/actions/runs/48096945808) روی commit `6e10e4f6ec4d6027eb180217c99e8c99336e7a92`.
  - Frontend lint: موفق
  - Frontend unit tests: موفق
  - Frontend production build: موفق
  - Migration از revision فعلی Supabase تا head شاخه: موفق
  - `alembic check`: موفق
  - Backend test suite: هنگام آخرین بررسی در حال اجرا؛ نتیجه نهایی هنوز ثبت نشده است.
- آخرین Visual QA: [run 48096945834](https://github.com/mahakas/test01/actions/runs/48096945834)، در حال اجرا.
- اجرای Visual QA قبلی [run 48091831132](https://github.com/mahakas/test01/actions/runs/48091831132) موفق بود و artifact تصویری حدود 25.5 MB تولید کرد.
- Backup/Restore drill: [run 48095851590](https://github.com/mahakas/test01/actions/runs/48095851590) موفق بود.
- Workflowها به concurrency و path filters مجهز شده‌اند تا اجرای تکراری بی‌دلیل کمتر شود.

### ممیزی Supabase

- پروژه `jmqgzaqydvkjysqlaloe` از حالت توقف خارج و `ACTIVE_HEALTHY` شد؛ PostgreSQL 17.11، پلن Free، region `us-west-2`.
- ممیزی دیتابیس فقط‌خواندنی بود؛ هیچ schema، policy، grant یا row تغییر داده نشده است.
- ۴۱ جدول public وجود دارد؛ RLS روی همه فعال است، اما فقط دو Policy برای خواندن `grades` و `majors` تعریف شده‌اند. ۳۹ جدول بدون Policy به‌صورت fail-closed از Data API قابل دسترسی نیستند.
- revision فعلی Alembic در دیتابیس `b3c4d5e6f7a8` است و schema از کد فعلی عقب است؛ جداولی مانند `ai_providers`, `feature_model_routes`, `ai_audit_logs`, `user_quotas`, `ai_credit_ledger`, `answer_verification_policies`, `agent_definitions`, `classrooms` و `parent_school_courses` موجود نیستند.
- `vector` (pgvector) نصب است. هیچ Supabase Edge Function مستقر نیست.
- ۰ کاربر Auth، ۰ کاربر public، ۰ کتاب، ۰ صفحه کتاب، ۰ embedding، ۰ session، ۰ تراکنش پرداخت و ۰ Storage object مشاهده شد؛ داده‌های seed و تنظیمات آموزشی/پلن/صورتحساب وجود دارند و باید حفظ شوند.
- هیچ Critical security issue گزارش نشد. هشدارهای باقی‌مانده: event-trigger تابع `public.rls_auto_enable()` با SECURITY DEFINER، دو duplicate index، چهار FK بدون index و ۵۱ unused-index notice. تابع event-trigger دستکاری نشده؛ unused-indexها به‌دلیل فعالیت کم دیتابیس مبنای حذف قرار نگرفته‌اند.
- پلن Free بکاپ روزانه خودکار ندارد و ممکن است پس از بی‌فعالیتی پروژه را pause کند؛ برای Production باید محدودیت‌های پلن بازبینی شود.

### Workflowهای آمادهٔ دیتابیس

- `.github/workflows/supabase-pre-migration-backup.yml`: تهیه dump با PostgreSQL 17، اعتبارسنجی archive، رمزگذاری AES-256 و بارگذاری Artifact رمز‌شده.
- `.github/workflows/supabase-apply-alembic-migrations.yml`: اجرای دستی Migration فقط روی `gpt`، با ورودی اجباری `backup_confirmed=true`، کنترل revision شروع و اجرای `alembic upgrade head` و `alembic check`.
- هر دو Workflow به secretهای GitHub نیاز دارند:
  - `SUPABASE_DB_URL`: connection URI دیتابیس؛ ترجیحاً Session Pooler با SSL.
  - `BACKUP_PASSPHRASE`: رمز قوی حداقل ۲۴ کاراکتری برای رمزگذاری فایل بکاپ.
- این secrets هنوز تنظیم نشده‌اند؛ به همین دلیل بکاپ و Migration واقعی Supabase هنوز اجرا نشده‌اند.

## 9. کارهای باز و ترتیب ادامه

1. **تکمیل CI جاری:** منتظر نتیجه Backend suite و Visual QA بمان؛ هر failure را اصلاح و دوباره تست کن.
2. **بکاپ Supabase:** کاربر باید `SUPABASE_DB_URL` و `BACKUP_PASSPHRASE` را در GitHub → Settings → Secrets and variables → Actions تنظیم کند. هیچ‌کدام نباید در چت ارسال شوند.
3. **اجرای بکاپ:** Workflow `supabase-pre-migration-backup` را روی شاخه `gpt` اجرا کن؛ Artifact رمز‌شده را دانلود و خارج از GitHub نگهداری کن.
4. **ارتقای دیتابیس:** پس از تأیید بکاپ، Workflow `supabase-apply-alembic-migrations` را با `backup_confirmed=true` اجرا کن؛ سپس جداول، revision، schema parity و Supabase advisors را دوباره بررسی کن.
5. **OpenRouter:** پس از آماده‌شدن schema، secrets محیط اجرا را تنظیم کن: `LLM_BASE_URL`, `LLM_API_KEY`, `VISION_MODEL_A`, `VISION_MODEL_B`, `VISION_MODEL_PRIMARY` و `SECRET_KEY` پایدار و قوی. کلید فقط در Secret Manager یا Provider Vault وارد شود؛ سپس Probe واقعی و تست کیفیت فارسی/تصویر/JSON/fallback اجرا شود.
6. **تکمیل API audit:** raw fetchهای باقی‌مانده را دوباره بشمار؛ موارد ضروری مانند upload/download/blob و احراز هویت را از مواردی که باید به `apiClient` منتقل شوند تفکیک کن.
7. **QA نهایی:** artifactهای تصویری را بررسی کن، مشکلات UI/UX و دسترس‌پذیری را اصلاح کن و CI/Visual QA/Backup drill را روی آخرین commit سبز نگه دار.
8. **انتشار:** هیچ merge به `main` و هیچ Production deploy بدون تأیید جداگانه انجام نشود.


## 10. ممیزی تکمیلی و سخت‌سازی مجوزهای Data API — 2026-12-08

### یافته‌های تأییدشده
- بررسی مجدد pg_policies نشان داد تنها Policyهای موجود در schema عمومی مربوط به grades و majors هستند و هر دو فقط SELECT عمومی دارند.
- تابع public.rls_auto_enable() یک event-trigger function با SECURITY DEFINER و search_path=pg_catalog است. ACL فعلی پیش از Migration جدید شامل EXECUTE برای PUBLIC و نقش‌های Supabase بود.
- revision واقعی Supabase همچنان b3c4d5e6f7a8 است؛ این بررسی فقط‌خواندنی بود و تابع، ACL یا داده‌های واقعی تغییر نکردند.
- در production guard کنترل‌های CSRF، Redis اجباری، rate-limit fail-closed، wildcard host و قدرت SECRET_KEY و AUTH_SECRET وجود دارند. تنظیمات واقعی Production هنوز با secrets محیط استقرار ارزیابی نشده‌اند.

### Migration سخت‌سازی
- Migration جدید: backend/alembic/versions/1b2c3d4e5f60_supabase_public_api_privilege_hardening.py
- والد: 0a1b2c3d4e5f
- تغییرات: لغو grantهای مستقیم anon/authenticated روی جداول و sequenceهای public، حفظ SELECT روی grades/majors، لغو EXECUTE تابع event-trigger از PUBLIC و نقش‌های API، و محدودسازی default privileges برای role اجراکننده Alembic.
- downgrade عمداً grantهای گسترده قبلی را بازنمی‌گرداند؛ بازگرداندن دسترسی باید با Migration forward و Policy مشخص انجام شود.
- CI اکنون role fixtureهای Supabase را ایجاد و privilege boundary جداول خصوصی، جداول عمومی آموزشی و جدول‌های آتی را آزمایش می‌کند.

### آخرین اعتبارسنجی
- آخرین commit مشاهده‌شده شاخه gpt: bd1be9dca40c73b10f8b7b4cf5336c2accb694d6.
- CI: https://github.com/mahakas/test01/actions/runs/48099117401
  - Frontend lint/tests/build: موفق.
  - Fresh PostgreSQL migrations: موفق.
  - Upgrade از revision واقعی Supabase تا head: موفق.
  - Supabase Data API privilege boundary test: موفق.
  - Schema/ORM check و Backend suite: هنوز در حال اجرا هنگام آخرین بررسی؛ نتیجه نهایی ثبت نشده است.
- Visual QA: https://github.com/mahakas/test01/actions/runs/48099117362 موفق.
- Migration امنیتی جدید هنوز روی Supabase واقعی اجرا نشده است؛ ACL واقعی تابع event-trigger در بررسی مجدد همچنان دست‌نخورده بود.

### ترتیب بعدی
1. دریافت نتیجه نهایی Backend suite و schema check در run فوق؛ هر failure باید پیش از ادامه اصلاح شود.
2. تهیه و اعتبارسنجی بکاپ رمز‌شده Supabase با Workflow موجود؛ secrets فقط در GitHub Actions و هرگز در چت.
3. بازبینی دقیق Migration جدید و اجرای آن فقط پس از بکاپ قابل بازیابی.
4. پس از Migration، بررسی مجدد grants، function ACL، RLS policies، Alembic head، جدول‌ها و Supabase advisors.
5. ادامه ممیزی API/auth/CSRF/RBAC، مسیرهای upload، دسترسی فایل‌ها، RAG citations و UX؛ بدون تغییر Production و بدون merge به main.


## 11. اصلاح شکست CI و هم‌ترازی تست Redis — 2026-12-08

### یافته از اجرای CI شماره 48099117401
- Frontend lint، unit tests و production build موفق بودند.
- Migration روی PostgreSQL تازه، ارتقا از revision دیتابیس Supabase، آزمون privilege boundary و schema/ORM check موفق بودند.
- Backend suite با ۱۱ شکست، ۸۸۸ موفق و ۴ تست Skip پایان یافت.
- ۱۰ شکست ناشی از اجرای Migration مخصوص PostgreSQL روی SQLite در تست‌های زنجیره Migration بود؛ خطای ثبت‌شده `sqlite3.OperationalError: near "DO": syntax error`.
- یک شکست مستقل در تست Redis رخ داد: تست از `GET` برای خواندن کلید محدودکننده استفاده می‌کرد، درحالی‌که پیاده‌سازی جدید rate limiter کلیدها را به‌صورت Redis Sorted Set ذخیره می‌کند؛ Redis پاسخ WRONGTYPE می‌داد.

### اصلاحات ثبت‌شده
- Commit `bfa6ffda0bfee36b16fd5515df85067e35401914`: Migration سخت‌سازی ACL اکنون فقط در PostgreSQL اجرا می‌شود؛ SQLite به‌عنوان محیط تست schema-only بدون تغییر باقی می‌ماند.
- Commit `b7cd3a919e46ecde9fce42e96010cce23d8814b2`: تست Redis با `ZCARD` شمارنده Sorted Set را بررسی می‌کند و انتظار آن با sliding-window اتمیک هم‌راستا شده است.
- این تغییرات منطق محدودیت درخواست یا مرز امنیتی Data API را تضعیف نمی‌کنند.

### اعتبارسنجی پس از اصلاح
- CI و Visual QA جدید پس از Commit اول شروع شدند؛ اجرای کامل روی آخرین SHA باید پس از Commit دوم نیز تأیید شود.
- تا ثبت نتیجه اجرای جدید، وضعیت Backend suite و CI نهایی «در انتظار» است.


## 12. بازطراحی هویت بصری و ممیزی اولیه UI — 2026-12-08

### مبنای تحقیق و تصمیم طراحی
- هویت بصری پیش‌فرض از Mint/Teal به **Darsyar Indigo** تغییر کرد: نیلی عمیق به‌عنوان رنگ کنش اصلی، آبی-فیروزه‌ای به‌عنوان رنگ ثانویهٔ اطلاعاتی، کهربایی برای تأکیدهای محدود، و سطوح خنثی با ته‌رنگ سرد برای کاهش شلوغی بصری.
- حالت روشن: accent برابر `#4f46e5`، canvas برابر `#f5f6fc` و foreground برابر `#182033`.
- حالت تاریک: accent برابر `#a5b4fc`، canvas برابر `#11152a` و foreground برابر `#eef0ff`.
- فونت فارسی Vazirmatn حفظ شد؛ چون خوانایی متن فارسی و فرمول‌ها از تغییر تزئینی فونت مهم‌تر است.
- گرادیان‌های چندرنگ و سایه‌های سبز/صورتی قدیمی در پوستهٔ اصلی با سطوح آرام‌تر و وابسته به توکن‌های رنگ جایگزین شدند. پالت انتخابی کاربر همچنان از مسیر تنظیمات ظاهر قابل تغییر است.
- مرجع دسترس‌پذیری: WCAG 2.2 معیار 1.4.3 حداقل نسبت کنتراست 4.5:1 برای متن معمولی و 3:1 برای متن بزرگ را تعیین می‌کند؛ معیار 1.4.11 نیز برای نشانه‌های بصری معنادار کنترل‌ها و اجزای گرافیکی نسبت حداقل 3:1 می‌خواهد.
  - https://www.w3.org/TR/WCAG22/#contrast-minimum
  - https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html
- محاسبهٔ پالت اصلی: کنتراست متن سفید روی accent روشن حدود 6.29:1 و متن تیره روی accent تاریک حدود 8.90:1 است. این فقط آزمون جفت‌رنگ‌های اصلی است و به‌معنای تأیید کامل WCAG برای تمام صفحات نیست.

### ممیزی ساختار واقعی
- تعداد مسیرهای صفحه‌ای موجود در `frontend/app`: **۵۲ فایل `page.tsx`**.
- پنل مدیریت و آموزش: ۲۲ صفحه؛ شامل نمای کلی، نقش‌ها، کاربران، ارائه‌دهندگان، مدرسه والدین، مشاهده‌پذیری و ۱۶ مسیر کاتالوگ/آموزش.
- حساب کاربری: ۱۲ صفحه؛ شامل پروفایل، صورتحساب، ارتقا، مصرف، راهنما و تنظیمات عمومی/ظاهر/اعلان/حریم خصوصی/ذخیره‌سازی/سطل بازیافت.
- تجربه یادگیری و نقش‌ها: ۱۸ صفحه؛ شامل داشبورد، کلاس‌ها، حل عمیق، آزمون، فلش‌کارت، کتاب زنده، تسلط، اشتباهات، دفترچه، اعلان‌ها، والدین، برنامه‌ریز، پادکست، پیشرفت، مطالعه و معلم.
- زیرساخت UI مشترک از قبل وجود دارد: `tokens.css`، `ds-components.css`، `globals.css`، `interface-redesign.css`، `student-redesign.css`، `darsyar-theme.css` و primitives زیر `components/ui` مانند Button، Card، Field، Modal، PageHeader، StatCard، Table و States.
- مسئلهٔ اصلی اولیه نبودن Design System نبود؛ مشکل، انباشت لایه‌های قدیمی و جدید، overrideهای متعدد، رنگ‌های hardcoded باقی‌مانده و تفاوت میزان استفادهٔ صفحات از primitives مشترک بود.

### ماتریس ممیزی و وضعیت
| حوزه | یافتهٔ اولیه | وضعیت |
|---|---|---|
| مسیرها و گروه‌بندی صفحات | ۵۲ مسیر واقعی استخراج شد | انجام شد |
| توکن‌ها و پالت | پالت Mint قدیمی با هویت Indigo جایگزین شد | پیاده‌سازی اولیه |
| مهاجرت تنظیمات قدیمی | پیش‌فرض‌های دست‌نخوردهٔ Mint در هر دو حالت روشن/تاریک به Indigo مهاجرت می‌کنند؛ رنگ سفارشی کاربر حفظ می‌شود | پیاده‌سازی و تست افزوده شد؛ CI در انتظار |
| پوستهٔ مشترک | پس‌زمینه‌ها، sidebar، topbar و سطوح اصلی به توکن‌ها نزدیک‌تر شدند | پیاده‌سازی اولیه |
| کامپوننت‌های مشترک | primitives موجودند؛ میزان adoption و رفتار همهٔ صفحات هنوز ممیزی نشده | باز |
| پنل دانش‌آموز و معلم | shell و فایل CSS اختصاصی شناسایی شدند؛ بررسی صفحه‌به‌صفحه ادامه دارد | باز |
| پنل مدیریت | ۲۲ مسیر/صفحه و AdminSideNav شناسایی شدند | باز |
| حساب، والدین و تنظیمات | shell حساب برای پروفایل/تنظیمات مشترک است؛ پنل والد و مدرسه والدین نیز به آن متصل شدند | پیاده‌سازی اولیه؛ QA در انتظار |
| موبایل، تبلت، RTL و دسترس‌پذیری | ریشهٔ برنامه `lang=fa` و `dir=rtl` دارد؛ CSS breakpoint و focus-visible موجود است | آزمون جامع باز |
| Visual QA | اجرای تصویری برای commit نهایی تغییرات باید تکمیل و artifact بازبینی شود | در انتظار |

### تغییرات ثبت‌شده در کد
- `frontend/lib/preferences.ts`: preset پیش‌فرض Darsyar Indigo، swatchها و fallbackهای رنگ؛ مهاجرت محافظه‌کارانهٔ palette قدیمی فقط در صورت تطبیق دقیق مقادیر پیش‌فرض.
- `frontend/app/tokens.css`: توکن‌های سطح، متن، رنگ کنش، سایه و focus ring با پالت جدید هم‌تراز شدند.
- `frontend/app/darsyar-theme.css`: لایهٔ نهایی یکپارچه‌سازی سطوح روشن/تاریک و کاهش گرادیان‌های چندرنگ.
- `frontend/app/globals.css` و `frontend/app/student-redesign.css`: fallbackهای hardcoded رنگ کنش با Indigo هم‌تراز شدند.
- `frontend/components/AdminAppearancePanel.tsx` و `frontend/app/app/account/settings/appearance/page.tsx`: fallbackها و کنترل اصلاح خودکار کنتراست با پالت جدید هم‌تراز شدند.
- `frontend/components/PublicLandingPage.tsx`: صفحهٔ عمومی از توکن‌های مشترک canvas، ink، card، line و accent استفاده می‌کند و fallback آبی مستقل ندارد.
- `frontend/app/ds-components.css`: primitive مشترک دکمه با ارتفاع، فاصله، focus-visible و رفتار hover/active استاندارد شد.
- `frontend/app/app/parent/page.tsx` و `frontend/components/ParentSchoolWorkspace.tsx`: پنل والد و مدرسه والدین به پوستهٔ مشترک AccountShell منتقل شدند؛ ناوبری، جست‌وجو، اعلان‌ها و هدر حساب با سایر صفحات حساب هم‌راستا شد.
- `frontend/app/interface-redesign.css`: کنترل‌ها و layout دو بخش والدین با توکن‌های مشترک سطح، کادر، فاصله و focus تعریف شدند.
- `frontend/components/ParentSchoolWorkspace.tsx`: fallbackهای قدیمی آبی/خاکستری و رنگ‌های hardcoded برای حالت‌های هشدار/موفقیت به توکن‌های معنایی تبدیل شدند.
- `frontend/lib/preferences.ts`: focus ring به‌صورت پویا از رنگ accent انتخاب‌شدهٔ کاربر ساخته می‌شود؛ fallbackهای runtime نیز با Indigo هماهنگ شدند.
- `backend/app/services/account_service.py`: defaultهای سمت سرور به Indigo تغییر کردند؛ normalize فقط پالت‌های دقیقاً برابر با defaultهای قدیمی را در حالت خواندن مهاجرت می‌دهد و در حالت strict انتخاب صریح کاربر را حفظ می‌کند.
- `frontend/lib/preferences.ts`: مهاجرت سمت کلاینت اکنون پالت قدیمی Backend (`#177e77` / `#f7f9f8`) را نیز تشخیص می‌دهد؛ داده‌های سفارشی تغییر نمی‌کنند.
- `frontend/components/ExamsWorkspace.tsx`, `ExamRunner.tsx` و `frontend/app/globals.css`: رنگ آبی hardcoded و borderهای سیاه/شفاف به توکن‌های semantic تبدیل شدند.
- `frontend/e2e/visual-qa.spec.ts`: diagnostics اکنون رنگ accent و canvas واقعی، URL پاسخ‌های HTTP ناموفق و requestهای fail شده را ثبت می‌کند؛ برای پالت پیش‌فرض نیز assertion دارد.
- `frontend/tests/DesignSystem.test.tsx`: تست‌های قرارداد پالت، نسبت کنتراست و مهاجرت تنظیمات قدیمی/حفظ رنگ سفارشی اضافه شدند.

### وضعیت اعتبارسنجی
- آخرین commit کد UI در زمان ثبت این بخش: `088e3c0480ae34dcaaa3b3c9f21926526ceefefc`.
- اجرای اولیهٔ CI روی SHA `e3dce5a1d0386df62efff058f710918b3f446e97` پنج شکست تست داشت: سه تست ParentPortal به‌دلیل fixture ناقص preferences و دو تست ParentSchool به‌دلیل mock نشدن Next Router. این نقص در تست‌ها اصلاح شد؛ رفتار runtime برای پنهان‌کردن خطا تغییر داده نشد.
- اجرای CI پس از هم‌راستاسازی defaultهای Backend: [run 48110655039](https://github.com/mahakas/test01/actions/runs/48110655039) روی SHA `088e3c0480ae34dcaaa3b3c9f21926526ceefefc`: Frontend lint، **۶۳ فایل تست و ۳۸۷ تست** و Next.js production build موفق‌اند. Migration روی PostgreSQL تازه، ارتقا از revision Supabase، privilege boundary و ORM schema check نیز موفق‌اند؛ backend suite هنوز در جریان است.
- اجرای Visual QA پیشین [run 48107086993](https://github.com/mahakas/test01/actions/runs/48107086993) شامل ۱۶۰ تصویر و ۱۸ تست موفق بود، اما تصاویر نشان دادند defaultهای قدیمی Backend هنوز accent روشن را سبز نگه می‌دارند؛ این ریشه در run بعدی اصلاح شد.
- Visual QA جدید: [run 48110655070](https://github.com/mahakas/test01/actions/runs/48110655070) روی SHA نهایی جاری؛ seed، build و start backend/frontend موفق‌اند، اما نصب Chromium هنوز در جریان است و تصاویر جدید هنوز تولید نشده‌اند. هیچ نتیجهٔ ناتمامی Pass اعلام نمی‌شود.
- اجرای قبلی Visual QA روی commit `b7cd3a919e46ecde9fce42e96010cce23d8814b2` موفق بود، اما جایگزین QA تغییرات جدید نیست.
- هیچ ادعایی مبنی بر تکمیل بازطراحی همهٔ ۵۲ صفحه یا تأیید کامل دسترس‌پذیری مطرح نیست؛ مرحلهٔ بعدی مهاجرت تدریجی صفحات به primitives مشترک و تست صفحه‌به‌صفحه است.

## 13. نتایج Visual QA و اصلاح مسیر دریافت کتاب‌های آزمون — 2026-12-08

### بازبینی artifact تصویری
- اجرای Visual QA موفق: [run 48110655070](https://github.com/mahakas/test01/actions/runs/48110655070)، commit `088e3c04`.
- artifact شامل **۱۶۰ تصویر** برای نقش‌ها/صفحات پوشش‌داده‌شده، دو حالت روشن/تاریک و دو viewport دسکتاپ/موبایل است.
- diagnostics: صفر مورد horizontal overflow؛ ۸۰ تصویر روشن با accent/canvas صحیح (`#4f46e5` / `#f5f6fc`) و ۸۰ تصویر تاریک با (`#a5b4fc` / `#11152a`).
- ۱۲ مورد پاسخ ناموفق API در diagnostics ثبت شد (در ۳ endpoint و تکرار در دو حالت رنگ و دو viewport):
  1. `GET /api/v1/books` → 404 در صفحهٔ آزمون.
  2. `GET /api/v1/admin/books/2/pages/1/image` → 404 در دادهٔ آزمایشی صفحهٔ کتاب.
  3. `GET /api/v1/admin/providers/local-bge-readiness` → 500 در محیط Visual QA.
- این موارد را از مشکلات بصری تفکیک می‌کنیم؛ Visual QA قبلی صرفاً screenshot/diagnostics داشت و به‌تنهایی تضمین سلامت تمام APIها نبود.

### اصلاح آزمون‌ها
- ریشهٔ 404 صفحهٔ آزمون مشخص شد: فرانت‌اند endpoint قدیمی `/api/v1/books` را بدون grade می‌خواند، درحالی‌که API رسمی کتاب‌ها `/api/v1/curriculum/books` است و `grade_number` اجباری دارد؛ شاخه/رشته/سال تحصیلی نیز باید با پروفایل تحصیلی دانش‌آموز هم‌خوان باشند.
- Commit `b32fe8dd5a9966c8e800842ccf162f2d2a0b9084`: `ExamsWorkspace` اکنون ابتدا پروفایل تحصیلی را با `/api/v1/account/academic-profile` می‌خواند و سپس فقط با queryهای معتبر `/api/v1/curriculum/books` را فراخوانی می‌کند. در پروفایل ناقص، درخواست نامعتبر کتاب ارسال نمی‌شود و پیام راهنمای ثبت پایه نمایش داده می‌شود.
- Commit `ec58de63d515c48f6c030e92c43bf1ae32fe8812`: دو تست برای ساخت query صحیح از پروفایل و جلوگیری از درخواست کتاب در پروفایل ناقص افزوده شد.
- این تغییر روی شاخه `gpt` است؛ هیچ merge یا تغییر در `main` انجام نشده است.

### اعتبارسنجی جاری
- CI: [run 48124040008](https://github.com/mahakas/test01/actions/runs/48124040008) روی commit `b32fe8dd`؛ در زمان ثبت این یادداشت در حال اجرا بود.
- Visual QA: [run 48124040166](https://github.com/mahakas/test01/actions/runs/48124040166) روی همان commit؛ در زمان ثبت این یادداشت در حال اجرا بود.
- نتایج نهایی این دو اجرا باید پس از اتمام بررسی و در همین سند ثبت شوند.

### کارهای باز مرتبط
- endpoint readiness محلی BGE باید با traceback محیط Visual QA بررسی شود؛ readiness باید در نبود Python/model به‌صورت وضعیت `ready=false` و issues پاسخ دهد، نه 500.
- seed تصویری باید فایل واقعی تصویر صفحه را در مسیر storage بسازد یا دادهٔ BookPage را به منبع موجود اشاره دهد؛ fixture نباید به مسیر تصویری غایب ارجاع دهد.
- Visual QA باید پس از اصلاح این دو fixture دوباره اجرا شود و تعداد پاسخ‌های ناموفق API به صفر برسد؛ خطاهای واقعی نباید صرفاً از diagnostics حذف شوند.

### اصلاحات تکمیلی fixture و readiness
- Commit `ccf207ddcc31bc763fc5fbb6425cbed61fcc15a1`: seed تصویری اکنون PNG واقعی و مسیر مطلق معتبر برای تصاویر صفحات آزمایشی می‌سازد؛ 404 مربوط به فایل تصویر غایب باید در Visual QA بعدی برطرف شود.
- Commit `5fce4a187de1c4b796542133005e219cb1b44fbb`: readiness محلی BGE در برابر dimension نامعتبر و خطاهای محیط فایل/مدل مقاوم‌تر شد تا وضعیت ناآمادگی به‌صورت diagnostic برگردد.
- Commit `d3e0dfbb14de00e071109fe6cadc8c23d66dfa92`: تست‌های جدید برای dimension نامعتبر و خطای دسترسی به cache مدل اضافه شدند.
- هنوز traceback اجرای 500 قبلی در دسترس نیست؛ بنابراین این hardening را رفع قطعی علت آن 500 تلقی نمی‌کنیم. نتیجهٔ اجرای Visual QA جدید باید بررسی شود و اگر 500 باقی ماند، لاگ backend همان اجرا بررسی خواهد شد.


## 12. ادامه کار در شاخهٔ درخواستی و اصلاح ButtonLink — 2026-12-08

- مالک پروژه تأکید کرد تمام اصلاحات فقط روی شاخهٔ `gpt` انجام شوند.
- شاخهٔ `gpt` حفظ شد؛ هیچ reset، force-push یا جایگزینی تاریخچه انجام نشد.
- اصلاح ButtonLink که ابتدا در شاخهٔ موقت دیگری آماده شده بود، مستقیماً و به‌صورت دو commit مستقل روی `gpt` اعمال شد:
  - `3f12d687990aa8aa0f3dac442f48ab48e8db1249`: اعمال واقعی `loading` و `disabled` در ButtonLink، جلوگیری از navigation و click handler در وضعیت unavailable، و افزودن semantics دسترس‌پذیری.
  - `cbdf92be84d1c1c77613ed1830fc8b6b2f8c7f5f`: افزودن تست‌های رگرسیون برای loading و disabled.
- Workflow اصلی CI از قبل push روی `gpt` را پوشش می‌دهد؛ اجرای جدید CI با SHA بالا شروع شده است: https://github.com/mahakas/test01/actions/runs/48157543545
- Visual QA نیز برای همین SHA شروع شده است: https://github.com/mahakas/test01/actions/runs/48157543577
- PR شمارهٔ 44 که از شاخهٔ اشتباه `gpt-overhaul` به `main` باز شده بود، بدون merge بسته شد؛ اصلاحات آن روی `gpt` بازاعمال شده‌اند.
- این تغییر محدود، به‌معنای تکمیل ممیزی کل پروژه نیست. Backend، سایر صفحات و مسیرهای کاربری، responsive، دسترس‌پذیری، امنیت، کارایی، عملیات و E2E همچنان باید مرحله‌به‌مرحله بررسی و اصلاح شوند.
- `main` همچنان بدون تغییر باقی مانده است.


## 13. سخت‌سازی دسترس‌پذیری Drawerهای دانش‌آموز و مدیریت — 2026-12-08

### یافته
- هوک مشترک `frontend/lib/useNavDrawer.ts` فوکوس را به دکمهٔ بستن منتقل و Escape را مدیریت می‌کرد، اما Tab و Shift+Tab را داخل Drawer محصور نمی‌کرد؛ در نتیجه فوکوس صفحه‌کلید می‌توانست به محتوای پشت منوی باز منتقل شود.
- در `AdminSideNav` تابع `onClose` به‌صورت inline ساخته می‌شد و چون در dependencyهای effect بود، با هر render می‌توانست effect را teardown/re-run کند و فوکوس را زودتر از بسته‌شدن Drawer بازگرداند.
- این رفتار در هر دو Drawer دانش‌آموز و مدیریت از یک hook مشترک استفاده می‌شود؛ اصلاح در همان نقطهٔ مشترک انجام شد.

### تغییرات ثبت‌شده روی شاخه gpt
- `b6f687af8082bfc7113e8a2e4ec4e99d5f6fda42`: اضافه‌شدن focus trap برای Tab/Shift+Tab، انتقال فوکوس به اولین/آخرین کنترل در صورت خروج، نگهداری آخرین callback در ref و جلوگیری از restart شدن effect صرفاً به‌دلیل تغییر هویت callback.
- `67d4d63fd43ee32a1d50b747f66e178e57a57255`: تست‌های جدید برای wrap شدن Tab، Shift+Tab، خروج فوکوس، و به‌روزرسانی callback در زمان باز بودن Drawer.
- `422af02a7a040633a2e8d8e6484a8590d822fb03`: اتصال root ref منوی دانش‌آموز به hook.
- `a82ca19d1723739dbeb3da676d11b8a06bcc91c8`: افزودن ref و tabIndex قابل فوکوس به aside دانش‌آموز.
- `0490e4a3254121e87f928ef767107187501e8ec1`: اتصال root ref منوی مدیریت به hook.
- همهٔ تغییرات فقط روی شاخه `gpt` هستند؛ `main` تغییر نکرده است.

### اعتبارسنجی
- CI برای آخرین SHA یعنی `0490e4a3254121e87f928ef767107187501e8ec1` آغاز شده است:
  - https://github.com/mahakas/test01/actions/runs/48158324320
- Visual QA برای همان SHA آغاز شده است:
  - https://github.com/mahakas/test01/actions/runs/48158324377
- اجرای CIهای بین commitهای متوالی به‌دلیل concurrency و ورود commit جدید لغو شده‌اند؛ نتیجهٔ معتبر فقط اجرای نهایی روی آخرین SHA خواهد بود.
- تا ثبت نتیجهٔ نهایی CI و Visual QA، این اصلاحات «ثبت‌شده و در انتظار اعتبارسنجی» محسوب می‌شوند.
