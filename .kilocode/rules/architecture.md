# Darsyar (Iran AI Tutor): Architecture Rules

> Updated: 2026-12-06 (Phase 11 complete — see `docs/audit/PHASE_11_REPORT.md`, `PHASE_10_REPORT.md`, `PHASE_9_REPORT.md`,
> `PHASE_8_REPORT.md`, `PHASE_7_REPORT.md`, `PHASE_6_REPORT.md`, `PHASE_5_REPORT.md`, `PHASE_4_REPORT.md`,
> `PHASE_3_REPORT.md`, `PHASE_2_REPORT.md`, `PHASE_1_REPORT.md`, `PHASE_0_REPORT.md`). See
> `docs/audit/PROJECT_AUDIT.md` and `docs/audit/IMPLEMENTATION_ROADMAP.md` for the full inventory
> and Phase 0–14 plan.

Persian AI private tutor platform grounded in official Iranian textbooks (and explicitly tagged
supplementary resources via `books.source_type` / `catalog_textbooks.book_kind`).
Build strictly phase by phase in small, tested tasks; never break existing healthy features.

## Domain

- Scope: Iranian K-12 education (1405–1406 normalized catalog).
- Grades 1–9: no branch/major.
- Grades 10–12: branch and field of study (`education_branches`, `education_grounds`, `fields_of_study`):
  - **نظری** (۴ رشته: ریاضی‌فیزیک، علوم تجربی، ادبیات و علوم انسانی، علوم و معارف اسلامی)
  - **فنی‌وحرفه‌ای** (۴۴ رشته — نیازمند تکمیل/راستی‌آزمایی کد ملی و کتب تخصصی)
  - **کاردانش** (۷۴ رشته — نیازمند تکمیل/راستی‌آزمایی کد ملی و کتب تخصصی)
- Konkoor mode synthesizes grades 10–12 books across normalized applicability links (`multi_grade_rag.py`).
- Grounding policy: every tutor answer must cite textbook name, chapter, and printed page numbers
  and pass `grounding_guard.py` (`validate_answer_citations_strict`). Unverified `needs_review` /
  `failed` pages must never enter retrieval.

## Current Architecture Snapshot

- **Backend (`backend/app/`):** FastAPI async, SQLAlchemy 2 async, Alembic (50 migrations, single head
  `a0b1c2d3e4f5`), 49 modules in `app/api/` (`50` `.py` incl. `__init__.py`, including `admin.py` facade +
  self-guarded domain sub-routers, `admin_roles.py`, `admin_agents.py`, `admin_rag.py`,
  `admin_verification.py`, `admin_exams.py`, `admin_classrooms.py`, `admin_sms.py`,
  `admin_parent_school.py`, `credits.py`, `parent.py`, `parent_school.py`,
  `teacher.py`, `planner.py`, `notifications.py`, `widgets.py`, and 2 dependency
  modules; 452 OpenAPI operations, 196 `app/**/*.py` files), 111 ORM tables (including dynamic RBAC
  `roles`/`permissions`/`role_permissions`,
  nullable `storage_backend`/`storage_key` columns on 5 binary-owning tables via migration
  `f7a8b9c0d1e2`, Phase 3 widget registry tables `widget_definitions`, `role_default_widget_configs`,
  `user_dashboard_layouts` via migration `a8b9c0d1e2f3`, the human QA publishing gate table
  `ingestion_review_decisions` plus `books.qa_reviewed_by`/`qa_note` via migration `b9c0d1e2f3a4`,
  Phase 4 Agent Studio tables `agent_definitions`, `agent_tool_bindings`, `agent_execution_traces`
  via migration `c0d1e2f3a4b5`, Phase 5 structured extraction tables `extracted_formulas`,
  `extracted_tables`, `extracted_charts` via migration `f5a6b7c8d9e0`, Phase 6 RAG tables
  `document_chunks` (Parent-Child) & `rag_benchmark_cases` plus `books.source_type` via migration
  `a9b0c1d2e3f4`, Phase 7 AI Credit tables `model_pricing_catalog`, `credit_conversion_rules`,
  `ai_credit_wallets`, and append-only `ai_credit_ledger` with SQLite/PG triggers via migration
  `b0c1d2e3f4a5`, Phase 8 Answer Verification tables `answer_verification_policies` &
  `answer_verification_logs` via migration `c1d2e3f4a5b6`, and Phase 9 Learning Sciences tables
  `bkt_skill_states`, `exam_rubrics`, `question_bank_items` plus 8 FSRS columns on
  `flashcard_reviews` via migration `e3f4a5b6c7d8`, and Phase 10 Roles/Planner/Notifications tables
  `classrooms`, `classroom_members`, `assignments`, `assignment_submissions`,
  `parent_student_links`, `study_plans`, `study_plan_tasks`, `study_exam_targets`,
  `notifications`, and `notification_deliveries` via migration `f4a5b6c7d8e9`, and Phase 11
  independent SMS Wallet tables `sms_wallets`, append-only `sms_ledger` (SQLite/PG triggers + ORM
  listeners), `sms_delivery_logs`, and `sms_tariff_rules` plus 7 additive tier/quota columns on
  `plans` via migration `f8a9b0c1d2e3`, and Phase 12 Parent School tables `parent_school_courses`,
  `parent_school_lessons`, and `parent_school_progress` via migration `f9a0b1c2d3e4`, plus Phase 13
  `program_availability.source_url` and partial unique index `uq_catalog_textbook_year_national_code`
  on `(academic_year_id, national_code)` via migration `a0b1c2d3e4f5`, and Phase 14
  `ix_learning_events_created_at` on `learning_events` via migration `0a1b2c3d4e5f`), 99 service
  modules (`100` `.py` incl. `__init__.py`, adding Phase 14 `services/overview_report_service.py`
  (filterable financial/education ERP reports + CSV-with-BOM / RTL print-HTML PDF export),
  `services/alerting.py` (5-rule ops alerting with webhook), `services/backup_service.py`
  (SQLite/PostgreSQL backup-restore with SHA-256 manifest + CLI + `ops-backup-drill.yml` CI drill),
  `services/prompt_injection_guard.py` (EN/FA input injection corpus → `risk_flags` on `/tutor/ask`),
  `core/observability.py` (token-gated Prometheus `/metrics` with route-template cardinality),
  plus Locust load-test suite `backend/loadtests/` with real benchmark in `docs/LOAD_TESTING.md`,
  and Phase 13 `services/catalog_verification_service.py` +
  `db/catalog_data_official.py` + CLI `db/catalog_official_import.py` for official `chap.sch.ir`
  URL validation, per-year `national_code` uniqueness, JSON/CSV template export, transactional
  `catalog/import` with `dry_run` & `catalog_import_runs` audit trail, bulk verify, and student
  common+specialist textbook selector `GET /api/v1/curriculum/catalog-textbooks`; Phase 12 `services/parent_school_service.py` with CMS
  validators, alias-aware plan access gating, interactive quiz/checklist progress serializers,
  idempotent sample course seeding, and `parent_advisor` psychological/educational safety guard
  with Iran emergency hotlines `123`/`1480`/`115`/`110` + `AgentExecutionTrace`; Phase 11 `services/sms_wallet_service.py` with isolated
  `system_otp` vs `system_general` pools, atomic reserve/auto-refund & legacy plan migration, plus
  4 official Blueprint tiers `gift`/`basic`/`professional`/`premium` with backward-compatible
  `normal`/`pro`/`vip`/`trial` alias matching; Phase 10 `services/teacher_service.py`,
  `services/parent_service.py` with real `ParentCreditLimitError` enforcement inside
  `credit_ledger_service.reserve_credits`, `services/planner_service.py` wired into batched
  `widget_service.py:today_plan`, and `services/notification_service.py` honoring user
  `preferences["notifications"]`; Phase 9 `services/fsrs.py`, `services/bkt.py`, `services/exam_grader.py`,
  `services/learning_config_service.py`, `exam_grader` as the 22nd entry in `ROUTABLE_FEATURE_KEYS`,
  and 3 localized BloomTutor pedagogy skills `pedagogy_feynman`/`pedagogy_bloom`/`pedagogy_occam`
  for `15` total `SEED_SKILLS`, alongside Phase 8 `services/math_verifier.py` & `services/answer_verifier.py`,
  Phase 7 `services/credit_ledger_service.py`, and Phase 6 `services/rag_chunking_service.py`,
  `services/rag_reranker_service.py`, `services/rag_control_service.py`, alongside Phase 0–5 services: zero-dep async
  `services/storage_backend.py`, ClamAV + anti-zip-bomb `services/upload_guard.py`, SSRF-hardened
  `services/url_ingest_guard.py`, isolated PDF decode supervisor `services/pdf_isolated.py` +
  `scripts/pdf_decode_worker.py`, zero-dep OOXML/ZIP parsers in `services/document_parser.py` via
  `defusedxml`, deterministic `services/structured_extraction_service.py` with PDF `bbox_json`
  matching, N+1-free batched `services/widget_service.py` with 11 real DB-backed widgets,
  fail-closed `services/book_qa_service.py` / `services/curriculum_access.py`,
  Redis-backed/in-process-fallback `services/circuit_breaker.py` integrated into
  `services/ai_gateway.py`, and `services/agent_runtime.py` with 8 seeded Blueprint agents),
  standalone workers (`scripts/ingestion_worker.py`, `scripts/podcast_worker.py`), S3 migrator
  (`scripts/migrate_storage_to_s3.py`, dry-run default), and orphan-ref auditor
  (`scripts/check_orphan_refs.py`).
- **Frontend (`frontend/`):** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, RTL
  Persian + LTR KaTeX, 53 `page.tsx` routes (`53/53` static generation workers in `next build`):
  public RTL landing page at `/` (live `GET /api/v1/plans`), 30 user/account/role routes under
  `/app/*` (including `/app/teacher`, `/app/classes`, `/app/parent`, `/app/parent/school`
  (`ParentSchoolWorkspace.tsx` + `Parent Advisor` safety guard UI), `/app/planner`,
  `/app/notifications`, `/app/exams`, `/app/study/[bookId]` with split-screen
  `InteractiveWhiteboard.tsx` & `sessionStorage` `tutorStream.ts` checkpoint recovery,
  `/app/account/billing`, and `/app/account/usage`, with 19 non-permanent legacy redirects in
  `lib/appRoutes.ts` / `next.config.ts`), header `NotificationBell.tsx`, modular 11-widget 3-column RTL student dashboard in `components/widgets/*` +
  `StudentHomeDashboard.tsx` (customizable layout via `PUT /api/v1/dashboard/layout` and
  `POST /api/v1/dashboard/layout/reset`, respecting `is_pinned` and live capability auto-hide),
  5-type `ExamRunner.tsx` + `ExamsWorkspace.tsx`, BKT badge in `MasteryWorkspace.tsx`, FSRS memory
  badge in `FlashcardsWorkspace.tsx`, T9.5 quick actions + BloomTutor pedagogy chips in
  `MessageActions.tsx`, live common+specialist textbook preview in `AcademicProfilePicker.tsx`, and
  22 admin routes under `/admin/*` (including `/admin/education/verification`
  (`AdminCatalogVerificationPanel.tsx`), safe clickable official URL links in `AdminCatalogManager.tsx`,
  `/admin/users/[id]`, `/admin/parent-school`, Phase 14 filterable ERP reports block
  `AdminOverviewReports.tsx` (`lib/adminOverviewReports.ts`) with CSV/PDF export inside
  `/admin` overview tab, 26 admin sidebar tabs incl. Widget Manager `/admin?tab=widgets`, Agent Studio
  `/admin?tab=agents`, Phase 6 RAG Control Center `/admin?tab=rag`, Phase 7 AI Credit Financial
  Console `/admin?tab=credits` in `AdminCreditsPanel.tsx`, Phase 8 Answer Verification Center
  `/admin?tab=verification` in `AdminVerificationPanel.tsx`, Phase 9 Exams, Question Bank &
  Learning Sciences Center `/admin?tab=exams` in `AdminExamsPanel.tsx`, Phase 10 Classrooms,
  Parent Links & Notification Supervision `/admin?tab=classrooms` in `AdminClassroomsPanel.tsx`,
  Phase 11 SMS Wallet & 4-Tier Plan Console `/admin?tab=sms` in `AdminSmsWalletPanel.tsx`, and
  Phase 12 Parent School CMS & Safety Guard Lab `/admin?tab=parent_school` in
  `AdminParentSchoolPanel.tsx`, plus student `VerificationBadge.tsx`).
  Modularized
  `app/admin/page.tsx` (`components/admin/*`) and
  `StudentApp.tsx` (`components/student/*`).
- **AI Gateway (`services/ai_gateway.py`):** Single boundary for all LLM/vision/STT/TTS/embedding
  calls (`core/llm_client.py` holds the SDK import). All keys are Fernet-encrypted (`core/crypto.py`)
  and never returned in plaintext (`api_key: null`). Every call logs real per-model cost from
  `model_pricing_catalog` (`_PRICE_PER_MTOK` removed in Phase 7) to `ai_audit_logs`, and supports
  atomic `reserve → settle / refund` AI Credit accounting via `execute_with_credit_reservation`.
- **Auth & Security:** Argon2id passwords (`core/passwords.py`), SMS OTP (`demo`/`kavenegar`/
  `sms_ir`/`webhook`), HMAC-signed revocable `user_sessions`, CSRF double-submit (`core/csrf.py`),
  RBAC roles (`student`, `guardian`, `teacher`, `moderator`, `admin`, `super_admin`), magic-byte +
  optional ClamAV `zINSTREAM` malware upload guard (`services/upload_guard.py`, `off`/`warn`/`strict`
  via `CLAMAV_MODE`), `SVG`/`Mermaid` server sanitizer (`services/visual_safety.py`), startup
  `core/production_guard.py` (with non-breaking `production_warnings`), and Admin live health probes
  (`/api/v1/admin/settings/infrastructure`, `/test-storage`, `/test-clamav`).
- **Approved Product Policy Decisions (2026-12-06):**
  1. Public landing at `/` + User Panel at `/app/*` (implemented in `T2.1`).
  2. Textbook publishing requires a **human QA gate** (supersedes auto-publish; tracked for dedicated
     curriculum publishing update outside Phase 2's `T2.1`–`T2.3` scope).
  3. Grades 10–12 field/major selection is **student self-service**.
  4. Single JS lockfile policy: `frontend/package-lock.json` (`frontend/pnpm-lock.yaml` deleted);
     untracked `google_drive/` removed.
- **Embeddings & Vector Store:** Local `BAAI/bge-m3` (`1024` dimensions) default; supports `qdrant`
  or `pgvector` + PostgreSQL lexical hybrid search via RRF (`retrieval_service.py`).
- **Payments:** Abstract `payment_provider.py` (`demo`, `zarinpal`).

## Coding & Delivery Rules

- Python 3.11+ (CI uses Python 3.12 + PostgreSQL 16 with `pgvector` + Redis 7).
- Node 22 + `npm` (`package-lock.json` is the CI lockfile).
- Never hardcode secrets, real personal phone numbers, internal URLs, or model keys.
- All AI calls go through `services/ai_gateway.py`.
- Never claim a feature or test is `VERIFIED` without executing tests and checking real outputs.
- Keep user panel and admin panel aligned on every phase; ship zero decorative/dead UI controls.

## Never commit

- `.env` / `backend/.env`
- PDFs and uploaded user files
- `backend/storage/`
- `.venv/`, `node_modules/`, build caches
