# ADR — Phase 10: Gradual Data Normalization & Learning Analytics

**شناسه:** ADR-PHASE-10-DATA-NORMALIZATION
**تاریخ:** 2026-11-24
**وضعیت:** پذیرفته‌شده برای Vertical Slice انتخاب‌شده؛ سایر حوزه‌ها در سطح Proposal
**معماری هدف:** Modular Monolith (بدون تغییر)

## 1. زمینه و انگیزهٔ تصمیم

داده‌های پرتراکنش درسیار (پیام‌های گفت‌وگو، آزمون‌ها، رویدادهای یادگیری، مصرف AI) در ستون‌های JSON بزرگ ذخیره شده‌اند. این ساختار در فازهای اولیه سرعت توسعه را بالا برده، اما امروز سه مشکل ایجاد کرده است:

1. **قابلیت جست‌وجو و تجمیع:** هیچ کوئری SQL روی محتوای پیام‌ها یا رویدادهای یادگیری ممکن نیست؛ جست‌وجوی گفت‌وگوها فقط با JSON-scan در حافظهٔ برنامه انجام می‌شود.
2. **حساسیت امنیتی کلید آزمون:** Answer Key درون همان JSON سؤال‌ها ذخیره می‌شود و مرز امنیتی آن فقط در Serializer (`public_exam`) اعمال می‌شود — نه در ساختار داده.
3. **فقدان تاریخچهٔ رویداد:** برای SM-2 فقط وضعیت تجمعی per-card نگه‌داری می‌شود (`flashcard_reviews` درجا به‌روزرسانی می‌شود)؛ هیچ Ledger ضمیمه‌شوندهٔ رویداد برای Analytics معتبر وجود ندارد.

محدودیت قطعی فاز: هیچ حذف تاریخچه‌ای، هیچ Migration بزرگ یک‌جا، هیچ تغییر رفتار API، هیچ تغییر در SM-2 و منطق تصحیح آزمون، هیچ نقش جدید.

## 2. Data Inventory (کامل — همهٔ حوزه‌ها)

همهٔ ستون‌های JSON از الگوی مشترک `JSON().with_variant(JSONB, "postgresql")` استفاده می‌کنند. هیچ‌کدام نسخه‌دار (schema_version) نیستند. Alembic head پیش از فاز: `d9e0f1a2b3c4`؛ همهٔ 64 جدول مدل، Migration دارند.

### A. Chat

| مدل / ستون | ساختار فعلی |
|---|---|
| `ChatSession` (`chat_sessions`) | رابطه‌ای؛ ولی `messages` یک آرایهٔ JSON یکپارچه: `{id, role, content, sources?, attachment?}` — بدون timestamp پیام‌به‌پیام |
| Citations | درون `sources[]` هر پیام (book_id, book_title, grade_number, chapter_number, chapter_title, pdf_page_index, printed_page_number, citation) |
| Attachments | فقط نام فایل در `attachment`؛ بایت‌ها در `UserFile` رابطه‌ای |
| Message Parts / Blocks | کلاینت `PUT /sessions/{id}` آرایه را کامل جایگزین می‌کند؛ Streaming پیام نمی‌نویسد |

### B. Exam

| مدل / ستون | ساختار فعلی |
|---|---|
| `ExamSession.questions` | آرایهٔ JSON سؤال + گزینه‌ها + **`correct_option` و `explanation` (کلید) درون همان Blob** |
| `submitted_answers` | JSON دیکشنری `{question_id: choice}` |
| `report_card` | JSON نتیجهٔ تصحیح + `by_question[]` |

### C. Learning Events

| مدل / ستون | ساختار فعلی |
|---|---|
| `FlashcardReview` | رابطه‌ای ولی وضعیت تجمعی per `(card_id,user_id)` — درجا به‌روزرسانی؛ **تاریخچهٔ Reviewها حفظ نمی‌شود** |
| `FlashcardStudySession.results_json` | `{card_id: "got"|"missed"}`؛ مسیر study-session با بررسی duplicate، Idempotent است |
| پاسخ تمرین / Mistake / Mastery | رابطه‌ای در `mistake_bank_items`، `learning_evidence`، `learner_memory` — بدون Ledger رویداد |

### D. AI Usage & Pricing

| مدل / ستون | ساختار فعلی |
|---|---|
| `AiAuditLog` | `request_messages_json`، `rag_citations_json`، `tokens_in/out`، `estimated_cost_usd` |
| Pricing | یک قیمت hardcode برای همهٔ Providerها (`_PRICE_PER_MTOK["default"]`)؛ **بدون Pricing Version، بدون Actual Cost** |

### E. Media Assets

| مدل / ستون | ساختار فعلی |
|---|---|
| `UserFile` | رابطه‌ای (owner, storage_path, mime_type, category, chat_session_id)؛ نیازی به نرمال‌سازی فوری ندارد |
| پیوست در Chat | فقط filename رشته‌ای؛ پیوند به `UserFile` با تطبیق نام (کم‌دقت) |

## 3. جدول پیشنهاد مدل (حوزه → مدل رابطه‌ای هدف)

| حوزه | مدل فعلی | مدل رابطه‌ای پیشنهادی | Consumerهای Read | Consumerهای Write | ریسک |
|---|---|---|---|---|---|
| Chat | `chat_sessions.messages` (JSON) | `chat_messages` + `chat_message_parts` + `chat_message_citations` + `chat_message_attachments` (این فاز، Slice 1) | tutor.py (CRUD/search)، phase4_admin (count)، flashcard_sources.resolve_chat_source، account_service.find_file_dependencies، Frontend ChatMessage | tutor.py create/update، Backfill | متوسط — بازنویسی کامل آرایه توسط کلاینت؛ باید Mirror-sync تراکنشی باشد |
| Exam | `exam_sessions.{questions,submitted_answers,report_card}` (JSON) | `exam_questions` (عمومی) + `exam_answer_keys` (خصوصی، جدول جدا) + `exam_question_choices` + `exam_student_answers` (Proposal — این فاز اجرا نمی‌شود) | exam_service.public_exam/grade، flashcard_sources، mistake_bank_service، admin | exam_service.create/submit | بالا — مرز امنیتی کلید و منطق تصحیح؛ نیازمند بازطراحی Serializer |
| Learning Events | وضعیت تجمعی، بدون Ledger | `learning_events` (append-only، idempotency_key یکتا) (Slice 2 — فقط expand + تولیدکننده‌های محدود) | آینده: Analytics؛ فعلاً فقط Admin-free internal | flashcard_service (2 مسیر)، exam_service.submit | کم — جدول جدید، بدون تغییر منطق SM-2/تصحیح |
| AI Usage | `ai_audit_logs` (JSON prompts) | `ai_pricing_versions` + ستون‌های `model_version/pricing_version/cost_type/cost_source` روی audit یا جدول جدا `ai_usage_records` (Proposal) | admin.py usage stats | ai_gateway._write_audit | متوسط — نباید با Quota Accounting تداخل کند؛ نیازمند تصمیم مالک دربارهٔ منبع قیمت واقعی |
| Media | `user_files` رابطه‌ای | فقط افزودن `privacy_class`/`scan_status`/`retention_metadata` در صورت نیاز آینده (Proposal — بدون جابه‌جایی فایل) | account_service | account_service.save_user_file | کم؛ عدم اقدام در این فاز |

## 4. Inventory کامل هر JSON (نویسنده / خواننده / حذف / نسخه / حساسیت)

| JSON | می‌نویسد | می‌خواند | قابل حذف پس از Contract؟ | نسخه‌دار | تاریخی/حساس |
|---|---|---|---|---|---|
| `chat_sessions.messages` | tutor.py create/update (کلاینت-محور) | tutor.py (CRUD، search)، phase4_admin (count)، flashcard_sources (citation re-verify)، account_service (attachment deps)، Frontend | فقط پس از Reconciliation کامل + تأیید مالک (این فاز: هرگز) | خیر | بله — کل گفت‌وگوی دانش‌آموز |
| `exam_sessions.questions` | exam_service.create_exam | public_exam (فیلتر کلید)، flashcard_sources، mistake_bank، admin | خیر — تا تصمیم مالک دربارهٔ جداسازی کلید | خیر | بله — کلید آزمون |
| `exam_sessions.submitted_answers` / `report_card` | exam_service.submit_exam | exam_summary، flashcard_sources.resolve_mistake_source، mistake_bank_service | خیر | خیر | بله — پاسخ دانش‌آموز |
| `flashcards.citations_json` / `tags_json` | flashcard_service | serialize_card، anki_export، copy_public_deck | خیر (کوچک و embedded) | خیر | خیر |
| `flashcard_study_sessions.{card_order_json,results_json}` | flashcard_service | session_summary، answer_study_card | خیر | خیر | خیر |
| `ai_audit_logs.request_messages_json` / `rag_citations_json` | ai_gateway._write_audit | admin.py audit detail | خیر | خیر | بله — پرامپت کامل |
| `mistake_bank_items.{choices_json,source_json}` | mistake_bank_service.build_mistake_rows | serializer، practice، flashcard source | خیر | خیر | بله — کلید masked |
| `deep_solve_sessions.{steps_json,state_json}` | deep_solve_service | public_view (gate سمت سرور)، admin | خیر | خیر | بله — نردبان راه‌حل |
| `learner_memory.data_json` | learner_memory_service، admin edit | تزریق حافظهٔ context، admin | خیر | خیر | بله — پروفایل یادگیری |
| `notebook_blocks.metadata_json`، `living_book_cache.{blocks,rejected}_json`، `podcast_*` | notebook/living-book/podcast services | همان services + admin panels | خیر | خیر | بخشاً |
| `admin_action_logs.payload_json` | admin services | admin audit | خیر | خیر | بله — audit trail |
| `catalog_import_runs.stats`، `mastery_book_settings.chapter_overrides_json`، `quiz_validation_logs.*` | admin/catalog/mastery | همان | خیر | خیر | خیر |

## 5. مسیرهای مصرف‌کننده (همهٔ لایه‌ها)

- **Backend API:** `app/api/tutor.py` (chat CRUD/search)، `app/api/exams.py`، `app/api/flashcards.py`، `app/api/phase5.py`، `app/api/phase6.py`، `app/api/podcast.py`، `app/api/account.py`
- **Frontend API:** `frontend/lib/api.ts` + `frontend/lib/types.ts` (`ChatMessage` با id/role/content/sources/attachment — Contract پاسخ نباید تغییر کند)
- **Services:** tutor/chat_stream (بدون persistence)، flashcard_service (SM-2)، exam_service، mistake_bank_service، flashcard_sources، account_service
- **Background Workers:** `backend/scripts/ingestion_worker.py` (KB ingestion — با Chat/Exam بی‌ربط)، `podcast_worker.py` (با Chat بی‌ربط)
- **Reports/Admin UI:** `phase4_admin.py` (chat count)، `admin.py` (exam count/delete، ai audit detail)، پنل ادمین Frontend
- **Tests:** test_tutor_api، test_tutor_modes، test_phase4_memory_rag_streaming، test_admin_appearance_and_search، test_security_scope_hardening، test_multimodal، test_exams، test_phase3_flashcards، test_phase8_flashcard_study
- **Export/Import:** `anki_export.py` (flashcards)، `csv_export.py` (admin) — با Chat بی‌ربط
- **Analytics:** فعلاً فقط usage aggregate ادمین از `ai_audit_logs`؛ Analytics یادگیری وجود ندارد (خروجی این فاز: Ledger + تعریف محاسبات)

## 6. انتخاب Vertical Slice (معیارهای فاز)

امتیازدهی بر اساس: حجم داده، نرخ خواندن/نوشتن، تعداد Consumerها، پیچیدگی رابطه‌ها، حساسیت امنیتی، امکان Rollback، خطر از دست‌رفتن تاریخچه.

| حوزه | حجم | خواندن/نوشتن | Consumer | پیچیدگی | حساسیت | Rollback | خطر تاریخچه | جمع |
|---|---|---|---|---|---|---|---|---|
| **Chat** | بزرگ‌ترین Blob (آرایهٔ پیام‌ها) | بالا (هر PUT کل آرایه) | ~5 | متوسط | متوسط (گفت‌وگو) | عالی (JSON محفوظ) | صفر (JSON مرجع می‌ماند) | **انتخاب Slice 1** |
| Exam | متوسط | متوسط | ~4 | بالا | بسیار بالا (کلید) | متوسط | متوسط | Proposal |
| Learning Events | رشد مداوم | بالا | صفر امروز | کم | متوسط | عالی (append-only) | صفر | **انتخاب Slice 2 (فقط expand)** |
| AI Usage | بزرگ (prompts) | بالا | 1 (admin) | متوسط | بالا | خوب | کم | Proposal |
| Media | رابطه‌ای از قبل | — | — | — | — | — | — | بدون اقدام |

**تصمیم:** Slice 1 = نرمال‌سازی پیام‌های Chat (مطابق §7 فاز)؛ Slice 2 = Ledger رویدادهای یادگیری (مطابق §9 فاز، فقط expand + دو تولیدکنندهٔ کم‌ریسک). بقیهٔ حوزه‌ها فقط Proposal.

**دلیل انتخاب Chat به‌عنوان Slice 1:** بیشترین حجم و نرخ تراکنش، مشخص‌ترین قرارداد فاز (بخش 7)، Rollback بی‌خطر چون JSON مرجع باقی می‌ماند، و ارزش عملی فوری (جست‌وجوی رابطه‌ای، شمارش بدون Blob-scan، آماده‌سازی Citation رابطه‌ای).

## 7. مدل دادهٔ هدف Slice 1 — Chat

```
chat_messages            ← هر پیام JSON به‌صورت یک ردیف
  id              INTEGER PK
  session_id      FK chat_sessions.id (index)
  message_id      VARCHAR(128)   ← شناسهٔ قدیمی کلاینت، حفظ کامل
  seq             INTEGER        ← ترتیب دقیق در آرایهٔ JSON
  role            VARCHAR(16)    (user|assistant)
  content         TEXT           ← بدون خلاصه/بازنویسی
  created_at      TIMESTAMPTZ NULL  ← فقط برای پیام‌های زندهٔ dual-write؛ backfill=None (بدون ساخت زمان جعلی)
  provenance      VARCHAR(16)    ('backfill' | 'live')
  source_checksum CHAR(64)       ← sha256 دیکشنری canonical پیام، برای Reconciliation
  metadata_json   JSON           ← کلیدهای اضافی ناشناختهٔ آینده (هیچ چیز دور ریخته نمی‌شود)
  schema_version  INTEGER = 1
  UNIQUE(session_id, message_id)
  INDEX(session_id, seq)

chat_message_parts       ← محتوای پیام به‌صورت part (فعلاً یک part متنی per پیام؛ ساختار برای بلوک‌های آینده)
  id INTEGER PK, message_row_id FK chat_messages.id CASCADE, part_index INTEGER,
  part_type VARCHAR(32) ('text'), text TEXT NULL, payload_json JSON NULL
  UNIQUE(message_row_id, part_index)

chat_message_citations   ← حفظ کامل Provenance Citation
  id INTEGER PK, message_row_id FK CASCADE, citation_index INTEGER,
  book_id INTEGER NULL, book_title VARCHAR(255) NULL, grade_number INTEGER NULL,
  chapter_number INTEGER NULL, chapter_title VARCHAR(255) NULL,
  pdf_page_index INTEGER NULL, printed_page_number INTEGER NULL,
  chunk_ref VARCHAR(160) NULL,
  payload_json JSON NOT NULL    ← کل دیکشنری اصلی citation (هیچ فیلدی گم نمی‌شود)
  UNIQUE(message_row_id, citation_index)

chat_message_attachments
  id INTEGER PK, message_row_id FK CASCADE, attachment_index INTEGER,
  filename VARCHAR(512), user_file_id VARCHAR(36) NULL (best-effort resolve),
  payload_json JSON NULL
  UNIQUE(message_row_id, attachment_index)
```

### قواعد حفظ تاریخچه

- شناسه‌های قدیمی (`message_id`) حفظ می‌شوند.
- ترتیب دقیق با `seq`؛ Timestamp فقط برای ردیف‌های زندهٔ جدید — backfill هیچ زمانی نمی‌سازد (NULL + provenance='backfill').
- محتوا هرگز خلاصه/بازنویسی نمی‌شود؛ دیکشنری کامل پیام در `source_checksum` قابل راستی‌آزمایی است.
- مالکیت از Session (user_id) می‌آید؛ ردیف‌های پیام بدون Session معتبر ذخیره نمی‌شوند.

## 8. مدل دادهٔ هدف Slice 2 — Learning Events Ledger

```
learning_events
  id              VARCHAR(36) PK (uuid)
  event_id        VARCHAR(64) UNIQUE   ← شناسهٔ رویداد برای ردیابی بیرونی
  user_id         VARCHAR(36) NOT NULL (index)   ← مالک یکتا؛ هیچ cross-user
  event_type      VARCHAR(48) NOT NULL (index)   ← واژگان فاز: flashcard_reviewed | exam_submitted | exercise_answered | study_activity_recorded | mistake_created | mistake_resolved | learning_objective_updated
  occurred_at     TIMESTAMPTZ NOT NULL
  source          VARCHAR(32) NOT NULL ('flashcard_service' | 'exam_service' | ...)
  source_reference VARCHAR(255) NOT NULL
  entity_type     VARCHAR(48) NULL
  entity_id       VARCHAR(64) NULL
  provenance      JSON NULL
  schema_version  INTEGER NOT NULL = 1
  idempotency_key VARCHAR(160) NOT NULL UNIQUE   ← تحویل دوباره = بدون شمارش تکراری
  created_at      TIMESTAMPTZ server default
  INDEX(user_id, occurred_at), INDEX(event_type, occurred_at)
```

تولیدکننده‌های این فاز (همه در همان Transaction عمل اصلی). **قرارداد قطعی — اصلاح‌شده به‌موجب §14.3 و Final Amendment §4:** فهرست زیر، «مسیرهای مالکِ Orchestration» را معرفی می‌کند، نه تابع‌های داخلی؛ `flashcard_service.apply_review` خودش فقط منطق SM-2 است و **هرگز مستقلاً Event تولید نمی‌کند** (این بند فهرست قدیمی §8 را که «Event از apply_review» می‌گفت، جایگزین می‌کند):
- `flashcard_reviewed` از **Orchestration مرور مستقیم** (`POST /reviews` → `flashcard_service.review_with_idempotency`) — کلید: هدر اختیاری `Idempotency-Key` → `review:{user}:{operation_id}`؛ Event **پیش از اجرای SM-2** به‌صورت اتمیک Claim می‌شود (`INSERT … ON CONFLICT DO NOTHING`) و فقط درخواست برنده SM-2 را اجرا می‌کند؛ کلاینت بدون هدر: کلید fallback `review:{user}:{card}:{uuid4()}` (یک Event به‌ازای هر درخواست واقعی — محدودیت Retry مستند). روی Event تکراریِ commit‌شده، پاسخ معادل بدون اجرای مجدد SM-2 برگردانده می‌شود؛ کلید متعلق به کاربر/کارت ناسازگار → HTTP 409.
- `flashcard_reviewed` از `flashcard_service.answer_study_card` (مسیر study-session؛ مالک Duplicate Guard و Orchestration) — کلید: `study_answer:{session}:{card}`؛ guard روی `results_json` پس از قفل/Refresh سطر Session و پیش از اجرای SM-2 بررسی می‌شود؛ Event همان Claim عملیات است (دقیقاً یک‌بار؛ تکرار = پاسخ `already_recorded=true`، نه Event دوم)؛ فراخوانی داخلی `apply_review` Event دوم تولید نمی‌کند.
- `exam_submitted` از `exam_service.submit_exam` — کلید: `exam_submitted:{exam_session_id}` (submission تکراری با گارد status یکتا رد می‌شود = بدون Event دوم و بدون تصحیح مجدد).

هیچ مسیر دیگری خارج از این سه تولیدکنندهٔ مصوب Event ثبت نمی‌کند. عدم تغییر: الگوریتم SM-2، منطق تصحیح، Quota، هیچ Read مسیر موجود. Ledger صرفاً ضمیمه است.

## 9. راهبرد Migration (Expand → Dual → Backfill → Reconciliation → Contract)

- **Expand:** یک Migration مستقل (`phase10_chat_normalization_and_learning_events`) روی head فعلی؛ فقط create_table/create_index — هیچ ALTER روی جداول موجود؛ JSON قدیمی دست‌نخورده.
- **Dual-Write:** `app/services/chat_normalization.py::sync_session_messages()` در **همان Transaction** نوشتن JSON صدا زده می‌شود (create/update در tutor.py). Mirror-sync بر اساس آرایهٔ JSON فعلی: upsert بر `(session_id, message_id)`، حذف ردیف‌های absent، حفظ `created_at` ردیف‌های موجود. Write ناقص ناممکن است چون هر دو ساختار در یک DB transaction کامیت می‌شوند.
- **Dual-Read:** تنظیم `chat_message_read_mode` (پیش‌فرض `json`): `json` = رفتار امروز؛ `dual` = خواندن رابطه‌ای + راستی‌آزمایی parity؛ در مغایرت → fallback به JSON + ثبت Conflict.
- **Backfill:** `app/services/chat_backfill.py` + CLI `backend/scripts/phase10_backfill_chat.py`؛ batch کوچک (پیش‌فرض 25)، checkpoint در جدول `phase10_backfill_checkpoints` (وضعیت per job)، idempotent (skip اگر checksum یکسان)، ثبت processed/skipped/errors؛ restart از آخرین نقطهٔ تأییدشده.
- **Reconciliation:** `backend/scripts/phase10_reconcile_chat.py` — Row Count، Checksum per message، Source IDs، Ownership، Referential Integrity، Duplicate، Missing؛ خروجی JSON + MD در `docs/phase10/`.
- **Contract (حذف JSON):** در این فاز **انجام نمی‌شود**. حذف فقط پس از: Reconciliation کامل + Dual-Read موفق + تست همهٔ Consumerها + تأیید Backward Compatibility + تأیید مالک پروژه.

## 10. امنیت، مالکیت، حریم خصوصی

- جدول‌های جدید فقط با `session_id`/`message_row_id` از جدول مالک (chat_sessions) قابل دسترسی‌اند؛ همهٔ مسیرهای API همان فیلتر `user_id == current_user.id` را نگه می‌دارند.
- هیچ نقش جدید، هیچ دسترسی بین‌کاربری، هیچ سیاست Retention/Consent جدید.
- Learning Events با `user_id` ثبت می‌شوند و هر گزارش آینده باید بر همان فیلتر باشد.
- Answer Key آزمون در این فاز جابه‌جا نمی‌شود؛ جداسازی ساختاری کلید در Proposal (§3) مانده و نیازمند تصمیم مالک است.

## 11. Downgrade و ایمنی

- Downgrade این فاز فقط جداول جدید را حذف می‌کند؛ JSON قدیمی در طول کل فاز مرجع باقی می‌ماند، پس هیچ تنها-نسخه‌ای از داده از بین نمی‌رود.
- اگر پس از Backfill دادهٔ «فقط رابطه‌ای» (مثلاً created_at پیام‌های زنده) به‌وجود آمده باشد، Downgrade پیش از اجرا با هشدار در گزارش Reconciliation مشخص می‌شود؛ Read mode باید به `json` برگردد (رفتار امروز حفظ می‌شود).
- Downgrade destructive روی دادهٔ موجود ممنوع و در این فاز لازم نشده است.

## 12. تصمیم‌های باز برای مالک (خارج از این فاز)

1. حذف نهایی JSON پیام‌ها (Contract) پس از تکمیل موارد §9.
2. جداسازی ساختاری Answer Key آزمون (جدول خصوصی) + بازطراحی Serializer.
3. منبع قیمت واقعی AI (Pricing Version / Actual Cost) — نیازمند Provider invoices؛ بدون آن، هر هزینه «estimated» می‌ماند و باید برچسب بخورد.
4. Retention/Consent برای Media Assets و Ledger رویدادها.

---

## 13. Amendment (پیاده‌سازی — 2026-11-24، نسخهٔ نهایی)

اصلاحات زیر در طول پیاده‌سازی نهایی قطعی شدند و جایگزین/تکمیل‌کنندهٔ متن بالا هستند:

1. **Shadow-Read (به‌جای Dual-Read):** در حالت `chat_message_read_mode=dual`، همیشه JSON به API/Frontend تحویل داده می‌شود؛ نسخهٔ رابطه‌ای فقط برای راستی‌آزمایی parity خوانده می‌شود و هر واگرایی به‌عنوان Conflict ثبت می‌گردد. هیچ دادهٔ رابطه‌ای به Client تحویل نمی‌شود و Relational-Read Cutover در این فاز ممنوع است. (بند §9 خط 3 قبلی اصلاح شد.)
2. **Fallback ID قطعی:** پیام‌های با شناسهٔ غایب/خالی/تکراری حذف نمی‌شوند؛ شناسهٔ جایگزین `auto-{seq}-{hash12}` بر پایهٔ `(session_id, seq, checksum)` تولید می‌شود (قطعی بین اجراهای Backfill — بدون UUID تصادفی)، مقدار اصلی در `metadata_json.legacy_id` حفظ و با `id_replaced=true` علامت می‌خورد؛ تعدادشان در Reconciliation گزارش می‌شود.
3. **Checksum نسخهٔ 3:** `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))` + SHA-256 روی کل دیکشنری پیام.
4. **قفل نویسندهٔ همزمان:** در PostgreSQL سطر Session پیش از Mirror با `SELECT ... FOR UPDATE` قفل می‌شود؛ مالکیت Session از سطر Database تأیید می‌شود (شیء caller صرفاً مبنای اعتماد نیست).
5. **Attachment فقط با تطبیق یکتا:** `UserFile` فقط وقتی لینک می‌شود که دقیقاً یک فایل active با `user_id == session.user_id` و `chat_session_id == session.id` و همان filename وجود داشته باشد؛ در غیر این صورت `user_file_id=NULL` و مقدار اصلی حفظ می‌شود. تطبیق صرفِ filename ممنوع.
6. **Downgrade محافظت‌شده:** Downgrade با وجود ردیف در `learning_events`، ردیف `provenance='live'` در `chat_messages` یا Checkpoint در وضعیت `running` با خطای واضح متوقف می‌شود؛ ردیف‌های Backfill (بازساخت‌پذیر کامل از JSON) قابل حذف‌اند.
7. **Idempotency-Key مرور مستقیم:** کلید `review:{user_id}:{operation_id}` از هدر اختیاری `Idempotency-Key` می‌آید (Client per-action تولید می‌کند؛ Retry همان کلید؛ کلیک جدید کلید جدید). درخواست‌های بدون هدر رفتار قبلی را حفظ می‌کنند (هر درخواست واقعی یک رویداد؛ محدودیت مستند). کلید Study-session قطعی است: `study_answer:{session}:{card}`؛ کلید آزمون: `exam_submitted:{exam_session_id}` (Submission یکتاست).
8. **سازگاری حذف حساب:** طبق سیاست فعلی پروژه (Soft delete ردیف‌ها را نگه می‌دارد؛ Hard delete فقط بدون history)، `learning_events` به شرط history اضافه شد تا Hard delete وقتی Event وجود دارد رد شود؛ Events هرگز به کاربر دیگری منتسب نمی‌شوند.
9. **SQLite Savepoint quirk (مستند):** درایور pysqlite در RELEASE SAVEPOINT تراکنش را Commit می‌کند؛ نتیجهٔ عملیاتی در SQLite: رویداد در لحظهٔ ثبت پایدار می‌شود و در صورت Rollback کلِ عمل اصلی، کلید idempotency مانع شمارش دوباره در Retry می‌شود — تضمین تحویل‌شده («هیچ شمارش تکراری») روی هر دو Dialect یکسان است. روی PostgreSQL رفتار اتمیک کامل برقرار است.

---

## 14. Amendment — Transactional Integrity & Operation-Level Idempotency

**وضعیت:** Accepted (2026-11-24) — تکمیل‌کنندهٔ §13؛ بدون تغییر رفتار تجاری، قرارداد API، الگوریتم SM-2، منطق تصحیح آزمون یا سیاست Quota.

### 14.1 تضمین Transaction واقعی در SQLite و PostgreSQL

- ثبت Learning Event و تغییر وضعیت عملیات اصلی در **یک Transaction واقعی و مشترک** انجام می‌شود: Commit عمل اصلی ⇔ Commit Event؛ Rollback عمل اصلی ⇔ Rollback Event؛ هیچ Event مستقلی بدون عمل موفق باقی نمی‌ماند.
- **ممنوع:** SAVEPOINT/`begin_nested()` در مسیر ثبت Event. دلیل اثبات‌شده با نسخه‌های واقعی پروژه (Python 3.12.16، SQLAlchemy 2.1.9، aiosqlite 0.22.1، SQLite 3.53.1): درایور pysqlite در `RELEASE SAVEPOINT` تراکنش را Commit می‌کند و `ROLLBACK` بعدی بی‌اثر می‌شود (آزمون خام sqlite3: پس از RELEASE، خطای «no transaction is active»). بنابراین Idempotency با Savepoint کنترل نمی‌شود.
- **روش قطعی:** درج Event به‌صورت یک دستور DML با **Conflict Handling بومی Dialect** — `INSERT … ON CONFLICT (idempotency_key) DO NOTHING` (SQLite ≥3.24 و PostgreSQL هر دو پشتیبانی می‌کنند). اثبات تجربی: claim+rollback → حذف claim؛ claim+commit → پایدار؛ کلید تکراری → `rowcount=0` بدون خطا و بدون آلوده‌شدن تراکنش؛ سمت PG نیز کامپایل معتبر (بخش 10 گزارش نهایی).
- هیچ مسیر ثبت Event `commit()` مستقل ندارد؛ مالک Transaction، Service/لایهٔ فراخواننده است. خطای دیتابیس هنگام ثبت Event **منتشر می‌شود** تا Commit عمل اصلی رخ ندهد.
- SELECT پیش‌فحص فقط Fast Path است؛ داوری هم‌زمانی با Constraint یکتا انجام می‌شود، نه با SELECT.

### 14.2 Idempotency در سطح کل عملیات SM-2

- با هدر `Idempotency-Key`، کلید `review:{user_id}:{operation_id}` **پیش از اجرای SM-2** به‌صورت اتمیک در Ledger claim می‌شود (همان دستور ON CONFLICT، همان تراکنش). فقط برندهٔ claim اجازهٔ اجرای SM-2 دارد.
- Retry پس از موفقیت کامل: claim موجود → پاسخ معادل از وضعیت زمان‌بندی فعلی کارت ساخته می‌شود (`serialize_review` — همان الگوی Duplicate Guard مسیر Study)؛ SM-2 دوباره اجرا نمی‌شود؛ Event دوم ساخته نمی‌شود؛ قرارداد پاسخ `{"card_id","review"}` بدون تغییر.
- شکست عمل اصلی بعد از claim → Rollback کل تراکنش (claim هم حذف) → Retry واقعی می‌تواند عملیات را اجرا کند.
- دو درخواست هم‌زمان با کلید یکسان: Constraint یکتا داوری می‌کند (روی PG، INSERT دوم تا تعیین تکلیف تراکنش اول منتظر می‌ماند؛ روی SQLite، lock تک‌نویسنده). بازنده پاسخ replay می‌گیرد.
- کلید متعلق به کاربر/کارت ناسازگار → HTTP 409، بدون اختلاط داده.
- درخواست‌های بدون هدر: رفتار قبلی حفظ می‌شود (هر درخواست واقعی یک رویداد با کلید UUID)؛ محدودیت Retry مستند است.
- Client (Frontend) برای هر فعالیت واقعی یک Key می‌سازد و در Retry همان فعالیت همان Key را می‌فرستد؛ کلیک جدید Key جدید.

### 14.3 جلوگیری از Event دوگانه در Study

- گراف فراخوانی واقعی: `answer_study_card` → `apply_review` (بدون Event) → `record_review_outcomes` (یک Event با کلید `study_answer:{session}:{card}`). `apply_review` خودش هرگز Event نمی‌سازد.
- Duplicate Guard موجود واقعاً **قبل از** `apply_review` برمی‌گردد (results_json guard) → SM-2 برای هر کارت در هر Session حداکثر یک‌بار؛ پاسخ تکراری `already_recorded=true` با وضعیت فعلی Review.
- قاعده: برای هر فعالیت واقعی کاربر حداکثر یک Event معتبر `flashcard_reviewed`.

### 14.4 قفل و خواندن مجدد Chat در Backfill/Dual-Write

- ترتیب قطعی در `sync_session_messages`: شناسهٔ Session → قفل سطر (PostgreSQL: `SELECT ... FOR UPDATE`؛ SQLite: تک‌نویسنده — ادعای برابری Lock نمی‌شود) → **خواندن مجدد `messages` از سطر قفل‌شده** → تأیید مالکیت → Checksum با تابع مشترک → Mirror → Checkpoint در تراکنش صحیح.
- استفاده از Snapshot قدیمی caller برای Mirror ممنوع است؛ APIها JSON را روی همان شیء ORM تنظیم می‌کنند و sync وضعیت جاری DB را آینه می‌کند.

### 14.5 تابع Canonical Checksum واحد

- تنها `canonical_message_checksum` در `app/services/chat_normalization.py` مجاز به محاسبهٔ `source_checksum` است: `json.dumps(message, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` + SHA-256. Dual-Write، Backfill و Reconciliation همگی همین تابع را import می‌کنند؛ پیاده‌سازی موازی ممنوع.
