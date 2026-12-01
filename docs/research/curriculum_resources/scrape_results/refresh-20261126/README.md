# گزارش بازخزش فرادادهٔ پیوندهای کاتالوگ

- زمان تولید: `2026-11-26T02:44:59+00:00`
- پیوندهای یکتای ورودی: **158**
- تعداد ارجاع‌ها در کاتالوگ: **366**
- تعداد مبدأهای اولیه: **15**؛ مبدأهای تازهٔ تغییرمسیر نیز جداگانه کنترل شدند.
- وضعیت‌ها: `{"robots_unverified": 77, "ok_metadata_only": 78, "http_error": 3}`
- دامنه فقط URLهای فهرست‌شده در مانیفست قبلی است؛ پیوندهای تازه از صفحه‌ها دنبال نشده‌اند.
- پیش از درخواست هر مبدأ، `robots.txt` بررسی شد؛ برای `403`، `429` و robots نامشخص تلاش مجدد یا دورزدن انجام نشد.
- برای PDF/رسانه/فایل‌های اداری فقط HEAD انجام شد. محتوای باینری دریافت یا ذخیره نشد.
- برای صفحه‌های متنی فقط فرادادهٔ توصیفی از بخش head ثبت شد؛ HTML خام، متن صفحه، تیترهای بدنه و نمونهٔ متن ذخیره نشدند.
- هر بدنهٔ متنی فقط در حافظه تا سقف محدود پردازش شد و SHA-256 بایت‌های دیده‌شده ثبت شد؛ بدنه در خروجی نگهداری نمی‌شود.
- شرایط استفاده و مجوز بازنشر برای همهٔ دامنه‌ها تأیید نشده‌اند؛ `terms_status=not_verified`، `license_status=unknown` و `permission_status=needs_review` ثبت شده است.
- در نتیجه، خروجی برای کاتالوگ و بررسی حقوقی است، نه محتوای آمادهٔ RAG. متن کامل/PDF فقط پس از تأیید مجوز قابل استخراج و نگهداری است.
- `DERSYAR_DATA_ROOT` در محیط تنظیم نشده بود؛ این پوشه staging در workspace پروژه است و ذخیره‌سازی دائمی سرور تأیید نشده است.

## شمارش بر پایهٔ دامنهٔ URL اصلی

- `my-dars.com`: 64
- `www.chap.sch.ir`: 47
- `chap.sch.ir`: 14
- `samanketab.roshd.ir`: 14
- `chap.roshd.ir`: 7
- `media.roshd.ir`: 3
- `tvoccd.oerp.ir`: 2
- `chap.oerp.ir`: 1
- `irtextbook.ir`: 1
- `standard.roshd.ir`: 1
- `www.medu.ir`: 1
- `www.oerp.ir`: 1
- `www.roshd.ir`: 1
- `www.roshdmag.ir`: 1

## وضعیت robots.txt

- `http://chap.oerp.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `http://chap.roshd.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `http://chap.sch.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `http://tvoccd.oerp.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `http://www.chap.sch.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `https://irtextbook.ir` — HTTP None; رد/تأییدنشده؛ URLها بررسی نشدند. Robots policy could not be verified; origin skipped (ReadTimeout).
- `https://media.roshd.ir` — HTTP None; رد/تأییدنشده؛ URLها بررسی نشدند. Robots policy could not be verified; origin skipped (SSLError).
- `https://my-dars.com` — HTTP 200; مجاز به بررسی URLهای مجازشده. Published robots.txt parsed; per-URL rules are applied.
- `https://samanketab.roshd.ir` — HTTP 200; مجاز به بررسی URLهای مجازشده. Published robots.txt parsed; per-URL rules are applied.
- `https://standard.roshd.ir` — HTTP 200; مجاز به بررسی URLهای مجازشده. Published robots.txt parsed; per-URL rules are applied.
- `https://www.chap.sch.ir` — HTTP None; رد/تأییدنشده؛ URLها بررسی نشدند. Robots policy could not be verified; origin skipped (SSLError).
- `https://www.medu.ir` — HTTP None; رد/تأییدنشده؛ URLها بررسی نشدند. Robots policy could not be verified; origin skipped (ConnectTimeout).
- `https://www.oerp.ir` — HTTP 200; مجاز به بررسی URLهای مجازشده. Published robots.txt parsed; per-URL rules are applied.
- `https://www.roshd.ir` — HTTP 403; رد/تأییدنشده؛ URLها بررسی نشدند. Robots response was not 200/404/410; origin conservatively skipped.
- `https://www.roshdmag.ir` — HTTP 200; مجاز به بررسی URLهای مجازشده. Published robots.txt parsed; per-URL rules are applied.

## فایل‌ها

- `source_metadata.jsonl`: رکورد JSON برای هر URL یکتا، شامل ارجاع کاتالوگ، وضعیت دسترسی، فرادادهٔ عمومی و هش بدنهٔ بررسی‌شده.
- `source_metadata.csv`: نمای جدولی همان خروجی.
- `robots_policies.json`: نتیجهٔ robots برای مبدأهای منبع و تغییرمسیر.
- `extraction_errors.jsonl`: فهرست موارد ردشده یا ناموفق برای پیگیری.
- `scrape_catalog_metadata.py`: اسکریپت بازتولید این مرحله با محدودیت‌های ذخیره‌سازی فوق.
