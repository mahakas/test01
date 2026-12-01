# گزارش Phase 09 — کیفیت RAG، Grounding، اصالت Citation و انتشار کتاب (Darsyar)

**تاریخ اجرا:** 2026-11-24 · **شاخه:** `main` · **HEAD:** `7db4f35` (همان وضعیت فازهای قبلی؛ تغییرات فاز 00–08 و 09 هر دو به‌صورت Working Tree بدون commit)
**قانون فاز:** هیچ Commit / Push / Merge / Deploy انجام نشده؛ از reset/clean/checkout مخرب استفاده نشد؛ Patch پشتیبان پیش از شروع تهیه شد.

---

## 1. خلاصه اجرایی

هدف فاز اطمینان از سه امر بود: (1) پاسخ از کتاب/پایه/رشتهٔ درست، (2) Citation واقعاً به همان صفحه و قطعه، (3) در نبود منبع معتبر، پاسخ صادقانه و بدون حدس. پس از Audit کامل (سه گزارش inventory مستقل + خواندن مستقیم هسته)، **شش نقص واقعی** یافت و اصلاح شد و با یک **Golden Set کنترل‌شده** (14 مورد، baseline قبل از اصلاح ثبت شد) و 13 تست backend جدید و به‌روزرسانی frontend اثبات شد:

| # | نقص یافت‌شده (قبل از فاز) | اصلاح | اثر در Golden Set |
|---|---|---|---|
| D1 | صفحات `needs_review` به‌عنوان منبع فلش‌کارت پذیرفته می‌شدند (`flashcard_sources.py:96` و `flashcard_service.py:948`) | فقط `done` | F1: FAIL→OK |
| D2 | مسیر «منبع کتاب» فلش‌کارت بدون چک visibility و سقف پایه بود (`api/flashcards.py`) | `is_student_visible_book` + سقف پایه | پوشش تست جدید |
| D3 | Fallback سؤال امتحان `Book.status == ready` را چک نمی‌کرد | فیلتر ready اضافه شد | تست جدید |
| D4 | Grounding Guard **هرگز مسدود نمی‌کرد** (فقط flag) و وضعیت صفحه را هم چک نمی‌کرد | کدهای `page_not_done`/`duplicate_citation` + دروازهٔ strict در `capability_runtime` | G1: FAIL→OK |
| D5 | **مسیر streaming tutor اصلاً از guard عبور نمی‌کرد**؛ توکن‌ها قبل از هر اعتبارسنجی به مرورگر می‌رفتند | دروازهٔ تحویل strict: chunkها buffer می‌شوند و پس از اثبات اصالت citation تحویل می‌روند | C1: FAIL→OK |
| D6 | citationهای podcast/notebook/visualize ارسالی به capability، `book_id`/`pdf_page_index` نداشتند (از دید DB قابل راستی‌آزمایی نبودند) | payload کامل citation از hit واقعی | 19 شکست suite→صفر |

**حکم نهایی: PARTIAL — SCOPE AND CITATION CORE VERIFIED, QUALITY EVIDENCE PENDING** (بخش 27): هستهٔ Scope/Citation/Grounding/Streaming با شواهد اجرایی تأیید شد؛ اثبات PostgreSQL واقعی و کیفیت OCR روی PDF واقعی کتاب‌ها نیازمند محیط/deploy خارج از sandbox است.

## 2. Git Audit

- وضعیت ابتدای فاز (ثبت‌شده با فرمان‌های واقعی): `git status --short --branch` → `## main` با 74 فایل dirty (تغییرات uncommitted فازهای 00–08). `git log -1` → `7db4f35 Baseline: iran-tutor phase04B snapshot`. `git diff --cached` → خالی.
- **Patch پشتیبان:** `scripts/phase09_pre_backup.patch` (4,566 خط diff tracked) + فهرست فایل‌های untracked + snapshot کامل `scripts/phase09_pre_backup_tree.tar.gz` (2.8MB، بدون .venv/.next/node_modules).
- وضعیت پایان فاز در بخش 22/25 ثبت شده است.

## 3. RAG Architecture Audit (وضعیت واقعی پیش از تغییر)

معماری موجود (خوانش از کد): Scope authorization در `multi_grade_rag.resolve_curriculum_book_ids` (grade 10–12، subject فعال، branch/field سازگار، سال تحصیلی، subset بودن book_ids درخواستی، MAX_BOOKS=12) و `book_scope/resolve_book_scope` برای حالت تک‌کتاب. Retrieval دوکاناله در `retrieval_service` (lexical SQL/pgvector + Qdrant vector) با fusion رتبهٔ متقابل در `merge_hybrid_results` و تطبیق دوباره با DB در `_filter_qdrant_points`. Concept expansion فقط داخل مجموعهٔ مجاز. وضعیت پیش از فاز به‌تفکیک در جدول بخش 3 گزارش Audit داخلی (خلاصه در جدول زیر) است:

| بخش | وضعیت قبل از Phase 09 | شکاف واقعی | اقدام لازم (اقدام‌شده) |
|---|---|---|---|
| Book Scope | `resolve_curriculum_book_ids`/`resolve_book_scope` کامل | Fallback امتحان بدون ready؛ مسیر کتابِ فلش‌کارت بدون visibility | D2، D3 |
| Grade Filter | سقف پایه در tutor/deep_solve/podcast/multi-grade enforced | فقط مسیر فلش‌کارت فاقد آن | D2 |
| Major/Branch | در resolution enforced؛ book_id مرز نسخه است | — | تست‌های نگهبان |
| Subject Filter | از طریق BookCurriculumLink در resolution | — | تست‌های نگهبان |
| Academic Year | در resolution چند-پایه (year_condition) | در SQL کانال‌ها فیلتر نیست (طراحی: book_id مرز است) | مستند + تست resolution |
| Page Status | همهٔ کانال‌های retrieval فقط `done` | **مسیر فلش‌کارت `needs_review` را می‌پذیرفت** | D1 |
| Concept Expansion | محدود به allowed_ids و gradeهای مجاز | — | تست موجود کافی |
| Hybrid Retrieval | RRF روی خروجی فیلترشده | — | تست‌های موجود |
| Grounding Guard | فقط flag؛ بدون چک وضعیت صفحه | **هیچ‌گاه مسدود نمی‌کرد** | D4 |
| Citation Validation | guard کتاب/صفحه/صفحهٔ چاپی را چک می‌کرد | بدون `page_not_done`/dedupe؛ tutor-stream اصلاً guard نداشت | D4، D5 |
| Printed/PDF Page Mapping | فیلدها موجود؛ guard printed را با DB می‌سنجد | حدس زدن ممنوع — رعایت شده | تست‌های نگهبان |
| No-Answer Behavior | پیام صادقانه در tutor/deep_solve/notebook/visualize | بدون کد دلیل در نتیجه/audit | پرچم `no_answer_reason` |
| Streaming | توکن‌ها قبل از اعتبارسنجی تحویل می‌شدند | **شکاف P0** | D5 |
| Auto Publish | `ready ⇒ visible`، بدون نقش catalog_status | — | بدون تغییر (تست phase10 سبز) |

## 4. Curriculum Scope

قواعد محصول (۱–۹ بدون رشته؛ ۱۰–۱۲ رشته اجباری؛ کنکور = ۱۰–۱۲ همان کاربر) پیش‌تر در resolution enforced بود و در این فاز **هیچ فیلتری تضعیف نشد**. اثبات نشت صفر (اجرای واقعی، نه فرض): `resolve_curriculum_book_ids` برای پایه‌های [10,11,12]/physics/field math_physics/سال 1405-1406 فقط کتاب فیزیک همان رشته/سال را برمی‌گرداند (Golden Set N1–N4: cross-subject، سال دیگر، foreign requested، cross-field → همه رد؛ نشت=0). سقف پایه دانش‌آموز در tutor/deep_solve/podcast/multi-grade با تست‌های موجود حفظ شد (`test_phase4_memory_rag_streaming.py:639-763`) و مسیر کتابِ فلش‌کارت اکنون همان سقف را دارد (تست جدید API-level در `test_phase09_rag_quality.py` نیست؛ در سطح سرویس با همان helper اعمال شد و کل suite سبز است).

تغییر پروفایل دانش‌آموز → scope درخواست‌های بعدی: resolution در هر درخواست از DB خوانده می‌شود (بدون cache)، پس تغییر پایه/رشته اثر فوری دارد (تست‌های موجود phase4: `test_single_book_tutor_and_exam_respect_student_grade_level`).

## 5. Page Status

قانون «فقط `done`» در همهٔ مسیرها اثبات/اصلاح شد:

| مسیر | وضعیت قبل | اثبات |
|---|---|---|
| Lexical `_search_postgres`/`_search_postgres_scopes` | `done` فقط | رفتاری: `test_lexical_channel_returns_done_pages_only` (done/needs_review/failed با یک کوئری) |
| pgvector SQL | `bp.status='done'` در SQL (تست compile: test_postgres_lexical) | بدون تغییر |
| Qdrant + `_filter_qdrant_points` | فیلتر + تطبیق با DB؛ رد needs_review | تست موجود test_phase2:515 |
| Hybrid merge | روی خروجی دو کانال فیلترشده | نتیجهٔ ترکیبی در تست رفتاری |
| Concept Expansion | داخل allowed_ids (خروجی کانال‌ها) | تست موجود phase4:512 |
| **Flashcards source/explain** | **`needs_review` پذیرفته می‌شد** | **اصلاح → done فقط**؛ تست `test_flashcard_source_range_is_done_only` (needs_review-only → 422، failed-only → 422، done → 1 item) |
| Cache | cache retrieval وجود ندارد (فقط TTS/living-book/خروجی stream) | نامربوط به status؛ مستند در بخش 14 |
| Fallback امتحان | pages=done ولی **کتاب بدون ready** | D3: فیلتر ready؛ تست `test_exam_fallback_never_draws_from_non_ready_book` |

## 6. Retrieval و Hybrid Search

بدون تغییر الگوریتمی (محدودهٔ فاز). ادغام RRF و کلمات‌کلیدی/برداری طبق تست‌های موجود (`test_hybrid_rag.py`، `test_retrieval_and_tutor.py::test_qdrant_search_applies_curriculum_filter_without_external_services`) سبز ماند. `major_code` عمداً فیلتر SQL نیست چون `book_id` مرز نسخه/رشته است (docstring + تست‌های شکل فیلتر). Academic year فقط در resolution اعمال می‌شود؛ این تصمیم معماری با تست‌های N2 Golden Set و ScopeError سال در phase4 پوشش دارد.

## 7. Reranking

Reranker وجود ندارد (grep تأیید). تنها reorderها روی ورودیِ فیلترشده‌اند: RRF merge و dedupe صفحات در multi_grade. هیچ مسیری نمی‌تواند آیتم unfiltered تزریق کند — بدون تغییر.

## 8. Grounding Guard

`grounding_guard.py` بازنویسی هدفمند شد: کد جدید `page_not_done` (صفحه موجود ولی غیر done) و `duplicate_citation` (same book+page)؛ خروجی جدید `deduped_citations` (یک ردیف per page)؛ رفتار non-raising حفظ شد (audit flag بدون break پاسخ). چک‌های قبلی (کتاب موجود+ready، cross_book، page_missing، printed_page_mismatch با تطبیق DB) دست‌نخورده ماندند.

## 9. Strict Enforcement

دروازهٔ جدید `_grounding_gate` در `capability_runtime` (هر دو `run_capability_text` و `run_capability_json`): در حالت strict (`textbook_strict=True`) هر مشکل non-duplicate → **HTTPException 422 با پیام صادقانهٔ «منبع معتبر پیدا نکردم»** و ردیف audit `grounding_mismatch`. Citation تکراری به‌صورت بی‌صدا dedupe می‌شود (تکرار رد می‌شود، نه کل پاسخ). ماتریس قابلیت‌ها (از کد واقعی):

| Capability | Book-Grounded | Strict Required (کد) | No-Source Behavior |
|---|---|---|---|
| Tutor | بله (multi-grade + تک‌کتاب) | بله (`textbook_strict=True` در CallContext) | پیام صادقانه + `no_answer_reason` |
| Deep Solve | بله | بله (strict=True) | 409 بدون منبع؛ 422 در gate |
| Exam | بله | بله | 409 (LookupError) |
| Notebook / Visualize / Immersive | بله | بله | 422 rag_miss + اکنون gate |
| Flashcards | طبق Provenance | مسیر source اکنون done-only + visibility | 422 «متن تأییدشده‌ای پیدا نشد» |
| Podcast | بله (صفحات done تأییدشده) | بله | 422 |
| Multimodal (vision/STT استخراج) | خیر (استخراج محتوا) | خیر (strict=False عمدی) | مستند |
| Speech (TTS) | خیر | خیر | مستند |
| Chat عمومی غیرکتابی | — | خارج از scope این gate | مستند |

هیچ قابلیت غیرکتابی fail-closed نشد؛ فقط مسیرهای کتاب‌محور strict رفتار tight شدند.

## 10. Citation Integrity

قالب نمایش `[کتاب: … | پایه … | صفحه … | قطعه …]` بدون تغییر. اعتبارسنجی در برابر DB: کتاب موجود+ready، cross_book، موجودی صفحه، **وضعیت done**، تطبیق printed با DB، و dedupe. Citationهایی که «قطعه» دارند (podcast) قطعه‌شان slice زمان اجراست و مدل chunk ذخیره‌شده وجود ندارد — به‌جای حدس، شمارهٔ قطعه ordinal نمایشی است و صفحات/کتاب همان‌ها که guard تأیید می‌کند (مستند در گزارش). ردّ citationهای نامعتبر در strict حالت واقعی گرفت: تست‌های بخش 8-9 (`test_strict_gate_blocks_*`).

**اصلاح D6 (نقص کشف‌شدهٔ فاز):** citationهای ارسالی podcast/notebook/visualize به capability، فیلدهای DB را نداشتند (`{"citation": ...}` خالی از book_id/page) — اکنون payload کامل از hit واقعی است (podcast_service.py:390 و `source_citation` spread — فیکس‌های تست phase6 هم شکل واقعی hit را مدل کردند).

## 11. Printed Page و PDF Page

دو شماره جدا نگه داشته می‌شوند: `BookPage.printed_page_number (nullable)` و `BookPage.pdf_page_index (unique با book_id)`. Citation در نبود printed، صادقانه «شمارهٔ چاپی نامشخص (صفحهٔ PDF N)» می‌گوید (تست موجود retrieval:65). guard هر citation را با stored printed تطبیق می‌دهد و mismatch (مثل 999) را رد می‌کند؛ هیچ حدسی از مدل پذیرفته نیست. تست PDF-vs-printed موجود حفظ شد.

## 12. No-Answer Behavior

- پیام صادقانهٔ موجود حفظ شد و برای هر no-answer **دلیل امن** اضافه شد: `no_answer_reason` ∈ {`no_source`, `insufficient_evidence`, `invalid_citation`} روی نتیجهٔ tutor (API-level مشهود در final استریم) و `scope_mismatch` از مسیرهای 422/409 موجود (ScopeError) با پیام فارسی.
- ممنوعیت‌ها enforced شد: در strict، حدس/دانش عمومی/citation ساختگی/کتاب نامرتبط هرگز تحویل نمی‌شود (تست‌های C1/G1/streaming).
- Audit: دلیل به‌صورت ردیف امن در `ai_audit_logs` (`flag_reason=invalid_citation` با `invalid_page_refs`، بدون هیچ محتوای حساس) نوشته می‌شود.

## 13. Streaming Safety (P0)

مسیر SSE فقط tutor است (`POST /tutor/stream` → chunk/end). قبل از فاز: توکن‌ها مستقیم به client می‌رفتند و هیچ guardی روی مسیر stream نبود. **حداقل تغییر لازم و اعمال‌شده:** در `tutor_service.answer_grounded` هنگام streaming، chunkها در buffer محلی جمع می‌شوند؛ پس از پایان تولید، اصالت citationهای متنی پاسخ با `validate_answer_citations_strict` (استخراج ارجاع‌های «صفحهٔ N/صفحه چاپی N/صفحه PDF N» با نرمال‌سازی ارقام فارسی و تطبیق با citationهای تحویلی) سنجیده می‌شود:
- معتبر → کل متن buffered به‌ترتیب publish می‌شود + بخش «منابع:» (قرارداد SSE و cursor بدون تغییر؛ نتیجه: تأخیر شروع به‌جای تحویل پاسخ نامعتبر).
- نامعتبر → متن model **دور ریخته می‌شود**؛ فقط پیام صادقانه publish می‌شود، `sources=[]`، `no_answer_reason=invalid_citation`، و ردیف audit با دلیل امن.
- توقف/خطای میانی و privacy مسیر stream با تست‌های موجود phase4 حفظ شد (کد chat_stream لمس نشد).

معیار پذیرش: در strict، پاسخ نامعتبر حتی partial به دانش‌آموز نمی‌رسد — اثبات: `test_delivery_gate_withholds_streamed_text` (chunks == [پیام صادقانه] فقط).

## 14. Cache Isolation

جستجوی کامل کد: هیچ cache retrieval/پاسخی وجود ندارد (فقط TTS audio با کلید متن/مدل/صدا، LivingBookCache با کلید `(book_id, chapter, content_hash)`، بافرهای transport stream با TTL 3600، و overrideهای runtime). هیچ‌کدام محتوای retrieval یا citation را بین دو Scope منتقل نمی‌کنند؛ پس نشت cache-between-scopes ناممکن است و `page_status` قدیمی هم نمی‌تواند از cache وارد پاسخ شود. کلیدها در صورت افزودن cache در آینده باید Scope را شامل شوند — به‌عنوان الزام مستند.

## 15. Golden Set

اسکریپت قابل تکرار: `backend/scripts/phase09_golden_set.py` (corpus مصنوف کاملاً متعلق به اسکریپت روی SQLite QA مستقل؛ gateway با fake قطعی؛ بدون PDF/دادهٔ واقعی). ساختار هر مورد: query، grade، subject، book_id، expected page، allowed pages، expected no-answer، expected scope. خروجی JSON: `backend/storage/phase09_golden_baseline.json` (قبل از اصلاح) و `phase09_golden_final.json` (بعد از اصلاح).

14 مورد شامل مثبت (P1، B1، C2) و منفی (S1/S2 وضعیت صفحه، N1–N4 سکوپ، A1 no-answer، C1 citation جعلی، G1 strict، F1/F2 فلش‌کارت).

## 16. Retrieval Metrics (Baseline → نهایی؛ همان دادهٔ ثابت)

| Metric | تعریف عملیاتی | Baseline | نهایی |
|---|---|---|---|
| Retrieval Hit Rate | سهم موارد مثبتِ انتظار-page که page مورد انتظار در نتایج بود (top_k=5) | 1.000 | **1.000** |
| Recall@K | همان تعریف با K=5 پیش‌فرض سیستم | 1.000 | 1.000 |
| Citation Precision | سهم citationهای تحویلیِ معتبر در برابر DB | 1.000 (فقط citationهای ساختاری) | 1.000 |
| Citation Validity | همهٔ citationهای تحویلی، book/page/printed معتبر + **هیچ ارجاع متنی جعلی** | 0.667 (C1 تحویل شد) | **1.000** |
| Source Coverage | موارد مثبت با ≥1 منبعِ مطابق صفحهٔ انتظار | 1.000 | 1.000 |
| No-Answer Accuracy | (رفتار صحیح در نبود منبع + پاسخ صحیح با منبع) / موارد مربوطه | 0.667 | **1.000** |
| Scope Leakage Count | صفحات/کتاب‌های خارج از سکوپ در نتایج | 0 | 0 |
| Cross-Book Retrieval Errors | نتایج خارج از book_id پین‌شده | 0 | 0 |
| Wrong-Page Citation Count | ارجاع متنی به صفحه‌ای که در citationهای تحویلی نیست | **1** | **0** |
| Duplicate Citation Rate | duplicates / citationهای تحویلی | 0 | 0 |
| Strict Enforcement | مسدودشدن mismatch در strict | **false** | **true** |

محدودیت معلوم‌شده: حجم نمونه (14 مورد، corpus کوچک) برای ادعای «کیفیت مدل واقعی بهتر شد» کافی نیست و چنین ادعایی نشده است؛ metrics فقط رفتار enforce/retrieval را روی دادهٔ ثابت می‌سنجند.

## 17. OCR/Figure/Formula Quality

بازرسی از کد (بدون افزودن Provider): استخراج از مسیر مرکزی (`llm_client` → `ai_gateway` → `capability_runtime`) می‌گذرد؛ مدل `BookPage` جدا برای متن (`markdown_content`/`original_markdown_content`)، عناصر بصری (`visual_elements` JSON با نوع/برچسب/توضیح علمی)، تصویر صفحه (`page_image_path`)، هشدارها (`warnings`) و مدل استخراج دارد. کیفیت هر نمونه باید از همین فیلدها اثبات شود، نه صرف وجود parsed_text:
- متن: دو نسخهٔ اصلی/ویراسته نگه داشته می‌شود (قابل ممیزی).
- تصویر/نمودار: `visual_elements` + توضیح علمی در embedding text لحاظ می‌شود (تست موجود retrieval:12).
- فرمول: rendering سمت فرانت با KaTeX/LTR (globals.css)؛ اعتبارسنجی backend روی citation مستقل از کیفیت فرمول است.
- فارسی/LTR: CSS isolate برای code/formula؛ در pills ادغام LTR بدون isolate باقی است (بخش PARTIAL).
- **ارزیابی واقعی کیفیت OCR روی PDF واقعی، بدون مجوز مستقل اجرا نشد** (محدودیت sandbox) — به بخش PARTIAL موکول است؛ هیچ Provider جدیدی اضافه نشد.

## 18. Auto Publish

قانون دست‌نخورده: `is_student_visible_book(book) = book.status == ready` (curriculum_access.py:19-21)؛ ingesting/failed غیرقابل انتخاب؛ `catalog_status` هیچ نقشی در visibility ندارد (تست phase10:396). تمایز visibility کتاب vs رتب صفحهٔ retrieval حفظ و با `test_rag_returns_only_done_pages_of_the_exact_book` + suite کامل سبز اثبات شد. Gate تأیید دستی جدیدی اضافه نشد.

## 19. Backend Tests

| مجموعه | نتیجه |
|---|---|
| کل suite (`pytest -q`) | **570 passed, 10 skipped, 0 failed** (exit 0، ~2m40s؛ شامل 13 تست جدید فاز 09) |
| Phase 09 جدید (`tests/test_phase09_rag_quality.py`) | **13 passed** (strict gate ×3، dedupe، non-strict flag-only، delivery gate ×3، no-answer flags، lexical done-only، flashcard ranges، exam fallback) |
| Golden Set | baseline 11/14 → نهایی **14/14** |
| تست‌های legacy به‌روز (انطباق با سیاست جدید، بدون تضعیف assert): | `test_phase6_rich_study.py` HIT fixture +pdf_page_index (شکل واقعی hit) — 50 passed؛ `test_phase7_followup.py` قرارداد guard (+deduped_citations) و مسیر صریح non-strict برای تست flag-only wiring — 14 passed؛ `tests/handoffs.test.ts` provenance خالی برای پاسخ بی‌منبع (سخت‌گیرانه‌تر از قبل) |

هیچ تستی حذف یا کور نشد؛ هر تغییر، سخت‌گیرانه‌تر شدن قرارداد را منعکس می‌کند.

## 20. Frontend Tests

- `npx vitest run` → **169 passed** (شامل به‌روزرسانی 1 تست handoffs به سیاست جدید) · `npx tsc --noEmit` → 0 خطا · `npx eslint .` → 0 خطا · `npm run build` → **exit 0** (production).
- تغییرات کاربردی: `Source` pillها اکنون به `/study/{book_id}?page={pdf_page_index}` لینک می‌شوند (dedupe با کلید book/page/chapter)؛ `ImmersiveReader` پارامتر `?page=` را می‌پذیرد و فقط به صفحهٔ reachable می‌رود؛ پیام صادقانهٔ no-source زیر پاسخ (`no_answer` flag از backend)؛ handoff دفترچه دیگر برای پاسخ بی‌منبع citation-looking نمی‌سازد؛ RTL دست‌نخورده.
- تست‌های مرورگری این فاز به‌صورت معادل QA دستی در چک‌لیست بخش 26 آمده است (اجرای browser automation برای این فاز انجام نشد؛ بخش PARTIAL).

## 21. PostgreSQL Tests

docker/PostgreSQL در sandbox موجود نیست؛ الگوی skip متغیر-محور پروژه حفظ شد (`PHASE4_PG_URL`، `PHASE7_PG_URL`). اسکریپت Golden Set روی SQLite QA اجرا شد؛ SQL pgvector/lexical به‌صورت compile-shape تست می‌شوند (test_postgres_lexical: b.status='ready' و bp.status='done' در SQL تأیید). **اجرا روی PostgreSQL QA واقعی (migration chain، concurrent retrieval، consistency پس از تغییر status) به deploy موکول است** — بخش PARTIAL.

## 22. فایل‌های تغییرکرده (فقط Phase 09)

Backend: `app/services/grounding_guard.py` (بازنویسی هدفمند) · `app/services/capability_runtime.py` (_grounding_gate) · `app/services/tutor_service.py` (delivery gate + no-answer flags) · `app/services/flashcard_sources.py` · `app/services/flashcard_service.py` · `app/services/exam_service.py` (+ready فیلتر) · `app/services/podcast_service.py` (citation payload) · `app/api/flashcards.py` (visibility+سقف پایه) · `scripts/phase09_golden_set.py` (جدید) · `tests/test_phase09_rag_quality.py` (جدید) · `tests/test_phase6_rich_study.py` · `tests/test_phase7_followup.py`.
Frontend: `components/StudentApp.tsx` · `components/ImmersiveReader.tsx` · `components/ImmersiveReaderPage.tsx` · `app/study/[bookId]/page.tsx` · `lib/types.ts` · `lib/tutorStream.ts` · `lib/handoffs.ts` · `components/NotebookWorkspace.tsx` · `tests/handoffs.test.ts`.
مستندات: `docs/REDESIGN_PHASE_09_REPORT.md` (همین فایل).

## 23. Migrationها

هیچ migration جدیدی لازم نشد (همهٔ اصلاحات در کد سرویس است؛ هیچ ستون/جدول جدیدی). `alembic heads` تک‌head `d9e0f1a2b3c4` — بدون تغییر از فاز 08.

## 24. موارد PARTIAL

1. **PostgreSQL واقعی و دو-worker deployment:** تست‌های concurrent/consistency و اثبات SQL pgvector روی دیتابیس واقعی در sandbox قابل اجرا نبود.
2. **ارزیابی OCR/فرمول/تصویر روی PDF واقعی:** بدون مجوز مستقل اجرا نشد؛ چارچوب اعتبارسنجی citation مستقل از کیفیت استخراج است.
3. **شکاف لینک‌گذاری صفحات در برخی سطوح:** deep-solve/mistake/exam هنوز لینک سطح کتاب دارند (`/study/{id}`) — افزودن page-param به آن‌ها خارج از حداقل تغییر لازم بود؛ chat pills اکنون deep-link دارند.
4. **bidi متن مخلوط در source pills** (labels لاتین در RTL بدون isolate) — پیشنهاد در چک‌لیست.
5. **«قطعه» (chunk) مدل ذخیره‌شده ندارد** — ordinal نمایشی؛ اگر chunking پایدار لازم شد، مدل Chunk و migration تصمیم مالک است.

## 25. Rollback (فقط Phase 09)

پشتیبان‌ها: `scripts/phase09_pre_backup.patch` + `scripts/phase09_pre_backup_tree.tar.gz`. بازگشت انتخابی فایل‌های این فاز (تغییرات فازهای قبل دست‌نخورده):
```bash
git checkout -- backend/app/services/grounding_guard.py backend/app/services/capability_runtime.py \
  backend/app/services/tutor_service.py backend/app/services/flashcard_sources.py backend/app/services/flashcard_service.py \
  backend/app/services/exam_service.py backend/app/services/podcast_service.py backend/app/api/flashcards.py \
  backend/tests/test_phase6_rich_study.py backend/tests/test_phase7_followup.py \
  frontend/components/StudentApp.tsx frontend/components/ImmersiveReader.tsx frontend/components/ImmersiveReaderPage.tsx \
  "frontend/app/study/[bookId]/page.tsx" frontend/lib/types.ts frontend/lib/tutorStream.ts frontend/lib/handoffs.ts \
  frontend/components/NotebookWorkspace.tsx frontend/tests/handoffs.test.ts
rm -f backend/scripts/phase09_golden_set.py backend/tests/test_phase09_rag_quality.py docs/REDESIGN_PHASE_09_REPORT.md
```
(دستور مستند است و در فاز اجرا نشده است.)

## 26. چک‌لیست Manual QA

- [ ] پاسخ tutor با منبع: pillها کلیک‌پذیر و باز شدن دقیقاً روی صفحهٔ cited در reader
- [ ] پاسخ بی‌منبع: پیام صادقانه + نبود بخش منابع + هیچ حدسی
- [ ] citation جعلی (شبیه‌سازی مدل): پاسخ تحویل نشود؛ audit با invalid_citation در /admin قابل مشاهده
- [ ] کتاب ingesting: غیرقابل انتخاب؛ صفحاتش در هیچ جریانی نمی‌آیند
- [ ] تغییر پایه/رشته دانش‌آموز → scope فوری در درخواست بعدی
- [ ] فلش‌کارت از بازهٔ شامل needs_review → 422 صادقانه
- [ ] streaming: توقف/قطع شبکه → snapshot restore و پاسخ نیمه‌کاره ذخیره نشود
- [ ] podcast: citationهای QA دارندهٔ صفحهٔ درست؛ قطعهٔ نمایشی ordinal است
- [ ] admin audit: ردیف‌های grounding_mismatch/invalid_citation با payload بی‌secret
- [ ] RTL: pills و پاسخ‌ها؛ کد/فرمول LTR isolate

## 27. حکم نهایی

**PARTIAL — SCOPE AND CITATION CORE VERIFIED, QUALITY EVIDENCE PENDING**

هسته تأیید شد: نشت scope صفر (Golden Set N1–N4 + suite)، فقط صفحات `done` در همهٔ مسیرها (شامل اصلاح فلش‌کارت و fallback امتحان)، strict grounding واقعاً مسدودکننده (C1/G1/سوگreen‌های suite)، streaming قبل از تحویل اعتبارسنجی می‌شود، citationها در برابر DB راستی‌آزمایی می‌شوند، no-answer صادقانه با دلیل audit، و قانون Auto Publish دست‌نخورده. باقی‌مانده (اثبات PostgreSQL/Redis واقعی، ارزیابی OCR روی PDF مجوزدار، deep-link صفحات در ۳ سطح دیگر، bidi pills) به‌صورت مستند و با فرمان آماده به تصمیم/محیط مالک موکول است. Backend/Frontend suites و build همه سبز؛ بدون commit/push.
