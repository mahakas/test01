# راه‌اندازی OpenRouter برای محیط آزمایشی درسیار

**وضعیت:** راهنمای آماده‌سازی؛ اتصال واقعی تا زمان ثبت API Key و اجرای Probe تأییدشده محسوب نمی‌شود.

## 1. مقادیر اتصال

**پیش‌نیاز راه‌اندازی backend:** تنظیمات Pydantic فعلی همچنان این متغیرهای محیطی را اجباری می‌داند: `DATABASE_URL`، `LLM_BASE_URL`، `LLM_API_KEY`، `VISION_MODEL_A`، `VISION_MODEL_B` و `VISION_MODEL_PRIMARY`. بنابراین صرفاً ساخت Provider در پنل مدیریت برای شروع backend کافی نیست. مقادیر fallback را در Secret Manager محیط استقرار قرار بده؛ کلید واقعی فقط در Secret Manager یا Provider Vault امن نگهداری شود، نه در فایل tracked یا Git.


- نوع Provider در پنل مدیریت: `openai_compatible`
- نام پیشنهادی: `OpenRouter`
- Base URL: `https://openrouter.ai/api/v1`
- قابلیت‌ها: ابتدا `chat` و `vision`؛ قابلیت‌های دیگر فقط پس از Probe جداگانه فعال شوند.
- کلید API: فقط در فرم امن Provider در پنل مدیریت وارد شود؛ هرگز در Git، فایل مستندات یا پیام چت قرار نگیرد.

کلیدهای Provider در کد با Fernet رمز می‌شوند و مقدار plaintext از API فهرست Providerها برگردانده نمی‌شود. کلید رمزنگاری از `SECRET_KEY` مشتق می‌شود؛ بنابراین `SECRET_KEY` باید قوی، پایدار و پشتیبان‌گیری‌شده باشد. تغییر آن بدون برنامهٔ مهاجرت/ثبت مجدد کلیدهای Provider باعث می‌شود کلیدهای قبلی قابل رمزگشایی نباشند.

## 2. مدل‌های رایگان برای Smoke Test

شناسه‌ها و قابلیت‌ها در زمان نگارش از صفحه‌های رسمی OpenRouter بررسی شده‌اند؛ فهرست و محدودیت مدل‌های رایگان تغییر می‌کند.

| کاربرد آزمایشی | Model ID | نکته |
|---|---|---|
| مدل چندوجهی و پاسخ ساختاریافته | `nvidia/nemotron-3.5-super-vl:free` | متن و تصویر؛ پشتیبانی از tool calling و JSON Schema |
| استدلال متنی | `nvidia/nemotron-3-ultra-550b-a55b:free` | مدل متنی؛ tool calling دارد اما `response_format` را پشتیبانی نمی‌کند |

منابع رسمی:
- [OpenRouter Free Models](https://openrouter.ai/collections/free-models)
- [Nemotron 3.5 Super VL (free)](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free)
- [Nemotron 3 Ultra (free)](https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b:free)

مدل‌های رایگان OpenRouter محدودیت نرخ دارند؛ صفحهٔ رسمی در زمان بررسی سقف عمومی مدل‌های `:free` را ۲۰ درخواست در دقیقه و ۵۰ درخواست در روز اعلام می‌کرد. این ظرفیت برای تست و نمونه‌سازی است، نه تضمین سرویس Production.

**حریم خصوصی:** تا زمان بررسی قرارداد نگهداری داده و شرایط ارائه‌دهنده، هیچ اطلاعات هویتی دانش‌آموز، شماره تماس، محتوای خصوصی یا دادهٔ محرمانه‌ای به endpoint رایگان ارسال نشود. داده‌های تست باید ناشناس و حداقلی باشند.

## 3. مراحل پیکربندی

1. در OpenRouter یک API Key بساز.
2. در پنل مدیریت درسیار، بخش Providerها، یک Provider جدید با نوع `openai_compatible` بساز.
3. Base URL را روی `https://openrouter.ai/api/v1` بگذار و کلید را در فیلد API Key وارد کن.
4. برای شروع فقط قابلیت‌های `chat` و `vision` را فعال کن.
5. از گزینهٔ Test/Probe همان Provider استفاده کن؛ نتیجه، latency و model ID را ثبت کن.
6. در Model Routing، برای قابلیت‌های موردنیاز، مدل اصلی و fallback را جداگانه تعریف کن.
7. ابتدا با دادهٔ آزمایشی ناشناس، این مسیرها را بررسی کن: متن ساده، پاسخ JSON/structured، پیام چندمرحله‌ای، تصویر، timeout، rate-limit، failover و ثبت audit/هزینه.
8. پس از تأیید تست‌ها، مدل را برای ترافیک آزمایشی محدود فعال کن.

## 4. Embeddings

پروفایل پیش‌فرض پروژه `local_bge_m3` است. در این مرحله مسیر Embedding را به OpenRouter منتقل نکن؛ تغییر backend embedding می‌تواند فضای برداری را ناسازگار کند و نیازمند re-index و آزمون retrieval است.

## 5. معیار پذیرش

- Probe واقعی با پاسخ موفق و latency ثبت‌شده
- تأیید مدل برای قابلیت مورد استفاده (متن/تصویر/JSON/tool calling)
- تست timeout و 429 و رفتار fallback
- عدم افشای API Key در پاسخ API، log، خطا یا artifact
- تست فارسی و کیفیت آموزشی با مجموعهٔ سؤال‌های مرجع
- عدم ارسال PII یا دادهٔ محرمانه به مدل رایگان
- تأیید مستقل قبل از فعال‌سازی Production

**وضعیت فعلی:** API Key هنوز در اختیار محیط اجرا قرار نگرفته است؛ بنابراین هیچ درخواست واقعی OpenRouter از این مخزن ارسال یا تأیید نشده است.
