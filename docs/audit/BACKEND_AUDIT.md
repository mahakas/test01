# ممیزی کامل بک‌اند (`BACKEND_AUDIT.md`)

**فناوری‌ها:** FastAPI (async) · SQLAlchemy 2 (async) · Alembic · Pydantic v2 · Argon2id · Fernet (`cryptography`) · PyMuPDF · Redis (اختیاری در dev، اجباری در prod) · Qdrant / pgvector  
**حجم کد:** ۱۳۴ فایل در `backend/app/` (**۴۴٬۶۹۸ LOC**) · ۲۴ روتر (**۲۹۶ endpoint HTTP**) · ۷۰ سرویس · ۲۱ اسکریپت/Worker (۳٬۸۱۹ LOC) · ۶۸ فایل تست (**۷۳۹** `def test_*`، ۲۷٬۵۷۲ LOC).  
**وضعیت بررسی نحوی:** `py_compile` روی تمام ۱۳۴ فایل `backend/app/**/*.py` با **۰ خطا** گذرانده شد (`VERIFIED`). اجرای `pytest` محلی به دلیل نبود `.venv` مسدود (`BLOCKED`) است؛ آخرین CI (`47182000224`) روی کمیت `832ad24` در ۷ دقیقه و ۱۳ ثانیه `success` شده است.

---

## ۱. نقشه کامل ۲۴ روتر و ۲۹۶ Endpoint

| # | فایل روتر (`backend/app/api/`) | تعداد Route | گارد امنیتی اصلی | حوزه مسئولیت |
|---|---|---|---|---|
| 1 | `admin.py` (**۴٬۲۶۰ خط!**) | **۶۱** | `Depends(require_admin)` | نمای کلی، کتاب‌ها، صفحات، اینجست/بازپردازش، صورتحساب/پلن، ارائه‌دهندگان، مسیریابی، لاگ‌ها، بازخورد، staging physics3، نشست‌های legacy |
| 2 | `flashcards.py` | ۳۱ | کاربری (`require_student` / session) | دسته‌ها، کارت‌ها، مرور SM-2، جلسات مطالعه، گزارش خطا، خروجی CSV/Anki |
| 3 | `account.py` | ۲۰ | session کاربر | پروفایل، ترجیحات، فایل‌ها، نشست‌ها، رمز عبور، مصرف، خرید |
| 4 | `tutor.py` | ۲۰ | `require_student` | گفتگو، جریان SSE قابل‌بازیابی (`/stream`)، تاریخچه، پین جلسه، خلاصه |
| 5 | `admin_users.py` | ۱۶ | `Depends(require_admin)` | فهرست/جزئیات کاربر، تغییر نقش، سهمیه/کردیت، مسدودسازی، نشست‌ها، normalize |
| 6 | `phase5.py` | ۱۵ | `require_student` | `deep_solve`، `mistake_bank`، `mastery` |
| 7 | `phase6.py` | ۱۵ | `require_student` | `notebook` بلوکی، `living_book`، `web_visualize`، `tts` |
| 8 | `podcast.py` | ۱۵ | `require_student` | ساخت، وضعیت، پخش، بازخورد و پرسش پادکست |
| 9 | `auth.py` | ۱۴ | عمومی + Rate limit / session | ورود با رمز، OTP، ثبت‌نام، خروج، `/me` |
| 10 | `admin_catalog.py` | ۱۲ | `Depends(require_admin)` | CRUD کامل ۱۱ موجودیت کاتالوگ آموزشی ایران + archive/restore + overview |
| 11 | `curriculum.py` | ۱۲ | کاربری/عمومی | دوره‌ها، پایه‌ها، رشته‌ها، کتاب‌های در دسترس، تصاویر شکل‌ها (`/figures/`) |
| 12 | `kb.py` | ۱۲ | `Depends(require_admin)` | صف `kb_ingestion_jobs`، cancel/retry، recover-stale، استخراج شکل‌ها، reindex صفحه/فصل، benchmark |
| 13 | `phase5_admin.py` | ۸ | `Depends(require_admin)` | تنظیمات/override تسلط، بررسی `learning_evidence`، `action-logs` |
| 14 | `phase4_admin.py` | ۷ | `Depends(require_admin)` | مدیریت حافظه یادگیرنده، `concept-links`، جلسات گفتگو |
| 15 | `skills.py` | ۷ | `Depends(require_admin)` | مدیریت ۱۲ مهارت (Skills)، نسخه‌بندی، rollback، sandbox test |
| 16 | `capabilities.py` | ۶ | `require_admin` / read | مدیریت ۱۵ قابلیت (Capabilities) و Feature Flags |
| 17 | `plans.py` | ۵ | عمومی/کاربری | فهرست پلن‌ها، شروع پرداخت و verify (Zarinpal / Demo) |
| 18 | `exams.py` | ۴ | `require_student` | ساخت آزمون MCQ (A–D)، تحویل (بدون کلید پیش از ثبت!)، تصحیح، تاریخچه |
| 19 | `feedback.py` | ۴ | کاربری | ثبت بازخورد پاسخ (`wrong_answer`, `not_from_book`, `unclear`, `inappropriate`, `other`) |
| 20 | `academic_profile.py` | ۲ | `require_student` | خواندن و ذخیره خودخدمتی پایه/شاخه/زمینه/رشته |
| 21 | `learning_analytics.py` | ۲ | `require_student` | آمارهای تحلیلی یادگیرنده |
| 22 | `learning_progress.py` | ۲ | `require_student` | روند پیشرفت یادگیرنده |
| 23 | `phase6_admin.py` | ۲ | `Depends(require_admin)` | مدیریت کش `living_book` و `audio_cache` |
| 24 | `podcast_admin.py` | ۲ | `Depends(require_admin)` | آمار و مدیریت قسمت‌های پادکست |
| — | `main.py` | **۲** | عمومی | سلامت سیستم (`/health` و مسیر پایه) |
| **جمع** | **۲۴ روتر + `main.py`** | **۲۹۶** | — | **تمام روترهای ادمین دارای `Depends(require_admin)` هستند.** |

---

## ۲. احراز هویت، RBAC و یافته‌های حیاتی امنیتی/مجوزدهی

### نقاط قوت پیاده‌سازی‌شده
- **رمز عبور (`core/passwords.py`، ۱۳۴ خط):** هش **Argon2id** به همراه سیاست قدرت رمز؛ بدون ذخیره یا لاگ متن ساده.
- **OTP و پیامک (`services/sms_provider.py`):** پشتیبانی از `demo`، `kavenegar`، `sms_ir` و `webhook`.
- **نشست‌ها (`user_sessions`):** توکن‌های امضاشده با **HMAC** و قابلیت لغو تکی/جمعی در دیتابیس؛ همچنین `legacy_admin_sessions` برای لغو نشست‌های ادمین قدیمی.
- **CSRF (`core/csrf.py`، ۲۴۰ خط):** الگوی double-submit token با ۳ حالت `on` / `strict` / `off` برای mutationهای مبتنی بر کوکی `HttpOnly`.
- **رمزنگاری کلیدهای AI (`core/crypto.py`، ۸۰ خط):** Fernet symmetric encryption؛ کلید API هرگز در خروجی API برگردانده نمی‌شود (`api_key: null`).
- **گارد تولید (`core/production_guard.py`):** در محیط production از بالا آمدن سرویس با secret ضعیف، حالت `demo`، `dev_seed` فعال، نبود `REDIS_URL` یا `ALLOWED_HOSTS` باز (`*`) جلوگیری می‌کند.
- **گارد آپلود (`services/upload_guard.py`):** بررسی **magic bytes** و محدودیت نوع/حجم فایل. (اما **اسکن بدافزار/ClamAV وجود ندارد**.)
- **امنیت بصری (`services/visual_safety.py`، ۱۵۶ خط):** پاک‌سازی (sanitize) سمت سرور برای خروجی‌های `SVG` و `Mermaid` تولیدشده توسط مدل AI در برابر XSS.
- **محدودیت نرخ (`services/rate_limiter.py`، ۱۶۴ خط):** sliding-window روی Redis با fallback حافظه محلی.
- **تفکیک نقش‌ها (`services/rbac.py`, `services/permissions.py`, `api/rbac_deps.py`):** بررسی `can_manage_user(actor, target.role)` برای جلوگیری از ارتقای دسترسی توسط ادمین پایین‌تر.

### باگ‌ها و ریسک‌های واقعی شناسایی‌شده در کد
1. **[HIGH] باگ پیش‌نمایش کتاب برای `super_admin` و `moderator` (`backend/app/api/dependencies.py:117`):**  
   تابع `enforce_student_grade_level` تنها برای نقش‌های `{"teacher", "admin"}` نبود `grade_level` را دور می‌زند! بنابراین `super_admin` و `moderator` هنگام پیش‌نمایش کتاب دانش‌آموزی خطای **`409 Conflict`** می‌گیرند.
2. **[HIGH] قفل کامل نقش `guardian` (`backend/app/api/dependencies.py:96`):**  
   کاربر با نقش `guardian` در تمام مسیرهای `require_student` خطای **`403 Forbidden`** می‌گیرد و هم‌زمان **هیچ روتر/مسیر اختصاصی برای والدین وجود ندارد**؛ این نقش عملاً غیرقابل استفاده است.
3. **[MEDIUM] شماره تلفن واقعی‌نما سخت‌کد شده (`backend/app/core/config.py:108`):**  
   مقدار پیش‌فرض `dev_seed_phone = "09134303348"` در کد مخزن قرار دارد (ریسک افشای PII احتمالی و بهداشت امنیتی — باید با شماره آزمایشی/محیطی جایگزین شود).
4. **[MEDIUM] نبود اسکن بدافزار و نبود ایزوله‌سازی فرآیند PDF:**  
   `backend/scripts/pdf_supervisor_prototype.py` (۱۱۲ خط) تنها یک نمونه آزمایشی (spike) است و به خط تولید `ingestion_service.py` متصل نیست؛ PyMuPDF مستقیماً درون پروسه اصلی/worker اجرا می‌شود.
5. **[MEDIUM] فایل تک‌پارچه `admin.py` (۴٬۲۶۰ خط):**  
   ۶۱ endpoint در یک فایل واحد نگهداری می‌شوند که ریسک regression، تعارض merge و سختی بازبینی امنیتی را بالا می‌برد.
6. **[MEDIUM] نبود `audio_podcast_script` در `ROUTABLE_FEATURE_KEYS` (`ai_provider_service.py`):**  
   تنها ۱۷ کلید در `ROUTABLE_FEATURE_KEYS` تعریف شده و اگرچه `audio_podcast_tts` در خط ۱۶۸ تابع resolution هندل شده، نه `audio_podcast_script` و نه `audio_podcast_tts` از طریق پنل تنظیم مسیر (`AdminProvidersPanel.tsx`) قابل انتخاب مستقل نیستند.
7. **[LOW/MEDIUM] پرداخت و تسویه بدون Idempotency دفترکلی:**  
   `payment_provider.py` دارای `DemoPaymentProvider` و `ZarinpalPaymentProvider` است و `adjust_credits` در `admin_user_service.py` مستقیماً `users.tokens_remaining` را ویرایش می‌کند (بدون جدول دفترکل append-only `credit_ledger`).

---

## ۳. صف‌ها، Workerها و مدیریت فایل

| جزء | فایل | مکانیزم فعلی | وضعیت / ریسک |
|---|---|---|---|
| Worker اینجست کتاب | `backend/scripts/ingestion_worker.py` (۱۰۴ خط) | Polling دوره‌ای جدول `kb_ingestion_jobs` با idempotency و بازیابی stale heartbeat (`900s`) | کارآمد برای مقیاس کوچک؛ فاقد صف واقعی (Celery/ARQ/BullMQ) و autoscaling |
| Worker پادکست | `backend/scripts/podcast_worker.py` (۷۸ خط) | Polling جدول `podcast_episodes` + سرهم‌سازی با `ffmpeg` | وابسته به نصب `ffmpeg` در محیط اجرا |
| جریان SSE گفتگو | `backend/app/services/chat_stream.py` | قابل بازیابی با cursor (روی Redis یا حافظه محلی) | در صورت چند worker بدون Redis، بازیابی ممکن نیست |
| ذخیره فایل و رسانه | دیسک محلی (`backend/storage/books/...`) | ذخیره PDF، شکل‌های استخراجی (`figures/`)، فایل کاربران و صوت پادکست روی فایل‌سیستم محلی | **فاقد S3 / MinIO** — برای استقرار چندنودی (horizontal scale) یا کانتینر ephemeral (مانند Render بدون دیسک پایدار) ریسک از دست رفتن داده دارد |
| تنظیمات زمان اجرا | `backend/app/core/runtime_config.py` (۴۴۶ خط) | overrideهای زمان اجرا با فهرست `SECRET_FIELDS` | در محیط چندنودی باید از همگام‌سازی سراسری مطمئن شد |

---

## ۴. بررسی اتصال واقعی Frontend ↔ Backend (Endpointهای بدون UI)

در تطبیق خودکار ۲۹۶ endpoint بک‌اند با ۲۴۲ الگوی `/api/v1` فرانت‌اند، اکثریت قریب‌به‌اتفاق APIها **واقعاً به فرانت‌اند متصل‌اند**. تنها **۵ endpoint** فاقد هرگونه ارجاع در کد فرانت‌اند (`frontend/{app,components,lib}`) شناسایی شدند:

1. `POST /api/v1/admin/auth/revoke-legacy-sessions` (`admin.py:1074`) — بدون دکمه در پنل ادمین (باید در تب امنیت اضافه شود).
2. `POST /api/v1/admin/users/preview-normalize` (`admin_users.py:421`) — ابزار کمکی نرمال‌سازی بدون UI.
3. `POST /api/v1/admin/staging/physics3/search` — جستجوی آزمایشی اختصاصی کتاب `Darsyar_Physics3_ReadyForReview`، متصل به UI نیست.
4. `POST /api/v1/admin/staging/physics3/ask` — پرسش آزمایشی سخت‌کد برای فیزیک ۳، متصل به UI نیست (باید جایگزین شود با RAG Playground عمومی برای همه کتاب‌ها).
5. `POST /api/v1/feedback/flag` — بدون ارجاع در فرانت‌اند (فرانت‌اند از `/api/v1/feedback/answer` استفاده می‌کند).

علاوه بر این، Endpointهای `POST`/`DELETE` قابلیت‌ها و فیلدهای `allowed_roles`/`allowed_plans` در `capabilities.py` پیاده‌سازی شده‌اند اما در `AdminCapabilitiesPanel.tsx` نمایش داده نمی‌شوند.
