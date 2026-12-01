# PHASE 10 FINAL REPORT — Amendment 14 + Safe Implementation
## Chat Normalization & Learning Events (Darsyar)

**تاریخ:** 2026-11-24 · **ADR:** `docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md` — §13 (اصلاحات قبلی) + **§14 Amendment جدید** (Transactional Integrity & Operation-Level Idempotency)
**حکم کلی:** **PARTIAL — همهٔ تضمین‌های Amendment 14 روی SQLite اثبات و روی PostgreSQL با کامپایل dialect تأیید شد؛ اجرای runtime فقط با server واقعی PostgreSQL باقی است** (بخش ۲۱).

---

## 1. وضعیت اولیه Git و Repository

- `git log -1 --oneline` → `7db4f35 Baseline: iran-tutor phase04B snapshot`؛ branch: `main`؛ `git diff --cached` خالی.
- شروع فاز (بعد از کار Phase 10 قبلی): 73 modified + 52 untracked — همان وضعیت در پایان فاز (هیچ Commit/Push/Merge انجام نشده؛ `git log` تغییر نکرده).
- Patch و آرشیو پیش از فاز: `download/phase10_backup/phase09a_baseline.patch` و `repo_worktree_phase09a.tar.gz` (sha256 در `docs/phase10/gate_baseline.json`).
- نسخه‌های محیط (ثبت واقعی): Python 3.12.16 · SQLAlchemy 2.1.9 · aiosqlite 0.22.1 · SQLite 3.53.1 · Alembic 1.20.1 · FastAPI 0.128.0 · PostgreSQL server: موجود نیست (بخش ۲۱).

## 2. Amendment ثبت‌شده و محل آن

- فایل: `docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md`، بخش **«## 14. Amendment — Transactional Integrity & Operation-Level Idempotency»** با ۵ زیربخش: 14.1 Transaction واقعی (ممنوعیت SAVEPOINT + ON CONFLICT بومی + اثبات تجربی)، 14.2 Idempotency سطح عملیات SM-2، 14.3 Event دوگانهٔ Study، 14.4 قفل و خواندن مجدد Chat، 14.5 تابع Checksum واحد.

## 3. Migration ایجادشده و head نهایی

- Revision: **`a7b6c5d4e3f2`** (`backend/alembic/versions/a7b6c5d4e3f2_phase10_chat_normalization_and_learning_events.py`) روی head قبلی `d9e0f1a2b3c4`.
- شواهد: تست `test_migration_single_head_and_guarded_downgrade` → `ScriptDirectory.get_heads() == ["a7b6c5d4e3f2"]`؛ drill (بخش ۴) → `_alembic_version: ["a7b6c5d4e3f2"]`.
- Downgrade محافظت‌شده: سه گارد (learning_events غیرخالی / chat_messages با provenance='live' / checkpoint با status='running') — بخش ۱۷.

## 4. نتیجهٔ Backup و Restore

- اسکریپت: `/home/z/my-project/scripts/phase10_restore_drill.py` (خارج از Repository) → نتیجه در `docs/phase10/backup_restore_drill.json`.
- اجرا: Backup از `work/qa/phase10_qa.sqlite3` → Restore در مسیر ایزوله `work/qa/restore_drill.sqlite3` → **verdict: PASS** — sha256 برابر (source=backup=restored)، ۶۹ جدول، `_integrity_check: ok`، row counts همهٔ جدول‌های کلیدی برابر (`chat_messages=205`)، head یکسان.
- هیچ دیتابیس Production لمس نشد؛ دیتابیس QA مستقل با `alembic upgrade head` از DB خالی ساخته شده بود.

## 5. مدل‌ها و Indexهای جدید

- `backend/app/models/phase10.py` و `backend/app/models/chat.py`: `chat_messages` (UNIQUE(session_id,message_id)؛ INDEX(session_id,seq))، `chat_message_parts`، `chat_message_citations`، `chat_message_attachments`، `phase10_backfill_checkpoints`، `learning_events` (UNIQUE(event_id)، UNIQUE(idempotency_key)، INDEX(user_id,occurred_at)، INDEX(event_type,occurred_at)).
- شواهد: migration `a7b6c5d4e3f2` (create_table/create_index)؛ تست‌های `test_phase10_data_normalization.py` روی همین مدل‌ها؛ drill → ۶۹ جدول.

## 6. مسیرهای Dual-Write

- `app/api/tutor.py`: `create_chat_session` و `update_chat_session` و `start_tutor_stream` پس از تغییر JSON و قبل از Commit → `sync_session_messages(session, chat, provenance="live")`.
- `app/services/chat_normalization.py::sync_session_messages` — هرگز commit نمی‌کند؛ ترتیب §14.4: شناسه → قفل سطر (PG: `SELECT ... FOR UPDATE`) → **خواندن مجدد `messages` از سطر قفل‌شده** → تأیید مالکیت از DB → Checksum مشترک → Mirror → (حذف هماهنگ orphanها). شواهد: `test_dual_write_is_transactional`، `test_sync_verifies_session_ownership_from_database`، `test_overlapping_dual_writes_converge_without_duplicates`.

## 7. نتیجهٔ Backfill

- CLI: `backend/scripts/phase10_backfill_chat.py` روی QA (batch 10): **status: completed، processed_rows: 0، errors: 0** (checkpoint از اجرای قبلی در انتها؛ resume بدون کار تکراری). اجرای قبلی: refresh کامل ۲۰۵ ردیف به schema v3 + اجرای مجدد `--reset` → unchanged=205، duplicate=0.
- توقف/ادامه: تست‌های `test_backfill_*` (interrupt در `max_batches=1`، restart، partial failure با fail-fast و ثبت session_id خطا).

## 8. نتیجهٔ Reconciliation (اعداد واقعی)

- CLI: `backend/scripts/phase10_reconcile_chat.py` روی QA → **verdict: MATCH**؛ criteria: missing=0، unexpected_duplicates=0، ownership_mismatch=0، content_checksum_mismatch=0، citation_loss=0، attachment_payload_loss=0.
- اعداد: sessions=30، matched=30، json_messages=205، relational=205؛ row_provenance: live=0، backfill=205؛ checkpoints: `chat_messages_backfill` status=completed، processed=0، skipped=205، errors=0؛ orphans/duplicates همه صفر.
- خروجی‌ها: `docs/phase10/chat_reconciliation_report.json` + `.md` (قابل تکرار — معیارها سازندهٔ verdict هستند).

## 9. وضعیت Shadow-Read

- پیش‌فرض `chat_message_read_mode=json`؛ حالت `dual`: JSON همیشه پاسخ API؛ آینه فقط برای parity؛ Conflict ثبت؛ **Cutover ممنوع**.
- تاب‌آوری (جدید): خطای Shadow-Read رفتار اصلی را نمی‌شکند — `_chat_messages_response` در `tutor.py` با try/except → JSON برگردانده می‌شود. شواهد: `test_shadow_read_failure_never_breaks_chat_api`؛ `test_dual_read_modes_and_conflict_fallback` (checksum_mismatch/empty_mirror/extra_in_relational → JSON همیشه پاسخ).

## 10. رفتار واقعی Transaction در PostgreSQL

- Server موجود نیست؛ اثبات انجام‌شده: کامپایل offline همان دستور claim روی dialect postgresql — `INSERT INTO learning_events … ON CONFLICT (idempotency_key) DO NOTHING` (خروجی compiled در آزمون بخش 3.1؛ "ON CONFLICT" در SQL کامپایل‌شده). Semantics استاندارد PG: INSERT دوم با کلید درگیری تا تعیین تکلیف تراکنش اول منتظر می‌ماند؛ commit اول → rowcount=0 برای دوم (replay)؛ rollback اول → دوم claim را می‌برد.
- زنجیره تا `d9e0f1a2b3c4` قبلاً روی PostgreSQL 16.2 واقعی (Phase 09-A) تأیید شده. اجرای runtime فاز ۱۰ روی PG → PARTIAL (بخش ۲۱).

## 11. رفتار واقعی Transaction در SQLite

- مشکل اثبات‌شده (نسخه‌های واقعی): درایور pysqlite در `RELEASE SAVEPOINT` تراکنش را Commit می‌کند؛ آزمون خام sqlite3 پس از RELEASE → `ROLLBACK` با خطای «no transaction is active». نتیجه: **SAVEPOINT از مسیر Idempotency حذف شد** (قبلاً `begin_nested` بود).
- راه‌حل: `claim_learning_event` با `INSERT … ON CONFLICT (idempotency_key) DO NOTHING` (دستور DML واحد در تراکنش caller). اثبات تجربی روی SQLite 3.53.1/aiosqlite: claim+rollback → حذف؛ claim+commit → پایدار؛ کلید تکراری → rowcount=0 بدون خطا و تراکنش ادامه‌پذیر. شواهد تستی: `test_claim_commit_and_rollback_follow_caller`، `test_duplicate_claim_returns_won_false_without_error` (فایل `tests/test_phase10_transaction_integrity.py`).

## 12. نتیجهٔ تست Rollback

- `test_claim_commit_and_rollback_follow_caller` — claim+rollback → Event حذف (شمارندهٔ Ledger بعد از rollback برابر حالت قبل).
- `test_exam_rollback_discards_grade_and_event_together` — submit+Event سپس rollback → 0 Event و status=active؛ Retry → دقیقاً یک grading و یک Event.
- `test_sm2_failure_after_claim_rolls_back_everything` / `test_db_error_in_outcomes_prevents_commit` — خطای SM-2 یا Ledger بعد از claim → هیچ‌کدام commit نمی‌شوند (count=None, events=0).

## 13. نتیجهٔ تست Retry با Idempotency-Key

- Retry پس از شکست کامل: `test_retry_after_full_failure_runs_action_exactly_once` → یک عملیات + یک Event (claim با rollback پاک شده و عملیات واقعاً اجرا می‌شود).
- Retry پس از موفقیت کامل: `test_retry_after_success_does_not_rerun_sm2` → review_count/ease/repetitions بدون تغییر (SM-2 اجرا نشد)، یک Event، پاسخ معادل.
- سطح API: `test_api_review_with_header_replays_without_rerun` — دو POST با هدر یکسان → پاسخ `{"card_id","review"}` در هر دو، review_count=1 و یک Event در DB.

## 14. نتیجهٔ درخواست‌های هم‌زمان با Key یکسان

- داوری با Constraint یکتا (نه SELECT): `test_duplicate_claim_returns_won_false_without_error` — claim دوم داخل تراکنش → won=False، بدون خطا، تراکنش ادامه‌پذیر و فقط یک ردیف commit می‌شود.
- `test_uncommitted_claim_in_same_tx_replays_without_sm2` — مالک in-flight دیده می‌شود → بازنده replay می‌گیرد و SM-2 اجرا نمی‌شود.
- روی PostgreSQL، انتظار مالکیت با قفل unique-index همان معنا را دارد (بخش ۱۰)؛ تست هم‌زمانی واقعی PG نیازمند server → PARTIAL.

## 15. نتیجهٔ Call Graph و جلوگیری از Event دوگانه در Study

- گراف واقعی: `answer_study_card` → `apply_review` (فقط SM-2، بدون Event) → `record_review_outcomes(study_session_id=…)` (یک Event با `study_answer:{session}:{card}`).
- Duplicate Guard **قبل از** `apply_review` برمی‌گردد (`results_json` guard در flashcard_service.py:787) → SM-2 برای هر کارت در هر Session حداکثر یک‌بار؛ پاسخ تکراری `already_recorded=true`.
- شواهد: `test_study_duplicate_answer_blocks_sm2_and_keeps_single_event` (review_count پس از پاسخ تکراری ثابت، دقیقاً یک Event)، `test_study_call_graph_apply_review_creates_no_second_event`.

## 16. وضعیت Account Deletion

- مسیر واقعی حذف: فقط `app/api/admin_users.py` → `admin_user_service.delete_user` (Soft delete پیش‌فرض؛ Hard delete فقط بدون history). `learning_events` به شرط history اضافه شد → Hard delete با Event موجود رد می‌شود؛ Event هرگز منتقل نمی‌شود؛ هیچ Retention/Consent جدیدی ساخته نشد.
- شواهد: `test_events_respect_account_deletion_policy` (mode=soft، hard_delete_denied=true، event با همان user_id). مسیرهای دیگر (account.py/self-delete): بررسی شد — وجود ندارد.

## 17. نتیجهٔ Downgrade روی دیتابیس خالی و دارای داده

- خالی/فقط-Backfill: موفق (`test_sqlite_migration_chain_up_down_up_with_data` و گارد در `test_migration_single_head_and_guarded_downgrade`).
- با Event → RuntimeError («learning_events holds …»); با ردیف live → RuntimeError («live row(s) with real created_at»); با checkpoint running → RuntimeError («still 'running'») — هر سه در همان تست اثبات شده؛ سپس پس از پاک‌سازی، downgrade و re-upgrade موفق.
- Reconciliation پس از چرخهٔ up/down/up با داده: MATCH.

## 18. تعداد تست‌های Backend و Frontend

- Backend: `cd backend && pytest -q` → **617 passed, 13 skipped, 0 failed** (exit 0). فاز ۱۰: `test_phase10_data_normalization.py` (۲۵) + `test_phase10_transaction_integrity.py` (۱۷) = ۴۲.
- Frontend: `npx vitest run` → **172 passed (21 فایل)**.

## 19. نتیجهٔ Type Check، Lint و Build

- `npx tsc --noEmit` → exit 0. `npx eslint .` → exit 0. `npm run build` → exit 0 (Next.js production build).

## 20. Regressionهای اجراشده

- مجموعهٔ کامل ۶۱۷ تستی شامل: Chat CRUD/Search/Streaming، Tutor Modes، Citation Re-verification، Account Service، Flashcard SM-2 و Study، Exam Create/Submit/Grade، Mistake Bank، Admin Chat Count و Admin CSV، Quota Accounting، Auth و Session Security — همه سبز.
- Frontend: ۱۷۲ تست شامل FlashcardsWorkspace (تغییر rate برای Idempotency-Key) — سبز.
- تغییر رفتار: فقط مسیر مرور مستقیم **با هدر**؛ بدون هدر رفتار قبلی عیناً حفظ شد (`test_legacy_request_without_header_keeps_current_behaviour`: دو درخواست بدون هدر → دو Event، SM-2 دو بار — رفتار legacy مستند).

## 21. موارد PARTIAL، BLOCKED و محدودیت‌های محیط

| مورد | وضعیت | وابستگی دقیق |
|---|---|---|
| اجرای runtime Migration/Downgrade و تست هم‌زمانی واقعی روی PostgreSQL | PARTIAL | server مستقل QA PG (الگوی `phase09a_start_pg.sh`)؛ منطق dialect-agnostic است و کامپایل PG تأیید شده (بخش ۱۰) |
| Contract (حذف JSON) | عمداً انجام نشد | تأیید مالک پروژه |
| Retry بدون هدر | رفتار legacy حفظ شد (هر درخواست یک Event) | ارسال هدر سمت Client (پیاده شد) |
| BLOCKED | هیچ — Backup/Restore، Migration (SQLite)، Transaction Integrity و حفاظت از تاریخچه همه اثبات‌شده‌اند | — |

**فایل‌های کلیدی این فاز:** `app/services/learning_events.py` (claim با ON CONFLICT)، `app/services/flashcard_service.py` (`review_with_idempotency`، skip_event)، `app/api/flashcards.py` (هدر → مسیر claim)، `app/api/exams.py` (حذف swallow)، `app/services/chat_normalization.py` (خواندن از سطر قفل‌شده)، `app/api/tutor.py` (تاب‌آوری Shadow-Read)، `components/FlashcardsWorkspace.tsx` (تولید/ارسال Key)، `tests/test_phase10_transaction_integrity.py` (۱۷ تست)، `docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md §14`، `docs/phase10/backup_restore_drill.json`، `docs/phase10/chat_reconciliation_report.{json,md}`.

**هیچ Commit، Push، Merge یا Deploy انجام نشده است. Working Tree برای بررسی مالک حفظ شده.**

---

# Final Concurrency & ORM Integrity Verification

**تاریخ:** 2026-11-24 · **مبنای:** Final Amendment (Study Concurrency + SQLAlchemy ORM Refresh + Final Transaction Safety) · **حکم این بخش:** **PASS روی SQLite؛ اجرای runtime روی PostgreSQL همچنان PARTIAL** (server موجود نیست — بند ۱۶).

## 1. Call Graph نهایی Study

`POST …/study-sessions/{id}/answer` → `flashcard_service.answer_study_card` → (۱) re-select سطر Session با `populate_existing=True` (+ `FOR UPDATE` روی PG) → (۲) re-check مالکیت → (۳) Duplicate Guard روی `results_json` تازه → (۴) `claim_learning_event` اتمیک (`study_answer:{session}:{card}`، قبل از SM-2) → (۵) برنده: `apply_review` (فقط SM-2) → `record_review_outcomes(skip_event=True)` → به‌روزرسانی results/position → caller commit. بازندهٔ claim: `session.refresh(study)` → پاسخ تکراری مطابق قرارداد. فایل: `backend/app/services/flashcard_service.py::answer_study_card`.

## 2. محل واقعی Duplicate Guard

داخل `answer_study_card`، **بعد از** قفل/Refresh و re-check مالکیت، **قبل از** claim و SM-2 (فایل و تابع بالا؛ بلوک `existing = results.get(key)`). Guard قدیمی که قبل از قفل بود، جابه‌جا شد تا هرگز روی دادهٔ کهنه تصمیم نگیرد.

## 3. روش قفل‌کردن Study Session

PostgreSQL: `select(FlashcardStudySession).where(id==…).with_for_update()` — قفل ردیفی واقعی؛ درخواست دوم تا تعیین تکلیف اول منتظر می‌ماند و پس از آزاد شدن قفل، دادهٔ جاری را می‌بیند. SQLite: dialect فاقد FOR UPDATE است (ادعای قفل ردیفی نمی‌شود) — داوری هم‌زمانی با **claim اتمیک روی Unique Constraint** انجام می‌شود: INSERT دوم پشت write-lock نویسندهٔ اول پارک می‌شود و پس از commit او با conflict (rowcount=0) حل می‌شود؛ سپس Refresh و پاسخ تکراری. خطای Busy با timeout داخلی sqlite3 (5s) مدیریت می‌شود؛ هیچ Savepointی در مسیر نیست.

## 4. شواهد جلوگیری از اجرای دوبارهٔ SM-2

- `test_study_duplicate_answer_blocks_sm2_and_keeps_single_event` — پاسخ تکراری ترتیبی: `review.review_count == 1` ثابت می‌ماند.
- `test_concurrent_study_answers_single_sm2_and_event` — هم‌زمانی واقعی: پس از پایان هر دو درخواست، `review_count == 1`.
- `test_retry_after_success_does_not_rerun_sm2` — مرور مستقیم با همان Key: ease/repetitions/count بدون تغییر.

## 5. نتیجهٔ تست دو درخواست هم‌زمان برای یک کارت

`test_concurrent_study_answers_single_sm2_and_event` (دو Connection واقعی SQLite، بدون Mock): A کل جریان را بدون commit اجرا می‌کند (write-lock نزد claim)؛ B به‌صورت `asyncio.create_task` اجرا می‌شود، guard را روی دادهٔ کهنه می‌گذراند و روی claim insert پارک می‌شود؛ main پس از `sleep(0.15)` همان لحظه A را commit می‌کند؛ claim B به conflict (rowcount=0) حل می‌شود، B با `session.refresh` دادهٔ commit‌شده را می‌خواند و `already_recorded=true` با همان نتیجه برمی‌گرداند. خروجی: هر دو پاسخ 200 با قرارداد یکسان.

## 6. تعداد Eventهای ثبت‌شده در هر سناریو

| سناریو | Event | SM-2 |
|---|---|---|
| یک پاسخ Study (`test_study_duplicate…` بخش اول) | ۱ | ۱ |
| ارسال ترتیبی دوباره | ۰ (بدون Event دوم) | ۰ |
| دو درخواست هم‌زمان (`test_concurrent_study…`) | **۱** | **۱** |
| شکست عملیات اصلی (`test_study_failure_after_claim_rolls_back_and_retry_succeeds`) | ۰ پس از rollback | ۰ |
| Retry پس از شکست کامل (همان تست) | ۱ | ۱ |
| Retry پس از موفقیت (مرور مستقیم، `test_retry_after_success…`) | ۰ | ۰ |

## 7. روش Refresh واقعی ORM در Chat

`sync_session_messages` در `app/services/chat_normalization.py`: (۱) `await db.flush()` برای قرار دادن تغییر عمدی JSON در Transaction، (۲) re-select با `execution_options(populate_existing=True)` — اثبات تجربی: re-select ساده، شیء identity-map را کهنه نگه می‌دارد (`A` به‌جای `B-v2`) و با populate_existing مقدار جدید خوانده می‌شود — (۳) `FOR UPDATE` فقط برای PostgreSQL، (۴) تأیید مالکیت، (۵) Mirror از `messages` تازه‌شده با `canonical_message_checksum`.

## 8. وضعیت `populate_existing`

استفاده می‌شود (`populate_existing=True` روی select سطر ChatSession در sync و سطر FlashcardStudySession در answer_study_card). اثر جانبی مستندشده (بازنویسی تغییرات Flush‌نشده) با ترتیب flush-اول خنثی شده است؛ تست `test_chat_sync_preserves_unflushed_json_mutation` آن را اثبات می‌کند. در پیکربندی پیش‌فرض (autoflush=True) نیز re-select خودش flush می‌کند — flush صریح برای استحکام در هر پیکربندی است.

## 9. ترتیب Flush، Lock و Refresh

FlUSH ← LOCK (PG: FOR UPDATE) ← REFRESH (populate_existing) ← OWNERSHIP ← MIRROR. شواهد: کد `sync_session_messages` و تست‌های بند ۷/۸.

## 10. شواهد عدم استفاده از Snapshot قدیمی

- `test_chat_sync_refreshes_stale_identity_map_object` — نویسندهٔ دوم مقدار DB را عوض می‌کند؛ sync روی شیء کهنه → آینه از «نسخهٔ جدید» ساخته می‌شود و خود شیء refresh می‌شود.
- `test_overlapping_dual_writes_converge_without_duplicates` — دو نویسنده؛ نویسندهٔ دوم آینه را به وضعیت قدیمی برنمی‌گرداند (MATCH نهایی).
- Backfill: `sync_session_messages` همیشه از سطر refresh‌شده می‌خواند؛ تست‌های backfill (restart/interrupt/fail-fast) سبز.

## 11. رفتار متفاوت PostgreSQL و SQLite

PG: قفل ردیفی واقعی (`FOR UPDATE`) + منتظر ماندن درخواست دوم تا commit/rollback اول + خواندن دادهٔ جاری پس از قفل؛ داوری claim با unique index (INSERT دوم تا تعیین تکلیف اول منتظر می‌ماند). SQLite: بدون قفل ردیفی — تک‌نویسنده؛ claim دوم پشت write lock پارک می‌شود و پس از commit اول به conflict حل می‌شود؛ timeout داخلی (5s) رفتار Busy را کنترل می‌کند؛ اگر نویسندهٔ اول rollback کند، claim دوم موفق می‌شود و عملیات را اجرا می‌کند (رفتار صحیح retry). ادعای برابری قفل بین دو dialect نمی‌شود.

## 12. نتیجهٔ تست Transaction و Rollback در هر دو Dialect

SQLite (تست واقعی، بدون Mock): کل ماتریس §9.1 قبلی + دو تست جدید هم‌زمانی/rollback-retry Study — همه سبز (`pytest tests/ -q` → 621 passed, 13 skipped, 0 failed). PostgreSQL: کامپایل دستورات (ON CONFLICT، populate_existing/refresh، منطق FOR UPDATE فقط برای PG گیت می‌شود) تأیید؛ اجرای runtime نیازمند server مستقل QA → PARTIAL (بند ۱۶ گزارش اصلی).

## 13. محل واقعی تولید Event

- مرور مستقیم: `flashcard_service.review_with_idempotency` (claim قبل از SM-2) — `apply_review` هرگز Event نمی‌سازد.
- Study: `answer_study_card` (claim قبل از SM-2؛ `record_review_outcomes(skip_event=True)`).
- Exam: `app/api/exams.py::submit_exam` بعد از grading با `record_learning_event` (بدون swallow؛ خطا → عدم commit).
- سایر مسیرها: هیچ (فهرست مصوف §8 اصلاح‌شده).

## 14. اصلاح تناقض §8 و §14.3 ADR

فهرست تولیدکننده‌های §8 (`docs/adr/ADR-PHASE-10-DATA-NORMALIZATION.md`) بازنویسی شد: «مسیرهای مالک Orchestration» با کلیدها و رفتار claim/409/replay برای هر سه مسیر؛ صراحتاً ذکر شد `apply_review` فقط SM-2 است و Event تولید نمی‌کند و بند قدیمی §8 جایگزین شده است. §14.3 بدون تغییر معتبر است.

## 15. تعداد تست‌های موفق و نام تست‌های ناموفق/Skipped

- Backend: `cd backend && pytest -q` → **621 passed, 13 skipped, 0 failed** (exit 0). Skippedها همان ۱۳ مورد gate-محیطی قبلی‌اند (PostgreSQL-not-available و مشابه؛ نام‌ها بدون تغییر).
- فاز ۱۰: `test_phase10_data_normalization.py` = 27 (شامل ۲ تست جدید ORM Refresh) و `test_phase10_transaction_integrity.py` = 19 (شامل `test_concurrent_study_answers_single_sm2_and_event` و `test_study_failure_after_claim_rolls_back_and_retry_succeeds`).
- Frontend: vitest 172 passed (21 فایل)؛ `tsc --noEmit` 0؛ `eslint .` 0.
- ناموفق: هیچ.

## 16. محدودیت‌ها و موارد حل‌نشده

- اجرای runtime قفل ردیفی PG (`FOR UPDATE`) و داوری claim روی server واقعی PostgreSQL نیازمند instance مستقل QA است (server در این محیط نیست) → همان PARTIAL مستند قبلی؛ منطق dialect-aware است و برای PG گیت شده.
- SQLite: خطای «database is locked» در فشار بیش از timeout داخلی (5s) همچنان ممکن است (رفتار کنترل‌شده: خطای صریح به caller؛ Retry امن است چون claim/rollback اتمیک‌اند) — تغییر پیکربندی timeout/HTTP رفتار وسیع‌تری دارد و در این فاز انجام نشد.
- Concurrent پاسخ دو **کارت متفاوت** در یک Session روی SQLite: بعد از claim هر دو، آخرین نویسندهٔ `results_json` برنده است (pre-existing app-level race خارج از scope این Amendment که «یک Session/Card» را الزام می‌کند)؛ روی PG قفل ردیفی Session آن را نیز سریال می‌کند. برای SQLite، claim جداگانه برای هر کارت، Eventها را دقیق نگه می‌دارد (هر فعالیت یک Event) — ثبت به‌عنوان محدودیت مستند.

---

# PostgreSQL Runtime Verification & Study Concurrency Hardening

**تاریخ:** 2026-11-25 · **مبنای:** دستور Phase 10-B · **حکم این بخش:** **PASS** — PostgreSQL واقعی 16.2 تمام تست‌های الزامی را گذراند و Race کارت‌های متفاوت Study روی هر دو dialect برطرف و اثبات شد.

## 1. زیرساخت PostgreSQL واقعی

- **نسخه واقعی:** `PostgreSQL 16.2 on x86_64-pc-linux-gnu (gcc 10.2.1)` + pgvector 0.6.2 — خروجی `SELECT version()` در `pg_results.json` ثبت است.
- **اجرای ایزوله:** باینری‌های PostgreSQL داخل wheel پکیج `pgserver` (بدون سرویس سیستمی)؛ `initdb -A trust` روی `/home/z/my-project/work/phase10b/pgdata`؛ سرور فقط روی unix socket همان دایرکتوری + پورت loopback 5434. هیچ دیتابیس Production وجود ندارد یا تغییر کرده است.
- **اسکریپت‌ها (Persisted):** `scripts/phase10b_pg_bootstrap.py` (initdb/start/dbs)، `scripts/phase10b_pg_verify.py` (backup/restore، migration، downgrade، guards)، `scripts/phase10b_pg_chat_pipeline.py` (seed/backfill/dual-write/reconcile).
- **دیتابیس‌های QA مستقل:** `darsyar_qa10b` (اصلی)، `darsyar_qa10b_restore` (drill بازیابی)، `darsyar_qa10b_mig` (round-trip و گاردها).
- **درایور واقعی:** asyncpg 0.32.0 روی `postgresql+asyncpg://…?host=<pgdata>&port=5434` — همان الگوی Phase 09-A.

## 2. Migration و head

- `alembic upgrade head` روی دیتابیس خالی PostgreSQL واقعی → `alembic_version = a7b6c5d4e3f2` (برابر head مورد انتظار؛ فیلد `head_ok: true` در `pg_results.json`).
- هر ۶ جدول فاز ۱۰ ساخته شدند: `chat_messages`, `chat_message_parts`, `chat_message_citations`, `chat_message_attachments`, `learning_events`, `phase10_backfill_checkpoints`.
- **Downgrade روی دیتابیس خالی:** upgrade head → downgrade base → فقط `alembic_version` (خالی، ۰ ردیف) باقی می‌ماند؛ upgrade دوباره → head. (`round_trip_ok: true`)
- **گاردهای Downgrade روی PG واقعی** (هر سه مورد، downgrade ناموفق + `alembic_version` دست‌نخورده):
  - Event append-only: `RuntimeError: learning_events holds 1 append-only row(s)…`
  - Chat زنده: `RuntimeError: chat_messages holds 1 live row(s) with real created_at…`
  - Checkpoint در حال اجرا: `RuntimeError: 1 backfill checkpoint(s) are still 'running'…`
  - پس از پاک‌سازی، downgrade پایه بدون خطا اجرا شد (`clean_downgrade_after_cleanup.ok: true`).

## 3. Backup و Restore

- `pg_dump` کامل از `darsyar_qa10b` در حالت head (۱۸۸٬۲۶۶ بایت) **قبل از تغییر مخرب** (DROP SCHEMA) گرفته شد؛ اسکیمای اصلی پاک شد؛ dump با `psql -v ON_ERROR_STOP=1` داخل `darsyar_qa10b_restore` بازگردانی شد: **۶۹ جدول** شامل هر ۶ جدول فاز ۱۰، `alembic_version = a7b6c5d4e3f2`، `pg_restore_ok: true`، `restored_matches_head: true`.

## 4. Transaction/Rollback و هم‌زمانی با Idempotency-Key یکسان — روی PG واقعی

هر دو suite فاز ۱۰ با `PHASE10_TEST_DB_URL` روی `darsyar_qa10b` اجرا شد (fixtureها پیش از هر تست اسکیمای public را بازسازی می‌کنند تا معادل DB تازه باشد):

- `pytest tests/test_phase10_transaction_integrity.py -q` → **22 passed** — شامل:
  - `test_same_idempotency_key_single_execution` — دو Connection واقعی، یک Idempotency-Key؛ روی PG رویهٔ `ON CONFLICT DO NOTHING` منتظر commit رقیب می‌ماند و بازنده با `rowcount=0` مسیر replay را می‌رود؛ SM-2 یک‌بار، یک Event.
  - `test_sm2_failure_after_claim_rolls_back_everything` / `test_review_without_idempotency_key_commits_each_request` — rollback کامل و رفتار بدون Key دست‌نخورده.
- `pytest tests/test_phase10_data_normalization.py -q` → **27 passed** — Dual-Write، Backfill، Reconciliation، Shadow-Read، ghost-session و مالکیت.

## 5. SELECT FOR UPDATE واقعی در Study — روی PG

- `test_concurrent_study_answers_single_sm2_and_event` روی PG: درخواست اول سطر Session را با `FOR UPDATE` قفل می‌کند؛ درخواست دوم روی همان select **real-block** می‌شود، پس از commit اول دادهٔ تازه را می‌بیند و بدون اجرای SM-2 پاسخ تکراری می‌گیرد → `review_count == 1`، `len(events) == 1`، `results_json == {"1": "got"}`.
- `test_study_failure_after_claim_rolls_back_and_retry_succeeds` روی PG: شکست پس از claim → rollback همه‌چیز → Retry موفق با یک Event.

## 6. رفع Race کارت‌های متفاوت Study (SQLite) — علت، اصلاح، اثبات

- **علت دقیق:** در `answer_study_card`، دیکشنری `results` از snapshot `results_json` **قبل از claim** ساخته می‌شد (سطر قبلی `results = dict(study.results_json or {})`) و کل ستون با همان snapshot بازنویسی می‌شد. دو پاسخ هم‌زمان برای دو کارت متفاوت کلید claim متفاوت دارند (هر دو claim برنده‌اند)؛ روی SQLite که قفل ردیفی نیست، نویسندهٔ دوم فیلد کارت اول را از بین می‌برد (Last-Writer-Wins روی ستون کامل JSON).
- **اصلاح:** پس از **بردن claim** (که روی SQLite نقطهٔ سریال‌سازی write-lock است)، سطر با `session.refresh(study)` دوباره خوانده و `results_json` **merge** می‌شود (`results = dict(study.results_json or {}); results[key] = …`). روی PG ترتیب معادل را `FOR UPDATE` فراهم کرده بود؛ refresh اضافی بی‌ضرر است. Position/status از وضعیت merged محاسبه می‌شود. فایل: `app/services/flashcard_service.py::answer_study_card` (گام ۶ docstring).
- **تست‌های SQLite واقعی (بدون Mock):**
  - `test_concurrent_different_cards_both_results_survive` — دو Connection: A بدون commit قفل را می‌گیرد؛ B روی claim پارک می‌شود؛ پس از commit A، claim B موفق و merge هر دو نتیجه را نگه می‌دارد: `results_json == {"1":"got","2":"missed"}`، `[review_count] == [1,1]`، دو Event یکتا، `status=completed`.
  - `test_three_concurrent_different_cards_all_results_survive` — سه درخواست هم‌زمان: هر سه نتیجه، سه Event یکتا، `[1,1,1]`.
  - `test_study_position_and_retry_contract_after_merge` — پاسخ کارت دوم اول → position به اولین کارت بی‌پاسخ؛ Retry پس از موفقیت → duplicate بدون SM-2/Event دوم؛ شکل پاسخ API (`{result, already_recorded, review}`) ثابت.
- **همان تست‌ها روی PostgreSQL واقعی:** هر سه PASSED (ادغام در نتایج بند ۴).

## 7. Chat Dual-Write / Backfill / Reconciliation روی PostgreSQL واقعی

نتیجهٔ `phase10b_pg_chat_pipeline.py` (`pg_chat_results.json`):
- Seed: ۶ جلسه، ۲۱ پیام JSON.
- **Backfill** (`--batch-size 2`): `processed=21, unchanged=0, errors=0, failed=[], status=completed`؛ ادامهٔ اجرا (resume): `batches=0` — no-op امن.
- **Dual-Write زنده:** append یک پیام با ORM → `sync_session_messages(provenance="live")` → `inserted=1, unchanged=4`؛ آینه: ۴ ردیف backfill + ۱ ردیف live با ترتیب seq صحیح.
- **Reconciliation:** `verdict=MATCH`؛ همهٔ ۶ معیار صفر؛ `sessions_matched=6/6`، `json=22 = relational=22`، `provenance: live=1, backfill=21`، `integrity_violations=0`.

## 8. آمار تست‌ها و نتیجه

| مجموعه | نتیجه |
|---|---|
| `test_phase10_transaction_integrity.py` روی SQLite | 22 passed |
| همان روی PostgreSQL واقعی | 22 passed |
| `test_phase10_data_normalization.py` روی SQLite | 27 passed |
| همان روی PostgreSQL واقعی | 27 passed |
| کل Backend (SQLite) `pytest tests/ -q` | **624 passed, 13 skipped, 0 failed** |
| Frontend vitest / tsc / eslint | 172 passed / 0 / 0 |

- **ناموفق یا Skipped در PG: هیچ.** (۱۳ skipped همان gateهای محیطی SQLite است.)
- **آزمایش تکمیلی اثبات idempotency backfill:** اجرای مجدد backfill پس از TRUNCATE فقط mirror → `processed=22, unchanged=0`؛ در اجرای پایپ‌لاین اصلی، ردیف‌های موجود sync بعدی `unchanged` شمرده شدند — هر دو مسیر بدون دوباره‌کاری.

## 9. موارد حل‌نشده / محدودیت‌ها

- سرور QA یک cluster ایزولهٔ throwaway از باینری‌های pgserver است (PG 16.2 واقعی، ولی نه نصب سیستمی) — برای CI مالک، همان اسکریپت‌ها قابل اجراست.
- روی SQLite، timeout داخلی (5s) برای «database is locked» دست‌نخورده ماند؛ رفتار کنترل‌شده و Retry-safe (claim/rollback اتمیک) قبلاً مستند است.
- Concurrent پاسخ دو کارت متفاوت در یک Session روی SQLite اکنون نتایج را حفظ می‌کند؛ رقابت فقط روی مقدار `position` پایانی ممکن است بین دو برنده متفاوت باشد (هر دو روی کارت بی‌پاسخ یا completion فرود می‌آیند) — مطابق Contract فعلی، تغییر رفتار API داده نشد.

---

# Final Study Position Consistency Verification

**تاریخ:** 2026-11-25 · **مبنای:** دستور Final Acceptance · **حکم:** position در تمام ترتیب‌های هم‌زمان با Contract فعلی سازگار است — **کد تغییر نکرد** (طبق بند ۳ دستور: اثبات اعتبار به‌جای اصلاح). **حکم نهایی Phase 10: PASS.**

## ۱. Contract واقعی current_position (استخراج از کد، بدون اختراع Contract جدید)

منابع: `app/models/flashcards.py` (docstring کلاس، سطرهای ۱۱۰-۱۱۶)، `app/services/flashcard_service.py::answer_study_card` (سطرهای ۹۷۶-۹۹۳)، `serialize_session` (سطر ۶۵۷+) و endpoint پاسخ در `app/api/flashcards.py` (سطرهای ۴۷۴-۴۹۳).

- **`card_order_json`:** فهرست مرتب id کارت‌های این اجرا؛ shuffle در همین فیلد ذخیره می‌شود و پس از reload باقی می‌ماند.
- **`results_json`:** نگاشت `card_id (رشته) → "got" | "missed"`؛ منبع حقیقت پاسخ‌های اجرا.
- **`position`:** index صحیح (int) در `card_order_json` — «کارتِ در حال مشاهدهٔ دانش‌آموز».
- **`status` / `completed_at`:** `active → completed` وقتی هیچ کارت بی‌پاسخ نماند؛ در همان لحظه `completed_at = last_activity_at`.

**الگوریتم فعلی position پس از هر پاسخ موفق** (روی وضعیت merge‌شدهٔ کامل):

1. `current_index = order.index(card.id)` — index کارتِ تازه پاسخ‌داده‌شده (fallback: position فعلی clamp‌شده اگر کارت در order نباشد).
2. اسکن رو به جلو با wrap از `current_index` به دنبال اولین کارتِ بدون ثبت در `results_json` → `position = next_index`.
3. اگر هیچ کارت بی‌پاسخ نماند → `status="completed"` و `position = max(0, min(current_index, len(order)-1))` — یعنی index کارتِ تازه پاسخ‌داده‌شده، clamp به آخرین index.

**نمای API:** پاسخ endpoint شامل `session: serialize_session(study)` است که `position` و `status` را مستقیم از شیء commit‌شده می‌دهد؛ شکل پاسخ `{card_id, result, already_recorded, review, session}` — بدون تغییر در این فاز.

**مسیرهای بدون نوشتن position:** duplicate guard (پاسخ تکراری)، مسیر بازندهٔ claim همان کارت، و Retry پس از موفقیت/تکمیل — همه با پاسخ تکراری زودهنگام برمی‌گردند و position/status/SM-2 را دست نمی‌زنند.

## ۲. چرا آخرین نویسنده همیشه از وضعیت merge‌شدهٔ کامل محاسبه می‌کند (اثبات ساختاری)

- **SQLite:** برندهٔ claim از لحظهٔ INSERT claim تا commit خود، قفل تک‌نویسنده را نگه می‌دارد؛ claim برندهٔ بعدی فقط پس از commit قبلی حل می‌شود و refresh + merge + محاسبهٔ position او در همان بازهٔ قفل انجام می‌گیرد → هیچ نویسنده‌ای نمی‌تواند بین refresh و نوشتن position نویسندهٔ دیگری commit کند. مقدار نهایی position همیشه محاسبهٔ **آخرین commit‌کننده از روی وضعیت کامل** است؛ نوشتن position نویسنده‌های قبلی بازنویسی می‌شود.
- **PostgreSQL:** `SELECT … FOR UPDATE` روی سطر session کل چرخهٔ read-compute-write را سریال می‌کند — همان ضمانت، قوی‌تر.
- نتیجه: در سناریوهای «کارت‌های متفاوت باقی می‌مانند» مقدار position از هر دو برنده یکسان و **قطعی** است (S1 → ۲، S2 → ۱؛ تست‌ها اثبات می‌کنند)؛ در سناریوهای «تکمیل» مقدار نهایی = index کارتِ آخرین نویسنده که **هر مقدار ممکن با Contract سازگار است** (تست membership).

## ۳. نتایج شش سناریوی الزامی — SQLite و PostgreSQL واقعی 16.2

فایل تست: `tests/test_phase10_study_position_consistency.py` (۷ تست: ۶ سناریو + معکوس S1 برای Regression ترتیب). اجرا: SQLite پیش‌فرض و PG واقعی با `PHASE10_TEST_DB_URL` → **هر دو: ۷ passed / 0 failed**.

| # | سناریو | results_json | Event | SM-2 | position نهایی | status |
|---|---|---|---|---|---|---|
| S1 | هم‌زمان کارت ۱ و ۲ | `{"1":"got","2":"missed"}` ✅ | ۲ یکتا ✅ | `[1,1]` ✅ | **۲** (قطعی — کارت ۳) | active |
| S2 | هم‌زمان کارت ۱ و ۳ | `{"1":"got","3":"got"}` ✅ | ۲ یکتا ✅ | `[1,1]` ✅ | **۱** (قطعی — wrap به کارت ۲) | active |
| S3 | هم‌زمان سه کارت ۱،۲،۳ | هر سه ✅ | ۳ یکتا ✅ | `[1,1,1]` ✅ | ∈ {۰,۱,۲} — همه معتبر | **completed** ✅ |
| S4 | هم‌زمان آخرین کارت (۳) و کارت ۱، با کارت ۲ از قبل | هر سه ✅ | ۳ یکتا ✅ | `[1,1,1]` ✅ | ∈ {۰,۲} — همه معتبر | **completed** ✅ |
| S5 | Retry پس از تکمیل موفق | ثابت ✅ | ۲ (بدون Event جدید) ✅ | بدون تغییر ✅ | ثابت (۱) ✅ | completed ✅ |
| S6 | پاسخ تکراری کارت پاسخ‌داده (میانهٔ جلسه) | ثابت ✅ | ۱ (بدون Event جدید) ✅ | بدون تغییر ✅ | ثابت (۱) ✅ | active ✅ |
| S1′ | همان S1 با ترتیب معکوس درخواست‌ها (Regression) | همان | همان | همان | **۲** | active |

در همهٔ سناریوها همچنین بررسی شد: پاسخ هر برندهٔ هم‌زمان `already_recorded=False` (هر پاسخ برای کارت خودش واقعاً اولین بود)، شکل پاسخ سرویس `{result, already_recorded, review}` ثابت، و `results_json[order[position]]` در حالت active روی کارتِ بی‌پاسخ است.

## ۴. اصلاحات

**هیچ اصلاحی لازم نبود و انجام نشد.** بررسی + تست‌ها اثبات کردند: (الف) آخرین نویسنده همیشه از وضعیت merge‌شدهٔ کامل محاسبه می‌کند (بند ۲ بالا)؛ (ب) تمام مقادیر ممکن position در سناریوهای تکمیل، دقیقاً همان مقادیر مجاز الگوریتم Contract هستند؛ (ج) مسیرهای تکراری هرگز position را تغییر نمی‌دهند. مطابق بند ۳ دستور، کد تغییر نکرد و با تست مستند شد. SM-2، پاسخ API، ترتیب منطقی Study و قرارداد UI دست‌نخورده ماندند.

## ۵. آمار نهایی و حکم

| مجموعه | نتیجه |
|---|---|
| `test_phase10_study_position_consistency.py` روی SQLite | 7 passed |
| همان روی PostgreSQL واقعی 16.2 | 7 passed |
| کل Backend `pytest tests/ -q` (SQLite) | **631 passed, 13 skipped, 0 failed** |
| هر دو suite فاز ۱۰ روی PostgreSQL واقعی | **49 passed, 0 failed** |

**موارد حل‌نشده:** هیچ. **حکم نهایی Phase 10 (شامل Phase 10-A، 10-B و این Acceptance): PASS** — همهٔ نتایج حفظ می‌شوند، Event و SM-2 دقیقاً یک‌بار، و position در همهٔ ترتیب‌های هم‌زمان با Contract فعلی سازگار است.
