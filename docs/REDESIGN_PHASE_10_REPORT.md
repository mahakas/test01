# Darsyar — Phase 10 Report
## Chat Normalization + Learning Events Ledger

**تاریخ:** 2026-11-24 · **ADR:** `docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md` (Accepted for selected vertical slices + §13 Amendment)
**معماری:** Modular Monolith · **حکم نهایی:** **PARTIAL — CHAT NORMALIZATION VERIFIED, LEARNING EVENTS IMPLEMENTED, POSTGRESQL RUNTIME MIGRATION PENDING** (بخش ۲۷)

---

## 1. خلاصه اجرایی

- دو Slice قطعی فاز به‌طور کامل پیاده شد: **Slice 1 — Chat Normalization** (چهار جدول آینه‌ای رابطه‌ای + Dual-Write تراکنشی + Backfill قابل توقف/ادامه + Shadow-Read + Reconciliation) و **Slice 2 — Learning Events** (Ledger فقط-ضمیمه با کلید idempotency و سه تولیدکننده). JSON گفت‌وگو در تمام مدت فاز Source of Truth ماند و هیچ داده‌ای حذف/بازنویسی نشد.
- **Reconciliation نهایی روی QA: MATCH** — ۳۰/۳۰ جلسه، ۲۰۵/۲۰۵ پیام، و همهٔ معیارهای اجباری صفر: Missing=0، Unexpected Duplicate=0، Ownership Mismatch=0، Content Checksum Mismatch=0، Citation Loss=0، Attachment Payload Loss=0 (بخش ۱۱).
- **تست‌ها:** Backend **600 passed / 13 skipped / 0 failed** (13 skip فقط تست‌های gated محیطی PG/Redis است)؛ تست‌های جدید فاز ۱۰: **25 passed**؛ Frontend: vitest **172 passed**، tsc/eslint/build همه exit 0.
- هیچ Commit/Push/Merge/Deploy انجام نشد؛ هیچ دیتابیس Production لمس نشد؛ SM-2، منطق تصحیح آزمون، Quota Accounting و همهٔ قراردادهای API دست‌نخورده ماندند.
- تنها مورد PARTIAL: اجرای Migration روی Server واقعی PostgreSQL (server در این سندباکس موجود نیست؛ SQL فاز به‌صورت offline روی dialect `postgresql+asyncpg` تأیید شد — بخش ۲۰).

## 2. Git Audit

- `git log -1` → `7db4f35 Baseline: iran-tutor phase04B snapshot`؛ `git diff --cached` خالی؛ وضعیت شروع فاز: 62 modified + 41 untracked (کار فازهای 00–09A) — همه حفظ شد.
- وضعیت پایان فاز: **73 modified + 52 untracked** — تفاوت فقط فایل‌های این فاز است (بخش ۲۴).
- هیچ reset/clean/checkout مخرب و هیچ Stash اجباری استفاده نشد.
- Patch پشتیبان کامل وضعیت قبل از فاز: `download/phase10_backup/phase09a_baseline.patch` + آرشیو کامل worktree با `.git` (`repo_worktree_phase09a.tar.gz`، sha256 ثبت‌شده در `gate_baseline.json`).

## 3. Backup و Restore

- **Gate:** اسکریپت `scripts/phase10_gate.py` (خارج از Repository) قبل از هر تغییر اجرا شد → `GATE PASS` (`docs/phase10/gate_baseline.json`).
- Alembic Head قبل از فاز: **`d9e0f1a2b3c4`** ثبت شد. نسخهٔ PostgreSQL: در این سندباکس server موجود نیست (بدون docker/root)؛ آخرین تأیید واقعی PostgreSQL 16.2 در Phase 09-A انجام شده بود — به‌عنوان محیطی ثبت و در بخش ۲۰ PARTIAL گزارش شد.
- دیتابیس QA مستقل (`work/qa/phase10_qa.sqlite3`) با اجرای واقعی `alembic upgrade head` از DB خالی ساخته و بذر شد: 3 کاربر، 1 کتاب، ۳۰ جلسهٔ گفت‌وگو با ۲۰۵ پیام (با Citation/Attachment)، ۱۲ آزمون (نیمه submitted)، ۲۰ فلش‌کارت + ۲۰ ردیف SM-2.
- **Restore Drill:** Backup فایل → Restore در مسیر دوم → sha256 برابر، Row Count و Checksum همهٔ جدول‌های هدف برابر، `PRAGMA integrity_check=ok` → **PASS**. Baseline کامل ۶۳ جدول: `download/phase10_backup/qa_baseline_counts.json`.

## 4. Data Inventory

کامل و در ADR §2 و §4 ثبت شده است. Hotspotها: `chat_sessions.messages` (آرایهٔ JSON client-replaceable)، کلید آزمون درون `questions` JSON، نبود تاریخچهٔ Review در SM-2 (وضعیت تجمعی in-place)، قیمت AI hardcode بدون Pricing Version، `UserFile` رابطه‌ای (بدون نیاز به اقدام). هیچ‌کدام از JSONها نسخه‌دار نبودند؛ همهٔ جداول مدل Migration دارند.

## 5. ADR Implementation

ADR §3–§9 به‌طور کامل برای دو Slice اجرا شد؛ Amendment §13 تمام تصمیم‌های نهایی پیاده‌سازی را مستند می‌کند: Shadow-Read (به‌جای تحویل رابطه‌ای)، Fallback ID قطعی، Checksum نسخهٔ 3، قفل `FOR UPDATE`، تطبیق یکتای Attachment، Downgrade محافظت‌شده، سیاست `Idempotency-Key`، سازگاری حذف حساب، و quirk مستند SQLite در savepoint.

## 6. Migration

- Revision **`a7b6c5d4e3f2`** روی `d9e0f1a2b3c4` — فقط `create_table`/`create_index` برای ۶ جدول جدید؛ هیچ ALTER/DROP/Rewrite روی داده یا JSON موجود.
- **تک Head:** `ScriptDirectory.get_heads() == ["a7b6c5d4e3f2"]` در تست اثبات شد.
- **Downgrade محافظت‌شده:** قبل از هر DROP سه گارد بررسی می‌شود — `learning_events` غیرخالی → RuntimeError؛ ردیف `provenance='live'` در `chat_messages` (دارای `created_at` غیرقابل بازسازی) → RuntimeError؛ Checkpoint در وضعیت `running` → RuntimeError. ردیف‌های Backfill (بازساخت‌پذیر کامل از JSON) قابل حذف‌اند. هر سه گارد در تست اثبات شده‌اند.
- سازگاری هر دو dialect: روی SQLite زنجیرهٔ کامل + up/down/up اجرا شد (بخش ۱۹)؛ روی PostgreSQL تولید SQL offline موفق بود (بخش ۲۰).

## 7. Chat Models

مطابق ADR §7، با تطبیق مدل واقعی پروژه (`chat_sessions.id` = UUID String(36)؛ message_id تا 128):

| جدول | ستون‌های کلیدی | Constraintها |
|---|---|---|
| `chat_messages` | id, session_id(FK CASCADE), message_id, seq, role, content, created_at(NULL برای backfill), provenance, source_checksum(64), metadata_json, schema_version=3, created_row_at | UNIQUE(session_id,message_id) · INDEX(session_id,seq) |
| `chat_message_parts` | message_row_id(FK CASCADE), part_index, part_type, text, payload_json | UNIQUE(message_row_id,part_index) |
| `chat_message_citations` | message_row_id(FK CASCADE), citation_index, book_id, book_title, grade_number, chapter_number, chapter_title, pdf_page_index, printed_page_number, chunk_ref, payload_json(کل دیکشنری اصلی) | UNIQUE(message_row_id,citation_index) |
| `chat_message_attachments` | message_row_id(FK CASCADE), attachment_index, filename, user_file_id, payload_json | UNIQUE(message_row_id,attachment_index) |
| `phase10_backfill_checkpoints` | job_name(PK), last_processed_key, processed_count, skipped_count, error_count, batch_size, status, updated_at, created_at | — |
| `learning_events` | بخش ۱۶ | UNIQUE(event_id) · UNIQUE(idempotency_key) · INDEX(user_id,occurred_at) · INDEX(event_type,occurred_at) |

## 8. Dual-Write

- نقطهٔ اتصال: همهٔ مسیرهای نوشتن `messages` در `tutor.py` — `create_chat_session` و `update_chat_session` — پس از تغییر JSON و **قبل از Commit**، `sync_session_messages()` را صدا می‌زنند؛ تابع **خودش commit نمی‌کند** و هر دو ساختار در یک Transaction ذخیره می‌شوند (تست `test_dual_write_is_transactional`: rollback → صفر ردیف).
- `sync_session_messages`: سطر Session از Database دوباره خوانده می‌شود (در PostgreSQL با `SELECT ... FOR UPDATE` برای جلوگیری از Race؛ مالکیت از سطر معتبر تأیید می‌شود — شیء caller مبنا نیست)؛ Upsert بر `(session_id, message_id)`؛ `seq` دقیقاً مطابق ترتیب آرایه؛ حذف از JSON → حذف هماهنگ از آینه در همان عملیات؛ `created_at` ردیف‌های موجود حفظ می‌شود؛ پیام زندهٔ جدید → UTC سمت سرور؛ پیام Backfill → `created_at=NULL`.
- محتوا از Snapshot معتبر JSON خوانده می‌شود؛ اجرای مجدد همان JSON وضعیت رابطه‌ای را دقیقاً بازتولید می‌کند (Idempotent — ۲۰۵ unchanged در اجرای مجدد QA).

## 9. Shadow-Read

- پیش‌فرض `chat_message_read_mode=json` (رفتار امروز). حالت `dual`: **JSON همیشه دادهٔ تحویلی به API/Frontend است**؛ نسخهٔ رابطه‌ای به‌صورت Shadow خوانده و per-position (seq) با JSON مقایسه می‌شود؛ هر واگرایی در هر دو جهت → Conflict ثبت + JSON برنده. هیچ دادهٔ رابطه‌ای به Client تحویل نمی‌شود؛ **Relational-Read Cutover در این فاز ممنوع و پیاده‌سازی نشد**.
- تست‌ها: parity کامل بدون conflict؛ دستکاری مستقیم ردیف آینه → conflict با `checksum_mismatch`؛ آینهٔ خالی → `empty_mirror`؛ ردیف اضافه → `extra_in_relational`؛ در همهٔ حالت‌ها پاسخ API برابر JSON ماند (`test_dual_read_modes_and_conflict_fallback`).

## 10. Backfill

`app/services/chat_backfill.py` + CLI `backend/scripts/phase10_backfill_chat.py`:

- Batch پیش‌فرض ۲۵ با امکان تعیین `--batch-size` در اجرای دستی QA؛ ترتیب قطعی بر `chat_sessions.id`؛ Checkpoint پایدار و **در همان تراکنشِ بچ** کامیت می‌شود (کرسر هرگز از کار نکامیت‌شده جلوتر نمی‌رود)؛ Resume از آخرین Session تأییدشده؛ ثبت processed/skipped/errors/replaced_ids؛ مالکیت Session حفظ می‌شود؛ JSON هرگز تغییر نمی‌کند.
- `created_at` ردیف‌های Live هرگز بازنویسی نمی‌شود (قواعد provenance در بخش ۸).
- اثبات‌ها: First Run، توقف وسط اجرا (`max_batches=1` → `interrupted`)، Restart تا اتمام، اجرای مجدد با `--reset` (۲۰۵ unchanged، صفر duplicate)، Partial Batch Failure با fail-fast و ثبت `session_id` خطا در گزارش (رکورد شکست‌خورده پنهان نمی‌شود)، Concurrent Live Write (نوشتن زنده قبل/بعد Backfill → unchanged و بدون بازنویسی timestamp).
- Backfill فقط روی DB مستقل QA اجرا شد؛ Parity کاملاً اثبات شد (بخش ۱۱).

## 11. Reconciliation

`backend/scripts/phase10_reconcile_chat.py` — برای هر Session: تعداد پیام JSON/رابطه‌ای، message_id (با حساب‌داری شناسه‌های جایگزین)، seq، role، content، source_checksum، metadata، **Citations (تعداد + checksum هر payload)**، **Attachments (filename + payload + لینک)**، User Ownership، Referential Integrity، Duplicate Count، Missing Count. خروجی: JSON + Markdown + Summary کلی + per-Session + فهرست Conflictها (`docs/phase10/chat_reconciliation_report.{json,md}`). هیچ Conflictی برای سبز شدن نادیده گرفته نشد — معیارها سازندهٔ verdict هستند.

**نتیجهٔ نهایی روی QA (بعد از Backfill کامل):**

| معیار | مقدار |
|---|---|
| Missing | **0** |
| Unexpected Duplicate | **0** |
| Ownership Mismatch | **0** |
| Content Checksum Mismatch | **0** |
| Citation Loss | **0** |
| Attachment Payload Loss | **0** |
| Verdict | **MATCH** — ۳۰/۳۰ جلسه، ۲۰۵/۲۰۵ پیام |

پیام‌های قدیمی بدون Timestamp خطا تلقی نمی‌شوند: `created_at=NULL` برای `provenance=backfill` معتبر است و فقط «timestamp جعلی» یا «ردیف زندهٔ بی‌زمان» violation شمرده می‌شود (صفر مورد).

## 12. Checksum

- از **کل دیکشنری پیام** ساخته می‌شود (نه فقط content): canonical JSON با `sort_keys=True`، `ensure_ascii=False`، `separators=(",", ":")`، UTF-8، SHA-256 (تغییر هر فیلد → checksum متفاوت؛ تست `test_checksum_canonical_stability`).
- نگهداری در `chat_messages.source_checksum`؛ پایهٔ Reconciliation و Shadow-Read.
- نسخهٔ شِما (`schema_version=3`)؛ ردیف‌های نسخه‌های قبلی در اجرای بعدی Mirror خودکار به فرمت فعلی refresh می‌شوند (در QA: ۲۰۵ ردیف v2→v3 بدون تغییر محتوا).

## 13. Ownership

- همهٔ Read/Write از مالکیت Session عبور می‌کنند؛ sync مالکیت را از سطر Database تأیید می‌کند (شیء با مالک ناسازگار → `PermissionError`؛ Session ناموجود → `ValueError` — تست `test_sync_verifies_session_ownership_from_database`).
- هیچ دسترسی مستقیم به `chat_messages` فقط با message_id وجود ندارد؛ User A نمی‌تواند Session/پیام/Attachment User B را بخواند یا لینک کند (تست‌های owner-scope).
- Citationهای قدیمی حذف یا بازنویسی نمی‌شوند (payload کامل حفظ — بخش ۱۵)؛ مسیرهای Admin Read فعلی حفظ شدند؛ Learning Event همیشه با user_id مالک ثبت می‌شود.

## 14. Attachments

- تطبیق UserFile **فقط با filename ممنوع** است: Resolve فقط با تطبیق یکتای (owner `user_id` == مالک Session) + (ارتباط `chat_session_id` با همین Session) + filename + `status='active'` انجام می‌شود؛ در ابهام یا عدم تطبیق → `user_file_id=NULL` و payload اصلی (filename در ستون filename، null/empty در metadata_json) حفظ می‌شود؛ هیچ فایلی از کاربر دیگر لینک نمی‌شود.
- تست `test_attachment_strict_resolution` هر چهار حالت را اثبات می‌کند: تطبیق یکتا → لینک؛ فایل جلسهٔ دیگر → NULL؛ دو فایل همنام (ابهام) → NULL؛ فایل کاربر دیگر → NULL.
- Hard-delete یک Session (purge) ردیف‌های آینه را در همان Transaction پاک می‌کند (`delete_session_mirror`) تا آینه از Session در dialectهای بدون FK-cascade (SQLite) جا نماند (تست `test_session_purge_removes_mirror_rows`).

## 15. Citations

- هر Citation به ستون‌های Provenance (book_id، grade، chapter، printed_page، pdf_page_index، chunk_ref) تجزیه و **دیکشنری کامل اصلی** در `payload_json` حفظ می‌شود — هیچ فیلدی گم نمی‌شود.
- Reconciliation checksum هر citation payload را با JSON مقایسه می‌کند → Citation Loss = 0.
- Citationهای بدون منبع (`sources: null/[]`) عیناً در `metadata_json` حفظ می‌شوند (round-trip دقیق — parity صفر در Shadow-Read).

## 16. Learning Events

- `learning_events` با ستون‌های فاز: id, event_id(UNIQUE), user_id, event_type, occurred_at, source, source_reference, entity_type, entity_id, provenance, schema_version, idempotency_key(UNIQUE), created_at + INDEXهای (user_id,occurred_at) و (event_type,occurred_at). نوع user_id (String) از مدل واقعی User هم‌خوان است (ردیف‌های audit پروژه FK ندارند).
- **Append-only در سطح Application:** هیچ Update/Delete/ویرایشی در سرویس یا API وجود ندارد (تست `test_learning_event_ledger_is_append_only`).
- تولیدکننده‌های فعال (هر سه در همان Transaction عمل اصلی، با pre-check + SAVEPOINT برای Race):
  - `flashcard_reviewed` از مسیر study-session (`answer_study_card` → `record_review_outcomes`): کلید قطعی `study_answer:{session_id}:{card_id}` — پاسخ تکراری هرگز Event دوم نمی‌سازد و SM-2 دقیقاً یک‌بار تغذیه می‌شود.
  - `flashcard_reviewed` از مرور مستقیم (`POST /{card_id}/review`): کلید `review:{user_id}:{operation_id}` از هدر اختیاری (بخش ۱۷).
  - `exam_submitted` از `POST /{exam_id}/submit`: قرارداد واقعی بررسی شد — هر ExamSession فقط یک Submission نهایی دارد (قفل وضعیت در `submit_exam`) → کلید `exam_submitted:{exam_session_id}`.
- **Payload حداقلی:** فقط دادهٔ تحلیل (rating/correct/study_session_id و score/total_questions)؛ Answer Key، متن خصوصی کاربر و محتوای کامل پیام‌ها ذخیره نمی‌شود.
- مدیریت Unique Conflict برای هر دو dialect: pre-check SELECT + SAVEPOINT (بخش ۱۷/۱۸ — رفتار SQLite مستند).

## 17. Idempotency

- **ممنوعیت کلید UUID4-per-retry برقرار شد:** برای مرور مستقیم، هدر اختیاری `Idempotency-Key` (Backward-compatible؛ ۱–۱۲۸ کاراکتر؛ 422 برای مقدار نامعتبر) اضافه شد — Client هنگام شروع اقدام یک Operation ID می‌سازد، در Retry همان کلید را می‌فرستد، کلیک جدید کلید جدید می‌گیرد؛ کلید منطقی `review:{user_id}:{operation_id}`. تست: دو بار با همان کلید → یک Event؛ کلید جدید → Event جدید (`test_review_idempotency_key_header_creates_stable_event`).
- درخواست‌های قدیمی بدون هدر: رفتار فعلی API عیناً حفظ می‌شود (هر درخواست واقعی یک Event؛ UUID fallback) — این محدودیت صریحاً در ADR §13 و همین بخش مستند است.
- Frontend فعلی هدر نمی‌فرستد؛ هیچ تغییر Frontend لازم نشد و هیچ قراردادی نشکست.
- Duplicate delivery: pre-check + SAVEPOINT → بدون دوباره‌شماری در تحویل تکراری؛ بدون شکستن عمل اصلی هنگام Retry؛ Timestamp سمت سرور.
- **Event و Rollback تراکنش منبع:** تست `test_event_and_source_rollback_never_double_counts` — Submit+Event سپس Rollback کامل، سپس Retry موفق → دقیقاً یک Event و وضعیت درست آزمون؛ تضمین روی هر دو dialect یکسان (SQLite quirk مستند و خودترمیم با کلید idempotency).

## 18. Privacy و Retention

- هیچ Retention/Consent/Privacy Policy جدیدی تعریف نشد.
- **رفتار حذف حساب بررسی شد** (`admin_user_service.delete_user`): پروژه Soft delete می‌کند (ردیف‌ها با `users.id` می‌مانند، credentials پاک، login بسته) و Hard delete فقط برای حساب بدون history مجاز است. برای هم‌سویی: `learning_events` به شرط history اضافه شد — Hard delete وقتی Event برای حساب وجود دارد رد می‌شود (`hard_delete_denied`)، پس Event هرگز برخلاف سیاست باقی نمی‌ماند یا یتیم نمی‌شود؛ Events هرگز به کاربر دیگری منتسب نمی‌شوند (تست `test_events_respect_account_deletion_policy`).
- Export: خروجی سراسری per-user وجود ندارد (فقط anki/CSV ادمین مرتبط با فلش‌کارت/آمار)؛ Events در هیچ Export/پاسخ API عمومی ظاهر نمی‌شوند → مسیر نشت جدید ایجاد نشد.
- اطلاعات حساس (Answer Key، متن کامل پیام، محتوای خصوصی) در Event یا Log کپی نمی‌شود.

## 19. SQLite Tests

- زنجیرهٔ کامل Alembic از DB خالی تا head روی SQLite: **PASS** (شامل سه اصلاح سازگاری از پیش موجود: batch_alter_table در `f3a4b5c6d7e8` و `b8c9d0e1f2a3`، و `now()`→`CURRENT_TIMESTAMP` در ۵ فایل اولیه — معنا در PG حفظ شد).
- **Downgrade Empty** روی SQLite: PASS. **Downgrade with Events / با ردیف Live / با Checkpoint running:** هر سه با پیام واضح متوقف شدند (تست `test_migration_single_head_and_guarded_downgrade`).
- Upgrade پس از Downgrade با داده: PASS — JSON گفت‌وگو پس از Downgrade سالم ماند و پس از upgrade دوباره Backfill + Reconciliation = **MATCH**.
- همهٔ ۲۵ تست فاز ۱۰ روی SQLite اجرا و سبز شدند.

## 20. PostgreSQL Tests

- Server PostgreSQL در این سندباکس موجود نیست (بدون docker/privilege). اجرا شده:
  - **Offline SQL generation** روی dialect `postgresql+asyncpg` برای Revision فاز (`d9e0f1a2b3c4:head`): موفق — DDL کامل در `docs/phase10/full_chain_upgrade.sql`؛ Downgrade هم ۱۶ دستور DROP تمیز تولید کرد (`phase10_downgrade.sql`).
  - زنجیره تا `d9e0f1a2b3c4` قبلاً روی PostgreSQL واقعی 16.2 در Phase 09-A تأیید شده بود (گزارش Phase 09-A §3).
- تست‌های concurrency PG فازهای 07/08 طبق طراحی خودشان Skip شدند (بدون `PHASE7/8_PG_URL`).
- **وابستگی دقیق برای بستن این مورد:** instance مستقل QA PostgreSQL (الگوی `phase09a_start_pg.sh`) → `alembic upgrade head`، `downgrade -1` (Empty و با Events)، اجرای Backfill/Reconciliation روی PG، و تست‌های concurrency. منطق گاردها dialect-agnostic است (SQL ساده).

## 21. Frontend Tests

- `npx vitest run` → **172 passed (21 فایل)** · `npx tsc --noEmit` → exit 0 · `npx eslint .` → exit 0 · `npm run build` → exit 0.
- سازگاری قرارداد: `ChatMessage`، `sources`، `attachment`، message id و ترتیب پیام‌ها در پاسخ API عیناً حفظ شد (Shadow-Read پاسخ رابطه‌ای تحویل نمی‌دهد)؛ هیچ Frontend مجبور به دانستن مدل رابطه‌ای نیست؛ هیچ تغییر Frontend برای این فاز لازم نشد.

## 22. Performance

- Benchmark واقعی روی DB QA (۳۰ جلسه/۲۰۵ پیام — dataset QA-سایز؛ فقط مقایسهٔ نسبی، بدون ادعای Production)، ۴۰ تکرار، median/p95 (`docs/phase10/phase10_perf.json`):

| Query | قبل (JSON scan) | بعد (رابطه‌ای) |
|---|---|---|
| خلاصهٔ جلسات (شمارش) | 0.237 ms (p95 0.285) | 0.036 ms (p95 0.046) |
| خواندن پیام‌های جلسه | 0.022 ms | 0.015 ms |
| جست‌وجو در پیام‌ها | 0.219 ms | 0.028 ms |

- Additional recorded: Backfill Batch Time (batch ۸–۱۰ → زیر یک ثانیه روی QA)، Checksum Processing (۲۰۵ پیام در زیر یک ثانیه)، Write Overhead (یک INSERT batch + یک SELECT per-attachment در مسیر Dual-Write — در حد ms روی QA). Row Count و Index Usage از گزارش Reconciliation/gate (۲۰۵/۲۰۵؛ INDEXهای session+seq، user+time، type+time).
- خواندن‌های Shadow در حالت `dual` هزینهٔ راستی‌آزمایی اضافه دارند و فقط برای QA فعال شد؛ پیش‌فرض JSON است.

## 23. Regression

مجموعهٔ کامل Backend (۶۰۰ تست) و Frontend (۱۷۲ تست) سبز است؛ این قابلیت‌ها بدون تغییر تأیید شدند: Chat CRUD/Search/Streaming، Notebook Handoff Idempotency، Citation و Provenance، Exam Answer Security و Grading، Flashcard SM-2 و Export، Mistakes، Mastery، Podcast، Durable Ingestion، RAG Scope، Auto Publish، Quota Accounting، Admin Audit، Authentication و Session. هیچ تست قدیمی حذف یا ضعیف نشد (۶۰۰ > ۵۸۸ قبلی — فقط افزایش).

## 24. فایل‌های تغییرکرده

**جدید (این فاز):** `docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md` · `docs/phase10/*` (gate/reconciliation/perf/SQL) · `backend/app/models/phase10.py` · `backend/alembic/versions/a7b6c5d4e3f2_phase10_chat_normalization_and_learning_events.py` · `backend/app/services/{chat_normalization,chat_backfill,learning_events}.py` · `backend/scripts/{phase10_backfill_chat,phase10_reconcile_chat}.py` · `backend/tests/test_phase10_data_normalization.py`
**اصلاح‌شده:** `backend/app/models/chat.py` (۴ جدول آینه‌ای + schema v3) · `backend/app/api/tutor.py` (Dual-Write/Shadow-Read/purge) · `backend/app/api/flashcards.py` (هدر Idempotency-Key) · `backend/app/api/exams.py` (رویداد exam_submitted) · `backend/app/services/flashcard_service.py` (رویداد + operation_id؛ SM-2 بدون تغییر) · `backend/app/services/admin_user_service.py` (گارد hard-delete) · `backend/app/core/config.py` (`chat_message_read_mode`) · `backend/app/models/__init__.py` · ۷ فایل Migration قدیمی (سازگاری SQLite — بخش ۱۹)
**پشتیبان‌ها (خارج از Repository):** `download/phase10_backup/*`

## 25. موارد PARTIAL

| مورد | شرح | وابستگی دقیق |
|---|---|---|
| Migration روی PostgreSQL واقعی | SQL فاز offline تأیید؛ اجرای واقعی ممکن نشد | instance مستقل QA PG (الگوی phase09a) |
| تست‌های concurrency PG | Skip طبق طراحی خودشان | همان instance + متغیرهای PHASE7/8_PG_URL |
| Contract (حذف JSON) | عمداً انجام نشد — نیازمند تأیید مالک | تصمیم مالک |
| Idempotency مرور بدون هدر | رفتار legacy حفظ شد؛ Retry بدون کلید قابل dedupe نیست | سمت Client (ارسال هدر) — مستند |
| SQLite savepoint quirk | Event در SQLite در لحظهٔ ثبت پایدار می‌شود؛ سازگاری با کلید idempotency تضمین‌شده | فقط مستندسازی (رفتار درایور) |

## 26. Rollback

- `alembic downgrade -1` با گاردهای بخش ۶: هیچ تنها‌نسخه‌ای از داده حذف نمی‌شود — Events یا ردیف‌های Live موجود، Downgrade را متوقف می‌کنند؛ ردیف‌های Backfill (بازساخت‌پذیر از JSON) آزادانه حذف می‌شوند.
- رفتار API با پیش‌فرض `chat_message_read_mode=json` مستقل از آینه است؛ Rollback عملیاتی = بازگرداندن تنظیم به `json`.
- Rollback سطح Repository: patch + آرشیو قبل از فاز موجود است؛ طبق محدودیت فاز هیچ git-mutation انجام نشده است.

## 27. حکم نهایی

**PARTIAL — CHAT NORMALIZATION VERIFIED, LEARNING EVENTS IMPLEMENTED, POSTGRESQL RUNTIME MIGRATION PENDING**

- Slice 1 (Chat): Backup اثبات‌شده، Schema مطابق ADR، Dual-Write اتمیک، Backfill قابل توقف/ادامه، Checksum کامل، **Reconciliation بدون هیچ اختلاف حل‌نشده**، Shadow-Read بدون تغییر پاسخ API، Ownership بدون نشت، Attachments بدون اتصال اشتباه → **تأیید کامل روی SQLite QA**.
- Slice 2 (Learning Events): Ledger فقط-ضمیمه، سه تولیدکننده، Idempotency بدون Duplicate Event، سازگاری حذف حساب → **پیاده‌سازی و تست کامل روی SQLite**.
- مانع PASS: اجرای واقعی Migration/Downgrade و تست‌های concurrency روی Server PostgreSQL در این سندباکس ممکن نشد (فقط offline SQL) — با فراهم‌شدن instance مستقل QA PostgreSQL، این فاز بر اساس همین گزارش قابل ارتقا به **PASS — PHASE 10 VERTICAL SLICES VERIFIED** است.
- هیچ Commit، Push، Merge یا Deploy انجام نشد.
