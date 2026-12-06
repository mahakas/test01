# ممیزی کامل دیتابیس (`DATABASE_AUDIT.md`)

**ORM:** SQLAlchemy 2 Async (`backend/app/models/*.py` — ۱۴ فایل مدل، **۷۰ جدول**)  
**مایگریشن‌ها:** Alembic (`backend/alembic/versions/` — **۳۵ فایل**، تک‌سرشاخه `c4d5e6f7a8b9`)  
**موتورهای پشتیبانی‌شده:** PostgreSQL 16 (+ `pgvector` در CI/Supabase) و SQLite (`aiosqlite`) برای توسعه/تست سبک.  
> **توجه:** مطابق محدودیت‌های این مرحله، هیچ جدولی ساخته/حذف نشده و هیچ مایگریشنی تولید یا اجرا نشده است. اتصال `supabase` در پلتفرم فعال است اما بدون درخواست صریح کاربر به دیتابیس زنده دست زده نشده است (در `config.py:127` پشتیبانی `VECTOR_BACKEND="pgvector"` برای Supabase PostgreSQL مستند شده است).

---

## ۱. فهرست کامل تمام ۷۰ جدول ORM

### الف) احراز هویت، کاربران، پلن و مالی — `auth.py` (۹ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) | توضیح |
|---|---|---|---|---|
| `plans` | `Plan` | ۱۱ | ندارد | بسته‌های `normal`, `pro`, `vip` (نه ۴ بسته Blueprint) |
| `billing_settings` | `BillingSettings` | ۸ | ندارد | تنظیمات کلی trial و صورتحساب |
| `users` | `User` | ۲۸ | ندارد *(فاقد FK به `plans.code`!)* | اطلاعات کاربر، نقش، رمز Argon2id، `tokens_remaining` (قابل‌تغییر)، `preferences` JSON |
| `otp_codes` | `OtpCode` | ۹ | ندارد | کدهای یک‌بارمصرف پیامکی |
| `payment_transactions` | `PaymentTransaction` | ۱۳ | `users.id` | تراکنش‌های Zarinpal / Demo / `admin_grant` |
| `token_usage_logs` | `TokenUsageLog` | ۹ | `users.id` | ثبت مصرف توکن (نه دفترکل دوطرفه AI Credit) |
| `user_sessions` | `UserSession` | ۹ | `users.id` | نشست‌های HMAC قابل‌لغو |
| `legacy_admin_sessions` | `LegacyAdminSession` | ۴ | ندارد | مدیریت لغو نشست‌های ادمین قدیمی |
| `user_files` | `UserFile` | ۱۲ | `users.id` | فایل‌های آپلودشده کاربران روی دیسک |

### ب) نظام آموزشی و محتوای درسی — `curriculum.py` (۱۵ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) |
|---|---|---|---|
| `education_cycles` | `EducationCycle` | ۵ | — |
| `education_branches` | `EducationBranch` | ۷ | — |
| `fields_of_study` | `FieldOfStudy` | ۷ | `education_branches.id`, `education_grounds.id` |
| `academic_years` | `AcademicYear` | ۷ | — |
| `subjects` | `Subject` | ۸ | — |
| `grades` | `Grade` | ۶ | `education_cycles.id` |
| `majors` | `Major` | ۳ | — *(ساختار قدیمی هم‌زیست با `fields_of_study`)* |
| `books` | `Book` | ۱۷ | `academic_years.id`, `catalog_textbooks.id`, `grades.id`, `majors.id` *(دارای `source_type` شامل `supplement`)* |
| `book_curriculum_links` | `BookCurriculumLink` | ۷ | `books.id`, `education_branches.id`, `fields_of_study.id`, `subjects.id` |
| `book_pages` | `BookPage` | ۱۸ | `books.id` *(محتوای هر صفحه و وضعیت `done`/`needs_review`/`failed`)* |
| `curriculum_units` | `CurriculumUnit` | ۱۴ | `academic_years.id`, `curriculum_units.id`, `education_branches.id`, `fields_of_study.id`, `grades.id`, `subjects.id` |
| `learning_objectives` | `LearningObjective` | ۹ | `curriculum_units.id` |
| `objective_prerequisites` | `ObjectivePrerequisite` | ۳ | `learning_objectives.id` |
| `book_page_objectives` | `BookPageObjective` | ۴ | `book_pages.id`, `learning_objectives.id` |
| `learning_evidence` | `LearningEvidence` | ۱۷ | `book_pages.id`, `books.id`, `learning_objectives.id`, `users.id` |

### پ) کاتالوگ رسمی ۱۴۰۵–۱۴۰۶ — `catalog.py` (۷ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) |
|---|---|---|---|
| `education_grounds` | `EducationGround` | ۶ | `education_branches.id` |
| `catalog_textbooks` | `CatalogTextbook` | ۲۲ | `academic_years.id`, `catalog_sources.id`, `grades.id`, `subjects.id` *(دارای `book_kind`, `audience`, `experimental`, `regional`)* |
| `catalog_course_textbooks` | `CatalogCourseTextbook` | ۱۰ | `academic_years.id`, `catalog_textbooks.id`, `education_branches.id`, `fields_of_study.id`, `grades.id` |
| `program_availability` | `ProgramAvailability` | ۱۱ | `academic_years.id`, `catalog_sources.id`, `fields_of_study.id` |
| `student_academic_profiles` | `StudentAcademicProfile` | ۹ | `academic_years.id`, `education_branches.id`, `education_grounds.id`, `fields_of_study.id`, `grades.id`, `users.id` |
| `catalog_sources` | `CatalogSource` | ۸ | — |
| `catalog_import_runs` | `CatalogImportRun` | ۹ | `academic_years.id` |

### ت) گفتگو و استناد — `chat.py` (۵ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) |
|---|---|---|---|
| `chat_sessions` | `ChatSession` | ۱۳ | `books.id` *(بدون FK به `users.id`!)* |
| `chat_messages` | `ChatMessage` | ۱۲ | `chat_sessions.id` |
| `chat_message_parts` | `ChatMessagePart` | ۶ | `chat_messages.id` |
| `chat_message_citations` | `ChatMessageCitation` | ۱۲ | `chat_messages.id` |
| `chat_message_attachments` | `ChatMessageAttachment` | ۶ | `chat_messages.id` |

### ث) قابلیت‌ها، مهارت‌ها و اینجست دانش — `capabilities.py` (۵ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) |
|---|---|---|---|
| `capabilities` | `Capability` | ۱۲ | — |
| `skills` | `Skill` | ۱۵ | `capabilities.key` |
| `skill_versions` | `SkillVersion` | ۱۰ | `skills.id` |
| `kb_ingestion_jobs` | `KbIngestionJob` | ۲۲ | `books.id` |
| `source_figures` | `SourceFigure` | ۱۵ | `book_pages.id`, `books.id` |

### ج) حاکمیت AI و ارائه‌دهندگان — `governance.py` (۵ جدول)
| جدول | کلاس | ستون | کلیدهای خارجی (`FK`) |
|---|---|---|---|
| `ai_providers` | `AiProvider` | ۱۳ | — |
| `feature_model_routes` | `FeatureModelRoute` | ۱۲ | `ai_providers.id` |
| `user_quotas` | `UserQuota` | ۹ | `users.id` |
| `ai_audit_logs` | `AiAuditLog` | ۲۰ | — *(بدون FK به `users.id` یا `ai_providers.id`)* |
| `answer_feedback` | `AnswerFeedback` | ۱۷ | `ai_audit_logs.id`, `users.id` |

### چ) فلش‌کارت (SM-2) — `flashcards.py` (۵ جدول)
`flashcard_decks` (۱۱، FK: `books.id`, `users.id`) · `flashcards` (۸، FK: `flashcard_decks.id`) · `flashcard_reviews` (۱۰، FK: `flashcards.id`, `users.id`) · `flashcard_study_sessions` (۱۳، FK: `flashcard_decks.id`, `users.id`) · `flashcard_reports` (۷، FK: `flashcards.id`, `users.id`).

### ح) یادگیری عمیق و تسلط — `phase5.py` (۶ جدول)
`mistake_bank_items` (۲۲، FK: `books.id`, `users.id`) · `deep_solve_sessions` (۱۴، FK: `books.id`, `users.id`) · `mastery_chapter_progress` (۱۱، FK: `books.id`, `users.id`) · `mastery_book_settings` (۶، FK: `books.id`) · `quiz_validation_logs` (۱۰، بدون FK) · `admin_action_logs` (۶، بدون FK).

### خ) دفترچه، کتاب زنده و صوت — `phase6.py` (۴ جدول) و `podcast.py` (۴ جدول)
- `phase6.py`: `notebooks` (۸) · `notebook_blocks` (۱۰) · `living_book_cache` (۱۱) · `audio_cache` (۱۲).
- `podcast.py`: `podcast_episodes` (۲۸) · `podcast_segments` (۱۲) · `podcast_feedbacks` (۷) · `podcast_questions` (۷).

### د) سایر مدل‌ها (۵ جدول)
- `concepts.py` (۱): `concept_links` (۹، FK: `books.id`)
- `exam.py` (۱): `exam_sessions` (۱۶، FK: `books.id` — *بدون FK به `users.id`!*)
- `learner_memory.py` (۱): `learner_memories` (۱۶، FK: `books.id`, `users.id`)
- `phase10.py` (۲): `learning_events` (۱۳، بدون FK) · `phase10_backfill_checkpoints` (۹، بدون FK)

---

## ۲. وضعیت ۳۵ مایگریشن Alembic

تمام ۳۵ فایل مایگریشن در `backend/alembic/versions/` از ریشه `a04a943af8b1` (`initial`) آغاز شده و پس از یک نقطه ادغام (`d1e2f3a4b5c6` از دو شاخه `d4e5f6a7b8c9` و `f6a7b8c9d0e1`) به **یک سرشاخه (single head)** واحد **`c4d5e6f7a8b9`** (`chat_session_pin`) همگرا می‌شوند.

> **ناهنجاری نام‌گذاری (Naming Collision):** فایل `a1b2c3d4e5f6_curriculum_unit_branch_scope.py` با پیشوند `a1b2c3d4e5f6_` نام‌گذاری شده که با فایل `a1b2c3d4e5f6_phase5_deep_learning.py` هم‌پوشانی پیشوند دارد، در حالی که شناسه واقعی `revision` داخل فایل **`d1e2f3a4b5c6`** است. این مورد در اجرای Alembic خطا نمی‌دهد اما برای توسعه‌دهندگان گمراه‌کننده است (در صورت تغییرنام بعدی باید با دقت انجام شود).

فهرست خلاصه زنجیره revisions (۳۵ فایل):
`a04a943af8b1` → `7562ccf427ce` → `c398e215d1aa` → `d4f8b92a1e3c` → `e5a7c1d39b2f` → `f1a2b3c4d5e6` → `a2b3c4d5e6f7` → `b3c4d5e6f7a8` → `c7d8e9f0a1b2` → `d8e9f0a1b2c3` → `e9f0a1b2c3d4` → `f2a3b4c5d6e7` → *(شاخه A: `a1b2c3d4e5f6` → `c3d4e5f6a7b8` → `d4e5f6a7b8c9` | شاخه B: `f6a7b8c9d0e1`)* → merge `d1e2f3a4b5c6` → `e2f3a4b5c6d7` → `f3a4b5c6d7e8` → `a4b5c6d7e8f9` → `b7c1d2e3f4a5` → `c8d9e0f1a2b3` → `d0e1f2a3b4c5` → `e1f2a3b4c5d6` → `b8c9d0e1f2a3` → `c9d0e1f2a3b4` → `a1b2c3d4e5f9` → `b5c6d7e8f9a0` → `d9e0f1a2b3c4` → `a7b6c5d4e3f2` → `b1c2d3e4f5a6` → `c2d3e4f5a6b7` → `d2e3f4a5b6c7` → `a7b8c9d0e1f2` → **`c4d5e6f7a8b9` (HEAD)**.

---

## ۳. ایرادات یکپارچگی و طراحی اسکیمای فعلی

1. **فقدان کلید خارجی (Soft References):** جداول `chat_sessions`، `exam_sessions`، `ai_audit_logs`، `quiz_validation_logs`، `admin_action_logs` و `learning_events` فاقد `ForeignKey` به `users.id` هستند (و `users.plan_code` نیز FK به `plans.code` ندارد). این موضوع ریسک رکوردهای یتیم (orphan records) هنگام حذف کاربر یا تغییر کد پلن ایجاد می‌کند.
2. **هم‌زیستی مدل قدیمی و جدید رشته:** جدول قدیمی `majors` در کنار ساختار کامل جدید `education_branches` / `education_grounds` / `fields_of_study` باقی مانده است.
3. **ذخیره صفحه‌محور بدون Chunk:** جدول `book_pages` واحد نهایی نمایه‌سازی است؛ هیچ جدول `book_chunks`، `extracted_tables`، `extracted_formulas` یا `extracted_charts` وجود ندارد.
4. **مالیِ قابل‌ویرایش درجا:** موجودی در ستون `users.tokens_remaining` overwrite می‌شود (بدون دفترکل immutable / idempotency key برای بازگشت وجه یا اصلاح حسابداری).
5. **انحراف `docker-compose.yml` از CI:** `docker-compose.yml` از `postgres:16-alpine` (بدون اکستنشن `vector`) + Qdrant استفاده می‌کند، در حالی که CI روی `pgvector/pgvector:pg16` (بدون Qdrant) اجرا می‌شود.
6. **داده‌های کاتالوگ ۱۴۰۵–۱۴۰۶ ناقص/نیازمند تأیید:** همه رکوردهای `national_code` در کاتالوگ `NULL` هستند؛ ۴۴ رشته فنی‌وحرفه‌ای و ۷۴ رشته کاردانش با وضعیت `needs_verification` ثبت شده‌اند و کتاب‌های تخصصی فنی‌وحرفه‌ای و کاردانش عمداً seed نشده‌اند.

---

## ۴. جداول و ستون‌های مورد نیاز سند مرجع (پیشنهادی — بدون ایجاد مایگریشن)

| دامنه | جداول/ستون‌های غایب در برابر `Blueprint` | فاز پیشنهادی |
|---|---|---|
| **مالی و AI Credit** | `ai_credit_wallets`, `ai_credit_ledger` (append-only), `model_pricing_catalog` (هزینه ورودی/خروجی واقعی هر مدل), `credit_conversion_rules`, `provider_cost_logs` | فاز ۷ / ۱۱ |
| **کیف‌پول پیامک** | `sms_wallets`, `sms_ledger`, `sms_delivery_logs`, `sms_tariff_rules` | فاز ۱۱ |
| **نقش معلم و کلاس** | `classrooms`, `classroom_members`, `assignments`, `assignment_submissions`, `teacher_feedback` | فاز ۱۰ |
| **والدین و مدرسه والدین** | `parent_student_links` (با کد دعوت/تأیید)، `parent_spending_limits`, `parent_school_courses`, `parent_school_lessons`, `parent_school_progress`, `parent_weekly_reports` | فاز ۱۰ / ۱۲ |
| **داشبورد و ویجت‌ها** | `widget_definitions` (رجیستری ۱۱+ ویجت)، `user_dashboard_layouts`, `role_default_widget_configs` | فاز ۳ |
| **RAG چندرسانه‌ای و Chunking** | `document_chunks` (parent/child + bbox)، `extracted_formulas`, `extracted_tables`, `extracted_charts`, `ingestion_review_decisions` | فاز ۵ / ۶ |
| **Answer Verification** | `answer_verification_logs` (امتیاز استناد، تطابق نقل‌قول، صحت ریاضی، تناسب پایه، حکم pass/repair/refuse) | فاز ۸ |
| **ایجنت‌ها** | `agent_definitions`, `agent_tool_bindings`, `agent_execution_traces` | فاز ۴ |
| **تکرار فاصله‌دار و تسلط** | ستون‌های **FSRS** (`stability`, `difficulty`, `elapsed_days`, `scheduled_days`, `lapses`, `state`) روی `flashcard_reviews`؛ جدول `bkt_skill_states` (`p_init`, `p_transit`, `p_slip`, `p_guess`, `p_known`) | فاز ۹ |
| **آزمون پیشرفته** | `question_bank_items` (تشریحی/کوتاه‌پاسخ/جای‌خالی/تطبیقی + چندگزینه‌ای)، `exam_rubrics`, `exam_item_responses` | فاز ۹ |
| **اعلان‌ها و برنامه‌ریز** | `notifications` (inbox + کانال)، `notification_deliveries`, `study_plans`, `study_plan_tasks` | فاز ۱۰ |
| **امنیت و نقش پویا** | `roles`, `permissions`, `role_permissions` (برای تبدیل ماتریس سخت‌کد فعلی به RBAC قابل‌ویرایش در پنل) | فاز ۱ |
