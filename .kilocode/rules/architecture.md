# Darsyar (Iran AI Tutor): Architecture Rules

> Updated: 2026-12-06 (Phase 3 complete — see `docs/audit/PHASE_3_REPORT.md`, `PHASE_2_REPORT.md`,
> `PHASE_1_REPORT.md`, `PHASE_0_REPORT.md`). See `docs/audit/PROJECT_AUDIT.md` and
> `docs/audit/IMPLEMENTATION_ROADMAP.md` for the full inventory and Phase 0–14 plan.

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

- **Backend (`backend/app/`):** FastAPI async, SQLAlchemy 2 async, Alembic (39 migrations, single head
  `a8b9c0d1e2f3`), 37 modules in `app/api/` (including `admin.py` facade + 8 self-guarded domain
  sub-routers, `admin_roles.py`, `parent.py`, `widgets.py`, and 2 dependency modules; 307 OpenAPI
  operations, 150 `app/**/*.py` files), 76 ORM tables (including dynamic RBAC `roles`/`permissions`/
  `role_permissions`, nullable `storage_backend`/`storage_key` columns on 5 binary-owning tables via
  migration `f7a8b9c0d1e2`, and Phase 3 widget registry tables `widget_definitions`,
  `role_default_widget_configs`, `user_dashboard_layouts` via migration `a8b9c0d1e2f3`), 72 services
  (including zero-dep async `services/storage_backend.py`, ClamAV `services/upload_guard.py`, and
  N+1-free batched `services/widget_service.py` with 11 real DB-backed widgets), standalone workers
  (`scripts/ingestion_worker.py`, `scripts/podcast_worker.py`), S3 migrator
  (`scripts/migrate_storage_to_s3.py`, dry-run default), and orphan-ref auditor
  (`scripts/check_orphan_refs.py`).
- **Frontend (`frontend/`):** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, RTL
  Persian + LTR KaTeX, 43 `page.tsx` routes (`43/43` static generation workers in `next build`):
  public RTL landing page at `/` (live `GET /api/v1/plans`), 22 user/account/guardian routes under
  `/app/*` (including `/app/study/[bookId]`, with 14 non-permanent legacy redirects in
  `lib/appRoutes.ts` / `next.config.ts`), modular 11-widget 3-column RTL student dashboard in
  `components/widgets/*` + `StudentHomeDashboard.tsx` (customizable layout via
  `PUT /api/v1/dashboard/layout` and `POST /api/v1/dashboard/layout/reset`, respecting `is_pinned`
  and live capability auto-hide), and 20 admin routes under `/admin/*` (including `/admin/users/[id]`
  and the Widget Manager tab `/admin?tab=widgets` in `AdminWidgetsPanel.tsx`). Modularized
  `app/admin/page.tsx` (`components/admin/*`) and
  `StudentApp.tsx` (`components/student/*`).
- **AI Gateway (`services/ai_gateway.py`):** Single boundary for all LLM/vision/STT/TTS/embedding
  calls (`core/llm_client.py` holds the SDK import). All keys are Fernet-encrypted (`core/crypto.py`)
  and never returned in plaintext (`api_key: null`). Every call logs to `ai_audit_logs`.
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
