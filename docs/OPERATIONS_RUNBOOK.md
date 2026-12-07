# Runbook عملیاتی — مانیتورینگ، هشدار، بکاپ/بازیابی و DR (فاز ۱۴ · `T14.4`)

## ۱. مانیتورینگ

### شاخص‌های Prometheus (`GET /metrics`)

- **فعال‌سازی:** متغیر `METRICS_TOKEN` را تنظیم کنید؛ اسکرپر هدر `X-Metrics-Token` می‌فرستد. بدون توکن، endpoint در محیط غیر-تولید باز و در production با `404` بسته است (`production_guard` در startup هشدار می‌دهد).
- **سری‌ها:**
  - `http_requests_total{method,route,status}` — شمارنده (route = الگوی مسیر، نه path خام؛ کاردینالیتی محدود).
  - `http_request_duration_seconds{method,route,quantile}` + `_sum` + `_count` — summary تأخیر هر مسیر.
  - `http_server_errors_total` / `http_client_errors_total` — شمارنده‌های 4xx/5xx.
  - `darsyar_uptime_seconds` — آپ‌تایم فرآیند.
- **پیکربندی نمونه scrape (Prometheus):**

```yaml
scrape_configs:
  - job_name: darsyar
    metrics_path: /metrics
    authorization:
      type: Bearer   # یا هدر سفارشی X-Metrics-Token از طریق relabel
      credentials: "__METRICS_TOKEN__"
    static_configs: [{ targets: ["api.darsyar.ir:8000"] }]
```

- **Health:** `GET /health` (سبک) و `GET /api/v1/system/status` (وضعیت سرویس‌ها) برای probe زنده.

### گیت‌های داشبورد ادمین

`GET /api/v1/admin/overview` + صفحهٔ `/admin` (کارت‌های KPI و صف بازبینی) نمای عملیاتی روزانه را می‌دهند؛ گزارش‌های مالی/آموزشی فیلترپذیر و خروجی CSV/PDF در همان صفحه (بخش «گزارش‌های مالی و آموزشی داشبورد ERP»).

## ۲. هشداردهی (Alerting)

- سرویس: `backend/app/services/alerting.py` — با `ALERT_WEBHOOK_URL` هشدارها به webhook (Slack/Telegram/generic) با بدنهٔ JSON ارسال می‌شوند؛ بدون webhook فقط لاگ می‌شوند.
- اجرای یک چرخه (cron-friendly):

```cron
*/5 * * * *  cd /srv/darsyar/backend && .venv/bin/python -m app.services.alerting --json >> /var/log/darsyar-alerts.log 2>&1
```

| قانون | شرط | شدت |
|---|---|---|
| `error_rate_high` | نرخ 5xx ≥ `ALERT_ERROR_RATE_THRESHOLD` (پیش‌فرض ۵٪، حداقل ۲۰ نمونه) | critical |
| `latency_p95_high` | p95 ≥ `ALERT_P95_MS_THRESHOLD` (پیش‌فرض ۳۰۰ms) | warning |
| `stuck_ingest` | کتاب `ingesting` قدیمی‌تر از ۶۰ دقیقه | warning |
| `book_failures` | وجود کتاب `failed` | warning |
| `backup_stale` | تازه‌ترین مانیفست بکاپ قدیمی‌تر از ۲۶ ساعت (یا نبود آن) | critical |

## ۳. بکاپ و بازیابی (PostgreSQL + S3)

### ابزار

`backend/app/services/backup_service.py` با CLI:

```bash
cd backend
.venv/bin/python -m app.services.backup_service backup --label nightly
.venv/bin/python -m app.services.backup_service verify  --path backups/<stamp>-nightly
.venv/bin/python -m app.services.backup_service restore --path backups/<stamp>-nightly
.venv/bin/python -m app.services.backup_service prune   --keep 7
```

- **SQLite:** کپی آنلاین crash-safe (backup API) + `PRAGMA integrity_check` پس از restore.
- **PostgreSQL:** `pg_dump --no-owner -Fc` / `pg_restore --clean --if-exists` (نیازمند `postgresql-client`).
- **فایل‌ها:** درخت `storage/` با checksum SHA-256 per-file در `manifest.json` (بازیابی با تأیید checksum — دستکاری بکاپ رد و restore متوقف می‌شود).
- **S3:** با `BACKUP_S3_PREFIX` + `STORAGE_BACKEND=s3`، مانیفست و dumpها به باکت آپلود می‌شوند (`push_backup_to_storage`) — یا هم‌زمان‌سازی خارجی با `mc mirror`/`aws s3 sync`.
- **نگه‌داری:** `prune` با `BACKUP_KEEP` (پیش‌فرض ۷).

### زمان‌بندی پیشنهادی

```cron
# بکاپ شبانهٔ دیتابیس + فایل‌ها، سپس push به S3 و هشدار در صورت شکست
15 2 * * *  cd /srv/darsyar/backend && .venv/bin/python -m app.services.backup_service backup --label nightly && .venv/bin/python -m app.services.backup_service prune
```

### مته بازیابی (Restore Drill) — ماهانه

1. آخرین بکاپ را روی staging بازیابی کنید: `restore --path backups/<stamp>-nightly` (دستور DB هدف را با `DATABASE_URL` staging بدهید).
2. `verify` باید `ok: true` برگرداند؛ `PRAGMA integrity_check` / `pg_restore` باید سبز باشند.
3. Smoke: `GET /health` + ورود ادمین + یک گزارش داشبورد.
4. نتیجه را در چک‌لیست عملیاتی ثبت کنید. **CI نیز یک متهٔ خودکار دارد:** workflow `ops-backup-drill.yml` (سرویس PostgreSQL واقعی، backup → تخریب داده → restore → assert) در هر push اجرا می‌شود.

## ۴. Disaster Recovery

| سناریو | RPO | RTO | اقدام |
|---|---|---|---|
| از‌دست‌رفتن DB (فساد/پاک‌شدن) | ≤ ۲۴ ساعت (شبانه)؛ با pg_dump ساعتی ≤ ۱ ساعت | ≤ ۱ ساعت | restore آخرین dump + تأیید integrity + replay لاگ‌های پرداخت از `payment_transactions` export |
| از‌دست‌رفتن فایل‌ها (S3/local) | ≤ ۲۴ ساعت | ≤ ۲ ساعت | sync از باکت/بکاپ + تأیید checksum مانیفست |
| قطع Redis | ۰ (stateless) | فوری | rate-limiter با `fail_closed` auth را ۵۰۳ می‌دهد تا Redis برگردد (پیکربندی `RATE_LIMIT_FAILURE_MODE=fail_open` فقط در شرایط اضطراری) |
| قطع LLM provider | ۰ | — | circuit breaker + پیام صادقانه به کاربر؛ هزینه‌ای ثبت نمی‌شود |
| منطقه/داداسنتر | ≤ ۲۴ ساعت | ≤ ۴ ساعت | استقرار از image + `restore` از S3 + `alembic upgrade head` |

**چک‌لیست وقوع حادثه:** (۱) فعال‌سازی حالت read-only از پنل در صورت لزوم (۲) بررسی `error_rate`/`p95` در `/metrics` (۳) اجرای `backup pre-incident` (۴) ارتباط با کاربران (۵) پس از رفع: smoke + ثبت postmortem.

## ۵. ریسک تحلیلی جدول‌های بزرگ (`ai_audit_logs`, `learning_events`)

- ایندکس‌های موجود: `ix_ai_audit_logs_created_at/user_id/feature_key/status`، `ix_learning_events_user_time/type_time` + **`ix_learning_events_created_at` (افزوده‌شده در فاز ۱۴ — migration `0a1b2c3d4e5f`)**.
- در مقیاس بزرگ (>۵۰M ردیف): پارتیشن‌بندی ماهانه روی `created_at` (PostgreSQL) یا Materialized View برای گزارش‌های ماهانه؛ خلاصه‌سازی/حذف نگه‌داری ماهانه با اسکریپت prune (داده‌های قدیمی‌تر از ۱۸۰ روز را به storage سرد منتقل کنید).
- کوئری‌های گزارش داشبورد (`overview_report_service`) با سقف `20,000` ردیف per query اجرا می‌شوند تا بار تحلیلی کنترل شود.

## ۶. محیط‌های production — چک‌لیست startup

`production_guard` از اجرای production با تنظیمات ناامن جلوگیری می‌کند (رمزضعیف، demo mode، CSRF off، rate-limit off، `ALLOWED_HOSTS=*`، نبود Redis) و دربارهٔ `STORAGE_BACKEND=local`، `CLAMAV_MODE=off`، **`METRICS_TOKEN`/`ALERT_WEBHOOK_URL`/`BACKUP_DIR`** هشدار می‌دهد. پیش از لانچ: همهٔ هشدارها را صفر کنید.
